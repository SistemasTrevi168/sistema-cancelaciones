"""
Cotejo del Word contra los PDF del expediente (Revisión).

El sistema vuelve a leer la carta y la constancia guardadas (con la misma lectura que usa al crear el expediente)
y compara cada dato con lo que lleva el Word:
  · Word hecho con la plantilla: se compara contra los datos del expediente (son los que se escriben en el Word).
  · Word subido por el personal (Completar con cartas): se busca el dato del PDF dentro del texto del Word.
Lo que no coincide sale como alerta «No coincide con la carta/constancia».

Lo leído de cada PDF se guarda por su huella (LecturaPdf): un PDF escaneado pasa por OCR una sola vez.
El último cotejo se guarda con una «firma» (PDF + datos + Word subido); si algo cambia, se vuelve a hacer.
"""
import hashlib
import json
import os
import re
import tempfile
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

import completar
import documentos
import models
import services

# (campo, etiqueta, de qué documento sale, cómo se compara)
CAMPOS = [
    ("nombre_acreditado", "Nombre del acreditado", "carta", "texto"),
    ("numero_credito", "Número de crédito", "carta", "digitos"),
    ("numero_carta", "Número de carta", "carta", "digitos"),
    ("fecha_expedicion", "Fecha de la carta", "carta", "fecha"),
    ("fecha_liquidacion", "Fecha de liquidación", "carta", "fecha"),
    ("monto_credito", "Monto del crédito", "constancia", "monto"),
    ("folio_real", "Folio real", "constancia", "digitos"),
    ("numero_escritura", "Número de escritura", "constancia", "numero"),
    ("fecha_escritura", "Fecha de escritura", "constancia", "fecha"),
    ("notario_origen_completo", "Notario", "constancia", "texto"),
    ("datos_inmueble", "Inmueble", "constancia", "parecido"),
    ("nombre_acreditado_2", "Nombre del trabajador dos", "carta", "texto"),
    ("numero_credito_2", "Crédito del trabajador dos", "carta", "digitos"),
]
_VACIOS = {"", "NO_ENCONTRADO", "N/A", "NULL", "NONE", "UNDEFINED", "NO CONSTA", "SIN DATO"}
DOCUMENTO = {"carta": "la carta", "constancia": "la constancia"}


def _vacio(v: Any) -> bool:
    return str(v or "").strip().strip('"').upper() in _VACIOS


