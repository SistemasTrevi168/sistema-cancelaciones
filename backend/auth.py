from fastapi import APIRouter, Response, Request, HTTPException, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
from passlib.context import CryptContext
import os
import time
import uuid

from database import get_db
from models import Usuario, Sesion
import nombres

pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto"
)

# Duración de la sesión (igual que la cookie: 24 horas)
DURACION_SESION = timedelta(hours=24)

# Ya no se cierra la sesión por inactividad. Al entrar, la persona elige:
#  - «Mantener la sesión activa en este dispositivo»: dura DIAS_SESION_MANTENIDA días desde su último uso.
#  - Sin marcar: se cierra sola a la HORA_CIERRE_SESION (hora del centro de México), fin del horario de trabajo.
#    Si entra después de esa hora, se cierra HORAS_FUERA_DE_HORARIO horas después de entrar.
INACTIVIDAD_SEGUNDOS = 0  # (se conserva el nombre: 0 = sin cierre por inactividad)
HORA_CIERRE_SESION = os.getenv("HORA_CIERRE_SESION", "20:00")
HORAS_FUERA_DE_HORARIO = float(os.getenv("HORAS_FUERA_DE_HORARIO", "2"))
DIAS_SESION_MANTENIDA = int(os.getenv("DIAS_SESION_MANTENIDA", "30"))
try:
    from zoneinfo import ZoneInfo
    ZONA_MX = ZoneInfo("America/Mexico_City")
except Exception:  # pragma: no cover
    ZONA_MX = timezone(timedelta(hours=-6))
# Funciones que tiene esta versión del servidor: la pantalla solo muestra las que el servidor ya sabe hacer
# (así, si la pantalla se publica antes que el servidor, no aparecen botones que todavía no funcionarían)
FUNCIONES = ["editar_expediente", "actualizar_existente", "password_usuario", "compartir", "restablecer_password", "observaciones", "notificaciones", "registro_compartidos", "tiempo_real", "comentarios", "coincidencias", "panel_admin", "zip_historial", "sesion_horario", "redactar_inmueble", "genero_usuario", "editar_usuario", "datos_complementarios", "compartir_solo_admin", "testimonios", "revision", "fases"]
GRACIA_SEGUNDOS = int(os.getenv("GRACIA_SEGUNDOS", "45"))

# Por qué se cerró una sesión (para avisarle al otro dispositivo). Se guarda en memoria unas horas.
_MOTIVOS_CIERRE: dict = {}


def anotar_cierre(ids, motivo: str):
    ahora = time.time()
    for sid in ids:
        _MOTIVOS_CIERRE[sid] = (motivo, ahora)
    # Se avisa al instante al navegador de esa sesión (si está conectado)
    try:
        import tiempo_real
        for sid in ids:
            tiempo_real.publicar_cierre(sid, motivo)
    except Exception as e:
        print(f"Aviso en tiempo real no enviado: {e}")
    for sid, (_, t) in list(_MOTIVOS_CIERRE.items()):
        if ahora - t > 6 * 3600:
            _MOTIVOS_CIERRE.pop(sid, None)


def motivo_de_cierre(sid: str) -> str:
    return (_MOTIVOS_CIERRE.get(sid) or ("expirada", 0))[0]


def hash_password(password: str) -> str:
    # Truncar a 72 bytes si excede el límite estricto de bcrypt
    pwd_bytes = password.encode('utf-8')[:72]
    return pwd_context.hash(pwd_bytes.decode('utf-8', errors='ignore'))


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _a_utc(fecha: datetime) -> datetime:
    """Normaliza fechas sin zona horaria (algunas BD las regresan así) a UTC."""
    if fecha.tzinfo is None:
        return fecha.replace(tzinfo=timezone.utc)
    return fecha


LONGITUD_MINIMA_PASSWORD = 6


