"""
Revisión de expedientes.

  · El administrador asigna a cada REVISOR uno o varios OPERADORES: el revisor ve todos sus expedientes (también los
    nuevos) en su «Bandeja de revisión». El administrador no revisa: asigna, y recibe las revisiones de lo suyo.
  · Los revisores entran por su propio acceso («Revisores») y tienen su propio panel.
  · El revisor NO cambia datos ni el Word: los revisa junto a los PDF (y subraya en el Word y en los PDF), hace
    observaciones y decide: «Aprobar» o «Enviar con observaciones».
  · Al dueño del expediente (operador o administrador) le llega el aviso; corrige, marca cada observación como
    atendida y lo regresa a revisión («Corregido»). El revisor cierra cada observación o la reabre.
  · El sistema marca solo las posibles fallas (alertas), según las reglas que el administrador deja prendidas.
"""
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import event, or_, true
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

import compartir
import cotejo
import kpis
import models
import notificaciones
from auth import require_admin, require_user
from database import get_db

router = APIRouter(prefix="/api/revision", tags=["revision"])

ESTADOS = ("pendiente", "con_observaciones", "corregido", "aprobado")
NOMBRE_ESTADO = {"pendiente": "Pendiente", "con_observaciones": "Con observaciones", "corregido": "Corregido", "aprobado": "Aprobado"}
_SIN = {"", "NO_ENCONTRADO", "NONE", "NULL", "N/A"}

# Lo que el sistema revisa solo: (id, título, detalle, prendida por omisión)
REGLAS = [
    ("escritura", "Falta notario, número o fecha de escritura", "Necesita el notario y, además, el número o la fecha de la escritura (como «Incidencia»).", True),
    ("carta", "Faltan los datos de la carta de instrucción", "Número de carta, fecha de la carta o fecha de liquidación vacíos.", True),
    ("conyuge", "Plantilla de casado(a) sin cónyuge", "La plantilla pide el nombre del cónyuge y viene vacío.", True),
    ("soltero", "Plantilla de soltero(a) con cónyuge", "Trae cónyuge, pero la plantilla es de soltero(a).", True),
    ("monto", "Falta el monto del crédito", "El monto viene vacío.", True),
    ("folio", "Falta el folio real", "El folio real viene vacío.", True),
    ("inmueble", "Faltan los datos del inmueble", "El inmueble viene vacío.", True),
    ("coac", "Coacreditados: faltan datos del trabajador dos", "Plantilla de coacreditados sin nombre o crédito del trabajador dos.", True),
    ("repetido", "Crédito repetido", "Ese número de crédito está en otro expediente.", True),
    ("pdf", "No coincide con los PDF", "Compara el Word con la carta y la constancia guardadas (al abrir el expediente).", True),
    ("complementarios", "Faltan los datos complementarios", "Sin EXP., escritura, volumen o fecha (del Excel).", False),
]


def _vacio(v: Any) -> bool:
    return str(v or "").strip().upper() in _SIN


def _ahora():
    return datetime.now(timezone.utc)


def _nombres(db: Session) -> Dict[str, str]:
    return {u.username: (u.nombre_mostrar or u.username) for u in db.query(models.Usuario).all()}


def es_revisor(usuario: dict) -> bool:
    """Solo los usuarios de tipo «Revisor» revisan (el administrador asigna, no revisa)."""
    return (usuario or {}).get("role") == "revisor" and not compartir.es_admin(usuario)


def operadores_de(db: Session, revisor: str) -> List[str]:
    A = models.AsignacionRevisor
    return [a.operador for a in db.query(A).filter(A.revisor == revisor).all()]


def puede_revisar(db: Session, exp, usuario: dict) -> bool:
    """El revisor revisa lo de sus operadores asignados y lo que le compartieron (siempre sin editar)."""
    if not es_revisor(usuario):
        return False
    yo = usuario.get("username")
    return compartir.revisa_a(db, yo, exp.usuario_propietario) or compartir.compartido_con(db, exp, yo)


def _filtro_del_revisor(db: Session, revisor: str):
    """Condición SQL: expedientes que ese revisor puede revisar (asignados + compartidos con él)."""
    E, C = models.Expediente, models.Compartido
    operadores = operadores_de(db, revisor)
    compartidos = db.query(C).filter(C.con_usuario == revisor).all()
    duenos_todos = {c.propietario for c in compartidos if c.todos}
    ids = []
    for c in compartidos:
        if not c.todos and c.expediente_id:
            try:
                ids.append(uuid.UUID(str(c.expediente_id)))
            except ValueError:
                pass
    if compartir.TODOS in operadores:
        # Revisa todo el sistema: todos los expedientes (menos los de otros revisores, que no hacen expedientes)
        return true(), [o for o in operadores if o != compartir.TODOS], duenos_todos
    condiciones = []
    if operadores or duenos_todos:
        condiciones.append(E.usuario_propietario.in_(set(operadores) | duenos_todos))
    if ids:
        condiciones.append(E.id.in_(ids))
    return (or_(*condiciones) if condiciones else None), operadores, duenos_todos


def _fila(e, r: Dict[str, Any], nombres: Dict[str, str], alertas: List[str]) -> Dict[str, Any]:
    d = e.datos_extraidos or {}
    return {
        "id": str(e.id), "nombre": d.get("nombre_acreditado") or "", "credito": e.numero_credito,
        "plantilla": d.get("plantilla_seleccionada") or d.get("plantilla") or "",
        "operador": e.usuario_propietario, "operador_nombre": nombres.get(e.usuario_propietario, e.usuario_propietario),
        "fecha": e.fecha_creacion.isoformat() if e.fecha_creacion else None,
        "estado_expediente": (e.estado or "GENERADO").upper(),
        "revision": r["estado"], "pendientes": r["pendientes"], "atendidas": r["atendidas"],
        "alertas": alertas,
    }


