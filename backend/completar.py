"""
Completar con la carta de instrucción los expedientes que se proyectaron solo con la constancia.

Flujo:
  1. Se proyecta el expediente con la pura constancia y se descarga su Word.
  2. El personal modifica ese Word a su gusto y lo vuelve a subir aquí (POST /api/completar/words): se reconoce
     de qué expediente es (por una marca que el sistema pone en cada Word, o por el nombre y el crédito/folio)
     y queda como el Word de ese expediente (no se crea otro).
  3. Cuando llega la carta de instrucción, se sube aquí (POST /api/completar/cartas): se lee, se busca su
     expediente (por número de crédito o por nombre) y se completan sus datos. Si ese expediente tiene un Word
     subido, los datos de la carta se escriben en su lugar dentro de ESE Word (respetando lo que modificaron);
     si no, se vuelve a generar con la plantilla.
"""
import hashlib
import io
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

import compartir
import kpis
import models
import services
from auth import require_user
from complementarios import _aplicar, _BLANCO, _credito, _palabras, _plano, _texto_word, _visibles, comparar_nombres
from database import get_db

router = APIRouter(prefix="/api/completar", tags=["completar"])

MARCA = "expediente:"
_MAX = 300
_SIN = {"", "NO_ENCONTRADO", "NONE", "NULL", "N/A", "SIN_CREDITO"}


# ---------------------------------------------------------------------------------------------
# Marca en el Word: así, cuando lo vuelvan a subir, se sabe de qué expediente es
# ---------------------------------------------------------------------------------------------
def marcar_word(ruta: str, expediente_id: Any) -> None:
    try:
        import docx
        d = docx.Document(ruta)
        d.core_properties.identifier = f"{MARCA}{expediente_id}"
        d.save(ruta)
    except Exception as e:
        print(f"No se pudo marcar el Word {ruta}: {e}")


def marca_de_word(contenido: bytes) -> Optional[str]:
    try:
        import docx
        ident = str(docx.Document(io.BytesIO(contenido)).core_properties.identifier or "")
    except Exception:
        return None
    return ident[len(MARCA):].strip() if ident.startswith(MARCA) else None


def _vacio(v: Any) -> bool:
    return str(v or "").strip().upper() in _SIN


def tiene_carta(datos: Dict[str, Any]) -> bool:
    d = datos or {}
    return not (_vacio(d.get("numero_carta")) and _vacio(d.get("fecha_expedicion")) and _vacio(d.get("fecha_liquidacion")))


def word_subido(db: Session, expediente_id: Any) -> Optional[models.WordSubido]:
    return db.query(models.WordSubido).filter(models.WordSubido.expediente_id == str(expediente_id)).first()


def quitar_word_subido(db: Session, expediente_id: Any, usuario: str, motivo: str) -> bool:
    """El Word subido deja de usarse (por ejemplo, porque se editaron los datos en el sistema)."""
    ws = word_subido(db, expediente_id)
    if not ws:
        return False
    db.delete(ws)
    db.add(models.Actividad(username=usuario, tipo="word_subido_quitado", expediente_id=str(expediente_id), detalle={"motivo": motivo}))
    db.flush()  # la sesión no hace autoflush: sin esto, quien pregunte después todavía lo vería
    return True


def con_word_subido(db: Session, ids: List[str]) -> set:
    """De esos expedientes, cuáles tienen un Word subido (sin traer el contenido)."""
    if not ids:
        return set()
    W = models.WordSubido
    return {r[0] for r in db.query(W.expediente_id).filter(W.expediente_id.in_([str(i) for i in ids])).all()}


def ruta_word_subido(db: Session, expediente) -> Optional[str]:
    """Si el expediente tiene un Word subido por el personal, lo deja en disco y regresa su ruta."""
    ws = word_subido(db, expediente.id)
    if not ws or not ws.contenido:
        return None
    from main import GENERADOS_DIR
    os.makedirs(GENERADOS_DIR, exist_ok=True)
    ruta = os.path.join(GENERADOS_DIR, f"subido_{expediente.id}_{uuid.uuid4().hex[:6]}.docx")
    with open(ruta, "wb") as f:
        f.write(ws.contenido)
    return ruta