def validar_password_nueva(password: str):
    """Reglas mínimas para una contraseña nueva."""
    if not password or len(password) < LONGITUD_MINIMA_PASSWORD:
        raise HTTPException(status_code=400, detail=f"La contraseña debe tener al menos {LONGITUD_MINIMA_PASSWORD} caracteres.")
    if len(password.encode("utf-8")) > 72:
        raise HTTPException(status_code=400, detail="La contraseña es demasiado larga (máximo 72 caracteres).")


def cerrar_sesiones_de(db: Session, username: str, excepto: str = None, motivo: str = "cerrada"):
    """Cierra todas las sesiones abiertas de un usuario (opcionalmente menos una)."""
    import tiempo_real
    tiempo_real.avisar_al_guardar(db, username, "sesiones")
    q = db.query(Sesion).filter(Sesion.username == username)
    if excepto:
        q = q.filter(Sesion.id != excepto)
    anotar_cierre([s.id for s in q.all()], motivo)
    q.delete(synchronize_session=False)


def _inactiva(sesion) -> bool:
    """Ya no hay cierre por inactividad (se dejó la función por compatibilidad)."""
    return False


def _hora_cierre():
    try:
        h, m = (int(x) for x in str(HORA_CIERRE_SESION).strip().split(":")[:2])
        return h % 24, m % 60
    except Exception:
        return 20, 0


def cierre_programado(desde: datetime) -> datetime:
    """Cuándo se cierra una sesión sin «mantener» abierta a esa hora: hoy a la hora de cierre (o unas horas después si ya pasó)."""
    local = _a_utc(desde).astimezone(ZONA_MX)
    h, m = _hora_cierre()
    cierre = local.replace(hour=h, minute=m, second=0, microsecond=0)
    if local >= cierre:
        # Entró después del horario: se le dan unas horas más
        cierre = local + timedelta(hours=HORAS_FUERA_DE_HORARIO)
    return cierre.astimezone(timezone.utc)


def sesion_mantenida(sesion) -> bool:
    return bool(getattr(sesion, "mantener", False))


def vence(sesion) -> datetime:
    """Hora a la que vence la sesión (la que llegue primero: su expiración o el fin del horario)."""
    fin = _a_utc(sesion.expira_en)
    if not sesion_mantenida(sesion) and sesion.creada_en:
        fin = min(fin, cierre_programado(sesion.creada_en))
    return fin


def _motivo_vencida(sesion) -> str:
    return "expirada" if sesion_mantenida(sesion) else "horario"


def _marcar_uso(sesion, db: Session):
    """Guarda el último uso de la sesión (como máximo cada 10 segundos)."""
    try:
        ultimo = getattr(sesion, "ultimo_uso", None)
        if ultimo is None or (_ahora() - _a_utc(ultimo)).total_seconds() >= 10:
            sesion.ultimo_uso = _ahora()
            if sesion_mantenida(sesion):
                # «Mantener activa»: cuenta desde el último uso
                sesion.expira_en = _ahora() + timedelta(days=DIAS_SESION_MANTENIDA)
            db.commit()
    except Exception:
        db.rollback()


def comprobar_password(user: Usuario, password: str, db: Session) -> bool:
    """
    Verifica la contraseña contra el hash bcrypt.
    Si en la BD quedó una contraseña en texto plano (insertada a mano), se acepta
    UNA vez y se reemplaza de inmediato por su versión encriptada, para que deje
    de existir en texto plano sin dejar fuera al usuario.
    """
    try:
        return pwd_context.verify(password, user.password_hash)
    except Exception:
        pass

    if user.password_hash and user.password_hash == password:
        user.password_hash = hash_password(password)
        db.commit()
        return True
    return False


router = APIRouter(prefix="/api/auth", tags=["Autenticación"])


# Schemas de Pydantic
class LoginRequest(BaseModel):
    username: str
    password: str
    # «Mantener la sesión activa en este dispositivo»
    mantener: bool = False
    # Por dónde entra: "revisor" (acceso de Revisores) o "general" (operadores y administradores).
    # Vacío: versiones anteriores de la página (se deja entrar como antes).
    portal: str = ""