def _expediente(db: Session, expediente_id: Any):
    try:
        uid = uuid.UUID(str(expediente_id))
    except ValueError:
        raise HTTPException(status_code=400, detail="ID de expediente inválido")
    exp = db.query(models.Expediente).filter(models.Expediente.id == uid).first()
    if not exp:
        raise HTTPException(status_code=404, detail="Expediente no encontrado")
    return exp


def _para_revisar(db: Session, expediente_id: Any, usuario: dict):
    exp = _expediente(db, expediente_id)
    if not puede_revisar(db, exp, usuario):
        raise HTTPException(status_code=404, detail="Expediente no encontrado")
    return exp


def _para_ver(db: Session, expediente_id: Any, usuario: dict):
    """El dueño (y quien tiene acceso) o quien lo revisa."""
    exp = _expediente(db, expediente_id)
    if not (compartir.tiene_acceso(db, exp, usuario) or puede_revisar(db, exp, usuario)):
        raise HTTPException(status_code=404, detail="Expediente no encontrado")
    return exp


def _revision(db: Session, expediente_id: Any, crear: bool = False) -> Optional[models.RevisionExpediente]:
    R = models.RevisionExpediente
    r = db.query(R).filter(R.expediente_id == str(expediente_id)).first()
    if r is None and crear:
        r = R(expediente_id=str(expediente_id), estado="pendiente", marcas_word=[])
        db.add(r)
        db.flush()
    return r


# ---------------------------------------------------------------------------------------------
# Alertas automáticas
# ---------------------------------------------------------------------------------------------
def reglas_prendidas(db: Session) -> Dict[str, bool]:
    ajuste = db.query(models.AjusteSistema).filter(models.AjusteSistema.clave == "reglas_revision").first()
    guardado = (ajuste.valor if ajuste and isinstance(ajuste.valor, dict) else {}) or {}
    return {rid: bool(guardado.get(rid, defecto)) for rid, _, _, defecto in REGLAS}


def _digitos(v: Any) -> str:
    return re.sub(r"\D", "", str(v or ""))


def conteo_creditos(db: Session) -> Dict[str, int]:
    conteo: Dict[str, int] = {}
    for (c,) in db.query(models.Expediente.numero_credito).all():
        d = _digitos(c)
        if len(d) >= 6:
            conteo[d] = conteo.get(d, 0) + 1
    return conteo


def alertas_de(exp, reglas: Dict[str, bool], creditos: Optional[Dict[str, int]] = None) -> List[Dict[str, str]]:
    """Posibles fallas del expediente (con los datos guardados)."""
    d = exp.datos_extraidos or {}
    plantilla = str(d.get("plantilla_seleccionada") or d.get("plantilla") or "").upper()
    salida = []

    def agregar(rid, detalle=""):
        if reglas.get(rid):
            titulo = next(t for i, t, _, _ in REGLAS if i == rid)
            salida.append({"id": rid, "titulo": titulo, "detalle": detalle})

    # Basta el notario con el número de la escritura, o el notario con la fecha (hoja de criterios, igual que «Incidencia»)
    faltan = []
    if _vacio(d.get("notario_origen_completo")):
        faltan.append("notario")
    if _vacio(d.get("numero_escritura")) and _vacio(d.get("fecha_escritura")):
        faltan.append("número o fecha de escritura")
    if faltan:
        agregar("escritura", "Falta: " + ", ".join(faltan) + ".")
    if _vacio(d.get("numero_carta")) and _vacio(d.get("fecha_expedicion")) and _vacio(d.get("fecha_liquidacion")):
        agregar("carta", "Todavía no tiene los datos de la carta.")
    elif any(_vacio(d.get(k)) for k in ("numero_carta", "fecha_expedicion", "fecha_liquidacion")):
        agregar("carta", "Falta parte de los datos de la carta.")
    casado = bool(re.search(r"CASAD[OA]", plantilla))
    if casado and _vacio(d.get("nombre_conyuge")):
        agregar("conyuge")
    if re.search(r"SOLTER[OA]", plantilla) and not _vacio(d.get("nombre_conyuge")):
        agregar("soltero", f"Cónyuge: {d.get('nombre_conyuge')}")
    if _vacio(d.get("monto_credito")):
        agregar("monto")
    if _vacio(d.get("folio_real")):
        agregar("folio")
    if _vacio(d.get("datos_inmueble")):
        agregar("inmueble")
    if "COAC" in plantilla and (_vacio(d.get("nombre_acreditado_2")) or _vacio(d.get("numero_credito_2"))):
        agregar("coac")
    if creditos is not None:
        c = _digitos(exp.numero_credito)
        if len(c) >= 6 and creditos.get(c, 0) > 1:
            agregar("repetido", f"El crédito {c} está en {creditos[c]} expedientes.")
    if any(_vacio(d.get(k)) for k in ("comp_expediente", "comp_escritura", "comp_volumen", "comp_fecha")):
        agregar("complementarios")
    return salida