# ---------------------------------------------------------------------------------------------
# Escribir los datos de la carta en un Word (en los espacios que quedaron vacíos)
# ---------------------------------------------------------------------------------------------
def valores_de_carta(datos: Dict[str, Any]) -> Dict[str, str]:
    """Los datos de la carta con el mismo formato que les da la plantilla."""
    def v(k):
        x = str(datos.get(k) or "").strip()
        return "" if _vacio(x) else x
    credito = v("numero_credito")
    if credito and '"' not in credito and "(" not in credito:
        credito = services.credito_a_letras(credito)
    return {"fecha_expedicion": v("fecha_expedicion"), "numero_carta": v("numero_carta"),
            "fecha_liquidacion": v("fecha_liquidacion"), "numero_credito": credito}


def llenar_carta_en_word(contenido: bytes, valores: Dict[str, str], cual: int = 1) -> (bytes, List[str]):
    """
    Llena en el Word los datos de la carta donde quedaron en blanco:
      «Con fecha ___, el INSTITUTO…» · «…de hipoteca con (el) número ___, al suscrito Notario…»
      «…a partir del día ___. La mencionada carta…» · «…número de crédito ___, CANCELA…»
    cual=2 llena los del trabajador dos (coacreditados: la segunda vez que aparece cada lugar).
    Lo que ya tenga texto no se toca. Regresa (docx, lugares_llenados).
    """
    import docx
    d = docx.Document(io.BytesIO(contenido))
    B = _BLANCO
    lugares = [
        ("fecha de la carta", "fecha_expedicion", r"Con\s+fecha(" + B + r"),\s*el\s+INSTITUTO"),
        ("número de carta", "numero_carta", r"hipoteca\s+con\s+(?:el\s+)?número(" + B + r"),\s*al\s+suscrito"),
        ("fecha de liquidación", "fecha_liquidacion", r"a\s+partir\s+del\s+día(" + B + r")\.\s*La\s+mencionada"),
        ("número de crédito", "numero_credito", r"n[uú]mero\s+de\s+cr[eé]dito(" + B + r"),\s*CANCELA"),
    ]
    hechos: List[str] = []
    vistos: Dict[str, int] = {}
    for p in d.paragraphs:
        for nombre, clave, patron in lugares:
            if not valores.get(clave):
                continue
            # También cuenta el lugar si ya está lleno (para saber cuál es el del trabajador dos)
            lleno_o_vacio = re.compile(patron.replace("(" + B + r")", r"(" + B + r"|\s+[^,\.]{1,200}?)"), re.I)
            for m in list(lleno_o_vacio.finditer(p.text)):
                vistos[clave] = vistos.get(clave, 0) + 1
                if vistos[clave] != cual:
                    continue
                if re.fullmatch(B, m.group(1) or ""):
                    if _aplicar(p, patron, {1: " " + valores[clave]}):
                        hechos.append(nombre)
                break
    # Coacreditados: «…con los números de crédito ___ del “TRABAJADOR UNO” y ___ del “TRABAJADOR DOS”, CANCELA…»
    if valores.get("numero_credito") and "número de crédito" not in hechos:
        q = r"[“\"]"
        patron = (r"n[uú]meros\s+de\s+cr[eé]dito(" + B + r")del\s+" + q + r"TRABAJADOR\s+UNO") if cual == 1 else \
                 (q + r"TRABAJADOR\s+UNO" + r"[”\"]\s+y(" + B + r")del\s+" + q + r"TRABAJADOR\s+DOS")
        for p in d.paragraphs:
            if re.search(patron, p.text) and _aplicar(p, patron, {1: " " + valores["numero_credito"] + " "}):
                hechos.append("número de crédito")
                break
    salida = io.BytesIO()
    d.save(salida)
    return salida.getvalue(), hechos


# ---------------------------------------------------------------------------------------------
# ¿De qué expediente es? (Word o carta)
# ---------------------------------------------------------------------------------------------
def _resumen_exp(e, ws=None) -> Dict[str, Any]:
    d = e.datos_extraidos or {}
    return {"id": str(e.id), "nombre": d.get("nombre_acreditado") or "", "credito": "" if _vacio(e.numero_credito) else e.numero_credito,
            "folio": d.get("folio_real") or "", "dueno": e.usuario_propietario,
            "fecha": e.fecha_creacion.strftime("%d/%m/%Y") if e.fecha_creacion else "",
            "con_carta": tiene_carta(d), "plantilla": d.get("plantilla_seleccionada") or "",
            "word_subido": ({"nombre": ws.nombre, "subido_en": ws.subido_en.isoformat() if ws.subido_en else None,
                             "subido_por": ws.subido_por, "con_carta": bool(ws.con_carta)} if ws else None)}


