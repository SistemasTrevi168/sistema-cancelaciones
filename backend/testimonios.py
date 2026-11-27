"""
Convertir a Testimonios: se suben Word (hechos fuera del sistema, o descargados del sistema y modificados) y se
regresan con el formato de testimonio (el de la macro de la notaría, ver folios.py) en un ZIP.

Si el Word es de un expediente que está en el sistema (por la marca que el sistema pone en sus Word, o por el
nombre del acreditado), ese Word queda como el Word de su expediente (igual que en «Completar con cartas»):
así, lo que se descargue del sistema después (Folios y Testimonio) sale de ese mismo Word, sin duplicar nada.
"""
import hashlib
import io
import os
import uuid
import zipfile
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

import compartir
import completar
import folios
import kpis
import models
from auth import require_user
from complementarios import _texto_word, _visibles
from database import get_db

router = APIRouter(prefix="/api/testimonios", tags=["testimonios"])

_MAX = 300
_ZIPS: Dict[str, Dict[str, Any]] = {}


def _guardar_zip(datos: bytes, usuario: str) -> str:
    ahora = datetime.now(timezone.utc)
    for t in [t for t, v in _ZIPS.items() if (ahora - v["en"]).total_seconds() > 3600]:
        _ZIPS.pop(t, None)
    token = uuid.uuid4().hex
    _ZIPS[token] = {"datos": datos, "usuario": usuario, "en": ahora}
    return token


@router.post("/convertir")
async def convertir(files: List[UploadFile] = File(...), actualizar: bool = Form(True), db: Session = Depends(get_db),
                    usuario: dict = Depends(require_user)):
    """
    Convierte cada Word al formato de testimonio. actualizar=True: si el Word es de un expediente del sistema,
    queda como el Word de ese expediente.
    """
    from main import GENERADOS_DIR, obtener_expediente_autorizado
    puede_actualizar = actualizar and not compartir.es_revisor(usuario)
    os.makedirs(GENERADOS_DIR, exist_ok=True)
    exps = None
    resultados = []
    buf = io.BytesIO()
    usados = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for archivo in files[:_MAX]:
            nombre = os.path.basename((archivo.filename or "documento.docx").replace("\\", "/"))[:200]
            res: Dict[str, Any] = {"archivo": nombre}
            contenido = await archivo.read()
            if not nombre.lower().endswith(".docx") or not contenido:
                res.update(estado="error", detalle="No es un Word (.docx). Si es .doc, ábrelo en Word y guárdalo como .docx.")
                resultados.append(res)
                continue
            entrada = os.path.join(GENERADOS_DIR, f"testimonio_in_{uuid.uuid4().hex}.docx")
            salida = os.path.join(GENERADOS_DIR, f"testimonio_out_{uuid.uuid4().hex}.docx")
            try:
                with open(entrada, "wb") as f:
                    f.write(contenido)
                hecho = folios.convertir_a_folios(entrada, salida)
                with open(salida, "rb") as f:
                    convertido = f.read()
            except Exception as e:
                res.update(estado="error", detalle=f"No se pudo convertir ese Word: {e}")
                resultados.append(res)
                continue
            finally:
                for r in (entrada, salida):
                    try:
                        os.remove(r)
                    except OSError:
                        pass
            base = nombre[:-5]
            sal = f"{base}_TESTIMONIO.docx"
            k = 2
            while sal in usados:
                sal = f"{base}_TESTIMONIO ({k}).docx"
                k += 1
            usados.add(sal)
            z.writestr(sal, convertido)
            res.update(estado="convertido", salida=sal, firmas_quitadas=hecho.get("firmas_quitadas", 0))
            if hecho.get("firmas_quitadas", 0) == 0:
                res["detalle"] = "No encontré el bloque de firmas (entre «VI.- Que leí este instrumento…» y «…SELLO DE AUTORIZAR»): revisa el final."
            # ¿Es de un expediente del sistema?
            exp = None
            try:
                marca = completar.marca_de_word(contenido)
                if marca:
                    exp = obtener_expediente_autorizado(db, marca, usuario)
                    res["por"] = "marca"
            except HTTPException:
                exp = None
            if exp is None:
                try:
                    texto = _texto_word(contenido)
                except Exception:
                    texto = ""
                if exps is None:
                    exps = _visibles(db, usuario).order_by(models.Expediente.fecha_creacion.desc()).limit(5000).all()
                cands = completar._candidatos_por_texto(exps, texto) if texto else []
                if len(cands) == 1:
                    exp = cands[0]
                    res["por"] = "nombre"
                elif len(cands) > 1:
                    res["varios"] = [completar._resumen_exp(e) for e in cands[:10]]
            if exp is not None:
                res["expediente"] = completar._resumen_exp(exp)
                if puede_actualizar:
                    ws = completar.word_subido(db, exp.id)
                    if ws is None:
                        ws = models.WordSubido(expediente_id=str(exp.id))
                        db.add(ws)
                    ws.nombre, ws.contenido, ws.huella = nombre, contenido, hashlib.sha256(contenido).hexdigest()
                    ws.subido_por, ws.subido_en = usuario["username"], datetime.now(timezone.utc)
                    ws.con_carta = completar.tiene_carta(exp.datos_extraidos or {})
                    db.add(models.Actividad(username=usuario["username"], tipo="word_subido", expediente_id=str(exp.id),
                                            numero_credito=exp.numero_credito, detalle={"archivo": nombre, "por": res.get("por"), "origen": "Convertir a Testimonios"}))
                    db.commit()
                    res["actualizado"] = True
            resultados.append(res)
    n = sum(1 for r in resultados if r["estado"] == "convertido")
    kpis.registrar(usuario["username"], "testimonios", None, None, words=len(resultados), convertidos=n,
                   actualizados=sum(1 for r in resultados if r.get("actualizado")))
    token = _guardar_zip(buf.getvalue(), usuario["username"]) if n else None
    return {"resultados": resultados, "convertidos": n, "actualizados": sum(1 for r in resultados if r.get("actualizado")), "zip": token}


@router.get("/zip/{token}")
def descargar(token: str, usuario: dict = Depends(require_user)):
    z = _ZIPS.get(token)
    if not z or z["usuario"] != usuario["username"]:
        raise HTTPException(status_code=404, detail="Ese ZIP ya no está disponible; vuelve a subir los Word.")
    return Response(z["datos"], media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="Testimonios.zip"'})