# ---------------------------------------------------------------------------------------------
# Resúmenes (para la bandeja y para Mi Historial)
# ---------------------------------------------------------------------------------------------
def resumen_por_expediente(db: Session, ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """{expediente_id: {estado, pendientes, atendidas}} solo de los que ya tienen revisión u observaciones."""
    if not ids:
        return {}
    ids = [str(i) for i in ids]
    R, O = models.RevisionExpediente, models.ObservacionRevision
    salida: Dict[str, Dict[str, Any]] = {}
    for r in db.query(R.expediente_id, R.estado).filter(R.expediente_id.in_(ids)).all():
        salida[r[0]] = {"estado": r[1], "pendientes": 0, "atendidas": 0}
    for eid, estado, enviada in db.query(O.expediente_id, O.estado, O.enviada).filter(O.expediente_id.in_(ids)).all():
        s = salida.setdefault(eid, {"estado": "pendiente", "pendientes": 0, "atendidas": 0})
        if estado == "pendiente" and enviada:
            s["pendientes"] += 1
        elif estado == "atendida":
            s["atendidas"] += 1
    return salida


def _obs_json(o: models.ObservacionRevision, nombres: Dict[str, str]) -> Dict[str, Any]:
    return {"id": o.id, "campo": o.campo or "", "texto": o.texto, "documento": o.documento or "", "marca": o.marca or None,
            "estado": o.estado, "enviada": bool(o.enviada), "revisor": o.revisor, "revisor_nombre": nombres.get(o.revisor, o.revisor),
            "respuesta": o.respuesta or "", "atendida_por": nombres.get(o.atendida_por, o.atendida_por) if o.atendida_por else None,
            "atendida_en": o.atendida_en.isoformat() if o.atendida_en else None,
            "creada_en": o.creada_en.isoformat() if o.creada_en else None}


def _observaciones(db: Session, expediente_id: Any) -> List[models.ObservacionRevision]:
    O = models.ObservacionRevision
    return db.query(O).filter(O.expediente_id == str(expediente_id)).order_by(O.creada_en.asc()).all()


# ---------------------------------------------------------------------------------------------
# Bandeja
# ---------------------------------------------------------------------------------------------
@router.get("/bandeja")
def bandeja(operador: str = Query(""), db: Session = Depends(get_db), usuario: dict = Depends(require_user)):
    """Expedientes para revisar: los de los operadores asignados al revisor y los que le compartieron."""
    if not es_revisor(usuario):
        raise HTTPException(status_code=403, detail="Solo los revisores revisan expedientes.")
    E = models.Expediente
    condicion, operadores, duenos_todos = _filtro_del_revisor(db, usuario["username"])
    if condicion is None:
        return {"expedientes": [], "operadores": [], "sin_asignar": True}
    q = db.query(E).filter(condicion)
    if operador:
        q = q.filter(E.usuario_propietario == operador)
    exps = q.order_by(E.fecha_creacion.desc()).limit(3000).all()
    reglas = reglas_prendidas(db)
    creditos = conteo_creditos(db) if reglas.get("repetido") else None
    resumen = resumen_por_expediente(db, [str(e.id) for e in exps])
    nombres = _nombres(db)
    del_pdf = cotejo.alertas_guardadas(db, exps) if reglas.get("pdf") else {}
    filas = [_fila(e, resumen.get(str(e.id), {"estado": "pendiente", "pendientes": 0, "atendidas": 0}), nombres,
                   [a["titulo"] for a in alertas_de(e, reglas, creditos) + del_pdf.get(str(e.id), [])]) for e in exps]
    # Operadores: los asignados y los dueños de lo que le compartieron
    todos = list(dict.fromkeys(list(operadores) + sorted(duenos_todos) + sorted({e.usuario_propietario for e in exps})))
    return {"expedientes": filas, "operadores": [{"usuario": o, "nombre": nombres.get(o, o)} for o in todos]}


@router.get("/historial")
def historial(db: Session = Depends(get_db), usuario: dict = Depends(require_user)):
    """Historial del revisor: los expedientes que YA revisó (aprobó o les mandó observaciones)."""
    if not es_revisor(usuario):
        raise HTTPException(status_code=403, detail="Solo los revisores tienen historial de revisiones.")
    yo = usuario["username"]
    R, O, E = models.RevisionExpediente, models.ObservacionRevision, models.Expediente
    decididos = {r.expediente_id: r for r in db.query(R).filter(R.revisor == yo).all()}
    mis_obs = db.query(O).filter(O.revisor == yo, O.enviada.is_(True)).all()
    ids = set(decididos) | {o.expediente_id for o in mis_obs}
    uids = []
    for i in ids:
        try:
            uids.append(uuid.UUID(str(i)))
        except ValueError:
            pass
    exps = db.query(E).filter(E.id.in_(uids)).all() if uids else []
    resumen = resumen_por_expediente(db, [str(e.id) for e in exps])
    nombres = _nombres(db)
    obs_por_exp: Dict[str, List[models.ObservacionRevision]] = {}
    for o in mis_obs:
        obs_por_exp.setdefault(o.expediente_id, []).append(o)
    filas = []
    for e in exps:
        k = str(e.id)
        f = _fila(e, resumen.get(k, {"estado": "pendiente", "pendientes": 0, "atendidas": 0}), nombres, [])
        mias = obs_por_exp.get(k, [])
        r = decididos.get(k)
        fechas = [x for x in [r.actualizado_en if r else None] + [o.creada_en for o in mias] if x]
        f.update({
            "observaciones_enviadas": len(mias),
            "observaciones_cerradas": sum(1 for o in mias if o.estado == "cerrada"),
            "revisado_en": max(fechas).isoformat() if fechas else None,
            "puede_revisar": puede_revisar(db, e, usuario),
        })
        filas.append(f)
    filas.sort(key=lambda x: x["revisado_en"] or "", reverse=True)
    return {"expedientes": filas}


ACCIONES = {
    "observaciones": "Envió observaciones", "aprobado": "Aprobó el expediente", "cerrada": "Confirmó y cerró una observación",
    "reabierta": "Reabrió una observación", "editada": "Cambió una observación", "eliminada": "Eliminó una observación",
    "atendida": "Marcó una observación como atendida", "corregido": "Regresó el expediente corregido",
}


def _eventos_anteriores(db: Session, exps: Dict[str, Any], con_eventos: set) -> List[Dict[str, Any]]:
    """Para expedientes revisados antes de que existiera el registro: lo que se sabe por sus observaciones."""
    salida = []
    ids = [i for i in exps if i not in con_eventos]
    if not ids:
        return salida
    O, R = models.ObservacionRevision, models.RevisionExpediente
    for o in db.query(O).filter(O.expediente_id.in_(ids), O.enviada.is_(True)).all():
        base = {"expediente_id": o.expediente_id, "campo": o.campo or "", "texto": o.texto}
        salida.append({**base, "actor": o.revisor, "accion": "observaciones", "en": o.creada_en, "detalle": {"observaciones": [{"campo": o.campo or "", "texto": o.texto}]}})
        if o.atendida_en:
            salida.append({**base, "actor": o.atendida_por or exps[o.expediente_id].usuario_propietario, "accion": "atendida", "en": o.atendida_en,
                           "detalle": {"campo": o.campo or "", "texto": o.texto, "respuesta": o.respuesta or ""}})
        if o.cerrada_en:
            salida.append({**base, "actor": o.revisor, "accion": "cerrada", "en": o.cerrada_en, "detalle": {"campo": o.campo or "", "texto": o.texto}})
    for r in db.query(R).filter(R.expediente_id.in_(ids), R.estado == "aprobado").all():
        salida.append({"expediente_id": r.expediente_id, "actor": r.revisor or "", "accion": "aprobado", "en": r.actualizado_en, "detalle": {}})
    return salida


@router.get("/mis-revisiones")
def mis_revisiones(todos: int = 0, db: Session = Depends(get_db), usuario: dict = Depends(require_user)):
    """Para el dueño (operador o administrador): todo lo que pasó en la revisión de sus expedientes, quién y cuándo.
    todos=1 (solo administradores): de todos los expedientes."""
    E, V = models.Expediente, models.EventoRevision
    q = db.query(E)
    if not (todos and compartir.es_admin(usuario)):
        q = q.filter(E.usuario_propietario == usuario["username"])
    revisados = {r.expediente_id for r in db.query(models.RevisionExpediente.expediente_id).all()} | \
                {o.expediente_id for o in db.query(models.ObservacionRevision.expediente_id).filter(models.ObservacionRevision.enviada.is_(True)).all()} | \
                {v.expediente_id for v in db.query(V.expediente_id).all()}
    uids = []
    for i in revisados:
        try:
            uids.append(uuid.UUID(str(i)))
        except ValueError:
            pass
    exps = {str(e.id): e for e in (q.filter(E.id.in_(uids)).all() if uids else [])}
    if not exps:
        return {"eventos": [], "resumen": {}}
    filas = [{"expediente_id": v.expediente_id, "actor": v.actor, "accion": v.accion, "en": v.creado_en, "detalle": v.detalle or {}}
             for v in db.query(V).filter(V.expediente_id.in_(list(exps))).all()]
    filas += _eventos_anteriores(db, exps, {f["expediente_id"] for f in filas})
    nombres = _nombres(db)
    resumen = resumen_por_expediente(db, list(exps))
    salida = []
    for f in filas:
        e = exps[f["expediente_id"]]
        d = e.datos_extraidos or {}
        salida.append({
            "expediente_id": f["expediente_id"], "nombre": d.get("nombre_acreditado") or "", "credito": e.numero_credito,
            "dueno": e.usuario_propietario, "dueno_nombre": nombres.get(e.usuario_propietario, e.usuario_propietario),
            "actor": f["actor"], "actor_nombre": nombres.get(f["actor"], f["actor"]), "es_revisor": f["accion"] not in ("atendida", "corregido"),
            "accion": f["accion"], "accion_texto": ACCIONES.get(f["accion"], f["accion"]), "detalle": f["detalle"],
            "en": f["en"].isoformat() if f["en"] else None,
            "estado_actual": resumen.get(f["expediente_id"], {}).get("estado", "pendiente"),
        })
    salida.sort(key=lambda x: x["en"] or "", reverse=True)
    return {"eventos": salida[:3000]}


@router.get("/{expediente_id}")
def detalle(expediente_id: str, db: Session = Depends(get_db), usuario: dict = Depends(require_user)):
    """Todo lo de la revisión de un expediente (para el revisor, y para el dueño sus observaciones)."""
    exp = _para_ver(db, expediente_id, usuario)
    from main import renglon_historial
    reglas = reglas_prendidas(db)
    r = _revision(db, exp.id)
    nombres = _nombres(db)
    obs = _observaciones(db, exp.id)
    revisor = puede_revisar(db, exp, usuario)
    # Al dueño solo le llegan las observaciones ya enviadas (las que el revisor aún escribe no las ve)
    visibles = [o for o in obs if revisor or o.enviada]
    return {
        "expediente": renglon_historial(exp),
        "operador_nombre": nombres.get(exp.usuario_propietario, exp.usuario_propietario),
        "estado": r.estado if r else "pendiente",
        "revisor": nombres.get(r.revisor, r.revisor) if r and r.revisor else None,
        "marcas_word": (r.marcas_word if r else []) or [],
        "alertas": alertas_de(exp, reglas, conteo_creditos(db) if reglas.get("repetido") else None),
        # Cotejo con los PDF: el último si sigue vigente (si no, la pantalla lo pide a /cotejo)
        "alertas_pdf": cotejo.alertas_guardadas(db, [exp]).get(str(exp.id)) if reglas.get("pdf") else [],
        "cotejo_activo": bool(reglas.get("pdf")),
        "observaciones": [_obs_json(o, nombres) for o in visibles],
        "puede_revisar": revisor,
        "es_dueno": exp.usuario_propietario == usuario.get("username") or compartir.tiene_acceso(db, exp, usuario),
    }


@router.get("/{expediente_id}/cotejo")
def cotejo_con_pdf(expediente_id: str, forzar: int = 0, db: Session = Depends(get_db), usuario: dict = Depends(require_user)):
    """Compara el Word con la carta y la constancia guardadas (lee los PDF; con OCR si hace falta)."""
    exp = _para_ver(db, expediente_id, usuario)
    resultado = cotejo.cotejar(db, exp, forzar=bool(forzar))
    return {**resultado, "alertas": cotejo.alertas_de_resultado(resultado) if resultado.get("estado") == "listo" else []}


@router.get("/{expediente_id}/word")
def word(expediente_id: str, db: Session = Depends(get_db), usuario: dict = Depends(require_user)):
    """El Word oficial del expediente (para verlo y subrayarlo en la revisión). No cambia nada."""
    exp = _para_ver(db, expediente_id, usuario)
    from main import asegurar_word
    ruta = asegurar_word(exp, db)
    if not ruta:
        raise HTTPException(status_code=404, detail="No se pudo obtener el Word de este expediente.")
    with open(ruta, "rb") as f:
        contenido = f.read()
    return Response(contenido, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.put("/{expediente_id}/marcas-word")
def guardar_marcas_word(expediente_id: str, payload: Dict[str, Any] = Body(...), db: Session = Depends(get_db),
                        usuario: dict = Depends(require_user)):
    """Subrayados del revisor sobre el Word: [{id, texto, n, color}]."""
    exp = _para_revisar(db, expediente_id, usuario)
    limpias = []
    for m in (payload.get("marcas") or [])[:300]:
        texto = str((m or {}).get("texto") or "").strip()[:500]
        if not texto:
            continue
        color = str(m.get("color") or "amarillo")
        if not re.fullmatch(r"[a-z]{3,10}|#[0-9a-fA-F]{6}", color):
            color = "amarillo"
        limpias.append({"id": str(m.get("id") or uuid.uuid4().hex)[:40], "texto": texto, "n": max(0, int(m.get("n") or 0)),
                        "color": color.lower(), "por": m.get("por") or usuario["username"]})
    r = _revision(db, exp.id, crear=True)
    r.marcas_word = limpias
    flag_modified(r, "marcas_word")
    db.commit()
    return {"marcas_word": limpias}


@router.post("/{expediente_id}/observaciones")
def agregar_observacion(expediente_id: str, payload: Dict[str, Any] = Body(...), db: Session = Depends(get_db),
                        usuario: dict = Depends(require_user)):
    exp = _para_revisar(db, expediente_id, usuario)
    texto = str(payload.get("texto") or "").strip()
    if not texto:
        raise HTTPException(status_code=400, detail="Escribe la observación.")
    marca = payload.get("marca") if isinstance(payload.get("marca"), dict) else None
    if marca:
        marca = {"texto": str(marca.get("texto") or "")[:500], "color": str(marca.get("color") or "")[:10], "id": str(marca.get("id") or "")[:40]}
    o = models.ObservacionRevision(expediente_id=str(exp.id), revisor=usuario["username"], campo=str(payload.get("campo") or "")[:80],
                                   texto=texto[:2000], documento=str(payload.get("documento") or "")[:20], marca=marca)
    db.add(o)
    _revision(db, exp.id, crear=True)
    db.commit()
    return {"observacion": _obs_json(o, _nombres(db))}


@router.delete("/observaciones/{observacion_id}")
def borrar_observacion(observacion_id: str, db: Session = Depends(get_db), usuario: dict = Depends(require_user)):
    """El revisor elimina una observación (también una ya enviada, si se equivocó)."""
    o = db.query(models.ObservacionRevision).filter(models.ObservacionRevision.id == observacion_id).first()
    if not o:
        raise HTTPException(status_code=404, detail="Observación no encontrada")
    exp = _para_revisar(db, o.expediente_id, usuario)
    if o.enviada:
        _evento(db, exp, usuario["username"], "eliminada", campo=o.campo or "", texto=o.texto)
    db.delete(o)
    db.flush()
    # Sin observaciones enviadas, el expediente vuelve a «Pendiente»; si las que quedan ya están atendidas, a «Corregido»
    r = _revision(db, exp.id)
    if r and r.estado in ("con_observaciones", "corregido"):
        enviadas = [x for x in _observaciones(db, exp.id) if x.enviada]
        if not enviadas:
            r.estado = "pendiente"
        elif r.estado == "con_observaciones" and not any(x.estado == "pendiente" for x in enviadas):
            r.estado = "corregido"
    db.commit()
    return {"status": "exito", "estado": r.estado if r else "pendiente"}


@router.put("/observaciones/{observacion_id}")
def editar_observacion(observacion_id: str, payload: Dict[str, Any] = Body(...), db: Session = Depends(get_db),
                       usuario: dict = Depends(require_user)):
    """El revisor corrige el texto (o el dato) de una observación que todavía no se cierra."""
    o = db.query(models.ObservacionRevision).filter(models.ObservacionRevision.id == observacion_id).first()
    if not o:
        raise HTTPException(status_code=404, detail="Observación no encontrada")
    exp = _para_revisar(db, o.expediente_id, usuario)
    if o.estado == "cerrada":
        raise HTTPException(status_code=400, detail="Esa observación ya está cerrada: reábrela para cambiarla.")
    texto = str(payload.get("texto") if payload.get("texto") is not None else o.texto).strip()
    if not texto:
        raise HTTPException(status_code=400, detail="Escribe la observación.")
    if o.enviada and texto != o.texto:
        _evento(db, exp, usuario["username"], "editada", campo=o.campo or "", antes=o.texto, texto=texto[:2000])
    o.texto = texto[:2000]
    if "campo" in payload:
        o.campo = str(payload.get("campo") or "")[:80]
    if o.enviada and o.estado == "pendiente":
        nombres = _nombres(db)
        acreditado = (exp.datos_extraidos or {}).get("nombre_acreditado") or "el expediente"
        _notificar(db, exp.usuario_propietario, usuario["username"], f"{nombres.get(usuario['username'], usuario['username'])} cambió una observación",
                   f"{acreditado}: {o.texto[:140]}", exp, "editada")
    db.commit()
    return {"observacion": _obs_json(o, _nombres(db))}


def _evento(db: Session, exp, actor: str, accion: str, **detalle):
    """Queda registrado en el historial de revisiones del dueño (pestaña «Revisiones» de Mi Historial)."""
    db.add(models.EventoRevision(expediente_id=str(exp.id), propietario=exp.usuario_propietario, actor=actor, accion=accion, detalle=detalle or {}))


def _notificar(db: Session, para: str, de: str, titulo: str, mensaje: str, exp, accion: str):
    if para and para != de:
        notificaciones.notificar(db, para, "revision", titulo, mensaje, {"expediente_id": str(exp.id), "accion": accion})


@router.post("/{expediente_id}/decision")
def decidir(expediente_id: str, payload: Dict[str, Any] = Body(...), db: Session = Depends(get_db), usuario: dict = Depends(require_user)):
    """«aprobar» o «observaciones» (envía al dueño las observaciones nuevas)."""
    exp = _para_revisar(db, expediente_id, usuario)
    decision = str(payload.get("decision") or "")
    nombres = _nombres(db)
    yo = nombres.get(usuario["username"], usuario["username"])
    acreditado = (exp.datos_extraidos or {}).get("nombre_acreditado") or "el expediente"
    r = _revision(db, exp.id, crear=True)
    obs = _observaciones(db, exp.id)
    if decision == "aprobar":
        for o in obs:
            if o.estado != "cerrada":
                o.estado, o.cerrada_en = "cerrada", _ahora()
        r.estado, r.revisor = "aprobado", usuario["username"]
        _evento(db, exp, usuario["username"], "aprobado")
        _notificar(db, exp.usuario_propietario, usuario["username"], f"{yo} aprobó un expediente", acreditado, exp, "aprobado")
    elif decision == "observaciones":
        nuevas = [o for o in obs if o.estado == "pendiente" and not o.enviada]
        abiertas = [o for o in obs if o.estado == "pendiente"]
        if not abiertas:
            raise HTTPException(status_code=400, detail="Agrega al menos una observación antes de enviarla.")
        for o in nuevas:
            o.enviada = True
        r.estado, r.revisor = "con_observaciones", usuario["username"]
        n = len(nuevas) or len(abiertas)
        _evento(db, exp, usuario["username"], "observaciones",
                observaciones=[{"campo": o.campo or "", "texto": o.texto} for o in (nuevas or abiertas)])
        _notificar(db, exp.usuario_propietario, usuario["username"], f"{yo} te envió {n} observación(es)",
                   f"{acreditado}: corrige y marca cada observación como atendida.", exp, "observaciones")
    else:
        raise HTTPException(status_code=400, detail="Decisión no válida.")
    db.commit()
    kpis.registrar(usuario["username"], "revision", exp.id, exp.numero_credito, decision=decision)
    return {"estado": r.estado, "observaciones": [_obs_json(o, nombres) for o in obs]}


@router.post("/observaciones/{observacion_id}/atender")
def atender(observacion_id: str, payload: Dict[str, Any] = Body(default={}), db: Session = Depends(get_db),
            usuario: dict = Depends(require_user)):
    """El dueño del expediente marca la observación como atendida (con una respuesta opcional)."""
    o = db.query(models.ObservacionRevision).filter(models.ObservacionRevision.id == observacion_id).first()
    if not o or not o.enviada:
        raise HTTPException(status_code=404, detail="Observación no encontrada")
    exp = _expediente(db, o.expediente_id)
    if not compartir.tiene_acceso(db, exp, usuario):
        raise HTTPException(status_code=404, detail="Observación no encontrada")
    o.estado, o.respuesta = "atendida", str(payload.get("respuesta") or "").strip()[:1000]
    o.atendida_por, o.atendida_en = usuario["username"], _ahora()
    _evento(db, exp, usuario["username"], "atendida", campo=o.campo or "", texto=o.texto, respuesta=o.respuesta or "")
    db.flush()
    # Con la última atendida, el expediente regresa solo al revisor como «Corregido» (le llega el aviso)
    regresado = False
    r = _revision(db, exp.id)
    if r and r.estado == "con_observaciones" and not any(x.estado == "pendiente" and x.enviada for x in _observaciones(db, exp.id)):
        _marcar_corregido(db, exp, usuario)
        regresado = True
    db.commit()
    return {"observacion": _obs_json(o, _nombres(db)), "regresado": regresado}


@router.post("/{expediente_id}/regresar")
def regresar(expediente_id: str, db: Session = Depends(get_db), usuario: dict = Depends(require_user)):
    """El dueño ya atendió todo: el expediente regresa al revisor como «Corregido»."""
    exp = _expediente(db, expediente_id)
    if not compartir.tiene_acceso(db, exp, usuario):
        raise HTTPException(status_code=404, detail="Expediente no encontrado")
    obs = _observaciones(db, exp.id)
    if any(o.estado == "pendiente" and o.enviada for o in obs):
        raise HTTPException(status_code=400, detail="Todavía hay observaciones sin atender.")
    actual = _revision(db, exp.id)
    if actual and actual.estado == "corregido":
        return {"estado": "corregido"}  # ya regresó solo al atender la última observación
    r = _marcar_corregido(db, exp, usuario)
    db.commit()
    return {"estado": r.estado}


def _marcar_corregido(db: Session, exp, usuario: dict):
    """El expediente regresa al revisor como «Corregido» y se le avisa."""
    obs = _observaciones(db, exp.id)
    r = _revision(db, exp.id, crear=True)
    r.estado = "corregido"
    _evento(db, exp, usuario["username"], "corregido")
    nombres = _nombres(db)
    yo = nombres.get(usuario["username"], usuario["username"])
    acreditado = (exp.datos_extraidos or {}).get("nombre_acreditado") or "el expediente"
    for rev in {o.revisor for o in obs if o.estado == "atendida"} or ({r.revisor} if r.revisor else set()):
        _notificar(db, rev, usuario["username"], f"{yo} corrigió un expediente", f"{acreditado}: listo para revisarlo de nuevo (márcalo como aprobado si ya quedó).", exp, "corregido")
    return r


@router.post("/observaciones/{observacion_id}/{accion}")
def cerrar_o_reabrir(observacion_id: str, accion: str, db: Session = Depends(get_db), usuario: dict = Depends(require_user)):
    """El revisor confirma una observación atendida (cerrar) o la vuelve a abrir (reabrir)."""
    if accion not in ("cerrar", "reabrir"):
        raise HTTPException(status_code=404, detail="Acción no válida")
    o = db.query(models.ObservacionRevision).filter(models.ObservacionRevision.id == observacion_id).first()
    if not o:
        raise HTTPException(status_code=404, detail="Observación no encontrada")
    exp = _para_revisar(db, o.expediente_id, usuario)
    r = _revision(db, exp.id, crear=True)
    _evento(db, exp, usuario["username"], "cerrada" if accion == "cerrar" else "reabierta", campo=o.campo or "", texto=o.texto)
    if accion == "cerrar":
        o.estado, o.cerrada_en = "cerrada", _ahora()
    else:
        o.estado, o.cerrada_en = "pendiente", None
        o.enviada = True
        r.estado, r.revisor = "con_observaciones", usuario["username"]
        nombres = _nombres(db)
        _notificar(db, exp.usuario_propietario, usuario["username"], f"{nombres.get(usuario['username'], usuario['username'])} reabrió una observación",
                   f"{(exp.datos_extraidos or {}).get('nombre_acreditado') or 'Expediente'}: {o.texto[:120]}", exp, "observaciones")
    db.commit()
    return {"observacion": _obs_json(o, _nombres(db)), "estado": r.estado}


def al_editar(db: Session, exp, cambios: Dict[str, Any]):
    """Si se cambian los datos de un expediente ya aprobado, vuelve a quedar pendiente de revisión."""
    if not cambios:
        return
    r = _revision(db, exp.id)
    if r is not None and r.estado == "aprobado":
        r.estado = "pendiente"


# ---------------------------------------------------------------------------------------------
# Administración: asignaciones y reglas
# ---------------------------------------------------------------------------------------------
@router.get("/admin/config")
def config(db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    usuarios = db.query(models.Usuario).filter(models.Usuario.activo.is_(True)).all()
    A = models.AsignacionRevisor
    asign: Dict[str, List[str]] = {}
    for a in db.query(A).all():
        asign.setdefault(a.revisor, []).append(a.operador)
    revisores = [{"usuario": u.username, "nombre": u.nombre_mostrar or u.username,
                  "operadores": sorted(o for o in asign.get(u.username, []) if o != compartir.TODOS),
                  "todos": compartir.TODOS in asign.get(u.username, [])}
                 for u in usuarios if compartir.rol_de(u) == "revisor"]
    operadores = [{"usuario": u.username, "nombre": u.nombre_mostrar or u.username, "admin": bool(u.es_admin)}
                  for u in usuarios if compartir.rol_de(u) != "revisor"]
    prendidas = reglas_prendidas(db)
    return {"revisores": revisores, "operadores": operadores,
            "reglas": [{"id": i, "titulo": t, "detalle": d, "on": prendidas[i]} for i, t, d, _ in REGLAS]}


@router.put("/admin/asignaciones")
def asignar(payload: Dict[str, Any] = Body(...), db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    """payload: {"revisor": "laura", "operadores": ["anthony", "jorge"]} (la lista completa de ese revisor)."""
    revisor = str(payload.get("revisor") or "")
    u = db.query(models.Usuario).filter(models.Usuario.username == revisor).first()
    if not u or compartir.rol_de(u) != "revisor":
        raise HTTPException(status_code=400, detail="Ese usuario no es revisor.")
    usuarios = db.query(models.Usuario).all()
    validos = {x.username for x in usuarios}
    nombres = {x.username: (x.nombre_mostrar or x.username) for x in usuarios}
    # payload.todos=True: revisa todos los expedientes del sistema (también los de operadores nuevos)
    if payload.get("todos"):
        nuevos = [compartir.TODOS]
    else:
        nuevos = sorted({str(o) for o in (payload.get("operadores") or []) if str(o) in validos and str(o) != revisor})
    A = models.AsignacionRevisor
    antes = set(operadores_de(db, revisor))
    db.query(A).filter(A.revisor == revisor).delete(synchronize_session=False)
    for o in nuevos:
        db.add(A(revisor=revisor, operador=o, creado_por=admin["username"]))
    # Aviso al revisor de lo que le asignaron
    agregados = [o for o in nuevos if o not in antes]
    if compartir.TODOS in agregados:
        notificaciones.notificar(db, revisor, "revision", "Ahora revisas todos los expedientes del sistema",
                                 f"{nombres.get(admin['username'], admin['username'])} te asignó todos los expedientes para revisar.",
                                 {"accion": "asignado", "todos": True})
    elif agregados:
        lista = ", ".join(nombres.get(o, o) for o in agregados)
        notificaciones.notificar(db, revisor, "revision", f"Te asignaron {len(agregados)} operador(es) para revisar",
                                 f"Ya puedes revisar los expedientes de {lista}.", {"accion": "asignado", "operadores": agregados})
    db.commit()
    kpis.registrar(admin["username"], "asignar_revisor", None, None, revisor=revisor, operadores=nuevos)
    return {"revisor": revisor, "operadores": [o for o in nuevos if o != compartir.TODOS], "todos": compartir.TODOS in nuevos}


@router.put("/admin/reglas")
def guardar_reglas(payload: Dict[str, Any] = Body(...), db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    """payload: {"escritura": true, "repetido": false, ...}"""
    actuales = reglas_prendidas(db)
    for rid in actuales:
        if rid in payload:
            actuales[rid] = bool(payload[rid])
    S = models.AjusteSistema
    a = db.query(S).filter(S.clave == "reglas_revision").first()
    if a is None:
        a = S(clave="reglas_revision")
        db.add(a)
    a.valor, a.actualizado_por = actuales, admin["username"]
    flag_modified(a, "valor")
    db.commit()
    return {"reglas": actuales}


# ---------------------------------------------------------------------------------------------
# Aviso a los revisores cuando llegan expedientes nuevos de sus operadores
# (se junta lo de cada guardado; si ya tiene un aviso sin leer de ese operador, se le suma)
# ---------------------------------------------------------------------------------------------
@event.listens_for(Session, "after_flush")
def _anotar_nuevos(session, _contexto):
    for obj in session.new:
        if isinstance(obj, models.Expediente) and obj.usuario_propietario:
            session.info.setdefault("expedientes_nuevos", []).append((obj.usuario_propietario, str(obj.id)))


@event.listens_for(Session, "after_rollback")
def _olvidar_nuevos(session):
    session.info.pop("expedientes_nuevos", None)


@event.listens_for(Session, "after_commit")
def _avisar_nuevos(session):
    nuevos = session.info.pop("expedientes_nuevos", None)
    if not nuevos:
        return
    try:
        from database import SessionLocal
        db = SessionLocal()
        try:
            avisar_expedientes_nuevos(db, nuevos)
            db.commit()
        finally:
            db.close()
    except Exception as e:  # un aviso nunca debe romper el guardado
        print(f"Aviso a revisores: {e}")


def avisar_expedientes_nuevos(db: Session, nuevos: List[tuple]):
    por_dueno: Dict[str, List[str]] = {}
    for dueno, eid in nuevos:
        por_dueno.setdefault(dueno, []).append(eid)
    A, N = models.AsignacionRevisor, models.Notificacion
    asign = db.query(A).filter(A.operador.in_(list(por_dueno) + [compartir.TODOS])).all()
    if not asign:
        return
    nombres = _nombres(db)
    for dueno, ids in por_dueno.items():
        revisores = {a.revisor for a in asign if a.operador in (dueno, compartir.TODOS) and a.revisor != dueno}
        for rev in revisores:
            previo = (db.query(N).filter(N.username == rev, N.tipo == "revision", N.leida_en.is_(None), N.archivada_en.is_(None))
                      .order_by(N.creada_en.desc()).limit(20).all())
            previo = next((n for n in previo if (n.datos or {}).get("accion") == "nuevos" and (n.datos or {}).get("operador") == dueno), None)
            if previo is not None:
                todos_ids = list(dict.fromkeys(list((previo.datos or {}).get("ids") or []) + ids))[-200:]
                previo.datos = {**(previo.datos or {}), "ids": todos_ids, "expediente_id": todos_ids[0] if len(todos_ids) == 1 else None}
                previo.titulo = f"{nombres.get(dueno, dueno)}: {len(todos_ids)} expediente(s) nuevo(s) por revisar"
                flag_modified(previo, "datos")
                import tiempo_real
                tiempo_real.avisar_al_guardar(db, rev)
            else:
                notificaciones.notificar(db, rev, "revision", f"{nombres.get(dueno, dueno)}: {len(ids)} expediente(s) nuevo(s) por revisar",
                                         "Ya están en tu Bandeja de revisión.",
                                         {"accion": "nuevos", "operador": dueno, "ids": ids, "expediente_id": ids[0] if len(ids) == 1 else None})
