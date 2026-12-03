"""
Fases: carpetas donde se acomodan los expedientes del sistema (cada expediente en una sola fase).

  · El administrador crea, edita y elimina fases, y mete o mueve expedientes (desde Mi Historial o desde la fase).
  · Al generar (Caso Individual, Carga Masiva, Captura Manual, Excel) cualquiera elige la fase: la pantalla manda la
    fase en el encabezado «X-Fase» y el expediente nuevo se guarda ya en ella (sin tocar cada forma de generar).
  · Los revisores ven las fases y sus expedientes, sin cambiar nada. Los operadores solo eligen la fase al generar.
  · Eliminar una fase no borra expedientes: quedan «Sin fase».
"""
import contextvars
import uuid
from typing import Any, Dict, List

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import event, func
from sqlalchemy.orm import Session

import compartir
import kpis
import models
from auth import require_admin, require_user
from database import get_db

router = APIRouter(prefix="/api/fases", tags=["fases"])
SIN_FASE = "sin"

# La fase elegida en la pantalla al generar (encabezado X-Fase), para los expedientes nuevos de esa petición
FASE_AL_GENERAR: contextvars.ContextVar = contextvars.ContextVar("fase_al_generar", default=None)


class MiddlewareFase:
    """Lee el encabezado X-Fase de cada petición (ASGI puro, para que llegue también a los endpoints síncronos)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        valor = None
        for k, v in scope.get("headers") or []:
            if k == b"x-fase":
                valor = v.decode("latin-1").strip()[:64] or None
                break
        token = FASE_AL_GENERAR.set(valor)
        try:
            return await self.app(scope, receive, send)
        finally:
            FASE_AL_GENERAR.reset(token)


@event.listens_for(Session, "before_flush")
def _poner_fase(session, _contexto, _instancias):
    fase = FASE_AL_GENERAR.get()
    if not fase:
        return
    nuevos = [o for o in session.new if isinstance(o, models.Expediente) and not o.fase_id]
    if not nuevos:
        return
    # Solo una fase que existe (si la borraron mientras tanto, se guarda sin fase)
    with session.no_autoflush:
        existe = session.query(models.Fase.id).filter(models.Fase.id == fase).first() is not None
    if existe:
        for o in nuevos:
            o.fase_id = fase


def _puede_ver(usuario: dict):
    if not (compartir.es_admin(usuario) or usuario.get("role") == "revisor"):
        raise HTTPException(status_code=403, detail="Las fases son para administradores y revisores.")


def _json(f: models.Fase, cuenta: Dict[str, int], aprobados: Dict[str, int]) -> Dict[str, Any]:
    return {"id": f.id, "nombre": f.nombre, "descripcion": f.descripcion or "", "expedientes": cuenta.get(f.id, 0),
            "aprobados": aprobados.get(f.id, 0), "creado_en": f.creado_en.isoformat() if f.creado_en else None}


@router.get("")
def listar(db: Session = Depends(get_db), usuario: dict = Depends(require_user)):
    """Todas las fases. Para cualquiera (la lista para elegir al generar); los conteos solo a administradores y revisores."""
    fases = db.query(models.Fase).order_by(models.Fase.creado_en.asc(), models.Fase.nombre.asc()).all()
    if not (compartir.es_admin(usuario) or usuario.get("role") == "revisor"):
        return {"fases": [{"id": f.id, "nombre": f.nombre} for f in fases]}
    E = models.Expediente
    cuenta = {k: n for k, n in db.query(E.fase_id, func.count(E.id)).group_by(E.fase_id).all()}
    R = models.RevisionExpediente
    aprobados: Dict[str, int] = {}
    ids_aprobados = {r.expediente_id for r in db.query(R.expediente_id).filter(R.estado == "aprobado").all()}
    if ids_aprobados:
        for e in db.query(E.id, E.fase_id).filter(E.fase_id.isnot(None)).all():
            if str(e.id) in ids_aprobados:
                aprobados[e.fase_id] = aprobados.get(e.fase_id, 0) + 1
    return {"fases": [_json(f, cuenta, aprobados) for f in fases], "sin_fase": cuenta.get(None, 0),
            "puede_editar": compartir.es_admin(usuario)}


@router.post("")
def crear(payload: Dict[str, Any] = Body(...), db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    nombre = " ".join(str(payload.get("nombre") or "").split())[:80]
    if not nombre:
        raise HTTPException(status_code=400, detail="Escribe el nombre de la fase.")
    if db.query(models.Fase.id).filter(func.lower(models.Fase.nombre) == nombre.lower()).first():
        raise HTTPException(status_code=400, detail="Ya hay una fase con ese nombre.")
    f = models.Fase(nombre=nombre, descripcion=str(payload.get("descripcion") or "").strip()[:300], creado_por=admin["username"])
    db.add(f)
    db.commit()
    kpis.registrar(admin["username"], "fase_crear", None, None, fase=nombre)
    return _json(f, {}, {})


@router.put("/{fase_id}")
def editar(fase_id: str, payload: Dict[str, Any] = Body(...), db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    f = db.get(models.Fase, fase_id)
    if not f:
        raise HTTPException(status_code=404, detail="Fase no encontrada")
    if "nombre" in payload:
        nombre = " ".join(str(payload.get("nombre") or "").split())[:80]
        if not nombre:
            raise HTTPException(status_code=400, detail="Escribe el nombre de la fase.")
        otra = db.query(models.Fase.id).filter(func.lower(models.Fase.nombre) == nombre.lower(), models.Fase.id != fase_id).first()
        if otra:
            raise HTTPException(status_code=400, detail="Ya hay una fase con ese nombre.")
        f.nombre = nombre
    if "descripcion" in payload:
        f.descripcion = str(payload.get("descripcion") or "").strip()[:300]
    db.commit()
    return _json(f, {}, {})


@router.delete("/{fase_id}")
def eliminar(fase_id: str, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    """Elimina la fase; sus expedientes NO se borran: quedan sin fase."""
    f = db.get(models.Fase, fase_id)
    if not f:
        raise HTTPException(status_code=404, detail="Fase no encontrada")
    n = db.query(models.Expediente).filter(models.Expediente.fase_id == fase_id).update({models.Expediente.fase_id: None}, synchronize_session=False)
    nombre = f.nombre
    db.delete(f)
    db.commit()
    kpis.registrar(admin["username"], "fase_eliminar", None, None, fase=nombre, expedientes=n)
    return {"status": "exito", "sin_fase": n}


@router.post("/asignar")
def asignar(payload: Dict[str, Any] = Body(...), db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    """payload: {"ids": [...], "fase_id": "<id>" | null} — mete (o mueve) esos expedientes a la fase; null = sin fase."""
    fase_id = payload.get("fase_id") or None
    if fase_id and not db.get(models.Fase, fase_id):
        raise HTTPException(status_code=404, detail="Fase no encontrada")
    uids = []
    for i in payload.get("ids") or []:
        try:
            uids.append(uuid.UUID(str(i)))
        except ValueError:
            pass
    if not uids:
        raise HTTPException(status_code=400, detail="Marca al menos un expediente.")
    n = db.query(models.Expediente).filter(models.Expediente.id.in_(uids)).update({models.Expediente.fase_id: fase_id}, synchronize_session=False)
    db.commit()
    kpis.registrar(admin["username"], "fase_asignar", None, None, fase=fase_id, expedientes=n)
    return {"actualizados": n, "fase_id": fase_id}


@router.get("/{fase_id}/expedientes")
def expedientes(fase_id: str, db: Session = Depends(get_db), usuario: dict = Depends(require_user)):
    """Los expedientes de una fase («sin» = los que no tienen fase), con su estado de revisión."""
    _puede_ver(usuario)
    E = models.Expediente
    if fase_id == "todos":  # para «Agregar expedientes»: todos, con su fase
        f = None
        q = db.query(E)
    elif fase_id == SIN_FASE:
        f = None
        q = db.query(E).filter(E.fase_id.is_(None))
    else:
        f = db.get(models.Fase, fase_id)
        if not f:
            raise HTTPException(status_code=404, detail="Fase no encontrada")
        q = db.query(E).filter(E.fase_id == fase_id)
    exps = q.order_by(E.fecha_creacion.desc()).limit(5000).all()
    import revision
    resumen = revision.resumen_por_expediente(db, [str(e.id) for e in exps])
    nombres = {u.username: (u.nombre_mostrar or u.username) for u in db.query(models.Usuario).all()}
    # ¿El revisor lo puede abrir para revisar? (asignado a su dueño o compartido con él; se calcula por dueño)
    es_rev = revision.es_revisor(usuario)
    por_dueno: Dict[str, bool] = {}

    def revisa(e) -> bool:
        if not es_rev:
            return False
        if e.usuario_propietario not in por_dueno:
            por_dueno[e.usuario_propietario] = compartir.revisa_a(db, usuario["username"], e.usuario_propietario)
        return por_dueno[e.usuario_propietario] or compartir.compartido_con(db, e, usuario["username"])
    filas: List[Dict[str, Any]] = []
    for e in exps:
        d = e.datos_extraidos or {}
        filas.append({
            "id": str(e.id), "nombre": d.get("nombre_acreditado") or "", "credito": e.numero_credito,
            "operador": e.usuario_propietario, "operador_nombre": nombres.get(e.usuario_propietario, e.usuario_propietario),
            "fecha": e.fecha_creacion.isoformat() if e.fecha_creacion else None, "estado": (e.estado or "GENERADO").upper(),
            "revision": resumen.get(str(e.id), {}).get("estado", "pendiente"),
            "fase_id": e.fase_id,
            "puede_revisar": revisa(e),
        })
    if f:
        info = {"id": f.id, "nombre": f.nombre, "descripcion": f.descripcion or ""}
    elif fase_id == "todos":
        info = {"id": "todos", "nombre": "Todos los expedientes", "descripcion": ""}
    else:
        info = {"id": SIN_FASE, "nombre": "Sin fase", "descripcion": "Expedientes que todavía no están en ninguna fase."}
    return {"fase": info,
            "expedientes": filas, "puede_editar": compartir.es_admin(usuario)}