class VerifyPasswordRequest(BaseModel):
    password: str


class CambiarPasswordRequest(BaseModel):
    password_actual: str
    password_nueva: str


# --- SEMILLERO: CREAR USUARIOS INICIALES SI LA TABLA ESTÁ VACÍA ---
def inicializar_usuarios_default(db: Session):
    if db.query(Usuario).count() == 0:
        nuevo_admin = Usuario(
            username="admin",
            password_hash=hash_password("admin123"),
            es_admin=True
        )
        if hasattr(Usuario, "role"):
            setattr(nuevo_admin, "role", "admin")
        db.add(nuevo_admin)
        db.commit()


# --- DEPENDENCIAS DE SEGURIDAD (usar con Depends en los endpoints) ---

def session_id_de(request: Request):
    """
    Identificador de la sesión: de la cookie o del encabezado "Authorization: Bearer ...".
    El encabezado es necesario en iPhone/Safari, que bloquea las cookies entre
    sitios distintos (el frontend está en vercel.app y el backend en railway.app).
    """
    cookie = request.cookies.get("session_id")
    if cookie:
        return cookie
    encabezado = request.headers.get("authorization") or ""
    if encabezado.lower().startswith("bearer "):
        token = encabezado[7:].strip()
        return token or None
    return None


def obtener_sesion(request: Request, db: Session) -> dict:
    session_id = session_id_de(request)
    if not session_id:
        raise HTTPException(status_code=401, detail="Sesión no válida o expirada")

    sesion = db.query(Sesion).filter(Sesion.id == session_id).first()
    if not sesion:
        raise HTTPException(status_code=401, detail="Sesión no válida o expirada")

    if vence(sesion) < _ahora():
        anotar_cierre([sesion.id], _motivo_vencida(sesion))
        db.delete(sesion)
        db.commit()
        raise HTTPException(status_code=401, detail="Sesión no válida o expirada")

    user = db.query(Usuario).filter(Usuario.username == sesion.username).first()
    if not user or getattr(user, "activo", True) is False:
        # El usuario fue eliminado o desactivado: la sesión deja de valer
        db.delete(sesion)
        db.commit()
        raise HTTPException(status_code=401, detail="Sesión no válida o expirada")

    _marcar_uso(sesion, db)

    return {
        "id": str(user.id),
        "username": user.username,
        "es_admin": bool(sesion.es_admin),
        "role": sesion.role,
        "sesion_id": sesion.id,
        "nombre_mostrar": getattr(user, "nombre_mostrar", None) or "",
        "color_acento": getattr(user, "color_acento", None) or "",
        "tema": getattr(user, "tema", None) or "",
    }


def con_foto(usuario: dict, db: Session) -> dict:
    """Agrega la foto de perfil (solo en las respuestas que la necesitan)."""
    user = db.query(Usuario).filter(Usuario.username == usuario.get("username")).first()
    datos = {k: v for k, v in usuario.items() if k != "sesion_id"}
    datos["foto"] = getattr(user, "foto", None) or ""
    datos["genero"] = genero_de_usuario(user)
    datos["debe_cambiar_password"] = bool(getattr(user, "debe_cambiar_password", False))
    return datos


def genero_de_usuario(user) -> str:
    """FEMENINO / MASCULINO por el nombre que se muestra (o el usuario); '' si no se sabe. Para el saludo de bienvenida."""
    if not user:
        return ""
    fijo = str(getattr(user, "genero", None) or "").upper()
    if fijo in ("FEMENINO", "MASCULINO"):
        return fijo
    nombre = (getattr(user, "nombre_mostrar", None) or "").strip() or str(getattr(user, "username", "") or "").replace(".", " ").replace("_", " ")
    try:
        return nombres.genero(nombre) if nombre else ""
    except Exception:
        return ""


def datos_del_dispositivo(request: Request) -> dict:
    ip = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip() or (request.client.host if request.client else "")
    return {"user_agent": (request.headers.get("user-agent") or "")[:300], "ip": ip[:60]}