def _digitos(texto: Any) -> str:
    return re.sub(r"\D", "", str(texto or ""))


def _candidatos_por_texto(exps, texto: str) -> List[Any]:
    """Expedientes cuyo nombre aparece completo en el texto del Word (y, si lo tiene, su crédito o folio)."""
    palabras = set(_plano(texto).split())
    numeros = {_credito(c) for c in re.findall(r"\d{5,11}", texto)}
    salida = []
    for e in exps:
        nombre = (e.datos_extraidos or {}).get("nombre_acreditado") or ""
        pn = _palabras(nombre)
        if not pn or not set(pn) <= palabras:
            continue
        credito = _credito(e.numero_credito) if not _vacio(e.numero_credito) else ""
        folio = _credito(_digitos(str((e.datos_extraidos or {}).get("folio_real") or "").split("(")[0]))
        extra = (credito and credito in numeros) or (folio and folio in numeros)
        salida.append((2 if extra else 1, e))
    if not salida:
        return []
    mejor = max(p for p, _ in salida)
    return [e for p, e in salida if p == mejor]


def _expediente_visible(db: Session, usuario: dict, expediente_id: Any):
    from main import obtener_expediente_autorizado
    return obtener_expediente_autorizado(db, expediente_id, usuario)


# ---------------------------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------------------------
def _no_revisor(usuario: dict):
    if compartir.es_revisor(usuario):
        raise HTTPException(status_code=403, detail="Los revisores no pueden completar expedientes.")


@router.get("/pendientes")
def pendientes(db: Session = Depends(get_db), usuario: dict = Depends(require_user)):
    """Expedientes sin carta de instrucción (y los que ya tienen un Word subido), los más nuevos primero."""
    exps = _visibles(db, usuario).order_by(models.Expediente.fecha_creacion.desc()).limit(3000).all()
    subidos = {w.expediente_id: w for w in db.query(models.WordSubido).filter(models.WordSubido.expediente_id.in_([str(e.id) for e in exps])).all()} if exps else {}
    lista = [_resumen_exp(e, subidos.get(str(e.id))) for e in exps if not tiene_carta(e.datos_extraidos or {}) or str(e.id) in subidos]
    return {"expedientes": lista[:1000], "sin_carta": sum(1 for x in lista if not x["con_carta"])}


@router.post("/words")
async def subir_words(files: List[UploadFile] = File(...), expediente_id: str = Form(""), db: Session = Depends(get_db),
                      usuario: dict = Depends(require_user)):
    """
    Sube los Word que el personal modificó. Cada uno queda como el Word de su expediente (no se crea otro).
    expediente_id (opcional, con un solo archivo): para indicar a mano de qué expediente es.
    """
    _no_revisor(usuario)
    exps = None
    resultados = []
    for archivo in files[:_MAX]:
        nombre = os.path.basename((archivo.filename or "documento.docx").replace("\\", "/"))[:200]
        res: Dict[str, Any] = {"archivo": nombre}
        contenido = await archivo.read()
        if not nombre.lower().endswith(".docx") or not contenido:
            res.update(estado="error", detalle="No es un Word (.docx).")
            resultados.append(res)
            continue
        try:
            texto = _texto_word(contenido)
        except Exception:
            res.update(estado="error", detalle="No se pudo abrir el Word.")
            resultados.append(res)
            continue
        exp = None
        try:
            if expediente_id and len(files) == 1:
                exp = _expediente_visible(db, usuario, expediente_id)
                res["por"] = "elegido"
            elif marca_de_word(contenido):
                exp = _expediente_visible(db, usuario, marca_de_word(contenido))
                res["por"] = "marca"
        except HTTPException:
            exp = None
        if exp is None:
            if exps is None:
                exps = _visibles(db, usuario).order_by(models.Expediente.fecha_creacion.desc()).limit(5000).all()
            cands = _candidatos_por_texto(exps, texto)
            sin_carta = [e for e in cands if not tiene_carta(e.datos_extraidos or {})]
            cands = sin_carta or cands
            if len(cands) == 1:
                exp = cands[0]
                res["por"] = "nombre"
            elif len(cands) > 1:
                res.update(estado="varios", detalle="Hay varios expedientes con ese nombre: elige cuál es.",
                           candidatos=[_resumen_exp(e) for e in cands[:10]])
                resultados.append(res)
                continue
            else:
                res.update(estado="no_encontrado", detalle="No encontré de qué expediente es (ni la marca del sistema ni el nombre del acreditado).")
                resultados.append(res)
                continue
        datos = exp.datos_extraidos or {}
        con_carta = tiene_carta(datos)
        lugares: List[str] = []
        if con_carta:
            # Si el expediente ya tiene los datos de la carta, se escriben de una vez en los espacios vacíos
            contenido, lugares = llenar_carta_en_word(contenido, valores_de_carta(datos))
        ws = word_subido(db, exp.id)
        if ws is None:
            ws = models.WordSubido(expediente_id=str(exp.id))
            db.add(ws)
        ws.nombre, ws.contenido, ws.huella = nombre, contenido, hashlib.sha256(contenido).hexdigest()
        ws.subido_por, ws.subido_en, ws.con_carta = usuario["username"], datetime.now(timezone.utc), con_carta
        db.add(models.Actividad(username=usuario["username"], tipo="word_subido", expediente_id=str(exp.id), numero_credito=exp.numero_credito,
                                detalle={"archivo": nombre, "por": res.get("por"), "carta": lugares}))
        db.commit()
        res.update(estado="actualizado", expediente=_resumen_exp(exp, ws), lugares_carta=lugares)
        resultados.append(res)
    n = sum(1 for r in resultados if r["estado"] == "actualizado")
    kpis.registrar(usuario["username"], "words_subidos", None, None, words=len(resultados), actualizados=n)
    return {"resultados": resultados, "actualizados": n}