def _texto(v: Any) -> str:
    t = unicodedata.normalize("NFD", str(v or ""))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn").upper()
    t = re.sub(r"[^A-Z0-9Ñ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _digitos(v: Any) -> str:
    """'"0587654321" (cero cinco...)' -> '0587654321' (los dígitos entre comillas, o todos los dígitos)."""
    t = str(v or "")
    m = re.search(r'"\s*([\d\s\-]+?)\s*"', t)
    d = re.sub(r"\D", "", m.group(1) if m else t)
    return d.lstrip("0") or d


def _fecha(v: Any) -> str:
    t = str(v or "")
    if re.search(r"\d", t):
        try:
            convertida = services.convertir_fecha_texto(t)
            if convertida and convertida != "NO_ENCONTRADO":
                t = convertida
        except Exception:
            pass
    return _texto(t)


def _numero(v: Any) -> str:
    try:
        n = services.cualquier_numero_a_entero(str(v or "").strip().strip('"'))
        if n:
            return str(n)
    except Exception:
        pass
    d = _digitos(v)
    return d or _texto(v)


def _monto(v: Any) -> str:
    try:
        n = services.normalizar_monto(v)
    except Exception:
        n = None
    return f"{n:.2f}" if n is not None else _texto(v)


_FORMA = {"texto": _texto, "digitos": _digitos, "fecha": _fecha, "numero": _numero, "monto": _monto, "parecido": _texto}


def iguales(tipo: str, a: Any, b: Any) -> bool:
    x, y = _FORMA[tipo](a), _FORMA[tipo](b)
    if tipo == "parecido":
        return SequenceMatcher(None, x, y).ratio() >= 0.8
    return x == y


def _mostrar(tipo: str, v: Any) -> str:
    """Cómo se enseña el dato en la alerta (los números sin su letra)."""
    if tipo == "digitos":
        m = re.search(r'"\s*([\d\s\-]+?)\s*"', str(v or ""))
        return (m.group(1) if m else re.sub(r"\D", "", str(v or ""))) or _corto(v)
    return _corto(v)


def _corto(v: Any, n: int = 140) -> str:
    t = re.sub(r"\s+", " ", str(v or "")).strip()
    return t if len(t) <= n else t[:n].rstrip() + "…"


# ---------------------------------------------------------------------------------------------
# Lectura de los PDF (con caché por huella)
# ---------------------------------------------------------------------------------------------
def _leer_pdf(db: Session, doc: models.Documento) -> Dict[str, Any]:
    if doc.huella:
        guardada = db.get(models.LecturaPdf, doc.huella)
        if guardada is not None:
            return dict(guardada.datos or {})
    contenido = documentos._bajar(doc.clave)
    with tempfile.TemporaryDirectory() as carpeta:
        ruta = os.path.join(carpeta, "documento.pdf")
        with open(ruta, "wb") as f:
            f.write(contenido)
        datos = services.extraer_datos_pdf(ruta)
    datos = json.loads(json.dumps(datos, default=str))
    if doc.huella and "error_extraccion" not in datos:
        db.merge(models.LecturaPdf(huella=doc.huella, datos=datos))
        db.flush()
    return datos


def _texto_word(contenido: bytes) -> str:
    import io
    import docx
    d = docx.Document(io.BytesIO(contenido))
    partes = [p.text for p in services._parrafos(d)]
    for s in d.sections:
        partes += [p.text for p in s.header.paragraphs]
    return "\n".join(partes)


# ---------------------------------------------------------------------------------------------
# Firma: con qué PDF, datos y Word se hizo el cotejo
# ---------------------------------------------------------------------------------------------
def firma(datos: Dict[str, Any], huellas: List[str], huella_word: str = "") -> str:
    base = {"pdf": sorted(huellas), "datos": {c: str((datos or {}).get(c) or "") for c, *_ in CAMPOS}, "word": huella_word or ""}
    return hashlib.sha256(json.dumps(base, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _huella_word(ws: Optional[models.WordSubido]) -> str:
    if not ws:
        return ""
    return ws.huella or hashlib.sha256(ws.contenido or b"").hexdigest()


def firmas_de(db: Session, exps: List[Any]) -> Dict[str, str]:
    """Firma actual de varios expedientes (pocas consultas, para la bandeja)."""
    ids = [str(e.id) for e in exps]
    if not ids:
        return {}
    D = models.Documento
    huellas: Dict[str, List[str]] = {}
    for eid, h in db.query(D.expediente_id, D.huella).filter(D.expediente_id.in_(ids), D.borrado_en.is_(None)).all():
        huellas.setdefault(eid, []).append(h or "")
    W = models.WordSubido
    words = {w.expediente_id: _huella_word(w) for w in db.query(W).filter(W.expediente_id.in_(ids)).all()}
    return {str(e.id): firma(e.datos_extraidos or {}, huellas.get(str(e.id), []), words.get(str(e.id), ""))
            for e in exps if huellas.get(str(e.id))}


def alertas_guardadas(db: Session, exps: List[Any]) -> Dict[str, List[Dict[str, str]]]:
    """Alertas del último cotejo de cada expediente, si sigue vigente (mismos PDF, datos y Word)."""
    actuales = firmas_de(db, exps)
    if not actuales:
        return {}
    C = models.CotejoPdf
    salida = {}
    for c in db.query(C).filter(C.expediente_id.in_(list(actuales))).all():
        if c.firma == actuales.get(c.expediente_id):
            salida[c.expediente_id] = alertas_de_resultado(c.resultado or {})
    return salida


def alertas_de_resultado(resultado: Dict[str, Any]) -> List[Dict[str, str]]:
    salida = []
    for d in resultado.get("diferencias", []):
        salida.append({
            "id": "pdf", "campo": d["campo"],
            "titulo": f"No coincide con {DOCUMENTO.get(d['documento'], 'el PDF')}: {d['etiqueta']}",
            "detalle": f"Word: {d['word'] or '(vacío)'} · {DOCUMENTO.get(d['documento'], 'PDF').capitalize()}: {d['pdf']}",
        })
    return salida


# ---------------------------------------------------------------------------------------------
# El cotejo
# ---------------------------------------------------------------------------------------------
def comparar(datos_word: Dict[str, Any], datos_pdf: Dict[str, Any], texto_word: Optional[str] = None) -> Dict[str, Any]:
    """Compara campo por campo. Con texto_word (Word subido) se busca el dato del PDF dentro del Word."""
    diferencias, revisados, sin_leer = [], [], []
    word_txt = _texto(texto_word) if texto_word is not None else ""
    word_dig = re.sub(r"\D", "", texto_word or "")
    for campo, etiqueta, doc, tipo in CAMPOS:
        en_pdf = datos_pdf.get(campo)
        if campo.endswith("_2") and _vacio(en_pdf) and _vacio(datos_word.get(campo)):
            continue
        if _vacio(en_pdf):
            sin_leer.append(etiqueta)
            continue
        revisados.append(etiqueta)
        if texto_word is not None:
            if tipo in ("digitos", "monto"):
                buscado = _digitos(en_pdf) if tipo == "digitos" else re.sub(r"\D", "", _monto(en_pdf).split(".")[0])
                ok = bool(buscado) and buscado in word_dig
            elif tipo == "parecido":
                ok = SequenceMatcher(None, _texto(en_pdf), word_txt).find_longest_match(0, len(_texto(en_pdf)), 0, len(word_txt)).size >= 0.8 * len(_texto(en_pdf))
            elif tipo == "numero":
                ok = _texto(en_pdf) in word_txt or (_numero(en_pdf).isdigit() and _numero(en_pdf) in word_dig)
            else:
                ok = _FORMA[tipo](en_pdf) in word_txt
            if not ok:
                diferencias.append({"campo": campo, "etiqueta": etiqueta, "documento": doc, "word": "(no aparece en el Word)", "pdf": _mostrar(tipo, en_pdf)})
            continue
        en_word = datos_word.get(campo)
        if _vacio(en_word) or not iguales(tipo, en_word, en_pdf):
            diferencias.append({"campo": campo, "etiqueta": etiqueta, "documento": doc,
                                "word": "" if _vacio(en_word) else _mostrar(tipo, en_word), "pdf": _mostrar(tipo, en_pdf)})
    return {"diferencias": diferencias, "revisados": revisados, "sin_leer": sin_leer}


def cotejar(db: Session, exp, forzar: bool = False) -> Dict[str, Any]:
    """Cotejo del Word del expediente contra sus PDF guardados (usa el último si nada cambió)."""
    docs = [d for d in documentos.vigentes(db, str(exp.id)) if d.tipo in ("carta", "carta2", "constancia")]
    if not documentos.configurado():
        return {"estado": "sin_almacen"}
    if not docs:
        return {"estado": "sin_pdf"}
    ws = completar.word_subido(db, exp.id)
    f = firma(exp.datos_extraidos or {}, [d.huella or "" for d in docs], _huella_word(ws))
    guardado = db.get(models.CotejoPdf, str(exp.id))
    if guardado and guardado.firma == f and not forzar:
        return guardado.resultado
    try:
        lecturas = [_leer_pdf(db, d) for d in docs]
        import main
        datos_pdf, _actos, _sug = main.leer_grupo(lecturas, [d.nombre for d in docs], exp.numero_credito or "")
    except Exception as e:
        print(f"Cotejo con PDF de {exp.id}: {e}")
        return {"estado": "error", "mensaje": "No se pudieron leer los PDF de este expediente."}
    texto_word = _texto_word(ws.contenido) if ws and ws.contenido else None
    resultado = {"estado": "listo", "word_subido": texto_word is not None, "documentos": [d.nombre for d in docs],
                 **comparar(exp.datos_extraidos or {}, datos_pdf, texto_word)}
    if guardado:
        guardado.firma, guardado.resultado = f, resultado
    else:
        db.add(models.CotejoPdf(expediente_id=str(exp.id), firma=f, resultado=resultado))
    db.commit()
    return resultado