def require_user(request: Request, db: Session = Depends(get_db)) -> dict:
    """Exige que haya una sesión iniciada. Regresa los datos del usuario."""
    return obtener_sesion(request, db)


def require_admin(usuario: dict = Depends(require_user)) -> dict:
    """Exige que el usuario de la sesión sea administrador."""
    if not usuario.get("es_admin"):
        raise HTTPException(status_code=403, detail="No tienes permisos de administrador")
    return usuario


# Se mantiene por compatibilidad con código anterior
get_current_user = require_user


# --- ENDPOINTS ---

@router.post("/login")
def login(data: LoginRequest, response: Response, request: Request, db: Session = Depends(get_db)):
    # Inserta el usuario admin por defecto si la tabla está vacía
    inicializar_usuarios_default(db)

    user = db.query(Usuario).filter(Usuario.username == data.username).first()

    if not user or not comprobar_password(user, data.password, db):
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")

    # Solo se avisa que está desactivado si la contraseña era correcta
    if getattr(user, "activo", True) is False:
        raise HTTPException(status_code=403, detail="Tu usuario está desactivado. Contacta al administrador.")

    es_administrador = bool(getattr(user, "es_admin", False)) or getattr(user, "role", "") == "admin"
    rol_usuario = (getattr(user, "rol", None) or "").strip().lower()
    rol_nombre = "admin" if es_administrador else (rol_usuario if rol_usuario in ("operador", "revisor") else "operador")
    # Los revisores entran por su propio acceso, y los demás por el general
    portal = (data.portal or "").strip().lower()
    if portal == "revisor" and rol_nombre != "revisor":
        raise HTTPException(status_code=403, detail="Este usuario no es revisor. Entra por «Operadores y admin».")
    if portal == "general" and rol_nombre == "revisor":
        raise HTTPException(status_code=403, detail="Eres revisor: entra por el acceso de «Revisores».")

    # Limpieza de sesiones vencidas
    db.query(Sesion).filter(Sesion.expira_en < _ahora()).delete(synchronize_session=False)

    session_id = str(uuid.uuid4())
    db.add(Sesion(
        id=session_id,
        username=user.username,
        es_admin=es_administrador,
        role=rol_nombre,
        expira_en=_ahora() + (timedelta(days=DIAS_SESION_MANTENIDA) if data.mantener else DURACION_SESION),
        ultimo_uso=_ahora(),
        mantener=bool(data.mantener),
        **datos_del_dispositivo(request),
    ))
    db.commit()
    try:
        import kpis
        kpis.registrar(user.username, "login")
    except Exception:
        pass

    response.set_cookie(
        key="session_id",
        value=session_id,
        httponly=True,       # Protege la cookie contra JS malicioso (XSS)
        samesite="none",     # OBLIGATORIO: Permite compartir cookies entre Vercel y Railway
        secure=True,         # OBLIGATORIO: Requerido cuando samesite="none" (HTTPS)
        max_age=int(timedelta(days=DIAS_SESION_MANTENIDA).total_seconds()) if data.mantener else int(DURACION_SESION.total_seconds())
    )

    return {
        "status": "ok",
        "funciones": FUNCIONES,
        # El frontend lo guarda y lo manda en "Authorization" (para iPhone/Safari)
        "token": session_id,
        "user": {
            "id": str(user.id),
            "username": user.username,
            "es_admin": es_administrador,
            "role": rol_nombre,
            "nombre_mostrar": getattr(user, "nombre_mostrar", None) or "",
            "color_acento": getattr(user, "color_acento", None) or "",
            "tema": getattr(user, "tema", None) or "",
            "foto": getattr(user, "foto", None) or "",
            "genero": genero_de_usuario(user),
            "debe_cambiar_password": bool(getattr(user, "debe_cambiar_password", False)),
        }
    }


@router.get("/me")
def me(usuario: dict = Depends(require_user), db: Session = Depends(get_db)):
    return {"user": con_foto(usuario, db)}