def _datos_de_carta(ruta_pdf: str) -> Dict[str, Any]:
    d = services.extraer_datos_pdf(ruta_pdf)
    if d.get("_tipo_documento") != "carta":
        return {}
    return {k: d.get(k) for k in services.CAMPOS_DE_CARTA if not _vacio(d.get(k))}


@router.post("/cartas")
async def subir_cartas(files: List[UploadFile] = File(...), expediente_id: str = Form(""), db: Session = Depends(get_db),
                       usuario: dict = Depends(require_user)):
    """
    Sube cartas de instrucción y completa con ellas su expediente. Si el expediente tiene un Word subido,
    los datos se escriben en ese Word; si no, se vuelve a generar con la plantilla.
    expediente_id (opcional, con un solo archivo): para indicar a mano de qué expediente es.
    """
    _no_revisor(usuario)
    from main import GENERADOS_DIR, limpiar_datos_para_plantilla, regenerar_word_expediente
    import documentos
    exps = None
    resultados = []
    os.makedirs(GENERADOS_DIR, exist_ok=True)
    for archivo in files[:_MAX]:
        nombre = os.path.basename((archivo.filename or "carta.pdf").replace("\\", "/"))[:200]
        res: Dict[str, Any] = {"archivo": nombre}
        contenido = await archivo.read()
        if not contenido.startswith(b"%PDF"):
            res.update(estado="error", detalle="No es un PDF.")
            resultados.append(res)
            continue
        ruta = os.path.join(GENERADOS_DIR, f"carta_{uuid.uuid4().hex}.pdf")
        with open(ruta, "wb") as f:
            f.write(contenido)
        try:
            carta = _datos_de_carta(ruta)
        finally:
            try:
                os.remove(ruta)
            except OSError:
                pass
        if not carta:
            res.update(estado="error", detalle="No parece una carta de instrucción (no se encontraron sus datos).")
            resultados.append(res)
            continue
        res.update(carta={"nombre": carta.get("nombre_acreditado") or "", "credito": carta.get("numero_credito") or "",
                          "numero_carta": carta.get("numero_carta") or ""})
        exp = None
        try:
            if expediente_id and len(files) == 1:
                exp = _expediente_visible(db, usuario, expediente_id)
                res["por"] = "elegido"
        except HTTPException:
            exp = None
        if exp is None:
            if exps is None:
                exps = _visibles(db, usuario).order_by(models.Expediente.fecha_creacion.desc()).limit(5000).all()
            cred = _credito(carta.get("numero_credito"))
            por_credito = [e for e in exps if cred and not _vacio(e.numero_credito) and _credito(e.numero_credito) == cred]
            por_nombre = [e for e in exps if comparar_nombres((e.datos_extraidos or {}).get("nombre_acreditado"), carta.get("nombre_acreditado")) != "distinto"]
            cands = por_credito or por_nombre
            # Primero los que todavía no tienen carta
            cands = [e for e in cands if not tiene_carta(e.datos_extraidos or {})] or cands
            if len(cands) == 1:
                exp = cands[0]
                res["por"] = "credito" if por_credito else "nombre"
            elif len(cands) > 1:
                res.update(estado="varios", detalle="Hay varios expedientes que coinciden: elige cuál es.",
                           candidatos=[_resumen_exp(e) for e in cands[:10]])
                resultados.append(res)
                continue
            else:
                res.update(estado="no_encontrado", detalle="No encontré el expediente de esta carta (ni por número de crédito ni por nombre).")
                resultados.append(res)
                continue
        anteriores = dict(exp.datos_extraidos or {})
        # Coacreditados: si la carta es del trabajador dos, sus datos van con «_2»
        es_dos = bool(anteriores.get("nombre_acreditado_2")) and \
            comparar_nombres(anteriores.get("nombre_acreditado_2"), carta.get("nombre_acreditado")) != "distinto" and \
            comparar_nombres(anteriores.get("nombre_acreditado"), carta.get("nombre_acreditado")) == "distinto"
        sufijo = "_2" if es_dos else ""
        nuevos = {f"{k}{sufijo}": v for k, v in carta.items() if k in ("fecha_expedicion", "numero_carta", "fecha_liquidacion", "numero_credito")}
        if not sufijo and carta.get("entidad_financiera") and _vacio(anteriores.get("entidad_financiera")):
            nuevos["entidad_financiera"] = carta["entidad_financiera"]
        ws = word_subido(db, exp.id)
        lugares: List[str] = []
        v: Dict[str, str] = {}
        try:
            if ws:
                datos = {**anteriores, **nuevos}
                num = datos.get("numero_credito") or exp.numero_credito
                finales = limpiar_datos_para_plantilla(datos, num)
                for k in ("plantilla_seleccionada", "_plantilla_version", "_coacreditados"):
                    if anteriores.get(k) is not None:
                        finales[k] = anteriores[k]
                v = valores_de_carta({c: finales.get(c + sufijo) for c in ("fecha_expedicion", "numero_carta", "fecha_liquidacion", "numero_credito")})
                lleno, lugares = llenar_carta_en_word(ws.contenido, v, cual=2 if sufijo else 1)
                ws.contenido, ws.huella, ws.con_carta = lleno, hashlib.sha256(lleno).hexdigest(), True
                exp.datos_extraidos = finales
                if not _vacio(num):
                    exp.numero_credito = num
                flag_modified(exp, "datos_extraidos")
                db.commit()
            else:
                plantilla = anteriores.get("plantilla_seleccionada") or anteriores.get("plantilla") or "plantilla_manera2.docx"
                regenerar_word_expediente(exp, {"datos": nuevos, "plantilla": plantilla}, db)
        except HTTPException as he:
            db.rollback()
            res.update(estado="error", detalle=he.detail)
            resultados.append(res)
            continue
        except Exception as e:
            db.rollback()
            res.update(estado="error", detalle=f"No se pudo completar: {e}")
            resultados.append(res)
            continue
        # La carta también queda guardada con el expediente (si el almacenamiento de PDF está configurado)
        guardada = False
        try:
            guardada = documentos.guardar_pdf(db, exp, "carta2" if sufijo else "carta", nombre, contenido, usuario.get("username"))
        except Exception as e:
            db.rollback()
            print(f"Aviso: no se guardó la carta {nombre}: {e}")
        db.add(models.Actividad(username=usuario["username"], tipo="carta_completada", expediente_id=str(exp.id), numero_credito=exp.numero_credito,
                                detalle={"archivo": nombre, "por": res.get("por"), "word_subido": bool(ws), "lugares": lugares, "trabajador": 2 if sufijo else 1}))
        db.commit()
        res.update(estado="completado", expediente=_resumen_exp(exp, word_subido(db, exp.id)), word_subido=bool(ws), lugares=lugares,
                   carta_guardada=guardada, trabajador=2 if sufijo else 1)
        if ws and len(lugares) < len([x for x in v.values() if x]):
            res["detalle"] = "Algunos datos no se encontraron en blanco en el Word (¿ya estaban escritos o se cambió esa parte?). Revísalo."
        resultados.append(res)
    n = sum(1 for r in resultados if r["estado"] == "completado")
    kpis.registrar(usuario["username"], "cartas_completadas", None, None, cartas=len(resultados), completados=n)
    return {"resultados": resultados, "completados": n}