@router.get("/sesion")
def estado_sesion(request: Request, db: Session = Depends(get_db)):
    """
    Igual que /me, pero responde 200 aunque no haya sesión.
    Lo usa el frontend al abrir la página para no llenar la consola de errores 401.
    """
    try:
        return {"autenticado": True, "user": con_foto(obtener_sesion(request, db), db), "funciones": FUNCIONES}
    except HTTPException:
        return {"autenticado": False, "user": None}


@router.get("/ping")
def ping(request: Request, activo: int = 0, db: Session = Depends(get_db)):
    """
    El navegador pregunta cada pocos segundos si su sesión sigue abierta.
    activo=1 indica que la persona estuvo usando el sistema (cuenta como actividad);
    activo=0 solo revisa, sin alargar la sesión.
    Responde 200 siempre: {"activa": bool, "motivo": "cerrada" | "inactividad" | "expirada"}.
    """
    sid = session_id_de(request)
    if not sid:
        return {"activa": False, "motivo": "expirada"}
    sesion = db.query(Sesion).filter(Sesion.id == sid).first()
    if not sesion:
        return {"activa": False, "motivo": motivo_de_cierre(sid)}
    user = db.query(Usuario).filter(Usuario.username == sesion.username).first()
    if not user or getattr(user, "activo", True) is False:
        anotar_cierre([sid], "cerrada")
        db.delete(sesion)
        db.commit()
        return {"activa": False, "motivo": "cerrada"}
    if vence(sesion) < _ahora():
        motivo = _motivo_vencida(sesion)
        anotar_cierre([sid], motivo)
        db.delete(sesion)
        db.commit()
        return {"activa": False, "motivo": motivo}
    if activo:
        _marcar_uso(sesion, db)
    return {"activa": True, "inactividad_segundos": 0, "mantener": sesion_mantenida(sesion),
            "cierra_en": vence(sesion).isoformat(), "funciones": FUNCIONES}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    session_id = session_id_de(request)
    if session_id:
        actual = db.query(Sesion).filter(Sesion.id == session_id).first()
        if actual:
            db.delete(actual)  # (así se avisa a sus otros dispositivos que esta sesión ya no está)
        db.commit()

    response.delete_cookie("session_id", samesite="none", secure=True)
    return {"status": "sesion_cerrada"}


@router.post("/verify-password")
def verify_password_endpoint(
    data: VerifyPasswordRequest,
    usuario: dict = Depends(require_user),
    db: Session = Depends(get_db)
):
    user_db = db.query(Usuario).filter(Usuario.username == usuario["username"]).first()
    if not user_db or not comprobar_password(user_db, data.password, db):
        raise HTTPException(status_code=400, detail="Contraseña incorrecta")

    return {"status": "autorizado"}


@router.post("/cambiar-password")
def cambiar_password(
    data: CambiarPasswordRequest,
    request: Request,
    usuario: dict = Depends(require_user),
    db: Session = Depends(get_db)
):
    """El usuario cambia su propia contraseña (debe escribir la actual)."""
    user_db = db.query(Usuario).filter(Usuario.username == usuario["username"]).first()
    if not user_db or not comprobar_password(user_db, data.password_actual, db):
        raise HTTPException(status_code=400, detail="La contraseña actual no es correcta.")

    validar_password_nueva(data.password_nueva)
    if data.password_nueva == data.password_actual:
        raise HTTPException(status_code=400, detail="La contraseña nueva debe ser diferente a la actual.")

    user_db.password_hash = hash_password(data.password_nueva)
    user_db.debe_cambiar_password = False  # ya puso una contraseña propia
    # Por seguridad se cierran sus otras sesiones abiertas (otras computadoras)
    cerrar_sesiones_de(db, user_db.username, excepto=session_id_de(request), motivo="contrasena")
    db.commit()
    return {"status": "exito", "mensaje": "Contraseña actualizada correctamente."}
