"""
Pruebas automáticas del backend (las corre GitHub en cada push, y se pueden correr a mano).

    cd backend
    DATABASE_URL=postgresql+psycopg://usuario@localhost:5432/base python tests/test_sistema.py

No usan PDFs reales (tienen datos personales): trabajan con datos de ejemplo.
Regresan código 1 si alguna prueba falla.
"""
import io
import json
import os
import shutil
import sys
import uuid
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("RESPALDOS_DESACTIVADOS", "1")

import docx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402

FALLAS = []


def chk(nombre, condicion, extra=""):
    print(("OK    " if condicion else "FALLA ") + nombre + (f"  -> {extra}" if (extra and not condicion) else ""))
    if not condicion:
        FALLAS.append(nombre)


def texto_word(contenido: bytes) -> str:
    return "\n".join(p.text for p in docx.Document(io.BytesIO(contenido)).paragraphs)


def cliente():
    return TestClient(main.app, base_url="https://testserver")


SUF = uuid.uuid4().hex[:6]
CREDITO = "15" + str(uuid.uuid4().int)[:8]
DATOS = {
    "nombre_acreditado": "MARIA PRUEBA EJEMPLO", "numero_credito": CREDITO, "monto_credito": "$150,000.00",
    "numero_carta": "0543910959", "entidad_financiera": "INFONAVIT", "fecha_liquidacion": "20/06/2024",
    "folio_real": "37509", "oficina_registral": "Toluca", "fecha_expedicion": "11/08/2026",
    "datos_inmueble": "Vivienda: DEPARTAMENTO 2, Lote: 2, Manzana: 10, Municipio: METEPEC, Estado: ESTADO DE MÉXICO",
    "credito_a_salario": "45.2095", "numero_escritura": "6411", "fecha_escritura": "10/09/2018",
    "notario_origen_completo": "del Licenciado Jorge Valdes Ramirez, Notario Público número veinticuatro del Estado de México",
}
PLANTILLA = "EDOMEX_AP_M_SOLTERA"

with cliente() as admin, cliente() as ana, cliente() as beto:
    r = admin.post("/api/auth/login", json={"username": "admin", "password": os.getenv("ADMIN_PASSWORD", "admin123")})
    chk("login admin", r.status_code == 200, r.text[:200])
    for nombre in ("ana", "beto"):
        r = admin.post("/api/admin/usuarios", data={"username": f"{nombre}_{SUF}", "password": "Prueba2026!", "es_admin": "false"})
        chk(f"crear usuario {nombre}", r.status_code == 200, r.text[:200])
    chk("login ana", ana.post("/api/auth/login", json={"username": f"ana_{SUF}", "password": "Prueba2026!"}).status_code == 200)
    chk("login beto", beto.post("/api/auth/login", json={"username": f"beto_{SUF}", "password": "Prueba2026!"}).status_code == 200)

    # ---- Permisos básicos
    chk("sin sesión no entra", cliente().get("/api/expedientes").status_code == 401)
    chk("operador no ve usuarios", ana.get("/api/admin/usuarios").status_code == 403)
    chk("operador no ve respaldos", ana.get("/api/admin/respaldos").status_code == 403)

    # ---- Créditos repetidos (antes de guardar no hay)
    r = ana.get("/api/expedientes/repetidos", params={"creditos": CREDITO}).json()
    chk("crédito nuevo no aparece como repetido", CREDITO not in r["repetidos"])

    # ---- Guardar (lee -> corrige -> guarda): queda GENERADO, con versión de plantilla y bitácora
    metricas = {"origen": "individual", "corregidos": ["fecha_escritura"], "cambios": {"fecha_escritura": ["", "10/09/2018"]}}
    r = ana.post("/api/expedientes/guardar", json={"expedientes": [{"ref": "x", "datos": DATOS, "plantilla": PLANTILLA,
                                                                    "archivos": [f"{CREDITO}_Carta.pdf"], "metricas": metricas}]})
    res = r.json()["resultados"][0]
    chk("guardar expediente", r.status_code == 200 and res.get("expediente_id"), r.text[:300])
    exp_id = res.get("expediente_id")
    chk("guarda la versión de plantilla", bool(res["datos_extraidos"].get("_plantilla_version")))

    hist = {h["id"]: h for h in ana.get("/api/expedientes").json()}
    chk("aparece en Mi Historial como GENERADO", hist.get(exp_id, {}).get("estado") == "GENERADO")
    chk("la plantilla no ha cambiado", hist.get(exp_id, {}).get("plantilla_cambio") is False)
    chk("beto no ve el expediente de ana", exp_id not in {h["id"] for h in beto.get("/api/expedientes").json()})

    r = beto.get("/api/expedientes/repetidos", params={"creditos": f"{CREDITO},123"}).json()["repetidos"]
    chk("repetido: avisa quién y cuándo (aunque sea de otro usuario)",
        CREDITO in r and r[CREDITO][0]["usuario"] == f"ana_{SUF}" and r[CREDITO][0]["fecha"])

    # ---- Estados
    r = ana.put(f"/api/expedientes/{exp_id}/estado", json={"estado": "revisado"})
    chk("cambiar a REVISADO", r.status_code == 200 and r.json()["estado"] == "REVISADO", r.text[:200])
    chk("estado inválido -> 400", ana.put(f"/api/expedientes/{exp_id}/estado", json={"estado": "FIRMADO"}).status_code == 400)
    chk("beto no cambia el estado de ana", beto.put(f"/api/expedientes/{exp_id}/estado", json={"estado": "ENTREGADO"}).status_code == 404)
    r = ana.post("/api/expedientes/estado", json={"ids": [exp_id], "estado": "ENTREGADO"})
    chk("cambio de estado de varios", r.json().get("cambiados") == 1)

    # ---- Editar y volver a descargar: queda en la bitácora con antes -> después
    datos2 = dict(DATOS, nombre_acreditado="MARIA PRUEBA CORREGIDA")
    r = ana.post(f"/api/expedientes/{exp_id}/generar-word", json={"datos": datos2, "plantilla": PLANTILLA})
    chk("descargar Word con datos corregidos", r.status_code == 200 and "MARIA PRUEBA CORREGIDA" in texto_word(r.content))

    b = ana.get(f"/api/expedientes/{exp_id}/bitacora").json()
    tipos = [e["tipo"] for e in b["eventos"]]
    chk("bitácora: guardar, estados y word", tipos[:1] == ["guardar"] and tipos.count("estado") == 2 and "word" in tipos, tipos)
    guardar_ev = b["eventos"][0]
    chk("bitácora: corrección antes -> después al guardar", guardar_ev["detalle"].get("cambios", {}).get("fecha_escritura") == ["", "10/09/2018"])
    word_ev = [e for e in b["eventos"] if e["tipo"] == "word"][-1]
    chk("bitácora: cambio al editar", word_ev["detalle"].get("cambios", {}).get("nombre_acreditado") == ["MARIA PRUEBA EJEMPLO", "MARIA PRUEBA CORREGIDA"],
        word_ev["detalle"])
    estado_ev = [e for e in b["eventos"] if e["tipo"] == "estado"][0]
    chk("bitácora: estado de -> a", estado_ev["detalle"] == {"de": "GENERADO", "a": "REVISADO"})
    chk("bitácora: versión de plantilla", (b.get("version") or {}).get("huella") == res["datos_extraidos"]["_plantilla_version"])
    chk("beto no ve la bitácora de ana", beto.get(f"/api/expedientes/{exp_id}/bitacora").status_code == 404)

    # ---- Versiones: si la plantilla cambia, el Word del expediente se regenera con la versión original
    ruta = main.resolver_ruta_plantilla(PLANTILLA)
    respaldo_plantilla = ruta + ".respaldo_prueba"
    shutil.copy(ruta, respaldo_plantilla)
    try:
        d = docx.Document(ruta)
        d.add_paragraph("VERSION NUEVA DE LA PLANTILLA")
        d.save(ruta)
        hist = {h["id"]: h for h in ana.get("/api/expedientes").json()}
        chk("Mi Historial avisa que la plantilla cambió", hist[exp_id]["plantilla_cambio"] is True)
        r = ana.post(f"/api/expedientes/{exp_id}/generar-word", json={"datos": datos2, "plantilla": PLANTILLA})
        chk("se regenera con la versión original", r.status_code == 200 and "VERSION NUEVA" not in texto_word(r.content))
        r = ana.post(f"/api/expedientes/{exp_id}/generar-word", json={"datos": datos2, "plantilla": PLANTILLA, "plantilla_actual": True})
        chk("con 'usar la plantilla actual' sale la nueva", r.status_code == 200 and "VERSION NUEVA" in texto_word(r.content))
        hist = {h["id"]: h for h in ana.get("/api/expedientes").json()}
        chk("después ya queda con la versión nueva", hist[exp_id]["plantilla_cambio"] is False)
        # Un expediente nuevo usa la plantilla nueva
        r = ana.post("/api/expedientes/vista-previa", json={"datos": DATOS, "plantilla": PLANTILLA})
        chk("vista previa usa la plantilla actual", "VERSION NUEVA" in texto_word(r.content))
    finally:
        shutil.move(respaldo_plantilla, ruta)

    # ---- Captura manual y coacreditados
    r = ana.post("/api/expedientes/generar-manual", json=dict(DATOS, numero_credito="77" + CREDITO[2:], plantilla=PLANTILLA))
    chk("captura manual", r.status_code == 200 and r.json().get("datos_extraidos", {}).get("_plantilla_version"), r.text[:200])
    coac = dict(DATOS, nombre_acreditado_2="JUAN SEGUNDO EJEMPLO", numero_credito_2="0900203137", numero_carta_2="0524486193",
                fecha_expedicion_2="01/02/2025", fecha_liquidacion_2="03/04/2024", credito_a_salario_2="40.5", monto_credito_2="120000")
    r = ana.post("/api/expedientes/vista-previa", json={"datos": coac, "plantilla": "COAC_EDOMEX_AP"})
    t = texto_word(r.content) if r.status_code == 200 else ""
    chk("coacreditados: Word con los dos trabajadores", "MARIA PRUEBA EJEMPLO" in t and "JUAN SEGUNDO EJEMPLO" in t and "{{" not in t)
    chk("coacreditados: monto del trabajador dos con letra", "$120,000.00 M.N. (CIENTO VEINTE MIL PESOS" in t)
    r = ana.post("/api/expedientes/normalizar-campo", json={"campo": "monto_credito_2", "texto": "5000"}).json()
    chk("normalizar dato del trabajador dos", r["valor"] == "$5,000.00" and "monto_letras_2" in r["extra"])

    # ---- ZIP (usa la versión guardada si el Word ya no está en disco)
    r = ana.post("/api/expedientes/descargar-zip", json=[exp_id])
    chk("descargar ZIP", r.status_code == 200 and len(zipfile.ZipFile(io.BytesIO(r.content)).namelist()) == 2)  # el Word y el Word para folios

    # ---- Respaldos
    r = admin.post("/api/admin/respaldos")
    chk("crear respaldo", r.status_code == 200 and r.json().get("id"), r.text[:200])
    lista = admin.get("/api/admin/respaldos").json()["respaldos"]
    chk("lista de respaldos", any(x["id"] == r.json().get("id") for x in lista))
    z = admin.get(f"/api/admin/respaldos/{r.json().get('id')}")
    archivo = zipfile.ZipFile(io.BytesIO(z.content))
    expedientes = json.loads(archivo.read("base/expedientes.json"))
    chk("el respaldo trae los expedientes", any(e["numero_credito"] == CREDITO for e in expedientes))
    chk("el respaldo trae las plantillas", any(n.startswith("plantillas/") for n in archivo.namelist()))
    chk("el respaldo trae las versiones de plantilla", len(json.loads(archivo.read("base/plantilla_versiones.json"))) >= 1)

    # ---- Inactividad / sesión
    r = ana.get("/api/auth/ping", params={"activo": 1}).json()
    chk("ping de sesión", r.get("activa") is True)

# ---- Nombres: orden (nombre primero) y género por el nombre de pila, no por el apellido
import nombres  # noqa: E402
for crudo, carta, esperado, genero in [
    ("PADILLA GUTIERREZ FERNANDO", "", "FERNANDO PADILLA GUTIERREZ", "MASCULINO"),
    ("PADILLA GUTIERREZ FERNANDO", "Fernando Padilla Gutiérrez", "FERNANDO PADILLA GUTIERREZ", "MASCULINO"),
    ("MORALES RUIZ ANDREA", "", "ANDREA MORALES RUIZ", "FEMENINO"),
    ("HERNANDEZ LOPEZ JOSE GUADALUPE", "", "JOSE GUADALUPE HERNANDEZ LOPEZ", "MASCULINO"),
    ("GARCIA CRUZ MARIA DE LOS ANGELES", "", "MARIA DE LOS ANGELES GARCIA CRUZ", "FEMENINO"),
    ("CARLOS ALBERTO SOTO VEGA", "", "CARLOS ALBERTO SOTO VEGA", "MASCULINO"),
    ("MENDOZA PEREZ XOCHITL", "", "XOCHITL MENDOZA PEREZ", "FEMENINO"),
    ("BAUTISTA LUNA ELISA", "", "ELISA BAUTISTA LUNA", "FEMENINO"),
]:
    chk(f"nombre en orden: {crudo}", nombres.ordenar_nombre(crudo, carta) == esperado, nombres.ordenar_nombre(crudo, carta))
    chk(f"género de {crudo}", nombres.genero(crudo) == genero, nombres.genero(crudo))
d = {"nombre_acreditado": "PADILLA GUTIERREZ FERNANDO", "_nombre_carta": "", "_propietarios": [], "datos_inmueble": "ESTADO DE MÉXICO"}
main.aplicar_acto_elegido(d, [])
sug = main.plantilla_sugerida.sugerir_plantilla(d, [], [])
chk("acreditado de la constancia queda con el nombre primero", d["nombre_acreditado"] == "FERNANDO PADILLA GUTIERREZ", d["nombre_acreditado"])
chk("plantilla sugerida de hombre", sug["genero"] == "MASCULINO" and "_H_" in sug["plantilla"], sug["plantilla"])

# ---- Actos de la constancia: escritura "INSTRUMENTO NUMERO", notario con el nombre antes del número, monto en VSMM
import actos_ifrem  # noqa: E402
import services  # noqa: E402
ACTO = ("INSTRUMENTO NUMERO 3404, DE FECHA 31 DE JULIO DE 2001. PASADA ANTE LA FE DEL NOTARIO PUBLICO LIC. VICTOR A VARELA PEREZ "
        "NUMERO 20, DEL DISTRITO DE TOLUCA. EN LA QUE CONSTA EL OTORGAMIENTO DE CREDITO CON CONSTITUCION DE GARANTIA HIPOTECA. "
        "ACREEDOR: INFONAVIT, DEUDOR: NELLY JIMENEZ MARTINEZ. IMPORTE DE LA OBLIGACION GARANTIZADA: 162.9260 VSMM. GARANTIA: INMUEBLE")
da = actos_ifrem.datos_de_acto({"texto": ACTO, "clave": "A.C.S."}, services)
chk("acto: número de escritura (INSTRUMENTO NUMERO)", da.get("numero_escritura_digitos") == "3404", da)
chk("acto: fecha de escritura", da.get("fecha_escritura") == "treinta y uno de julio de dos mil uno", da)
chk("acto: notario con el nombre antes del número", "Victor A. Varela Perez" in str(da.get("notario_origen_completo")) and "veinte" in str(da.get("notario_origen_completo")), da)
chk("acto: monto en veces salario", da.get("credito_a_salario_digitos") == "162.9260", da)
chk("acto: tipo de crédito por la clave A.C.S.", da.get("tipo_credito") == "AP", da)
db = actos_ifrem.datos_de_acto({"texto": "ESCRITURA NUMERO 12,345 DE FECHA 5 DE MARZO DE 2010 OTORGADA ANTE EL NOTARIO PUBLICO NUMERO 96 DEL ESTADO DE MEXICO, LIC. ANA LUISA MARTINEZ SOTO, EN LA QUE CONSTA EL CONTRATO DE MUTUO POR LA CANTIDAD DE $350,000.00"}, services)
chk("acto: notario después del número", "Ana Luisa Martinez Soto" in str(db.get("notario_origen_completo")), db)
chk("acto: monto 'por la cantidad de'", db.get("monto_credito") == "$350,000.00", db)

# ---- Actos: renglón pegado, actos sin volante y plan B por el cierre "VOLANTE ... ANALISTA:"
PEGADO = ["GRAVAMENES, HIPOTECAS, DERECHOS\nREALES Y LIMITACIONES DE DOMINIO\n--- 1000000002505 --- 13/12/2001 A.C.S. INSTRUMENTO NUMERO 3404, "
          "DE FECHA 31 DE JULIO DE 2001. PASADA ANTE LA FE DEL NOTARIO PUBLICO\nLIC. VICTOR A VARELA PEREZ NUMERO 20. VOLANTE: 1000000002505 "
          "CALIFICADOR: ORLANDO BENITEZ RUIZ - ANALISTA:NINGUNO\nVIGENTE"]
ap = actos_ifrem.dividir_actos(PEGADO)
chk("actos: renglón pegado", len(ap) == 1 and ap[0]["volante"] == "1000000002505" and ap[0]["clave"] == "A.C.S.", ap)
SIN_VOLANTE = ["INSCRIPCIONES DE PROPIEDAD\n---\n---\n05/03/1999\nC.V.\nCOMPRAVENTA QUE OTORGA JUAN PEREZ A FAVOR DE NELLY JIMENEZ. "
               "VOLANTE: 1000000001111 CALIFICADOR: X Y - ANALISTA:NINGUNO\n---\n---\n13/12/2001\nA.C.S.\nINSTRUMENTO NUMERO 3404 OTORGAMIENTO "
               "DE CREDITO CON GARANTIA HIPOTECA. VOLANTE: 1000000002505 CALIFICADOR: Z W - ANALISTA:NINGUNO"]
chk("actos: sin volante en la tabla", len(actos_ifrem.dividir_actos(SIN_VOLANTE)) == 2, actos_ifrem.dividir_actos(SIN_VOLANTE))
DESORDEN = ["GRAVAMENES, HIPOTECAS, DERECHOS REALES Y LIMITACIONES DE DOMINIO INSTRUMENTO NUMERO 3404 OTORGAMIENTO DE CREDITO CON GARANTIA "
            "HIPOTECA. VOLANTE: 1000000002505 CALIFICADOR: ORLANDO - ANALISTA:NINGUNO CANCELACION DE HIPOTECA ESCRITURA 5555. VOLANTE: "
            "1000000009999 CALIFICADOR: ANA - ANALISTA:INSCRIPCIONES"]
chk("actos: texto en otro orden (plan B)", len(actos_ifrem.dividir_actos(DESORDEN)) == 2, actos_ifrem.dividir_actos(DESORDEN))
chk("sesión: ya no se cierra por inactividad", main.auth.INACTIVIDAD_SEGUNDOS == 0)

# ---- Cónyuge: también donde la plantilla dice "con el consentimiento de su cónyuge" sin el nombre
d_cony = main.limpiar_datos_para_plantilla({"nombre_acreditado": "FABIOLA ZETA HERNANDEZ", "numero_credito": CREDITO, "tiene_conyuge": "Sí",
                                            "nombre_conyuge": "ARTURO ESCALONA MACEDO"}, CREDITO)
ruta_cony = os.path.join(main.GENERADOS_DIR, f"prueba_conyuge_{SUF}.docx")
if os.path.exists(main.resolver_ruta_plantilla("EDOMEX_AP_M_CASADA")) and "CASADA" in main.resolver_ruta_plantilla("EDOMEX_AP_M_CASADA"):
    services.generar_word_cancelacion(main.resolver_ruta_plantilla("EDOMEX_AP_M_CASADA"), d_cony, ruta_cony)
    t_cony = texto_word(open(ruta_cony, "rb").read())
    _cl = t_cony.find("C L Á U S U L A S")
    chk("cónyuge: el nombre solo en los antecedentes", t_cony.count("ARTURO ESCALONA MACEDO") == 1 and _cl > 0
        and "ARTURO ESCALONA MACEDO" in t_cony[:_cl] and "consentimiento de su cónyuge sobre" in t_cony[_cl:], t_cony[:300])
    os.remove(ruta_cony)
import docx as _docx  # noqa: E402
doc_c = _docx.Document()
doc_c.add_paragraph("“EL ACREDITADO”, con el consentimiento de su cónyuge, sobre el inmueble relacionado.")
services.completar_conyuge_en_documento(doc_c, "ANA RUIZ SOTO")
chk("cónyuge: se agrega 'la señora' con su nombre", "cónyuge, la señora ANA RUIZ SOTO, sobre" in doc_c.paragraphs[0].text, doc_c.paragraphs[0].text)
doc_c2 = _docx.Document()
doc_c2.add_paragraph("con el consentimiento de su cónyuge, sobre el inmueble.")
doc_c2.add_paragraph("------------ C L Á U S U L A S ------------")
doc_c2.add_paragraph("PRIMERA.- … por “EL ACREDITADO”, con el consentimiento de su cónyuge, sobre el inmueble relacionado.")
services.completar_conyuge_en_documento(doc_c2, "ANA RUIZ SOTO")
chk("cónyuge: en las cláusulas no se pone el nombre", "ANA RUIZ SOTO" in doc_c2.paragraphs[0].text and "ANA RUIZ SOTO" not in doc_c2.paragraphs[2].text, [p.text for p in doc_c2.paragraphs])

# ---- Editar un expediente guardado y actualizarlo al volver a subirlo
with cliente() as c_ed:
    tok_ed = c_ed.post("/api/auth/login", json={"username": f"ana_{SUF}", "password": "Prueba2026!"}).json().get("token")
    h_ed = {"Authorization": f"Bearer {tok_ed}"}
    cred_ed = "15" + str(uuid.uuid4().int)[:8]
    base_ed = {**DATOS, "numero_credito": cred_ed, "nombre_acreditado": "LUIS PRUEBA EDITAR"}
    r = c_ed.post("/api/expedientes/guardar", json={"expedientes": [{"ref": "e", "datos": base_ed, "plantilla": PLANTILLA}]}, headers=h_ed)
    id_ed = r.json()["resultados"][0]["expediente_id"]
    c_ed.put(f"/api/expedientes/{id_ed}/estado", json={"estado": "ENTREGADO"}, headers=h_ed)
    r = c_ed.put(f"/api/expedientes/{id_ed}/editar", json={"datos": {**base_ed, "nombre_acreditado": "LUIS PRUEBA EDITADO"}, "plantilla": PLANTILLA}, headers=h_ed)
    chk("editar: guarda el cambio", r.status_code == 200 and r.json()["expediente"]["acreditado"] == "LUIS PRUEBA EDITADO", r.text[:300])
    chk("editar: registra qué cambió", "nombre_acreditado" in (r.json().get("cambios") or {}), r.text[:300])
    chk("editar: si estaba Entregado regresa a Generado", r.json()["expediente"]["estado"] == "GENERADO", r.text[:300])
    ev = c_ed.get(f"/api/expedientes/{id_ed}/bitacora", headers=h_ed).json()["eventos"]
    chk("editar: queda en el historial de cambios", any(e["tipo"] == "editar" for e in ev), ev)
    antes = len(c_ed.get("/api/expedientes", headers=h_ed).json())
    r = c_ed.post("/api/expedientes/guardar", json={"expedientes": [{"ref": "u", "actualizar": id_ed, "plantilla": PLANTILLA,
                                                                       "datos": {**base_ed, "nombre_acreditado": "LUIS PRUEBA ACTUALIZADO"}}]}, headers=h_ed)
    res_u = r.json()["resultados"][0]
    chk("volver a subir: actualiza el existente", res_u.get("actualizado") and res_u.get("expediente_id") == id_ed, r.text[:300])
    chk("volver a subir: no crea otro expediente", len(c_ed.get("/api/expedientes", headers=h_ed).json()) == antes)
    ev = c_ed.get(f"/api/expedientes/{id_ed}/bitacora", headers=h_ed).json()["eventos"]
    chk("volver a subir: queda en el historial de cambios", any(e["tipo"] == "actualizar" for e in ev), ev)
    fila = next(h for h in c_ed.get("/api/expedientes", headers=h_ed).json() if h["id"] == id_ed)
    chk("historial: trae la plantilla con la que se guardó", fila["datos_extraidos"].get("plantilla_seleccionada") == PLANTILLA, fila["datos_extraidos"].get("plantilla_seleccionada"))
    tok_b = c_ed.post("/api/auth/login", json={"username": f"beto_{SUF}", "password": "Prueba2026!"}).json().get("token")
    r = c_ed.put(f"/api/expedientes/{id_ed}/editar", json={"datos": base_ed}, headers={"Authorization": f"Bearer {tok_b}"})
    chk("editar: otro operador no puede editarlo", r.status_code == 404, r.status_code)

# ---- Contraseñas: el admin cambia la de un usuario escribiendo la contraseña actual de ese usuario
with cliente() as c_pw:
    h_adm = {"Authorization": "Bearer " + c_pw.post("/api/auth/login", json={"username": "admin", "password": os.getenv("ADMIN_PASSWORD", "admin123")}).json()["token"]}
    beto_id = next(u["id"] for u in c_pw.get("/api/admin/usuarios", headers=h_adm).json() if u["username"] == f"beto_{SUF}")
    r = c_pw.post(f"/api/admin/usuarios/{beto_id}/password", json={"password_nueva": "Nueva2026!"}, headers=h_adm)
    chk("admin: sin la contraseña actual del usuario no la cambia", r.status_code == 400, r.status_code)
    r = c_pw.post(f"/api/admin/usuarios/{beto_id}/password", json={"password_actual": os.getenv("ADMIN_PASSWORD", "admin123"), "password_nueva": "Nueva2026!"}, headers=h_adm)
    chk("admin: con su propia contraseña (no la del usuario) no la cambia", r.status_code == 400, r.status_code)
    r = c_pw.post(f"/api/admin/usuarios/{beto_id}/password", json={"password_actual": "Prueba2026!", "password_nueva": "Nueva2026!"}, headers=h_adm)
    chk("admin: con la contraseña actual del usuario sí la cambia", r.status_code == 200, r.text[:200])
    chk("el usuario entra con la nueva", c_pw.post("/api/auth/login", json={"username": f"beto_{SUF}", "password": "Nueva2026!"}).status_code == 200)
    import auth as _auth  # noqa: E402

    class _U:  # usuario de prueba para el saludo
        def __init__(self, n, u): self.nombre_mostrar, self.username = n, u
    chk("saludo: Bienvenida para Laura Méndez", _auth.genero_de_usuario(_U("Laura Méndez", "laura")) == "FEMENINO")
    chk("saludo: Bienvenido para Pedro Salinas", _auth.genero_de_usuario(_U("Pedro Salinas", "pedro")) == "MASCULINO")

# ---- Plantilla guardada: descargar desde Mi Historial no debe cambiarla, y la corrección la regresa
with cliente() as c_pl:
    import reparaciones as _rep  # noqa: E402
    from database import SessionLocal as _SL  # noqa: E402
    h_b = {"Authorization": "Bearer " + c_pl.post("/api/auth/login", json={"username": f"beto_{SUF}", "password": "Nueva2026!"}).json()["token"]}
    cred = "19" + uuid.uuid4().hex[:8].translate(str.maketrans("abcdef", "123456"))
    r = c_pl.post("/api/expedientes/guardar", headers=h_b, json={"expedientes": [{"ref": "p1", "plantilla": "EDOMEX_AP_M_SOLTERA",
        "datos": {"numero_credito": cred, "nombre_acreditado": "MARIA PRUEBA PLANTILLA"}}]})
    eid = r.json()["resultados"][0]["expediente_id"]
    r = c_pl.post(f"/api/expedientes/{eid}/generar-word", headers=h_b, json={"datos": {"numero_credito": cred}})
    _db = _SL()
    from models import Expediente as _E  # noqa: E402
    _p = lambda: (_db.get(_E, uuid.UUID(eid)).datos_extraidos or {}).get("plantilla_seleccionada")  # noqa: E731
    chk("descarga sin plantilla usa la que se guardó", r.status_code == 200 and _p() == "EDOMEX_AP_M_SOLTERA", _p())
    # Así descargaba la pantalla anterior desde Mi Historial (con la plantilla por defecto)
    c_pl.post(f"/api/expedientes/{eid}/generar-word", headers=h_b, json={"plantilla": "CDMX_AP_H_SOLTERO", "datos": {"numero_credito": cred}})
    _db.expire_all()
    chk("(simulación) quedó con la plantilla por defecto", _p() == "CDMX_AP_H_SOLTERO", _p())
    res = _rep.reparar_plantillas(_db)
    _db.expire_all()
    chk("corrección: regresa a la plantilla con la que se guardó", _p() == "EDOMEX_AP_M_SOLTERA", _p())
    chk("corrección: lo reporta", any(x["id"] == eid for x in res["detalle"]), res["corregidos"])
    res2 = _rep.reparar_plantillas(_db, simular=True)
    chk("corrección: la segunda vez ya no cambia nada de ese expediente", not any(x["id"] == eid for x in res2["detalle"]))
    _db.close()

# ---- Eliminar un usuario que tiene expedientes (con respaldo previo)
with cliente() as c_del:
    h_adm = {"Authorization": "Bearer " + c_del.post("/api/auth/login", json={"username": "admin", "password": os.getenv("ADMIN_PASSWORD", "admin123")}).json()["token"]}
    nombre_del = f"borrar_{SUF}"
    c_del.post("/api/admin/usuarios", data={"username": nombre_del, "password": "Prueba2026!", "es_admin": "false"}, headers=h_adm)
    h_del = {"Authorization": "Bearer " + c_del.post("/api/auth/login", json={"username": nombre_del, "password": "Prueba2026!"}).json()["token"]}
    for i in range(2):
        c_del.post("/api/expedientes/guardar", headers=h_del, json={"expedientes": [{"ref": f"d{i}", "plantilla": "CDMX_AP_H_SOLTERO",
            "datos": {"numero_credito": f"18{i}{SUF[:6]}".ljust(10, "0")[:10], "nombre_acreditado": "JUAN BORRAR"}}]})
    # (el login del usuario deja su cookie: se vuelve a entrar como admin)
    h_adm = {"Authorization": "Bearer " + c_del.post("/api/auth/login", json={"username": "admin", "password": os.getenv("ADMIN_PASSWORD", "admin123")}).json()["token"]}
    lista = c_del.get("/api/admin/usuarios", headers=h_adm).json()
    u_del = next(u for u in lista if u["username"] == nombre_del)
    chk("usuarios: dice cuántos expedientes tiene", u_del.get("expedientes") == 2, u_del.get("expedientes"))
    r = c_del.delete(f"/api/admin/usuarios/{u_del['id']}", headers=h_adm)
    chk("eliminar: con expedientes y sin confirmar, no lo borra (409)", r.status_code == 409, r.status_code)
    r = c_del.delete(f"/api/admin/usuarios/{u_del['id']}", params={"con_expedientes": "true", "confirmar": "otro"}, headers=h_adm)
    chk("eliminar: confirmando con otro nombre, no lo borra", r.status_code == 400, r.status_code)
    n_resp = len(c_del.get("/api/admin/respaldos", headers=h_adm).json())
    r = c_del.delete(f"/api/admin/usuarios/{u_del['id']}", params={"con_expedientes": "true", "confirmar": nombre_del}, headers=h_adm)
    chk("eliminar: con sus expedientes", r.status_code == 200 and r.json().get("expedientes_eliminados") == 2, r.text[:200])
    chk("eliminar: hace un respaldo antes", bool(r.json().get("respaldo_id")))
    from database import SessionLocal as _SL2  # noqa: E402
    import models as _m  # noqa: E402
    _d = _SL2()
    chk("eliminar: ya no quedan sus expedientes", _d.query(_m.Expediente).filter(_m.Expediente.usuario_propietario == nombre_del).count() == 0)
    chk("eliminar: ya no queda su actividad", _d.query(_m.Actividad).filter(_m.Actividad.username == nombre_del).count() == 0)
    _d.close()
    chk("eliminar: ya no puede entrar", c_del.post("/api/auth/login", json={"username": nombre_del, "password": "Prueba2026!"}).status_code in (400, 401, 403))

# ---- Quitar permisos de administrador a otro admin (para poder eliminarlo)
with cliente() as c_rol:
    h_adm = {"Authorization": "Bearer " + c_rol.post("/api/auth/login", json={"username": "admin", "password": os.getenv("ADMIN_PASSWORD", "admin123")}).json()["token"]}
    nombre_adm2 = f"jefa_{SUF}"
    c_rol.post("/api/admin/usuarios", data={"username": nombre_adm2, "password": "Prueba2026!", "es_admin": "true"}, headers=h_adm)
    u2 = next(u for u in c_rol.get("/api/admin/usuarios", headers=h_adm).json() if u["username"] == nombre_adm2)
    chk("rol: se creó como administrador", u2["es_admin"] is True)
    r = c_rol.delete(f"/api/admin/usuarios/{u2['id']}", headers=h_adm)
    chk("rol: un administrador no se puede eliminar", r.status_code == 400, r.status_code)
    r = c_rol.put(f"/api/admin/usuarios/{u2['id']}/rol", json={"es_admin": False}, headers=h_adm)
    chk("rol: se le quitan los permisos de administrador", r.status_code == 200 and r.json()["es_admin"] is False, r.text[:200])
    adm = next(u for u in c_rol.get("/api/admin/usuarios", headers=h_adm).json() if u["username"] == "admin")
    r = c_rol.put(f"/api/admin/usuarios/{adm['id']}/rol", json={"es_admin": False}, headers=h_adm)
    chk("rol: la cuenta principal admin no se puede cambiar", r.status_code == 400, r.status_code)
    r = c_rol.delete(f"/api/admin/usuarios/{u2['id']}", headers=h_adm)
    chk("rol: ya como operador sí se puede eliminar", r.status_code == 200, r.text[:200])

# ---- Editar desde Mi Historial con el espacio de trabajo (guardar con actualizar + tipo_edicion)
with cliente() as c_ed:
    h_b = {"Authorization": "Bearer " + c_ed.post("/api/auth/login", json={"username": f"beto_{SUF}", "password": "Nueva2026!"}).json()["token"]}
    cred = "17" + SUF[:6].translate(str.maketrans("abcdef", "123456")).ljust(8, "0")
    r = c_ed.post("/api/expedientes/guardar", headers=h_b, json={"expedientes": [{"ref": "e1", "plantilla": "CDMX_AP_M_SOLTERA",
        "datos": {"numero_credito": cred, "nombre_acreditado": "ROSA EDICION", "folio_real": "111"}}]})
    eid = r.json()["resultados"][0]["expediente_id"]
    r = c_ed.post("/api/expedientes/guardar", headers=h_b, json={"expedientes": [{"ref": "e1", "plantilla": "EDOMEX_AP_M_SOLTERA", "actualizar": eid,
        "tipo_edicion": "editar", "datos": {"numero_credito": cred, "nombre_acreditado": "ROSA EDICION", "folio_real": "222"}}]})
    res = r.json()
    chk("edición completa: actualiza el mismo expediente", res.get("actualizados") == 1 and res["resultados"][0]["expediente_id"] == eid, str(res)[:200])
    b = c_ed.get(f"/api/expedientes/{eid}/bitacora", headers=h_b).json()
    tipos = [e.get("tipo") for e in b.get("eventos", [])]
    chk("edición completa: queda como «editó» en su historial", "editar" in tipos, tipos)
    chk("edición completa: guarda la plantilla nueva", b.get("plantilla") == "EDOMEX_AP_M_SOLTERA", b.get("plantilla"))

# ---- Compartir expedientes con usuarios de revisión
with cliente() as c_sh:
    def entrar_como(u, p):
        tok = c_sh.post("/api/auth/login", json={"username": u, "password": p}).json()["token"]
        c_sh.cookies.clear()  # cada petición va con su propio token (sin la cookie del último login)
        return {"Authorization": "Bearer " + tok}
    h_adm = entrar_como("admin", os.getenv("ADMIN_PASSWORD", "admin123"))
    prov, rev, otro = f"proy_{SUF}", f"rev_{SUF}", f"otro_{SUF}"
    c_sh.post("/api/admin/usuarios", data={"username": prov, "password": "Prueba2026!", "rol": "operador"}, headers=h_adm)
    c_sh.post("/api/admin/usuarios", data={"username": rev, "password": "Prueba2026!", "rol": "revisor"}, headers=h_adm)
    c_sh.post("/api/admin/usuarios", data={"username": otro, "password": "Prueba2026!"}, headers=h_adm)
    lista_u = {u["username"]: u for u in c_sh.get("/api/admin/usuarios", headers=h_adm).json()}
    chk("revisor: se crea con su tipo", lista_u[rev]["rol"] == "revisor" and lista_u[prov]["rol"] == "operador", lista_u[rev].get("rol"))
    h_p = entrar_como(prov, "Prueba2026!")
    ids = []
    for i in range(3):
        r = c_sh.post("/api/expedientes/guardar", headers=h_p, json={"expedientes": [{"ref": f"s{i}", "plantilla": "CDMX_AP_H_SOLTERO",
            "datos": {"numero_credito": f"16{i}{SUF[:7]}".ljust(10, "1")[:10], "nombre_acreditado": f"COMPARTIDO {i}"}}]})
        ids.append(r.json()["resultados"][0]["expediente_id"])
    h_r = entrar_como(rev, "Prueba2026!")
    chk("revisor: entra con rol revisor", c_sh.get("/api/auth/me", headers=h_r).json()["user"]["role"] == "revisor")
    chk("revisor: sin compartir no ve nada", c_sh.get("/api/compartidos", headers=h_r).json() == [])
    chk("revisor: no ve expedientes ajenos", c_sh.get(f"/api/expedientes/{ids[0]}/bitacora", headers=h_r).status_code == 404)
    r = c_sh.post("/api/expedientes/guardar", headers=h_r, json={"expedientes": [{"ref": "x", "plantilla": "CDMX_AP_H_SOLTERO", "datos": {"numero_credito": "1234567890"}}]})
    chk("revisor: no puede crear expedientes", r.status_code == 403, r.status_code)
    r = c_sh.post("/api/expedientes/generar-manual", headers=h_r, json={"datos": {"numero_credito": "1234567890"}, "plantilla": "CDMX_AP_H_SOLTERO"})
    chk("revisor: no puede usar captura manual", r.status_code == 403, r.status_code)
    chk("revisor: no puede compartir", c_sh.get("/api/compartir/directorio", headers=h_r).status_code == 403)
    # Solo los administradores comparten (reparten los expedientes de los operadores)
    chk("compartir: un operador ya no puede", c_sh.get("/api/compartir/directorio", headers=h_p).status_code == 403
        and c_sh.post("/api/compartir", headers=h_p, json={"ids": ids[:1], "usuarios": [rev]}).status_code == 403
        and c_sh.post("/api/compartir/quitar", headers=h_p, json={"ids": ids[:1], "usuarios": [rev]}).status_code == 403)
    dire = c_sh.get("/api/compartir/directorio", headers=h_adm).json()
    chk("directorio: operadores y revisores", any(d["usuario"] == otro for d in dire) and any(d["usuario"] == rev for d in dire), str(dire)[:160])
    # Compartir dos expedientes (el administrador reparte los de un operador)
    r = c_sh.post("/api/compartir", headers=h_adm, json={"ids": ids[:2], "usuarios": [rev]})
    chk("compartir: dos expedientes", r.status_code == 200 and r.json()["nuevos"] == 2, r.text[:200])
    vistos = {x["id"] for x in c_sh.get("/api/compartidos", headers=h_r).json()}
    chk("compartidos: el revisor ve esos dos", vistos == set(ids[:2]), vistos)
    chk("compartidos: no ve el tercero", c_sh.get(f"/api/expedientes/{ids[2]}/bitacora", headers=h_r).status_code == 404)
    r = c_sh.put(f"/api/expedientes/{ids[0]}/estado", headers=h_r, json={"estado": "REVISADO"})
    chk("revisor: NO cambia el estado de un compartido", r.status_code == 404, r.status_code)
    r = c_sh.post(f"/api/expedientes/{ids[0]}/generar-word", headers=h_r, json={"datos": {}})
    chk("revisor: no regenera el Word (lo ve en su revisión)", r.status_code == 404, r.status_code)
    chk("revisor: ve la bitácora de un compartido", c_sh.get(f"/api/expedientes/{ids[0]}/bitacora", headers=h_r).status_code == 200)
    chk("revisor: un compartido aparece en su bandeja", ids[0] in {x["id"] for x in c_sh.get("/api/revision/bandeja", headers=h_r).json()["expedientes"]})
    chk("revisor: puede observar un compartido", c_sh.get(f"/api/revision/{ids[0]}", headers=h_r).json().get("puede_revisar") is True)
    r = c_sh.post("/api/expedientes/guardar", headers=h_r, json={"expedientes": [{"ref": "e", "actualizar": ids[0], "tipo_edicion": "editar",
        "plantilla": "CDMX_AP_H_SOLTERO", "datos": {"numero_credito": f"160{SUF[:7]}".ljust(10, "1")[:10], "nombre_acreditado": "COMPARTIDO EDITADO"}}]})
    chk("revisor: NO edita un compartido", not (r.status_code == 200 and r.json().get("actualizados") == 1), r.text[:200])
    chk("revisor: NO edita un compartido (editar)", c_sh.put(f"/api/expedientes/{ids[0]}/editar", headers=h_r, json={"datos": {"monto_credito": "$1.00"}}).status_code in (403, 404))
    from database import SessionLocal as _SL3  # noqa: E402
    import models as _m3  # noqa: E402
    _d3 = _SL3()
    chk("compartido: sigue siendo de quien lo hizo", _d3.get(_m3.Expediente, uuid.UUID(ids[0])).usuario_propietario == prov)
    _d3.close()
    hist_p = {x["id"]: x for x in c_sh.get("/api/expedientes", headers=h_p).json()}
    chk("Mi Historial: dice con quién está compartido", [g["usuario"] for g in hist_p[ids[0]]["compartido_con"]] == [rev], hist_p[ids[0]].get("compartido_con"))
    acc = c_sh.get(f"/api/compartir/expediente/{ids[0]}", headers=h_adm).json()
    chk("accesos de un expediente", len(acc) == 1 and acc[0]["usuario"] == rev and acc[0]["directo"], acc)
    tipos = [e["tipo"] for e in c_sh.get(f"/api/expedientes/{ids[0]}/bitacora", headers=h_p).json()["eventos"]]
    chk("bitácora: compartir, sin cambios del revisor", "compartir" in tipos and "estado" not in tipos and "editar" not in tipos, tipos)
    # Otro operador tampoco puede compartir
    h_o = entrar_como(otro, "Prueba2026!")
    r = c_sh.post("/api/compartir", headers=h_o, json={"ids": ids, "usuarios": [rev]})
    chk("compartir: un operador no comparte (ni lo ajeno)", r.status_code == 403, r.status_code)
    # Quitar acceso
    c_sh.post("/api/compartir/quitar", headers=h_adm, json={"ids": [ids[1]], "usuarios": [rev]})
    vistos = {x["id"] for x in c_sh.get("/api/compartidos", headers=h_r).json()}
    chk("quitar acceso: ya no lo ve", vistos == {ids[0]}, vistos)
    # Compartir todo (incluye los futuros): «otro» se vuelve revisor
    c_sh.put(f"/api/admin/usuarios/{lista_u[otro]['id']}/rol", headers=h_adm, json={"rol": "revisor"})
    h_o = entrar_como(otro, "Prueba2026!")
    c_sh.post("/api/compartir", headers=h_adm, json={"todos": True, "propietario": prov, "usuarios": [otro]})
    r = c_sh.post("/api/expedientes/guardar", headers=h_p, json={"expedientes": [{"ref": "n", "plantilla": "CDMX_AP_H_SOLTERO",
        "datos": {"numero_credito": f"169{SUF[:7]}".ljust(10, "1")[:10], "nombre_acreditado": "NUEVO DESPUES"}}]})
    nuevo_id = r.json()["resultados"][0]["expediente_id"]
    vistos_o = {x["id"] for x in c_sh.get("/api/compartidos", headers=h_o).json()}
    chk("compartir todo: ve todos, también los nuevos", set(ids) | {nuevo_id} <= vistos_o, len(vistos_o))
    chk("compartir todo: aparece en la lista", [x["usuario"] for x in c_sh.get("/api/compartir/todos", params={"propietario": prov}, headers=h_adm).json()] == [otro])
    c_sh.post("/api/compartir/quitar", headers=h_adm, json={"todos": True, "propietario": prov, "usuarios": [otro]})
    chk("quitar todo: ya no ve nada", c_sh.get("/api/compartidos", headers=h_o).json() == [])
    # Cambiar el tipo de usuario
    r = c_sh.put(f"/api/admin/usuarios/{lista_u[rev]['id']}/rol", headers=h_adm, json={"rol": "operador"})
    chk("tipo de usuario: revisor -> operador", r.status_code == 200 and r.json()["rol"] == "operador", r.text[:150])

# ---- Restablecer una contraseña olvidada (el admin confirma con la suya; el usuario debe cambiarla al entrar)
with cliente() as c_rp:
    def entrar_rp(u, p):
        r = c_rp.post("/api/auth/login", json={"username": u, "password": p})
        c_rp.cookies.clear()
        return r
    h_adm = {"Authorization": "Bearer " + entrar_rp("admin", os.getenv("ADMIN_PASSWORD", "admin123")).json()["token"]}
    olv = f"olvido_{SUF}"
    c_rp.post("/api/admin/usuarios", data={"username": olv, "password": "Original2026!"}, headers=h_adm)
    uid = next(u["id"] for u in c_rp.get("/api/admin/usuarios", headers=h_adm).json() if u["username"] == olv)
    r = c_rp.post(f"/api/admin/usuarios/{uid}/restablecer-password", headers=h_adm, json={"password_admin": "mala", "password_nueva": "Temporal2026!"})
    chk("restablecer: con contraseña de admin incorrecta no", r.status_code == 400, r.status_code)
    r = c_rp.post(f"/api/admin/usuarios/{uid}/restablecer-password", headers=h_adm, json={"password_admin": os.getenv("ADMIN_PASSWORD", "admin123"), "password_nueva": "Temporal2026!"})
    chk("restablecer: sin saber la contraseña del usuario", r.status_code == 200, r.text[:200])
    chk("restablecer: la anterior ya no sirve", entrar_rp(olv, "Original2026!").status_code == 401)
    r = entrar_rp(olv, "Temporal2026!")
    chk("restablecer: entra con la temporal y se le pide cambiarla", r.status_code == 200 and r.json()["user"]["debe_cambiar_password"] is True, r.text[:200])
    h_o = {"Authorization": "Bearer " + r.json()["token"]}
    r = c_rp.post("/api/auth/cambiar-password", headers=h_o, json={"password_actual": "Temporal2026!", "password_nueva": "Propia2026!"})
    chk("restablecer: la cambia por una propia", r.status_code == 200, r.text[:200])
    r = entrar_rp(olv, "Propia2026!")
    chk("restablecer: ya no se le pide cambiarla", r.status_code == 200 and r.json()["user"]["debe_cambiar_password"] is False)

# --- Datos del inmueble sin «:» ---
_arm = main._texto_inmueble({"1_vivienda": "CASA 14", "4_lote": "14", "5_manzana": "15", "13_colonia": "LOS ALAMOS"})
chk("inmueble: se arma sin dos puntos", ":" not in _arm and "Manzana 15" in _arm, _arm)
_l1 = main.limpiar_datos_para_plantilla({"datos_inmueble": _arm, "numero_credito": "1"})["datos_inmueble"]
chk("inmueble: al volver a limpiarlo no se pierde nada", _l1 == _arm, _l1)
_l2 = main.limpiar_datos_para_plantilla({"datos_inmueble": "Vivienda: CASA 14, Manzana: 15", "numero_credito": "1"})["datos_inmueble"]
chk("inmueble: guardado antes con dos puntos sale sin ellos", _l2 == "Vivienda CASA 14, Manzana 15", _l2)

# --- Montos escritos de muchas formas ---
for _txt, _esp in [("$1,250,300.00", 1250300.0), ("$1´250,300.00", 1250300.0), ("$1'250,300.00", 1250300.0), ("$1.800.000.00", 1800000.0),
                   ("$1 250 300.00", 1250300.0), ("$170,869 02 M.N.", 170869.02), ("$250000", 250000.0), ("$198,640.00", 198640.0)]:
    chk(f"monto: {_txt}", services.normalizar_monto(_txt) == _esp, services.normalizar_monto(_txt))
chk("monto con letra de $1.800.000.00", services.numero_a_letras("$1.800.000.00").startswith("UN MILLÓN OCHOCIENTOS MIL PESOS"))
_d = actos_ifrem.datos_de_acto({"texto": "IMPORTE DE LA OBLIGACION GARANTIZADA: $170,869 02 M.N., EQUIVALENTE A 106.8765 VSMM.", "clave": "A.C.S."}, services)
chk("monto del acto con centavos separados por espacio", _d.get("monto_credito") == "$170,869.02", _d.get("monto_credito"))

# --- Número de escritura en distintas redacciones ---
for _txt in ["TESTIMONIO DE LA ESCRITURA PUBLICA NUMERO 6511, DE FECHA", "ESCRITURA No. 6,511 DE FECHA", "ESC. 6511 DEL",
             "ESCRITURA PUBLICA PASADA NUMERO 6511, ANTE", "INSTRUMENTO NOTARIAL 6511", "NUMERO DE ESCRITURA: 6511",
             "ESCRITURA NUMERO SEIS MIL QUINIENTOS ONCE, DE FECHA", "ESCRlTURA PUBLICA NUMERO 65I1, DE FECHA", "ESCRITURA PUBLICA N° 6511"]:
    chk(f"escritura: {_txt[:40]}", actos_ifrem.numero_escritura_de_texto(_txt) == "6511", actos_ifrem.numero_escritura_de_texto(_txt))
chk("escritura: no confunde el número del notario", actos_ifrem.numero_escritura_de_texto("TESTIMONIO NOTARIAL, NOTARIO PUBLICO NUMERO 68") is None)

# --- Notario: las redacciones más comunes de las constancias ---
_ESP_NOT = "del Licenciado Carlos Lara Vazquez, Notario Público número sesenta y siete del Estado de México"
for _txt in [
    "PASADA ANTE LA FE DEL NOTARIO PÚBLICO NUMERO 67 LIC. CARLOS LARA VAZQUEZ CON RESIDENCIA EN TOLUCA ESTADO DE MEXICO. EN EL QUE",
    "PASADA ANTE LA FE DEL NOTARIO PÚBLICO NUMERO 67 LIC.CARLOS LARA VAZQUEZ CON RESIDENCIA EN TOLUCA ESTADO DE MEXICO.",
    "ANTE LA FE DEL NOTARIO PUBLICO No. 67 LICENCIADO CARLOS LARA VAZQUEZ, CON RESIDENCIA EN TOLUCA, ESTADO DE MEXICO,",
    "ANTE LA FE DEL LIC. CARLOS LARA VAZQUEZ, NOTARIO PUBLICO NUMERO 67 DEL ESTADO DE MEXICO,",
    "OTORGADA ANTE EL NOTARIO PUBLICO NUMERO 67 DEL ESTADO DE MEXICO, LIC. CARLOS LARA VAZQUEZ, EN LA QUE",
    "ANTE LA NOTARIA PUBLICA NUMERO 67 A CARGO DEL LIC. CARLOS LARA VAZQUEZ, DEL ESTADO DE MEXICO",
    "ANTE LA FE DEL NOTARIO PUBLICO NUMERO SESENTA Y SIETE LIC. CARLOS LARA VAZQUEZ CON RESIDENCIA EN TOLUCA",
    "ANTE LA FE DEL NOT. PUB. NUM. 67 LIC. CARLOS LARA VAZQUEZ, CON RESIDENCIA EN TOLUCA",
    "ANTE LA FE DEL NOTARIO PUBLICO NUMERO 67 DE TOLUCA, ESTADO DE MEXICO, LIC. CARLOS LARA VAZQUEZ.",
]:
    chk(f"notario: {_txt[:45]}", actos_ifrem.notario_de_acto(_txt, services) == _ESP_NOT, actos_ifrem.notario_de_acto(_txt, services))
_n = actos_ifrem.notario_de_acto("ANTE LA FE DEL NOTARIO PUBLICO NUMERO 120 LIC. JORGE PEREZ GOMEZ CON RESIDENCIA EN LA CIUDAD DE MEXICO.", services) or ""
chk("notario: de la Ciudad de México por su residencia", _n.endswith("de la Ciudad de México"), _n)
_n = actos_ifrem.notario_de_acto("ANTE LA FE DE LA LICENCIADA ANA LUISA SOTO RUIZ, NOTARIA PUBLICA NUMERO 5 DEL ESTADO DE MEXICO,", services) or ""
chk("notario: licenciada", _n == "de la Licenciada Ana Luisa Soto Ruiz, Notario Público número cinco del Estado de México", _n)
chk("notario: guardado antes como «Notaria Publica» se corrige", services.acentos_notario("de la Licenciada Ana Soto, Notaria Publica numero cinco del Estado de Mexico") == "de la Licenciada Ana Soto, Notario Público número cinco del Estado de México")
chk("personas: sin «LA SEÑORA»", actos_ifrem.separar_personas("ADRIAN MANUEL REBOLLO PEDRAZA Y LA SEÑORA TERESA MORALES CORONA") == ["ADRIAN MANUEL REBOLLO PEDRAZA", "TERESA MORALES CORONA"])
chk("personas: sin «SU ESPOSA LA C.»", actos_ifrem.separar_personas("JUAN PEREZ LOPEZ Y SU ESPOSA LA C. MARIA RUIZ SOTO") == ["JUAN PEREZ LOPEZ", "MARIA RUIZ SOTO"])

# --- Foto de portada del perfil ---
with cliente() as c_por:
    _h = {"Authorization": "Bearer " + c_por.post("/api/auth/login", json={"username": "admin", "password": os.getenv("ADMIN_PASSWORD", "admin123")}).json()["token"]}
    c_por.cookies.clear()
    _img = "data:image/jpeg;base64," + "QUJD" * 10
    _r = c_por.put("/api/perfil/portada", headers=_h, json={"portada": _img, "posicion": 30})
    chk("portada: se guarda", _r.status_code == 200 and _r.json()["portada"] == _img and _r.json()["portada_pos"] == 30, _r.text[:200])
    _r = c_por.put("/api/perfil/portada", headers=_h, json={"posicion": 140})
    chk("portada: acomodar (se limita a 100)", _r.status_code == 200 and _r.json()["portada_pos"] == 100 and _r.json()["portada"] == _img, _r.text[:200])
    chk("portada: no imagen se rechaza", c_por.put("/api/perfil/portada", headers=_h, json={"portada": "data:text/html;base64,QUJD"}).status_code == 400)
    chk("portada: muy grande se rechaza", c_por.put("/api/perfil/portada", headers=_h, json={"portada": "data:image/jpeg;base64," + "A" * 1_700_000}).status_code == 400)
    chk("portada: sin sesión no", c_por.put("/api/perfil/portada", json={"posicion": 10}).status_code in (401, 403))
    _r = c_por.delete("/api/perfil/portada", headers=_h)
    chk("portada: quitar", _r.status_code == 200 and _r.json()["portada"] == "" and _r.json()["portada_pos"] == 50, _r.text[:200])

# --- Al editar, lo escrito a mano se imprime tal cual y las conversiones siguen al número ---
_L = main.limpiar_datos_para_plantilla
_INM = 'la vivienda habitacional marcada con el número dieciocho guion "a", construido sobre el lote dieciocho, manzana once, del lote condominal tres'
_RAW = "DATOS DE IDENTIFICACIÓN: VIVIENDA: CASA 18-A LOTE: 18 MANZANA: 11 MUNICIPIO: TOLUCA SUPERFICIE: 60 M2"
chk("inmueble escrito a mano: se respeta", _L({"datos_inmueble": _INM, "texto_raw": _RAW})["datos_inmueble"] == _INM)
chk("inmueble escrito a mano: no se recorta a lote y manzana", _L({"datos_inmueble": _INM})["datos_inmueble"] == _INM)
chk("inmueble leído del PDF: se arma con la constancia", _L({"datos_inmueble": "x", "texto_raw": _RAW}, desde_pdf=True)["datos_inmueble"].startswith('LA CASA MARCADA CON EL NÚMERO Y LETRA DIECIOCHO GUION "A", CONSTRUIDA SOBRE EL LOTE DIECIOCHO, MANZANA ONCE'))
chk("folio: al cambiar el número cambian sus letras", _L({"folio_real": '"321250" (TRESCIENTOS VEINTIÚN MIL DOSCIENTOS CUARENTA)'})["folio_real"] == '"321250" (trescientos veintiún mil doscientos cincuenta)')
chk("carta: al cambiar el número cambian sus letras", _L({"numero_carta": '"0543910958" (cero cinco cuatro tres nueve uno cero nueve cinco nueve)'})["numero_carta"].endswith("cinco ocho)"))
chk("carta 2: igual", _L({"numero_carta_2": "0543910958 (cero cinco)", "nombre_acreditado_2": "X"})["numero_carta_2"] == '"0543910958" (cero cinco cuatro tres nueve uno cero nueve cinco ocho)')
chk("escritura: número con sus letras viejas", _L({"numero_escritura": "15813 (quince mil ochocientos doce)"})["numero_escritura"] == "quince mil ochocientos trece")
chk("VSM con número: a letra", _L({"credito_a_salario": "78.6457"})["credito_a_salario"] == "setenta y ocho punto seis mil cuatrocientos cincuenta y siete")
chk("VSM con letra: tal cual", _L({"credito_a_salario": "setenta y ocho punto cinco"})["credito_a_salario"] == "setenta y ocho punto cinco")
chk("monto con letra corregido a mano (misma cantidad): se respeta",
    _L({"monto_credito": "$125,733.76", "monto_letras": "CIENTO VEINTICINCO MIL SETECIENTOS TREINTA Y TRES PESOS 76/100 M.N."})["monto_letras"].endswith("76/100 M.N."))
chk("monto con letra de otro monto: se recalcula",
    _L({"monto_credito": "$125,733.76", "monto_letras": "CIEN PESOS CON CERO CENTAVOS, MONEDA NACIONAL"})["monto_letras"].startswith("CIENTO VEINTICINCO MIL"))
chk("monto con letra: de los PDF siempre se calcula",
    _L({"monto_credito": "$125,733.76", "monto_letras": "CIENTO VEINTICINCO MIL SETECIENTOS TREINTA Y TRES PESOS 76/100 M.N."}, desde_pdf=True)["monto_letras"].endswith("MONEDA NACIONAL"))
chk("desglose del inmueble: se conserva", _L({"datos_inmueble": _INM, "4_lote": "18"}).get("4_lote") == "18")
with cliente() as c_cv:
    _h = {"Authorization": "Bearer " + c_cv.post("/api/auth/login", json={"username": f"ana_{SUF}", "password": "Prueba2026!"}).json()["token"]}
    c_cv.cookies.clear()
    _cred = "16" + str(uuid.uuid4().int)[:8]
    _base = {**DATOS, "numero_credito": _cred}
    _id = c_cv.post("/api/expedientes/guardar", json={"expedientes": [{"ref": "c", "datos": _base, "plantilla": PLANTILLA}]}, headers=_h).json()["resultados"][0]["expediente_id"]
    _ed = {**_base, "datos_inmueble": _INM, "folio_real": '"321250" (TRESCIENTOS VEINTIÚN MIL DOSCIENTOS CUARENTA)'}
    r = c_cv.put(f"/api/expedientes/{_id}/editar", json={"datos": _ed, "plantilla": PLANTILLA}, headers=_h)
    chk("editar inmueble a mano: se guarda", r.status_code == 200, r.text[:200])
    r = c_cv.post(f"/api/expedientes/{_id}/generar-word", json={"datos": {}, "plantilla": PLANTILLA}, headers=_h)
    _t = texto_word(r.content) if r.status_code == 200 else ""
    chk("Word: el inmueble escrito a mano", "marcada con el número dieciocho guion" in _t and "del lote condominal tres" in _t, _t[:300])
    chk("Word: el folio con sus letras nuevas", "321250" in _t and "DOSCIENTOS CINCUENTA" in _t.upper(), _t[:300])
    r = c_cv.post("/api/expedientes/normalizar-campo", headers=_h, json={"campo": "folio_real", "texto": "00321240"}).json()
    chk("normalizar folio: con su formato", r["valor"] == '"321240" (trescientos veintiún mil doscientos cuarenta)', r)

# --- El administrador ve el perfil de otro usuario y le cierra sesiones ---
with cliente() as c_vp:
    _ha = {"Authorization": "Bearer " + c_vp.post("/api/auth/login", json={"username": "admin", "password": os.getenv("ADMIN_PASSWORD", "admin123")}).json()["token"]}
    c_vp.cookies.clear()
    _tok_ana = c_vp.post("/api/auth/login", json={"username": f"ana_{SUF}", "password": "Prueba2026!"}).json()["token"]
    c_vp.cookies.clear()
    _ho = {"Authorization": "Bearer " + _tok_ana}
    _uid = next(u["id"] for u in c_vp.get("/api/admin/usuarios", headers=_ha).json() if u["username"] == f"ana_{SUF}")
    r = c_vp.get(f"/api/admin/usuarios/{_uid}/perfil", headers=_ha)
    _p = r.json() if r.status_code == 200 else {}
    chk("perfil ajeno: el admin lo ve", r.status_code == 200 and _p.get("username") == f"ana_{SUF}" and "resumen" in _p and _p.get("rol") == "operador", r.text[:200])
    chk("perfil ajeno: con sus sesiones", len(_p.get("sesiones") or []) >= 1, _p.get("sesiones"))
    chk("perfil ajeno: un operador no puede", c_vp.get(f"/api/admin/usuarios/{_uid}/perfil", headers=_ho).status_code == 403)
    chk("perfil ajeno: id inválido", c_vp.get("/api/admin/usuarios/no-existe/perfil", headers=_ha).status_code == 404)
    r = c_vp.post(f"/api/admin/usuarios/{_uid}/sesiones/cerrar-todas", headers=_ha)
    chk("perfil ajeno: cerrar todas sus sesiones", r.status_code == 200 and r.json()["sesiones"] == [], r.text[:200])
    chk("perfil ajeno: su sesión ya no sirve", c_vp.get("/api/perfil", headers=_ho).status_code == 401)

# --- Observaciones del expediente ---
chk("observaciones: se conservan al limpiar", main.limpiar_datos_para_plantilla({"observaciones": "  Falta   firma\r\n\n\n\nRevisar folio "})["observaciones"] == "Falta firma\n\nRevisar folio")
with cliente() as c_ob:
    _h = {"Authorization": "Bearer " + c_ob.post("/api/auth/login", json={"username": f"ana_{SUF}", "password": "Prueba2026!"}).json()["token"]}
    c_ob.cookies.clear()
    _hadm = {"Authorization": "Bearer " + c_ob.post("/api/auth/login", json={"username": "admin", "password": os.getenv("ADMIN_PASSWORD", "admin123")}).json()["token"]}
    c_ob.cookies.clear()
    c_ob.post("/api/admin/usuarios", data={"username": f"obs_{SUF}", "password": "Prueba2026!", "rol": "operador"}, headers=_hadm)
    _ho = {"Authorization": "Bearer " + c_ob.post("/api/auth/login", json={"username": f"obs_{SUF}", "password": "Prueba2026!"}).json()["token"]}
    c_ob.cookies.clear()
    _cred = "17" + str(uuid.uuid4().int)[:8]
    r = c_ob.post("/api/expedientes/guardar", json={"expedientes": [{"ref": "o", "datos": {**DATOS, "numero_credito": _cred, "observaciones": "Nota al crear"}, "plantilla": PLANTILLA}]}, headers=_h)
    _id = r.json()["resultados"][0]["expediente_id"]
    _fila = lambda: next(x for x in c_ob.get("/api/expedientes", headers=_h).json() if x["id"] == _id)  # noqa: E731
    chk("observaciones: se guardan al crear", _fila()["observaciones"] == "Nota al crear", _fila().get("observaciones"))
    c_ob.put(f"/api/expedientes/{_id}/estado", json={"estado": "ENTREGADO"}, headers=_h)
    r = c_ob.put(f"/api/expedientes/{_id}/observaciones", json={"observaciones": "Cambiada"}, headers=_h)
    chk("observaciones: se cambian", r.status_code == 200 and r.json()["observaciones"] == "Cambiada", r.text[:200])
    chk("observaciones: no cambian el estado", _fila()["estado"] == "ENTREGADO")
    chk("observaciones: otro operador no puede", c_ob.put(f"/api/expedientes/{_id}/observaciones", json={"observaciones": "x"}, headers=_ho).status_code in (403, 404))
    r = c_ob.post("/api/expedientes/observaciones", json={"ids": [_id], "observaciones": "Agregada", "agregar": True}, headers=_h)
    chk("observaciones: agregar a varios", r.json()["observaciones"].get(_id) == "Cambiada\nAgregada", r.text[:200])
    r = c_ob.put(f"/api/expedientes/{_id}/editar", json={"datos": {**DATOS, "numero_credito": _cred, "observaciones": "Cambiada\nAgregada"}, "plantilla": PLANTILLA}, headers=_h)
    chk("observaciones: se conservan al editar", r.json()["expediente"]["observaciones"] == "Cambiada\nAgregada", r.text[:200])
    _bit = c_ob.get(f"/api/expedientes/{_id}/bitacora", headers=_h).json()["eventos"]
    chk("observaciones: quedan en el historial de cambios", any(e["tipo"] == "observaciones" for e in _bit))
    r = c_ob.post(f"/api/expedientes/{_id}/generar-word", json={"datos": {}, "plantilla": PLANTILLA}, headers=_h)
    chk("observaciones: no salen en el Word", r.status_code == 200 and "Agregada" not in texto_word(r.content))
    r = c_ob.post("/api/expedientes/generar-manual", json={**DATOS, "numero_credito": "18" + str(uuid.uuid4().int)[:8], "observaciones": "Desde captura", "plantilla": PLANTILLA}, headers=_h)
    chk("observaciones: captura manual", (r.json().get("datos_extraidos") or {}).get("observaciones") == "Desde captura", r.text[:300])

# --- Cada dato sale de su documento (el inmueble nunca de la carta) ---
_c = services.combinar_datos_pareja([{"_tipo_documento": "carta", "datos_inmueble": "AVENIDA VICENTE LOMBARDO TOLEDO VIV. 33", "numero_carta": "0543910959",
                                       "numero_credito": "1508007670", "fecha_expedicion": "08/09/2025", "folio_real": "999"}])
chk("solo carta: sus datos sí", _c["numero_carta"] == "0543910959" and _c["numero_credito"] == "1508007670" and _c["fecha_expedicion"] == "08/09/2025")
chk("solo carta: el inmueble y el folio no salen de la carta", _c["datos_inmueble"] == "NO_ENCONTRADO" and _c["folio_real"] == "NO_ENCONTRADO", _c)
_c = services.combinar_datos_pareja([{"_tipo_documento": "constancia", "fecha_expedicion": "01/01/2020", "numero_credito": "1508007670", "datos_inmueble": "LOTE 5"}])
chk("solo constancia: la fecha de expedición no sale de la constancia", _c["fecha_expedicion"] == "NO_ENCONTRADO" and _c["datos_inmueble"] == "LOTE 5", _c)
chk("solo constancia: el crédito sí (es el mismo dato)", _c["numero_credito"] == "1508007670")

# --- Veces salario: solo las que trae el documento (nunca calculadas con el monto) ---
chk("VSM con letra", services.vsm_de_texto("un crédito hasta por setenta y ocho punto seis mil cuatrocientos cincuenta y siete veces el salario mínimo mensual") == "setenta y ocho punto seis mil cuatrocientos cincuenta y siete")
chk("VSM con número", services.vsm_de_texto("IMPORTE: 162.9260 VSMM") == "ciento sesenta y dos punto nueve mil doscientos sesenta")
chk("VSM: sin número no se inventa", services.vsm_de_texto("expresado en veces el salario mínimo") is None)
_d = actos_ifrem.datos_de_acto({"texto": "IMPORTE DE LA OBLIGACION GARANTIZADA: $125,733.76 M.N.", "clave": "A.C.S."}, services)
chk("acto sin VSM: no se calcula con el monto", not _d.get("credito_a_salario"), _d.get("credito_a_salario"))
_d = actos_ifrem.datos_de_acto({"texto": "CREDITO HASTA POR SETENTA Y OCHO PUNTO SEIS MIL CUATROCIENTOS CINCUENTA Y SIETE VECES EL SALARIO MINIMO, EQUIVALENTE A $125,733.76", "clave": "A.C.S."}, services)
chk("acto con VSM con letra", _d.get("credito_a_salario") == "setenta y ocho punto seis mil cuatrocientos cincuenta y siete", _d.get("credito_a_salario"))

# --- Notificaciones: a quien le comparten expedientes le llega un aviso ---
with cliente() as c_nt:
    _hadm = {"Authorization": "Bearer " + c_nt.post("/api/auth/login", json={"username": "admin", "password": os.getenv("ADMIN_PASSWORD", "admin123")}).json()["token"]}
    c_nt.cookies.clear()
    for _u in (f"ntA_{SUF}", f"ntB_{SUF}"):
        c_nt.post("/api/admin/usuarios", data={"username": _u, "password": "Prueba2026!", "rol": "operador"}, headers=_hadm)
    _ha = {"Authorization": "Bearer " + c_nt.post("/api/auth/login", json={"username": f"ntA_{SUF}", "password": "Prueba2026!"}).json()["token"]}
    c_nt.cookies.clear()
    _hb = {"Authorization": "Bearer " + c_nt.post("/api/auth/login", json={"username": f"ntB_{SUF}", "password": "Prueba2026!"}).json()["token"]}
    c_nt.cookies.clear()
    _ids = []
    for _n in range(2):
        r = c_nt.post("/api/expedientes/guardar", json={"expedientes": [{"ref": "n", "datos": {**DATOS, "numero_credito": "19" + str(uuid.uuid4().int)[:8], "nombre_acreditado": f"PERSONA NOTIF {_n}"}, "plantilla": PLANTILLA}]}, headers=_ha)
        _ids.append(r.json()["resultados"][0]["expediente_id"])
    chk("notificaciones: al inicio no hay", c_nt.get("/api/notificaciones", headers=_hb).json()["no_leidas"] == 0)
    c_nt.post("/api/compartir", json={"ids": _ids, "usuarios": [f"ntB_{SUF}"]}, headers=_hadm)
    _n = c_nt.get("/api/notificaciones", headers=_hb).json()
    chk("notificaciones: le llega una por compartir varios", _n["no_leidas"] == 1 and "2 expedientes" in _n["notificaciones"][0]["titulo"]
        and "PERSONA NOTIF" in _n["notificaciones"][0]["mensaje"], _n)
    c_nt.post("/api/compartir", json={"ids": _ids, "usuarios": [f"ntB_{SUF}"]}, headers=_hadm)
    chk("notificaciones: volver a compartir lo mismo no avisa otra vez", c_nt.get("/api/notificaciones", headers=_hb).json()["no_leidas"] == 1)
    chk("notificaciones: quien compartió no recibe", c_nt.get("/api/notificaciones", headers=_ha).json()["no_leidas"] == 0)
    c_nt.post("/api/compartir", json={"todos": True, "propietario": f"ntA_{SUF}", "usuarios": [f"ntB_{SUF}"]}, headers=_hadm)
    _n = c_nt.get("/api/notificaciones", headers=_hb).json()
    chk("notificaciones: compartir todos", _n["no_leidas"] == 2 and f"todos los expedientes de ntA_{SUF}" in _n["notificaciones"][0]["titulo"], _n)
    c_nt.post("/api/notificaciones/leer", json={"ids": [_n["notificaciones"][0]["id"]]}, headers=_hb)
    chk("notificaciones: marcar una", c_nt.get("/api/notificaciones", headers=_hb).json()["no_leidas"] == 1)
    c_nt.post("/api/notificaciones/leer", json={"todas": True}, headers=_hb)
    chk("notificaciones: marcar todas", c_nt.get("/api/notificaciones", headers=_hb).json()["no_leidas"] == 0)
    chk("notificaciones: sin sesión no", c_nt.get("/api/notificaciones").status_code == 401)
    # Dejar de compartir también avisa
    c_nt.post("/api/compartir/quitar", json={"ids": [_ids[0]], "usuarios": [f"ntB_{SUF}"]}, headers=_hadm)
    _n = c_nt.get("/api/notificaciones", headers=_hb).json()
    chk("notificaciones: dejar de compartir avisa", _n["no_leidas"] == 1 and "dejó de compartirte un expediente" in _n["notificaciones"][0]["titulo"]
        and "PERSONA NOTIF 0" in _n["notificaciones"][0]["mensaje"], _n["notificaciones"][:1])
    c_nt.post("/api/compartir/quitar", json={"ids": [_ids[0]], "usuarios": [f"ntB_{SUF}"]}, headers=_hadm)
    chk("notificaciones: quitar lo que ya no tenía no avisa", c_nt.get("/api/notificaciones", headers=_hb).json()["no_leidas"] == 1)
    c_nt.post("/api/compartir/quitar", json={"todos": True, "propietario": f"ntA_{SUF}", "usuarios": [f"ntB_{SUF}"]}, headers=_hadm)
    _n = c_nt.get("/api/notificaciones", headers=_hb).json()
    chk("notificaciones: dejar de compartir todos", f"todos los expedientes de ntA_{SUF}" in _n["notificaciones"][0]["titulo"] and _n["notificaciones"][0]["tipo"] == "quitar_todo", _n["notificaciones"][:1])
    # Quitar de la lista -> «Anteriores»
    _id1 = _n["notificaciones"][0]["id"]
    c_nt.post("/api/notificaciones/archivar", json={"ids": [_id1]}, headers=_hb)
    _n = c_nt.get("/api/notificaciones", headers=_hb).json()
    chk("notificaciones: archivar la pasa a anteriores", _id1 not in [x["id"] for x in _n["notificaciones"]] and _n["anteriores"][0]["id"] == _id1 and _n["anteriores"][0]["leida"])
    c_nt.post("/api/notificaciones/restaurar", json={"ids": [_id1]}, headers=_hb)
    chk("notificaciones: restaurar", _id1 in [x["id"] for x in c_nt.get("/api/notificaciones", headers=_hb).json()["notificaciones"]])
    c_nt.post("/api/notificaciones/archivar", json={"todas": True}, headers=_hb)
    _n = c_nt.get("/api/notificaciones", headers=_hb).json()
    chk("notificaciones: archivar todas", _n["notificaciones"] == [] and _n["no_leidas"] == 0 and len(_n["anteriores"]) >= 4)
    c_nt.post("/api/notificaciones/borrar", json={"todas": True}, headers=_hb)
    chk("notificaciones: vaciar anteriores", c_nt.get("/api/notificaciones", headers=_hb).json()["anteriores"] == [])
    # Registro de lo compartido (solo admin)
    c_nt.post("/api/compartir", json={"ids": _ids, "usuarios": [f"ntB_{SUF}"]}, headers=_hadm)
    chk("registro: un operador no lo ve", c_nt.get("/api/compartir/registro", headers=_ha).status_code == 403)
    _r = c_nt.get("/api/compartir/registro", headers=_hadm).json()
    _mios = [x for x in _r if x["expediente_id"] in _ids]
    chk("registro: el admin ve qué, de quién, con quién y cuándo", len(_mios) == 2 and all(x["con_usuario"] == f"ntB_{SUF}" and x["compartio"] == "admin"
        and x["acreditado"].startswith("PERSONA NOTIF") and x["creado_en"] for x in _mios), _mios[:1])

# --- Tiempo real: con una sesión que ya no existe, el flujo avisa que se cerró ---
with cliente() as c_tr:
    r = c_tr.get("/api/eventos", headers={"Authorization": "Bearer no-existe"})
    chk("tiempo real: sesión cerrada se avisa", r.status_code == 200 and "event: sesion_cerrada" in r.text, r.text[:200])
    chk("errores del navegador: se registran", c_tr.post("/api/errores-cliente", json={"mensaje": "prueba", "donde": "test"}).status_code == 200)

# --- Comentarios, posibles duplicados y panel del administrador ---
with cliente() as c_x:
    _hadm = {"Authorization": "Bearer " + c_x.post("/api/auth/login", json={"username": "admin", "password": os.getenv("ADMIN_PASSWORD", "admin123")}).json()["token"]}
    c_x.cookies.clear()
    for _u in (f"cmA_{SUF}", f"cmB_{SUF}", f"cmC_{SUF}"):
        c_x.post("/api/admin/usuarios", data={"username": _u, "password": "Prueba2026!", "rol": "operador"}, headers=_hadm)
    def _tok(u):
        t = c_x.post("/api/auth/login", json={"username": u, "password": "Prueba2026!"}).json()["token"]
        c_x.cookies.clear()
        return {"Authorization": "Bearer " + t}
    _ha, _hb, _hc = _tok(f"cmA_{SUF}"), _tok(f"cmB_{SUF}"), _tok(f"cmC_{SUF}")
    _folio = "7" + str(uuid.uuid4().int)[:6]
    _cr1 = "21" + str(uuid.uuid4().int)[:8]
    r = c_x.post("/api/expedientes/guardar", json={"expedientes": [{"ref": "x", "datos": {**DATOS, "numero_credito": _cr1, "folio_real": _folio,
                 "numero_escritura": "98765", "fecha_escritura": "02/07/2008"}, "plantilla": PLANTILLA}]}, headers=_ha)
    _id = r.json()["resultados"][0]["expediente_id"]
    c_x.post("/api/compartir", json={"ids": [_id], "usuarios": [f"cmB_{SUF}"]}, headers=_hadm)
    n_antes = c_x.get("/api/notificaciones", headers=_ha).json()["no_leidas"]
    r = c_x.post(f"/api/expedientes/{_id}/comentarios", json={"texto": "Corrige el folio por favor"}, headers=_hb)
    chk("comentarios: el revisor comenta", r.status_code == 200 and r.json()["comentarios"][0]["texto"] == "Corrige el folio por favor", r.text[:200])
    _n = c_x.get("/api/notificaciones", headers=_ha).json()
    chk("comentarios: al dueño le llega aviso", _n["no_leidas"] == n_antes + 1 and _n["notificaciones"][0]["tipo"] == "comentario"
        and _n["notificaciones"][0]["datos"]["expediente_id"] == _id, _n["notificaciones"][:1])
    chk("comentarios: quien comenta no se avisa a sí mismo", all(x["tipo"] != "comentario" for x in c_x.get("/api/notificaciones", headers=_hb).json()["notificaciones"]))
    chk("comentarios: alguien sin acceso no los ve", c_x.get(f"/api/expedientes/{_id}/comentarios", headers=_hc).status_code == 404)
    chk("comentarios: vacío no", c_x.post(f"/api/expedientes/{_id}/comentarios", json={"texto": "  "}, headers=_ha).status_code == 400)
    _fila = next(x for x in c_x.get("/api/expedientes", headers=_ha).json() if x["id"] == _id)
    chk("comentarios: el historial trae cuántos hay", _fila.get("comentarios") == 1, _fila.get("comentarios"))
    _cid = c_x.get(f"/api/expedientes/{_id}/comentarios", headers=_ha).json()["comentarios"][0]["id"]
    chk("comentarios: no se borra el de otro", c_x.delete(f"/api/comentarios/{_cid}", headers=_ha).status_code == 403)
    chk("comentarios: se borra el propio", c_x.delete(f"/api/comentarios/{_cid}", headers=_hb).status_code == 200)
    # Duplicados por folio y por escritura
    r = c_x.post("/api/expedientes/coincidencias", json={"datos": {"numero_credito": "2299999999", "folio_real": f'"{_folio}" (LETRAS)'}}, headers=_hc).json()
    chk("duplicados: mismo folio en otro expediente", any(x["expediente_id"] == _id for x in r["folio"]), r)
    r = c_x.post("/api/expedientes/coincidencias", json={"datos": {"numero_credito": _cr1, "folio_real": _folio}, "excluir": _id}, headers=_ha).json()
    chk("duplicados: no se compara consigo mismo", not any(x["expediente_id"] == _id for x in r["folio"]), r)
    r = c_x.post("/api/expedientes/coincidencias", json={"datos": {"numero_credito": "2299999998", "numero_escritura": "noventa y ocho mil setecientos sesenta y cinco",
                 "fecha_escritura": "dos de julio de dos mil ocho"}}, headers=_hc).json()
    chk("duplicados: misma escritura (número y fecha)", any(x["expediente_id"] == _id for x in r["escritura"]), r)
    r = c_x.post("/api/expedientes/coincidencias", json={"datos": {"numero_credito": "2299999998", "numero_escritura": "98765", "fecha_escritura": "03/07/2009"}}, headers=_hc).json()
    chk("duplicados: mismo número con otra fecha y otro notario no cuenta", not any(x["expediente_id"] == _id for x in r["escritura"]), r)
    # Panel del administrador
    chk("panel: un operador no", c_x.get("/api/admin/panel", headers=_ha).status_code == 403)
    _p = c_x.get("/api/admin/panel", headers=_hadm).json()
    chk("panel: cifras y personas", _p["totales"]["total"] >= 1 and _p["totales"]["hoy"] >= 1 and len(_p["ultimos_14_dias"]) == 14
        and any(x["usuario"] == f"cmA_{SUF}" and x["hoy"] >= 1 for x in _p["personas"]), str(_p)[:300])

# --- Ajustes: sesión por horario, monto sin «con», redacción del inmueble ---
from datetime import datetime as _dt, timezone as _tz, timedelta as _td
_A = main.auth
_z = _A.ZONA_MX
_cierre = _A.cierre_programado(_dt(2026, 11, 3, 10, 30, tzinfo=_z))
chk("horario: entrando a las 10:30 se cierra a las 20:00", _cierre.astimezone(_z).strftime("%H:%M") == "20:00", _cierre)
_cierre = _A.cierre_programado(_dt(2026, 11, 3, 21, 0, tzinfo=_z))
chk("horario: entrando después de las 20:00 se cierra 2 h después", _cierre.astimezone(_z).strftime("%H:%M") == "23:00", _cierre)
chk("monto: sin «con» en los centavos", main.services.numero_a_letras("$246,555.99") ==
    "DOSCIENTOS CUARENTA Y SEIS MIL QUINIENTOS CINCUENTA Y CINCO PESOS NOVENTA Y NUEVE CENTAVOS, MONEDA NACIONAL", main.services.numero_a_letras("$246,555.99"))
chk("monto: cero centavos", main.services.numero_a_letras("100000").endswith("PESOS CERO CENTAVOS, MONEDA NACIONAL"), main.services.numero_a_letras("100000"))
chk("monto: las letras viejas con «con» pasan al formato nuevo",
    main._monto_letras_respetando("$245,310.50", "DOSCIENTOS CUARENTA Y CINCO MIL TRESCIENTOS DIEZ PESOS CON CINCUENTA CENTAVOS, MONEDA NACIONAL") ==
    "DOSCIENTOS CUARENTA Y CINCO MIL TRESCIENTOS DIEZ PESOS CINCUENTA CENTAVOS, MONEDA NACIONAL")
import inmueble as _inm
_t = _inm.redactar_inmueble({"1_vivienda": "12-B", "2_uso_de_suelo": "HABITACIONAL", "4_lote": "8-B", "5_manzana": "X", "9_calle": "AV. HACIENDA GERANIOS",
                             "11_denominacion_del_inmueble": "FRACCIONAMIENTO HABITACIONAL POPULAR", "13_colonia": "HACIENDA REAL DE TULTEPEC II",
                             "15_municipio": "TULTEPEC", "17_estado": "ESTADO DE MÉXICO"})
chk("inmueble: redacción como la escritura", _t == 'LA VIVIENDA HABITACIONAL MARCADA CON EL NÚMERO Y LETRA DOCE GUION "B", CONSTRUIDA SOBRE EL LOTE OCHO GUION "B", '
    'MANZANA DIEZ ROMANO, UBICADA EN AVENIDA HACIENDA GERANIOS, DEL FRACCIONAMIENTO HABITACIONAL POPULAR DENOMINADO "HACIENDA REAL DE TULTEPEC DOS ROMANO", '
    'Y EN CUANTO POR DERECHO LE CORRESPONDA, EN EL MUNICIPIO DE TULTEPEC, ESTADO DE MÉXICO', _t)
c_ses = cliente()
if True:
    _r = c_ses.post("/api/auth/login", json={"username": f"ana_{SUF}", "password": "Prueba2026!", "mantener": True})
    _hm = {"Authorization": "Bearer " + _r.json()["token"]}
    _p = c_ses.get("/api/auth/ping", headers=_hm).json()
    chk("sesión mantenida: no tiene hora de cierre", _p["activa"] and _p["mantener"] is True, _p)
c_ses2 = cliente()
if True:
    _r = c_ses2.post("/api/auth/login", json={"username": f"ana_{SUF}", "password": "Prueba2026!"})
    _hn = {"Authorization": "Bearer " + _r.json()["token"]}
    _p = c_ses2.get("/api/auth/ping", headers=_hn).json()
    chk("sesión normal: se cierra al terminar el horario", _p["activa"] and _p["mantener"] is False and _p["cierra_en"], _p)
    # Se simula que ya pasó la hora de cierre
    _db = main.SessionLocal()
    _s = _db.query(main.models.Sesion).filter(main.models.Sesion.id == _hn["Authorization"][7:]).first()
    _s.creada_en = _dt.now(_tz.utc) - _td(days=1)
    _db.commit(); _db.close()
    _p = c_ses2.get("/api/auth/ping", headers=_hn).json()
    chk("sesión normal: después del horario se cierra (motivo horario)", _p["activa"] is False and _p["motivo"] == "horario", _p)
    chk("sesión mantenida: sigue abierta", c_ses.get("/api/auth/ping", headers=_hm).json()["activa"] is True)
    _r = c_ses.post("/api/expedientes/redactar-inmueble", headers=_hm, json={"datos": {"1_vivienda": "DEPTO 2", "4_lote": "2", "15_municipio": "METEPEC", "17_estado": "MEXICO"}})
    chk("redactar inmueble: desde el desglose", _r.status_code == 200 and _r.json()["texto"].startswith("EL DEPARTAMENTO MARCADO CON EL NÚMERO DOS, CONSTRUIDO SOBRE EL LOTE DOS"), _r.text[:300])

# --- Mujer u hombre al dar de alta ---
c_gen = cliente()
_tk = c_gen.post("/api/auth/login", json={"username": "admin", "password": os.getenv("ADMIN_PASSWORD", "admin123")}).json()["token"]
_ha2 = {"Authorization": "Bearer " + _tk}
chk("género: se deduce del nombre", c_gen.post("/api/admin/genero-de-nombre", headers=_ha2, json={"nombre": "Laura"}).json()["genero"] == "FEMENINO")
_r = c_gen.post("/api/admin/usuarios", headers=_ha2, data={"username": f"meredit_{SUF}", "password": "Prueba2026!", "rol": "operador", "genero": "FEMENINO"})
chk("género: alta con mujer elegida", _r.status_code == 200, _r.text[:200])
_u = next((x for x in c_gen.get("/api/admin/usuarios", headers=_ha2).json() if x["username"] == f"meredit_{SUF}"), {})
chk("género: la lista lo trae fijo", _u.get("genero") == "FEMENINO" and _u.get("genero_fijo") is True, _u)
_r = c_gen.put(f"/api/admin/usuarios/{_u.get('id')}/genero", headers=_ha2, json={"genero": "MASCULINO"})
chk("género: se puede cambiar", _r.status_code == 200 and _r.json()["genero"] == "MASCULINO", _r.text[:200])
_r = c_gen.post("/api/auth/login", json={"username": f"meredit_{SUF}", "password": "Prueba2026!"})
chk("género: el saludo usa el elegido", _r.json()["user"]["genero"] == "MASCULINO", _r.text[:200])
chk("folio: con minúsculas", main.numero_folio_a_letras("41230") == "cuarenta y un mil doscientos treinta", main.numero_folio_a_letras("41230"))

# --- Editar usuario: nombre completo y mujer/hombre ---
c_gen = cliente()
_ha2 = {"Authorization": "Bearer " + c_gen.post("/api/auth/login", json={"username": "admin", "password": os.getenv("ADMIN_PASSWORD", "admin123")}).json()["token"]}
_r = c_gen.put(f"/api/admin/usuarios/{_u.get('id')}", headers=_ha2, json={"nombre_mostrar": "  Meredit   Ramírez Soto ", "genero": "FEMENINO"})
chk("editar usuario: guarda nombre y género", _r.status_code == 200 and _r.json()["nombre_mostrar"] == "Meredit Ramírez Soto" and _r.json()["genero"] == "FEMENINO", _r.text[:200])
_u2 = next((x for x in c_gen.get("/api/admin/usuarios", headers=_ha2).json() if x["username"] == f"meredit_{SUF}"), {})
chk("editar usuario: la lista lo refleja", _u2.get("nombre_mostrar") == "Meredit Ramírez Soto" and _u2.get("genero") == "FEMENINO", _u2)
chk("editar usuario: nombre muy largo", c_gen.put(f"/api/admin/usuarios/{_u.get('id')}", headers=_ha2, json={"nombre_mostrar": "x" * 61}).status_code == 400)
chk("editar usuario: id inválido", c_gen.put("/api/admin/usuarios/no-existe", headers=_ha2, json={"genero": "FEMENINO"}).status_code == 400)

# --- «Revisados» cuenta para quien cambió el estado ---
from database import SessionLocal as _SL  # noqa: E402
import models as _models  # noqa: E402
c_gen = cliente()
_ha2 = {"Authorization": "Bearer " + c_gen.post("/api/auth/login", json={"username": "admin", "password": os.getenv("ADMIN_PASSWORD", "admin123")}).json()["token"]}
_db = _SL()
_ex = _models.Expediente(usuario_propietario=f"meredit_{SUF}", numero_credito=f"77{SUF[:6]}", estado="GENERADO", datos_extraidos={"nombre_acreditado": "PRUEBA REVISADOS"})
_db.add(_ex); _db.commit(); _exid = str(_ex.id); _db.close()
_lista = lambda: {x["username"]: x for x in c_gen.get("/api/admin/usuarios", headers=_ha2).json()}
_antes_adm = _lista()["admin"]["revisados"]
_r = c_gen.put(f"/api/expedientes/{_exid}/estado", headers=_ha2, json={"estado": "REVISADO"})
chk("revisados: el admin lo marca revisado", _r.status_code == 200, _r.text[:200])
_l = _lista()
chk("revisados: cuenta para quien lo revisó", _l["admin"]["revisados"] == _antes_adm + 1, (_antes_adm, _l["admin"]["revisados"]))
chk("revisados: no cuenta para la dueña", _l[f"meredit_{SUF}"]["revisados"] == 0 and _l[f"meredit_{SUF}"]["en_revisado"] == 1, _l[f"meredit_{SUF}"])
c_gen.put(f"/api/expedientes/{_exid}/estado", headers=_ha2, json={"estado": "ENTREGADO"})
chk("revisados: entregado sigue contando", _lista()["admin"]["revisados"] == _antes_adm + 1)
c_gen.put(f"/api/expedientes/{_exid}/estado", headers=_ha2, json={"estado": "GENERADO"})
chk("revisados: regresado a generado ya no cuenta", _lista()["admin"]["revisados"] == _antes_adm)

# --- Datos complementarios: Excel que llega después (EXP., ESC, VOL., FECHA) ---
import openpyxl as _ox  # noqa: E402
c_cm = cliente()
_hc = {"Authorization": "Bearer " + c_cm.post("/api/auth/login", json={"username": "admin", "password": os.getenv("ADMIN_PASSWORD", "admin123")}).json()["token"]}
_cr = ["16" + str(uuid.uuid4().int)[:8] for _ in range(4)]
_L = "".join(chr(65 + int(ch, 16)) for ch in SUF)  # para que los nombres no se repitan entre corridas
_ids = []
for _i, (_cred, _nom) in enumerate([(_cr[0], f"VÍCTOR ANTONIO AGUILAR ESEIZA {_L}"), (_cr[1], f"LAURA PÉREZ GÓMEZ {_L}"), (_cr[2], f"JUAN RAMÍREZ SOLÍS {_L}")]):
    _d = dict(DATOS, numero_credito=_cred, nombre_acreditado=_nom)
    _r = c_cm.post("/api/expedientes/guardar", headers=_hc, json={"expedientes": [{"ref": f"c{_i}", "datos": _d, "plantilla": "EDOMEX_AP_H_SOLTERO"}]})
    _ids.append(_r.json()["resultados"][0].get("expediente_id"))
c_cm.put(f"/api/expedientes/{_ids[0]}/estado", headers=_hc, json={"estado": "REVISADO"})
_wb = _ox.Workbook(); _ws = _wb.active; _ws.title = "254"
_ws.append(["EXP.", "ESC", "FOLIO ", "VOL.", "FECHA ", "NÚMERO DE CRÉDITO", "NOMBRE DEL ACREDITADO"])
import datetime as _dt  # noqa: E402
_ws.append(["8920-2026", 18681, "52/", "186/", _dt.datetime(2026, 11, 3), int(_cr[0]), f"AGUILAR ESEIZA VICTOR ANTONIO {_L}"])  # coincide
_ws.append(["8921-2026", 18682, "52/", "187/", _dt.datetime(2026, 11, 3), int(_cr[1]), f"GOMEZ PEREZ MARTA {_L}"])  # crédito sí, nombre no
_ws.append(["8922-2026", 18683, "52/", "188/", _dt.datetime(2026, 11, 4), 999000111, f"RAMIREZ SOLIS JUAN {_L}"])  # solo nombre
_ws.append(["8923-2026", 18684, "52/", "189/", _dt.datetime(2026, 11, 4), int(_cr[3]), f"NUEVO ACREDITADO ZETA {_L}"])  # sin expediente
_buf = io.BytesIO(); _wb.save(_buf); _xls = _buf.getvalue()
_r = c_cm.post("/api/complementarios/analizar", headers=_hc, files={"file": ("LISTADO_PRUEBA.xlsx", _xls)})
chk("complementarios: lee el Excel", _r.status_code == 200 and _r.json()["excel"]["total"] == 4 and _r.json()["excel"]["hoja"] == "254", _r.text[:300])
_f = {x["n"]: x for x in _r.json().get("filas", [])}
chk("complementarios: crédito y nombre coinciden -> se actualiza solo en el sistema", _f.get(2, {}).get("cotejo") == "llenado" and _f[2].get("expediente_id") == _ids[0]
    and [x["expediente_id"] for x in _r.json()["automaticos"]["llenados"]] == [_ids[0]], _f.get(2))
_fila0 = next(h for h in c_cm.get("/api/expedientes", headers=_hc).json() if h["id"] == _ids[0])
chk("complementarios: el expediente del sistema ya trae los datos del Excel", _fila0["datos_extraidos"].get("comp_expediente") == "8920-2026", _fila0["datos_extraidos"].get("comp_expediente"))
chk("complementarios: crédito sí, nombre no -> revisar", _f.get(3, {}).get("cotejo") == "revisar_nombre", _f.get(3))
chk("complementarios: solo por nombre", _f.get(4, {}).get("cotejo") == "solo_nombre" and _f[4]["exp"]["id"] == _ids[2], _f.get(4))
chk("complementarios: sin expediente", _f.get(5, {}).get("cotejo") == "no_encontrado", _f.get(5))
chk("complementarios: datos normalizados", _f[2]["escritura"] == "18681" and _f[2]["volumen"] == "186" and _f[2]["fecha"] == "03/11/2026", _f[2])
_xid = _r.json()["excel"]["id"]
_r = c_cm.post(f"/api/complementarios/{_xid}/llenar", headers=_hc, json={"filas": [{"n": 2, "expediente_id": _ids[0]}, {"n": 4, "expediente_id": _ids[2]}], "fecha_termino": "2027-01-15"})
chk("complementarios: llena y regenera", _r.status_code == 200 and len(_r.json()["llenados"]) == 2 and not _r.json()["errores"], _r.text[:300])
_e = c_cm.get(f"/api/expedientes/{_ids[0]}/bitacora", headers=_hc).json()
chk("complementarios: no cambia el estado", _e["estado"] == "REVISADO", _e.get("estado"))
chk("complementarios: queda en el historial", any(ev["tipo"] == "complementarios" for ev in _e["eventos"]))
_w = c_cm.post("/api/expedientes/descargar-zip", headers=_hc, json=[_ids[0]])
_txt = ""
if _w.status_code == 200:
    _z = zipfile.ZipFile(io.BytesIO(_w.content))
    _doc = docx.Document(io.BytesIO(_z.read(_z.namelist()[0])))
    _txt = "\n".join(p.text for p in _doc.paragraphs) + "\n".join(p.text for s_ in _doc.sections for p in s_.header.paragraphs)
chk("complementarios: el Word trae instrumento, volumen, PE, fecha y EXP.",
    "INSTRUMENTO NÚMERO DIECIOCHO MIL SEISCIENTOS OCHENTA Y UNO." in _txt and "VOLUMEN NÚMERO CIENTO OCHENTA Y SEIS." in _txt
    and "PE-8920-2026" in _txt and "a los tres días del mes de noviembre" in _txt and "EXP. 8920-2026" in _txt and "18,681 ESP." in _txt, _txt[:400])
chk("complementarios: fecha de término en «firma ante mí»", "ante mí el día quince del mes de enero del año dos mil veintisiete, mismo" in _txt)
_r = c_cm.post("/api/complementarios/analizar", headers=_hc, files={"file": ("otra_vez.xlsx", _xls)})
chk("complementarios: el mismo Excel se reconoce", _r.json().get("ya_usado") is True and _r.json()["excel"]["llenados"] == 2 and _r.json()["excel"]["pendientes"] == 2, _r.text[:300])
_d = dict(DATOS, numero_credito=_cr[3], nombre_acreditado=f"ZETA NUEVO ACREDITADO {_L}")
_r = c_cm.post("/api/expedientes/guardar", headers=_hc, json={"expedientes": [{"ref": "z", "datos": _d, "plantilla": "EDOMEX_AP_H_SOLTERO"}]})
_res = _r.json()["resultados"][0]
chk("complementarios: al guardar uno pendiente se llena solo", _res.get("complementarios") is True and _res["datos_extraidos"].get("comp_expediente") == "8923-2026", _res.get("datos_extraidos", {}).get("comp_expediente"))
_lx = c_cm.get(f"/api/complementarios/{_xid}", headers=_hc).json()["excel"]
chk("complementarios: el renglón pendiente quedó usado", _lx["llenados"] == 3 and _lx["pendientes"] == 1, _lx)
# Un Word hecho fuera del sistema (sin expediente): se llena con su renglón del Excel
import services as _sv  # noqa: E402
_tmpw = os.path.join("uploads", f"word_fuera_{SUF}.docx")
_sv.generar_word_cancelacion(os.path.join("templates", "EDOMEX_AP_H_SOLTERO.docx"),
                             dict(DATOS, numero_credito="17" + _cr[3][2:], nombre_acreditado=f"ANA FUERA DEL SISTEMA {_L}"), _tmpw)
_wb2 = _ox.Workbook(); _ws2 = _wb2.active; _ws2.title = "254"
_ws2.append(["EXP.", "ESC", "FOLIO ", "VOL.", "FECHA ", "NÚMERO DE CRÉDITO", "NOMBRE DEL ACREDITADO"])
_ws2.append(["8930-2026", 18690, "52/", "190/", _dt.datetime(2026, 11, 5), int("17" + _cr[3][2:]), f"FUERA DEL SISTEMA ANA {_L}"])
_b2 = io.BytesIO(); _wb2.save(_b2)
_x2 = c_cm.post("/api/complementarios/analizar", headers=_hc, files={"file": (f"otro_{SUF}.xlsx", _b2.getvalue())}).json()
_r = c_cm.post(f"/api/complementarios/{_x2['excel']['id']}/words", headers=_hc,
               files=[("files", ("Fuera.docx", open(_tmpw, "rb").read())), ("files", ("raro.docx", b"no es word"))], data={"fecha_termino": "01/12/2026"})
_j = _r.json()
chk("complementarios: Word de fuera se llena", _r.status_code == 200 and _j.get("llenados") == 1 and _j["resultados"][0]["n"] == 2
    and len(_j["resultados"][0]["lugares"]) == 7, _r.text[:400])
chk("complementarios: un archivo que no es Word se reporta", _j["resultados"][1]["estado"] == "error")
chk("complementarios: el renglón queda usado por el Word", _j["excel"]["llenados"] == 1 and _j["excel"]["completo"] is True, _j.get("excel"))
_z = c_cm.get(f"/api/complementarios/zip/{_j['zip']}", headers=_hc)
_tz = ""
if _z.status_code == 200:
    _zz = zipfile.ZipFile(io.BytesIO(_z.content)); _dz = docx.Document(io.BytesIO(_zz.read("Fuera.docx")))
    _tz = "\n".join(p.text for p in _dz.paragraphs)
chk("complementarios: el ZIP trae el Word lleno", "INSTRUMENTO NÚMERO DIECIOCHO MIL SEISCIENTOS NOVENTA." in _tz and "EXP. 8930-2026" in _tz
    and "a los cinco días del mes de noviembre" in _tz and "ante mí el día primero del mes de diciembre del año dos mil veintiséis" in _tz, _tz[:300])

# Word de un expediente que SÍ está en el sistema: además del ZIP, se actualiza su expediente (sin duplicar)
_crs = "18" + str(uuid.uuid4().int)[:8]
_r = c_cm.post("/api/expedientes/guardar", headers=_hc, json={"expedientes": [{"ref": "s", "datos": dict(DATOS, numero_credito=_crs, nombre_acreditado=f"PEDRO EN SISTEMA {_L}"),
                                                                             "plantilla": "EDOMEX_AP_H_SOLTERO"}]})
_ids_s = _r.json()["resultados"][0]["expediente_id"]
_ws3 = _ox.Workbook(); _h3 = _ws3.active; _h3.title = "254"
_h3.append(["EXP.", "ESC", "FOLIO ", "VOL.", "FECHA ", "NÚMERO DE CRÉDITO", "NOMBRE DEL ACREDITADO"])
_h3.append(["8940-2026", 18700, "52/", "191/", _dt.datetime(2026, 11, 6), int(_crs), f"PEDRO OTRO NOMBRE {_L}"])
_b3 = io.BytesIO(); _ws3.save(_b3)
_x3 = c_cm.post("/api/complementarios/analizar", headers=_hc, files={"file": (f"sistema_{SUF}.xlsx", _b3.getvalue())}).json()
chk("complementarios: con el nombre distinto no se actualiza solo", _x3["filas"][0]["cotejo"] == "revisar_nombre" and not _x3["automaticos"]["llenados"], _x3["filas"][0].get("cotejo"))
_wsys = c_cm.post(f"/api/expedientes/{_ids_s}/generar-word", headers=_hc, json={}).content
_r = c_cm.post(f"/api/complementarios/{_x3['excel']['id']}/words", headers=_hc, files=[("files", ("Pedro.docx", _wsys))])
_j = _r.json()
chk("complementarios: el Word de un expediente del sistema también lo actualiza", _j["resultados"][0].get("en_sistema") is True
    and _j["resultados"][0].get("expediente_id") == _ids_s, _r.text[:400])
_fs = next(h for h in c_cm.get("/api/expedientes", headers=_hc).json() if h["id"] == _ids_s)
chk("complementarios: su expediente queda con los datos y con la plantilla actual (no con el Word subido)", _fs["datos_extraidos"].get("comp_expediente") == "8940-2026" and _fs.get("word_subido") is False, _fs["datos_extraidos"].get("comp_expediente"))
chk("complementarios: el Word del sistema trae los datos", "EXP. 8940-2026" in texto_word(c_cm.post(f"/api/expedientes/{_ids_s}/generar-word", headers=_hc, json={}).content))

# --- Convertir a Testimonios ---
_wt = c_cm.post(f"/api/expedientes/{_ids[2]}/generar-word", headers=_hc, json={}).content
_r = c_cm.post("/api/testimonios/convertir", headers=_hc, files=[("files", ("Juan.docx", _wt)), ("files", ("roto.docx", b"x"))])
_j = _r.json()
chk("testimonios: convierte y reconoce el expediente del sistema", _r.status_code == 200 and _j["convertidos"] == 1 and _j["resultados"][0].get("actualizado") is True
    and _j["resultados"][0]["expediente"]["id"] == _ids[2] and _j["resultados"][1]["estado"] == "error", _r.text[:400])
_zt = c_cm.get(f"/api/testimonios/zip/{_j['zip']}", headers=_hc)
with zipfile.ZipFile(io.BytesIO(_zt.content)) as _zz:
    _dt2 = docx.Document(io.BytesIO(_zz.read("Juan_TESTIMONIO.docx")))
chk("testimonios: el ZIP trae el Word con formato de testimonio", _dt2.sections[0].left_margin.twips == 1984 and not any("______" in p.text for p in _dt2.paragraphs))
_r = c_cm.post("/api/testimonios/convertir", headers=_hc, data={"actualizar": "false"}, files=[("files", ("Fuera.docx", open(_tmpw, "rb").read()))])
chk("testimonios: un Word de fuera del sistema solo se convierte", _r.json()["convertidos"] == 1 and not _r.json()["resultados"][0].get("actualizado"), _r.text[:300])

# --- Plantillas: las mejoras del repositorio no se pierden con una copia subida antes ---
_mp = main._marcas_plantilla(os.path.join("templates", "EDOMEX_AP_M_SOLTERA.docx"))
chk("plantillas: traen complementarios, fecha de término y formato folio", _mp == set(main._MARCAS_PLANTILLA), _mp)
_dp = _docx.Document(os.path.join("templates", "EDOMEX_AP_M_SOLTERA.docx"))
chk("plantillas: margen de arriba y encabezado del folio", (_dp.sections[0].top_margin.twips, _dp.sections[0].header_distance.twips) == (2693, 2169))
chk("plantillas: sin guiones escritos a mano", not any("----" in p.text for p in _dp.paragraphs))
chk("fecha: el día 1 es «primero»", services.convertir_fecha_texto("01/05/2020") == "primero de mayo de dos mil veinte"
    and main._fecha_con_letra("1 de mayo de 2020") == "primero de mayo de dos mil veinte"
    and main._fecha_con_letra("uno de mayo de dos mil veinte") == "primero de mayo de dos mil veinte"
    and services.convertir_fecha_texto("21/05/2020") == "veintiuno de mayo de dos mil veinte")

_v = cliente().get("/api/version")
chk("versión del servidor (sin sesión)", _v.status_code == 200 and _v.json().get("version"), _v.text[:200])

_k = c_cm.get("/api/admin/kpis", headers=_hc).json()
_fh = _k.get("por_fecha_hora") or []
chk("kpis: detalle por fecha y hora (para los filtros)", _fh and all({"fecha", "hora", "por_usuario"} <= set(x) for x in _fh)
    and sum(sum(x["por_usuario"].values()) for x in _fh) == _k["resumen"]["expedientes"], str(_fh[:2])[:200])

# --- Subrayados en los PDF (por huella del archivo) ---
_hs = "ab" * 32
_r = c_cm.get(f"/api/subrayados/{_hs}", headers=_hc)
chk("subrayados: un PDF sin subrayados", _r.status_code == 200 and _r.json()["marcas"] == [], _r.text[:200])
_r = c_cm.put(f"/api/subrayados/{_hs}", headers=_hc, json={"marcas": [
    {"id": "a1", "pagina": 2, "color": "verde", "rects": [[10, 20, 100.456, 9]], "texto": "VÍCTOR ANTONIO"},
    {"id": "a2", "pagina": 1, "color": "morado<script>", "rects": [[1, 2, 3, 4]]},
    {"id": "a3", "pagina": 1, "rects": []},
    {"id": "a4", "pagina": 3, "color": "#7C3AED", "rects": [[5, 5, 20, 8]]}]})
_m = c_cm.get(f"/api/subrayados/{_hs}", headers=_hc).json()["marcas"]
chk("subrayados: se guardan y se limpian", _r.status_code == 200 and len(_m) == 3 and _m[0]["color"] == "verde" and _m[0]["rects"][0][2] == 100.46
    and _m[1]["color"] == "amarillo" and _m[2]["color"] == "#7c3aed", _m)
chk("subrayados: huella inválida", c_cm.get("/api/subrayados/../../etc", headers=_hc).status_code in (400, 404))
chk("subrayados: sin sesión no", cliente().get(f"/api/subrayados/{_hs}").status_code == 401)
c_cm.put(f"/api/subrayados/{_hs}", headers=_hc, json={"marcas": []})
chk("subrayados: se pueden quitar todos", c_cm.get(f"/api/subrayados/{_hs}", headers=_hc).json()["marcas"] == [])

# --- Instrumento privado del INFONAVIT (sin notario, número con romanos) y nombres partidos en dos renglones ---
import actos_ifrem as _ai  # noqa: E402
chk("instrumento privado: número con romanos a letra", services.numero_instrumento_en_letra("VII-0610-1998-II")
    == "siete romano guion cero seiscientos diez guion mil novecientos noventa y ocho guion dos romano")
_acto_p = {"texto": "INSTRUMENTO VII-0610-1998-II DE FECHA 6- MARZO-1998 EN LA QUE CONSTA OTORGAMIENTO DE CREDITO Y CONSTITUCION DE GARANTIA "
                    "HIPOTECARIA. ACREEDOR: INFONAVIT DEUDOR: ELIAS GUADALUPE FLORES VEGA IMPORTE DE LA OBLIGACION GARANTIZADA: 130.0528 VSMM,", "clave": "A.C.S."}
_dp = _ai.datos_de_acto(_acto_p, services)
chk("instrumento privado: escritura, fecha y «notario» del INFONAVIT", _dp.get("numero_escritura", "").startswith("siete romano guion")
    and _dp.get("fecha_escritura") == "seis de marzo de mil novecientos noventa y ocho"
    and _dp.get("notario_origen_completo", "").startswith("el Instituto del Fondo Nacional de la Vivienda para los Trabajadores con fundamento en el artículo cuarenta y dos"), _dp)
chk("instrumento privado: al capturarlo a mano también se pasa a letra", main._numero_con_letra("VII-0610-1998-II").endswith("dos romano"))
_rp = os.path.join(main.GENERADOS_DIR, f"prueba_privado_{SUF}.docx")
services.generar_word_cancelacion(os.path.join("templates", "EDOMEX_AP_H_SOLTERO.docx"),
                                  dict(DATOS, numero_escritura=_dp["numero_escritura"], fecha_escritura=_dp["fecha_escritura"],
                                       notario_origen_completo=_dp["notario_origen_completo"]), _rp)
_tp = texto_word(open(_rp, "rb").read())
chk("instrumento privado: el Word dice «Por instrumento privado número …»", "Por instrumento privado número siete romano guion" in _tp
    and "otorgado ante la fe el Instituto del Fondo Nacional" in _tp, _tp[:300])
os.remove(_rp)
_rn = os.path.join(main.GENERADOS_DIR, f"prueba_notario_{SUF}.docx")
services.generar_word_cancelacion(os.path.join("templates", "EDOMEX_AP_H_SOLTERO.docx"), dict(DATOS), _rn)
chk("instrumento con notario: sigue diciendo «Por instrumento número»", "Por instrumento número" in texto_word(open(_rn, "rb").read()))
os.remove(_rn)
chk("constancia: se reconoce aunque el título venga en dos renglones", _ai.parece_constancia_ifrem(
    "FOLIO REAL\nELECTRÓNICO\nINSCRIPCIONES DE PROPIEDAD\nGRAVAMENES, HIPOTECAS, DERECHOS"))
chk("propietarios: nombre partido en dos renglones no se vuelve cónyuge",
    _ai.propietarios_primera_pagina("PROPIETARIO(S)\nNOMBRE\nR.F.C.\nIFE\nPEREZ PEREZ\nJUAN\nDATOS DE IDENTIFICACIÓN") == ["PEREZ PEREZ JUAN"]
    and _ai.propietarios_primera_pagina("PROPIETARIO(S)\nNOMBRE\nGOMEZ RUIZ ANA MARIA\nLOPEZ SOTO PEDRO\nDATOS DE IDENTIFICACIÓN") == ["GOMEZ RUIZ ANA MARIA", "LOPEZ SOTO PEDRO"])
chk("cónyuge: si con la carta se ve que es el resto del nombre, se junta", _ai.acreditado_y_conyuge(["JUAN PEREZ", "PEREZ LOPEZ"], "JUAN PEREZ PEREZ LOPEZ") == ("JUAN PEREZ PEREZ LOPEZ", "")
    and _ai.acreditado_y_conyuge(["JUAN PEREZ PEREZ", "MARIA LOPEZ RUIZ"], "JUAN PEREZ PEREZ") == ("JUAN PEREZ PEREZ", "MARIA LOPEZ RUIZ"))
chk("personas: «ES PRECIO DE» y «CASADO CON» no son nombres", _ai.personas_de_texto("COMPRADOR: ELIAS GUADALUPE FLORES VEGA, ES PRECIO DE: $111,500.00 M.N.") == ["ELIAS GUADALUPE FLORES VEGA"])

# --- Completar con cartas: Word modificado por el personal + carta de instrucción que llega después ---
import docx as _dx  # noqa: E402
import completar as _co  # noqa: E402
_crw = "17" + str(uuid.uuid4().int)[:8]
_nomw = f"ROSA ELENA CAMPOS {_L}"
_sin_carta = {k: v for k, v in DATOS.items() if k not in ("numero_carta", "fecha_expedicion", "fecha_liquidacion")}
_r = c_cm.post("/api/expedientes/guardar", headers=_hc, json={"expedientes": [{"ref": "w1", "datos": dict(_sin_carta, numero_credito=_crw, nombre_acreditado=_nomw),
                                                                             "plantilla": "EDOMEX_AP_H_SOLTERO"}]})
_idw = _r.json()["resultados"][0].get("expediente_id")
_pend = c_cm.get("/api/completar/pendientes", headers=_hc).json()
chk("completar: el expediente sin carta aparece en pendientes", any(x["id"] == _idw and not x["con_carta"] for x in _pend["expedientes"]))
_w = c_cm.post(f"/api/expedientes/{_idw}/generar-word", headers=_hc, json={}).content
chk("completar: el Word del sistema lleva la marca del expediente", _co.marca_de_word(_w) == _idw)
_doc = _dx.Document(io.BytesIO(_w))
_doc.add_paragraph("PÁRRAFO AGREGADO POR EL PERSONAL")
_b = io.BytesIO(); _doc.save(_b)
_r = c_cm.post("/api/completar/words", headers=_hc, files=[("files", ("editado.docx", _b.getvalue()))])
_j = _r.json()
chk("completar: el Word subido actualiza su expediente (por la marca)", _r.status_code == 200 and _j["actualizados"] == 1
    and _j["resultados"][0]["expediente"]["id"] == _idw and _j["resultados"][0]["por"] == "marca", _r.text[:300])
_n_exp = len(c_cm.get("/api/expedientes", headers=_hc).json())
_w2 = c_cm.post(f"/api/expedientes/{_idw}/generar-word", headers=_hc, json={}).content
chk("completar: al descargar se entrega el Word que subieron", "PÁRRAFO AGREGADO POR EL PERSONAL" in texto_word(_w2))
_z = c_cm.post("/api/expedientes/descargar-zip", headers=_hc, json=[_idw])
with zipfile.ZipFile(io.BytesIO(_z.content)) as _zz:
    chk("completar: en el ZIP también va el Word que subieron", "PÁRRAFO AGREGADO POR EL PERSONAL" in texto_word(_zz.read(_zz.namelist()[0])))
_fila = next(h for h in c_cm.get("/api/expedientes", headers=_hc).json() if h["id"] == _idw)
chk("completar: Mi Historial marca «Word subido» y no se duplica", _fila.get("word_subido") is True and len(c_cm.get("/api/expedientes", headers=_hc).json()) == _n_exp)
# Sin marca (p. ej. lo copiaron a otro documento): se reconoce por el nombre
_doc2 = _dx.Document(io.BytesIO(_b.getvalue())); _doc2.core_properties.identifier = ""
_b2w = io.BytesIO(); _doc2.save(_b2w)
_r = c_cm.post("/api/completar/words", headers=_hc, files=[("files", ("sin_marca.docx", _b2w.getvalue()))])
chk("completar: sin la marca se reconoce por el nombre del acreditado", _r.json()["resultados"][0].get("estado") == "actualizado"
    and _r.json()["resultados"][0]["expediente"]["id"] == _idw, _r.text[:300])
# Llega la carta (se simula la lectura del PDF)
_orig = services.extraer_datos_pdf
services.extraer_datos_pdf = lambda ruta, *a, **k: {"_tipo_documento": "carta", "nombre_acreditado": _nomw, "numero_credito": _crw,
                                                    "numero_carta": "0987654321", "fecha_expedicion": "05/11/2026", "fecha_liquidacion": "01/10/2026",
                                                    "entidad_financiera": "INFONAVIT"}
try:
    _r = c_cm.post("/api/completar/cartas", headers=_hc, files=[("files", ("carta.pdf", b"%PDF-1.4 prueba"))])
finally:
    services.extraer_datos_pdf = _orig
_j = _r.json()
chk("completar: la carta completa su expediente (por crédito)", _r.status_code == 200 and _j["completados"] == 1
    and _j["resultados"][0]["expediente"]["id"] == _idw and _j["resultados"][0]["por"] == "credito" and _j["resultados"][0]["word_subido"], _r.text[:400])
_w3 = texto_word(c_cm.post(f"/api/expedientes/{_idw}/generar-word", headers=_hc, json={}).content)
chk("completar: los datos de la carta quedan en el Word de ellos (sin perder su cambio)", "PÁRRAFO AGREGADO POR EL PERSONAL" in _w3
    and "0987654321" in _w3 and "cinco de noviembre de dos mil veintiséis" in _w3.lower(), [l for l in _w3.split("\n") if "INSTITUTO" in l or "0987" in l][:3])
chk("completar: ya no está pendiente de carta", not any(x["id"] == _idw and not x["con_carta"] for x in c_cm.get("/api/completar/pendientes", headers=_hc).json()["expedientes"]))
# Editar los datos en el sistema: se vuelve a usar la plantilla
_dat = c_cm.get("/api/expedientes", headers=_hc).json()
_dat = next(h for h in _dat if h["id"] == _idw)["datos_extraidos"]
_r = c_cm.put(f"/api/expedientes/{_idw}/editar", headers=_hc, json={"datos": dict(_dat, monto_credito="$160,000.00")})
chk("completar: al editar los datos se avisa y se vuelve a la plantilla", _r.json().get("word_subido_quitado") is True
    and "PÁRRAFO AGREGADO POR EL PERSONAL" not in texto_word(c_cm.post(f"/api/expedientes/{_idw}/generar-word", headers=_hc, json={}).content), _r.text[:200])

# --- Segundo Word: formato de testimonio ---
_wf = c_cm.post(f"/api/expedientes/{_ids[1]}/generar-word", headers=_hc, json={"testimonio": True})
_df = docx.Document(io.BytesIO(_wf.content))
_sf = _df.sections[0]
chk("folios: se descarga el Word para folios", _wf.status_code == 200 and "_TESTIMONIO" in _wf.headers.get("content-disposition", ""), _wf.headers.get("content-disposition"))
chk("folios: márgenes y encabezado del formato para folios", _sf.left_margin.twips == 1984 and _sf.right_margin.twips == 1984
    and _sf.top_margin.twips == 2551 and _sf.header_distance.twips == 1417 and "PAGE" in _sf.header._element.xml)
_tf = [p.text for p in _df.paragraphs]
chk("folios: sin firmas ni notas complementarias", not any("______" in x or "notas complementarias" in x for x in _tf)
    and any("SELLO DE AUTORIZAR" in x for x in _tf) and any("Que leí este instrumento" in x for x in _tf))
_tn = [p.text for p in docx.Document(io.BytesIO(c_cm.post(f"/api/expedientes/{_ids[1]}/generar-word", headers=_hc, json={}).content)).paragraphs]
chk("folios: el Word normal sigue con sus firmas", any("______" in x for x in _tn))
_szf = {r.font.size.pt for p in _df.paragraphs for r in p.runs if r.text.strip() and r.font.size}
_szn = {r.font.size.pt for p in docx.Document(io.BytesIO(c_cm.post(f"/api/expedientes/{_ids[1]}/generar-word", headers=_hc, json={"plantilla_actual": True}).content)).paragraphs for r in p.runs if r.text.strip() and r.font.size}
chk("letra: Folios en 9 y Testimonio en 7 (su encabezado en 9)", _szn == {9.0} and _szf == {7.0} and 'w:val="18"' in _sf.header._element.xml, (_szn, _szf))
_z = c_cm.post("/api/expedientes/descargar-zip", headers=_hc, json=[_ids[1]])
with zipfile.ZipFile(io.BytesIO(_z.content)) as _zz:
    _nn = _zz.namelist()
chk("folios: el ZIP trae los dos Word", len(_nn) == 2 and any(n.endswith("_TESTIMONIO.docx") for n in _nn), _nn)
_z = c_cm.post("/api/expedientes/descargar-zip?folios=false", headers=_hc, json=[_ids[1]])
with zipfile.ZipFile(io.BytesIO(_z.content)) as _zz:
    chk("folios: el ZIP sin folios solo trae el normal", len(_zz.namelist()) == 1)

# --- Actualizar a la plantilla actual (los que se generaron con una versión anterior) ---
from database import SessionLocal as _SL  # noqa: E402
import models as _mo  # noqa: E402
_idv = _ids[1]
c_cm.put(f"/api/expedientes/{_idv}/estado", headers=_hc, json={"estado": "REVISADO"})
_s = _SL(); _e = _s.query(_mo.Expediente).filter(_mo.Expediente.id == uuid.UUID(_idv)).first()
_e.datos_extraidos = {**(_e.datos_extraidos or {}), "_plantilla_version": "version_vieja"}
from sqlalchemy.orm.attributes import flag_modified as _fm  # noqa: E402
_fm(_e, "datos_extraidos"); _s.commit(); _s.close()
_fila = next(h for h in c_cm.get("/api/expedientes", headers=_hc).json() if h["id"] == _idv)
chk("plantilla vieja: se marca «Plantilla actualizada»", _fila["plantilla_cambio"] is True)
_r = c_cm.post("/api/expedientes/actualizar-plantilla", headers=_hc, json={"ids": [_idv, _ids_s]})
_j = _r.json()
chk("actualizar plantilla: se regenera con la actual, sin cambiar su estado", _r.status_code == 200 and len(_j["actualizados"]) == 1
    and _j["actualizados"][0]["plantilla_cambio"] is False and _j["actualizados"][0]["estado"] == "REVISADO", _r.text[:300])
chk("actualizar plantilla: el que tiene Word subido no se toca", any(o["id"] == _ids_s for o in _j["omitidos"]), _j["omitidos"])

# --- «Volver a la plantilla»: el expediente deja de usar el Word subido ---
_wv = c_cm.post(f"/api/expedientes/{_ids[2]}/generar-word", headers=_hc, json={}).content
_dv = docx.Document(io.BytesIO(_wv)); _dv.add_paragraph("CAMBIO A MANO"); _bv = io.BytesIO(); _dv.save(_bv)
c_cm.post("/api/completar/words", headers=_hc, files=[("files", ("a_mano.docx", _bv.getvalue()))])
chk("volver a la plantilla: antes descarga el Word subido", "CAMBIO A MANO" in texto_word(c_cm.post(f"/api/expedientes/{_ids[2]}/generar-word", headers=_hc, json={}).content))
_r = c_cm.post(f"/api/expedientes/{_ids[2]}/usar-plantilla", headers=_hc)
chk("volver a la plantilla: deja de usar el Word subido", _r.status_code == 200 and _r.json()["expediente"]["word_subido"] is False
    and "CAMBIO A MANO" not in texto_word(c_cm.post(f"/api/expedientes/{_ids[2]}/generar-word", headers=_hc, json={}).content), _r.text[:200])

# --- Inmueble: sin «SIN DENOMINACIÓN / SIN MUNICIPIO…» y sin datos repetidos ---
import inmueble as _inm  # noqa: E402
_ti = _inm.redactar_inmueble({"1_vivienda": "CASA 12-B", "4_lote": "8", "5_manzana": "X", "10_no_exterior": "S/N", "9_calle": "AVENIDA GERANIOS",
                              "11_denominacion_del_inmueble": "SIN DENOMINACIÓN", "13_colonia": "HACIENDA REAL", "15_municipio": "SIN MUNICIPIO", "17_estado": "MÉXICO"})
chk("inmueble: no escribe «SIN DENOMINACIÓN», «SIN MUNICIPIO» ni «S/N»", "SIN " not in _ti and "S/N" not in _ti and "MUNICIPIO" not in _ti and "HACIENDA REAL" in _ti, _ti)
_ti = _inm.redactar_inmueble({"1_vivienda": "12", "4_lote": "8", "5_manzana": "15", "9_calle": "CALLE ROBLES MZ. 15 LOTE 8", "13_colonia": "LAS FLORES", "15_municipio": "TECAMAC"})
chk("inmueble: la manzana y el lote repetidos en la calle salen una sola vez", _ti.count("MANZANA") == 1 and _ti.count("LOTE") == 1 and "CALLE ROBLES," in _ti, _ti)
_ti = _inm.redactar_inmueble({"1_vivienda": "DEPARTAMENTO 2", "11_denominacion_del_inmueble": "FRACCIONAMIENTO LAS AMÉRICAS", "13_colonia": "LAS AMÉRICAS", "15_municipio": "ECATEPEC"})
chk("inmueble: denominación y colonia iguales no se repiten", _ti.count("AMÉRICAS") == 1, _ti)
_den = "LA VIVIENDA DE INTERES SOCIAL NUMERO 003 NUCLEO 16 MANZANA B EDIFICIO 52 DEL MODULO HABITACIONAL JOSE MARIA MORELOS Y PAVON"
_ti = _inm.redactar_inmueble({"1_vivienda": "003", "2_uso_de_suelo": "HABITACIONAL", "5_manzana": "B", "9_calle": "NO CONSTA", "11_denominacion_del_inmueble": _den})
chk("inmueble: denominación con la descripción completa (vivienda y manzana una sola vez)",
    _ti == 'LA VIVIENDA HABITACIONAL DE INTERÉS SOCIAL MARCADA CON EL NÚMERO TRES, MANZANA "B", NÚCLEO DIECISÉIS, EDIFICIO CINCUENTA Y DOS, DEL MÓDULO HABITACIONAL JOSE MARIA MORELOS Y PAVON, Y EN CUANTO POR DERECHO LE CORRESPONDA', _ti)
_ti = _inm.redactar_inmueble({"11_denominacion_del_inmueble": _den, "15_municipio": "ECATEPEC"})
chk("inmueble: si no viene «Vivienda», el número se toma de la denominación", _ti.startswith("LA VIVIENDA DE INTERÉS SOCIAL MARCADA CON EL NÚMERO TRES, NÚCLEO DIECISÉIS, MANZANA"), _ti)
# --- Hoja de criterios: interior, romanos, «y en cuanto por derecho le corresponda» y huecos del Word ---
_ti = _inm.redactar_inmueble({"1_vivienda": "DEPARTAMENTO 202", "3_no_interior": "202", "4_lote": "5", "15_municipio": "TECAMAC", "17_estado": "MEXICO"})
chk("hoja: el interior igual al número de la vivienda no se escribe", "INTERIOR" not in _ti, _ti)
_ti = _inm.redactar_inmueble({"1_vivienda": "12", "3_no_interior": "B", "15_municipio": "TECAMAC"})
chk("hoja: un interior distinto sí se escribe", 'INTERIOR "B"' in _ti, _ti)
_ti = _inm.redactar_inmueble({"1_vivienda": "3", "5_manzana": '"II"', "12_seccion": "IV", "13_colonia": 'HACIENDA REAL "II"', "15_municipio": "TULTEPEC"})
chk("hoja: romanos entre comillas tal cual y sin comillas a la letra",
    'MANZANA "II"' in _ti and "SECCIÓN CUATRO ROMANO" in _ti and 'HACIENDA REAL "II"' in _ti and '""' not in _ti, _ti)
chk("hoja: «Y EN CUANTO POR DERECHO LE CORRESPONDA» antes del municipio", ', Y EN CUANTO POR DERECHO LE CORRESPONDA, EN EL MUNICIPIO DE TULTEPEC' in _ti, _ti)
_ti = _inm.redactar_inmueble({"1_vivienda": "3", "4_lote": "8"})
chk("hoja: sin municipio ni estado, la frase va al final", _ti.endswith(", Y EN CUANTO POR DERECHO LE CORRESPONDA"), _ti)
chk("hoja: al hacer el Word se agrega a textos de antes y se quita el cajón", services.convertir_inmueble_a_letras(
    "LA CASA 4, Y SU CORRESPONDIENTE CAJÓN DE ESTACIONAMIENTO, DE LA COLONIA \"LAS LOMAS II\", EN EL MUNICIPIO DE TECAMAC, ESTADO DE MÉXICO")
    == 'LA CASA cuatro, DE LA COLONIA "LAS LOMAS DOS ROMANO", Y EN CUANTO POR DERECHO LE CORRESPONDA, EN EL MUNICIPIO DE TECAMAC, ESTADO DE MÉXICO')
chk("hoja: la frase no se repite", services.convertir_inmueble_a_letras(_ti).count("CORRESPONDA") == 1)
from docx import Document as _DocH  # noqa: E402
_dh = _DocH()
_dh.add_paragraph("otorgó un crédito hasta por  veces el salario mínimo mensual vigente en ese entonces en el Distrito Federal, equivalente a esa fecha a la cantidad de $150,000.00 M.N. (CIENTO CINCUENTA MIL PESOS), con los intereses y demás accesorios legales ahí precisados.")
_ph = _dh.add_paragraph("un crédito hasta por ")
_ph.add_run("cuarenta y cinco punto dos mil noventa y cinco").bold = True
_ph.add_run(" veces el salario mínimo mensual vigente en ese entonces en el Distrito Federal, equivalente a esa fecha a la cantidad de , con los intereses y demás accesorios legales ahí precisados.")
_dh.add_paragraph("Por instrumento número , de fecha diez de mayo de dos mil uno, otorgado ante la fe del Licenciado X")
_dh.add_paragraph("Por instrumento número seis mil, de fecha , otorgado ante la fe del Licenciado X")
services.quitar_huecos(_dh)
_th = [p.text for p in _dh.paragraphs]
chk("hoja: sin veces salario -> «hasta por la cantidad de $…»", _th[0] == "otorgó un crédito hasta por la cantidad de $150,000.00 M.N. (CIENTO CINCUENTA MIL PESOS), con los intereses y demás accesorios legales ahí precisados.", _th[0])
chk("hoja: sin pesos -> «… veces el salario … Distrito Federal, con los intereses»", _th[1] == "un crédito hasta por cuarenta y cinco punto dos mil noventa y cinco veces el salario mínimo mensual vigente en ese entonces en el Distrito Federal, con los intereses y demás accesorios legales ahí precisados."
    and _dh.paragraphs[1].runs[1].bold, _th[1])
chk("hoja: sin número de escritura no queda «número ,»", _th[2] == "Por instrumento de fecha diez de mayo de dos mil uno, otorgado ante la fe del Licenciado X", _th[2])
chk("hoja: sin fecha de escritura no queda «de fecha ,»", _th[3] == "Por instrumento número seis mil, otorgado ante la fe del Licenciado X", _th[3])
# Actualizar Word a lo más reciente (expedientes de antes de los criterios)
import models as _mdh  # noqa: E402
from sqlalchemy.orm.attributes import flag_modified as _fmh  # noqa: E402
_dbh = main.SessionLocal()
_eh = _dbh.get(_mdh.Expediente, uuid.UUID(_ids[0]))
_eh.datos_extraidos = {k: v for k, v in (_eh.datos_extraidos or {}).items() if k != "_criterios"}
_eh.datos_extraidos["datos_inmueble"] = 'LA CASA CUATRO, DE LA COLONIA "LAS LOMAS II", EN EL MUNICIPIO DE TECAMAC, ESTADO DE MÉXICO'
_fmh(_eh, "datos_extraidos")
_dbh.commit(); _dbh.close()
_fh = next((x for x in c_cm.get("/api/expedientes", headers=_hc).json() if str(x.get("id")) == _ids[0]), {})
chk("actualizar Word: el de antes sale como pendiente de actualizar", _fh.get("criterios_viejos") is True, _fh)
chk("actualizar Word: solo el administrador", cliente().post("/api/expedientes/actualizar-word", json={"ids": [_ids[0]]}).status_code in (401, 403))
_r = c_cm.post("/api/expedientes/actualizar-word", headers=_hc, json={"ids": [_ids[0], _ids[1]]})
_ra = {str(f["id"]): f for f in _r.json().get("actualizados", [])} if _r.status_code == 200 else {}
chk("actualizar Word: los actualiza", _r.status_code == 200 and _ids[0] in _ra and _ids[1] in _ra and not _ra[_ids[0]].get("criterios_viejos"), _r.text[:300])
_dbh = main.SessionLocal()
_eh = _dbh.get(_mdh.Expediente, uuid.UUID(_ids[0]))
chk("actualizar Word: el texto del inmueble ya trae los criterios", (_eh.datos_extraidos or {}).get("datos_inmueble") ==
    'LA CASA CUATRO, DE LA COLONIA "LAS LOMAS DOS ROMANO", Y EN CUANTO POR DERECHO LE CORRESPONDA, EN EL MUNICIPIO DE TECAMAC, ESTADO DE MÉXICO', (_eh.datos_extraidos or {}).get("datos_inmueble"))
chk("actualizar Word: no cambia el estado", (_eh.estado or "").upper() == "REVISADO", _eh.estado)
_dbh.close()
chk("actualizar Word: el Word nuevo ya dice la frase", "Y EN CUANTO POR DERECHO LE CORRESPONDA" in texto_word(c_cm.post(f"/api/expedientes/{_ids[0]}/generar-word", headers=_hc, json={}).content))
chk("inmueble: al leer la constancia, «Sin denominación» queda vacío", main._valor_inmueble("Sin denominación") == "" and main._valor_inmueble("SIN MUNICIPIO") == ""
    and main._valor_inmueble("SINALOA") == "SINALOA")

# --- Revisión: revisores con operadores asignados, observaciones y avisos al dueño ---
_rv, _opr = f"rev_{SUF}x", f"opr_{SUF}x"
c_cm.post("/api/admin/usuarios", headers=_hc, data={"username": _rv, "password": "Prueba2026!", "rol": "revisor"})
c_cm.post("/api/admin/usuarios", headers=_hc, data={"username": _opr, "password": "Prueba2026!", "rol": "operador"})
c_rv, c_op = cliente(), cliente()
chk("revisión: el revisor no entra por el acceso general", c_rv.post("/api/auth/login", json={"username": _rv, "password": "Prueba2026!", "portal": "general"}).status_code == 403)
chk("revisión: un operador no entra por el acceso de revisores", c_op.post("/api/auth/login", json={"username": _opr, "password": "Prueba2026!", "portal": "revisor"}).status_code == 403)
_hr = {"Authorization": "Bearer " + c_rv.post("/api/auth/login", json={"username": _rv, "password": "Prueba2026!", "portal": "revisor"}).json()["token"]}
_ho = {"Authorization": "Bearer " + c_op.post("/api/auth/login", json={"username": _opr, "password": "Prueba2026!"}).json()["token"]}
_r = c_op.post("/api/expedientes/guardar", headers=_ho, json={"expedientes": [{"ref": "r1", "plantilla": "EDOMEX_AP_H_CASADO",
        "datos": dict(DATOS, numero_credito="19" + str(uuid.uuid4().int)[:8], nombre_acreditado=f"REVISADO PRUEBA {_L}", numero_escritura="", fecha_escritura="")}]})
_idr = _r.json()["resultados"][0]["expediente_id"]
chk("revisión: sin operadores asignados la bandeja está vacía", c_rv.get("/api/revision/bandeja", headers=_hr).json().get("sin_asignar") is True)
chk("revisión: un operador no entra a la bandeja", c_op.get("/api/revision/bandeja", headers=_ho).status_code == 403)
chk("revisión: el administrador no tiene bandeja de revisión", c_cm.get("/api/revision/bandeja", headers=_hc).status_code == 403)
_r = c_cm.put("/api/revision/admin/asignaciones", headers=_hc, json={"revisor": _rv, "operadores": [_opr]})
chk("revisión: el admin asigna operadores al revisor", _r.status_code == 200 and _r.json()["operadores"] == [_opr], _r.text[:200])
_b = c_rv.get("/api/revision/bandeja", headers=_hr).json()["expedientes"]
_fb = next((x for x in _b if x["id"] == _idr), None)
chk("revisión: el revisor ve los expedientes de su operador, con alertas", _fb is not None and _fb["revision"] == "pendiente"
    and any("escritura" in a.lower() for a in _fb["alertas"]) and any("cónyuge" in a.lower() for a in _fb["alertas"]), _fb)
chk("revisión: el revisor no puede editar el expediente", c_rv.put(f"/api/expedientes/{_idr}/editar", headers=_hr, json={"datos": {"monto_credito": "$1.00"}}).status_code == 404)
chk("revisión: el revisor sí ve el Word", c_rv.get(f"/api/revision/{_idr}/word", headers=_hr).status_code == 200)
c_rv.put(f"/api/revision/{_idr}/marcas-word", headers=_hr, json={"marcas": [{"id": "m1", "texto": "diez de septiembre", "n": 0, "color": "rosa"}]})
_o = c_rv.post(f"/api/revision/{_idr}/observaciones", headers=_hr, json={"campo": "Fecha de escritura", "texto": "Falta el número de escritura.",
       "documento": "word", "marca": {"id": "m1", "texto": "diez de septiembre", "color": "rosa"}}).json()["observacion"]
chk("revisión: el dueño no ve las observaciones antes de que se envíen", c_op.get(f"/api/revision/{_idr}", headers=_ho).json()["observaciones"] == [])
_r = c_rv.post(f"/api/revision/{_idr}/decision", headers=_hr, json={"decision": "observaciones"})
_o2 = c_rv.post(f"/api/revision/{_idr}/observaciones", headers=_hr, json={"campo": "Monto", "texto": "Observación equivocada"}).json()
_o2 = _o2.get("observacion", _o2)
_r2 = c_rv.put(f"/api/revision/observaciones/{_o2['id']}", headers=_hr, json={"texto": "Observación corregida"})
chk("revisión: el revisor edita una observación", _r2.status_code == 200 and _r2.json()["observacion"]["texto"] == "Observación corregida", _r2.text[:200])
chk("revisión: el dueño no edita observaciones", c_op.put(f"/api/revision/observaciones/{_o2['id']}", headers=_ho, json={"texto": "x"}).status_code == 404)
_r2 = c_rv.delete(f"/api/revision/observaciones/{_o2['id']}", headers=_hr)
chk("revisión: el revisor elimina una observación", _r2.status_code == 200 and _o2["id"] not in {x["id"] for x in c_rv.get(f"/api/revision/{_idr}", headers=_hr).json()["observaciones"]}, _r2.text[:200])
chk("revisión: enviar con observaciones", _r.status_code == 200 and _r.json()["estado"] == "con_observaciones", _r.text[:200])
_ns = c_op.get("/api/notificaciones", headers=_ho).json()
_ns = _ns.get("notificaciones", _ns) if isinstance(_ns, dict) else _ns
chk("revisión: al dueño le llega el aviso", any(n.get("tipo") == "revision" and (n.get("datos") or {}).get("expediente_id") == _idr for n in _ns), str(_ns)[:300])
_fh = next(h for h in c_op.get("/api/expedientes", headers=_ho).json() if h["id"] == _idr)
chk("revisión: Mi Historial del dueño muestra «con observaciones»", (_fh.get("revision") or {}).get("estado") == "con_observaciones" and _fh["revision"]["pendientes"] == 1, _fh.get("revision"))
chk("revisión: no se regresa con observaciones pendientes", c_op.post(f"/api/revision/{_idr}/regresar", headers=_ho).status_code == 400)
_at = c_op.post(f"/api/revision/observaciones/{_o['id']}/atender", headers=_ho, json={"respuesta": "Ya la puse"})
chk("revisión: al atender la última observación regresa solo al revisor", _at.json().get("regresado") is True, _at.text[:200])
_r = c_op.post(f"/api/revision/{_idr}/regresar", headers=_ho)
chk("revisión: el dueño atiende y lo regresa como «corregido»", _r.status_code == 200 and _r.json()["estado"] == "corregido", _r.text[:200])
_ns = c_rv.get("/api/notificaciones", headers=_hr).json()
_ns = _ns.get("notificaciones", _ns) if isinstance(_ns, dict) else _ns
chk("revisión: al revisor le llega que ya se corrigió", any((n.get("datos") or {}).get("accion") == "corregido" for n in _ns))
_r = c_rv.post(f"/api/revision/{_idr}/decision", headers=_hr, json={"decision": "aprobar"})
_d = c_op.get(f"/api/revision/{_idr}", headers=_ho).json()
chk("revisión: aprobar cierra las observaciones", _r.json()["estado"] == "aprobado" and all(o["estado"] == "cerrada" for o in _d["observaciones"])
    and _d["marcas_word"][0]["texto"] == "diez de septiembre", _d)
_dat = _fh["datos_extraidos"]
c_op.put(f"/api/expedientes/{_idr}/editar", headers=_ho, json={"datos": dict(_dat, monto_credito="$160,000.00")})
chk("revisión: si editan uno aprobado, vuelve a pendiente", c_op.get(f"/api/revision/{_idr}", headers=_ho).json()["estado"] == "pendiente")
_mr = c_op.get("/api/revision/mis-revisiones", headers=_ho).json()["eventos"]
_acc = [e["accion"] for e in _mr if e["expediente_id"] == _idr]
chk("mis revisiones: el dueño ve quién y qué hizo", {"observaciones", "atendida", "corregido", "aprobado"} <= set(_acc)
    and any(e["actor_nombre"] and e["accion"] == "aprobado" for e in _mr), _acc)
chk("mis revisiones: un revisor no ve las de otros dueños", c_rv.get("/api/revision/mis-revisiones", headers=_hr).json()["eventos"] == [])
_ns = c_rv.get("/api/notificaciones", headers=_hr).json()
_ns = _ns.get("notificaciones", _ns) if isinstance(_ns, dict) else _ns
chk("revisión: al revisor le llegó el aviso de que le asignaron un operador", any((n.get("datos") or {}).get("accion") == "asignado" for n in _ns), str(_ns)[:300])
_r = c_op.post("/api/expedientes/guardar", headers=_ho, json={"expedientes": [{"ref": "nv", "plantilla": "CDMX_AP_H_SOLTERO", "datos": {"numero_credito": "1577000111", "nombre_acreditado": "NUEVO PARA REVISAR"}}]})
_r = c_op.post("/api/expedientes/guardar", headers=_ho, json={"expedientes": [{"ref": "nv2", "plantilla": "CDMX_AP_H_SOLTERO", "datos": {"numero_credito": "1577000112", "nombre_acreditado": "OTRO PARA REVISAR"}}]})
_ns = c_rv.get("/api/notificaciones", headers=_hr).json()
_ns = _ns.get("notificaciones", _ns) if isinstance(_ns, dict) else _ns
_nv = [n for n in _ns if (n.get("datos") or {}).get("accion") == "nuevos"]
chk("revisión: le llega un aviso de expedientes nuevos (y se juntan)", len(_nv) == 1 and len(_nv[0]["datos"]["ids"]) >= 2, str(_nv)[:300])
# Asignarle todo el sistema
_r = c_cm.put("/api/revision/admin/asignaciones", headers=_hc, json={"revisor": _rv, "todos": True})
chk("revisión: el admin le asigna todos los expedientes", _r.status_code == 200 and _r.json()["todos"] is True, _r.text[:200])
_cfg = next(x for x in c_cm.get("/api/revision/admin/config", headers=_hc).json()["revisores"] if x["usuario"] == _rv)
chk("revisión: la configuración dice «todos»", _cfg["todos"] is True)
_r = c_cm.post("/api/expedientes/guardar", headers=_hc, json={"expedientes": [{"ref": "adm", "plantilla": "CDMX_AP_H_SOLTERO", "datos": {"numero_credito": "1577000999", "nombre_acreditado": "DEL ADMIN"}}]})
_ida = _r.json()["resultados"][0]["expediente_id"]
chk("revisión: con «todos» ve también los de otros usuarios", _ida in {x["id"] for x in c_rv.get("/api/revision/bandeja", headers=_hr).json()["expedientes"]})
c_cm.put("/api/revision/admin/asignaciones", headers=_hc, json={"revisor": _rv, "operadores": [_opr]})
chk("revisión: al quitar «todos» ya no los ve", _ida not in {x["id"] for x in c_rv.get("/api/revision/bandeja", headers=_hr).json()["expedientes"]})
# --- Fases ---
_r = c_cm.post("/api/fases", headers=_hc, json={"nombre": "Fase 1", "descripcion": "Primer lote"})
chk("fases: el admin crea una fase", _r.status_code == 200 and _r.json()["nombre"] == "Fase 1", _r.text[:200])
_f1 = _r.json()["id"]
chk("fases: no se repite el nombre", c_cm.post("/api/fases", headers=_hc, json={"nombre": "fase 1"}).status_code == 400)
chk("fases: un operador no crea fases", c_op.post("/api/fases", headers=_ho, json={"nombre": "X"}).status_code == 403)
chk("fases: el operador ve la lista para elegir", [f["nombre"] for f in c_op.get("/api/fases", headers=_ho).json()["fases"]] == ["Fase 1"])
_r = c_op.post("/api/expedientes/guardar", headers={**_ho, "X-Fase": _f1}, json={"expedientes": [{"ref": "fz", "plantilla": "CDMX_AP_H_SOLTERO", "datos": {"numero_credito": "1588000111", "nombre_acreditado": "CON FASE"}}]})
_idf = _r.json()["resultados"][0]["expediente_id"]
_fx = c_cm.get(f"/api/fases/{_f1}/expedientes", headers=_hc).json()
chk("fases: al generar con la fase elegida queda en ella", [x["id"] for x in _fx["expedientes"]] == [_idf], str(_fx)[:200])
_hfx = next(x for x in c_op.get("/api/expedientes", headers=_ho).json() if x["id"] == _idf)
chk("fases: Mi Historial dice la fase", _hfx.get("fase_id") == _f1)
_r = c_op.post("/api/expedientes/guardar", headers={**_ho, "X-Fase": "no-existe"}, json={"expedientes": [{"ref": "fz2", "plantilla": "CDMX_AP_H_SOLTERO", "datos": {"numero_credito": "1588000112", "nombre_acreditado": "FASE INVALIDA"}}]})
_idf2 = _r.json()["resultados"][0]["expediente_id"]
chk("fases: una fase que no existe se ignora", _idf2 in {x["id"] for x in c_cm.get("/api/fases/sin/expedientes", headers=_hc).json()["expedientes"]})
_r = c_cm.post("/api/fases", headers=_hc, json={"nombre": "Fase 2"}); _f2 = _r.json()["id"]
_r = c_cm.post("/api/fases/asignar", headers=_hc, json={"ids": [_idf, _idf2], "fase_id": _f2})
chk("fases: el admin mueve expedientes a otra fase", _r.status_code == 200 and _r.json()["actualizados"] == 2)
_lf = {f["id"]: f for f in c_cm.get("/api/fases", headers=_hc).json()["fases"]}
chk("fases: cada expediente en una sola fase", _lf[_f1]["expedientes"] == 0 and _lf[_f2]["expedientes"] == 2, _lf)
chk("fases: el revisor ve las fases", c_rv.get(f"/api/fases/{_f2}/expedientes", headers=_hr).status_code == 200)
chk("fases: el revisor no mueve", c_rv.post("/api/fases/asignar", headers=_hr, json={"ids": [_idf], "fase_id": _f1}).status_code == 403)
chk("fases: un operador no ve el apartado", c_op.get(f"/api/fases/{_f2}/expedientes", headers=_ho).status_code == 403)
_r = c_cm.put(f"/api/fases/{_f2}", headers=_hc, json={"nombre": "Fase 2 · diciembre"})
chk("fases: el admin edita la fase", _r.status_code == 200 and _r.json()["nombre"] == "Fase 2 · diciembre")
_r = c_cm.delete(f"/api/fases/{_f2}", headers=_hc)
chk("fases: eliminar la fase no borra expedientes", _r.status_code == 200 and _r.json()["sin_fase"] == 2
    and {_idf, _idf2} <= {x["id"] for x in c_cm.get("/api/fases/sin/expedientes", headers=_hc).json()["expedientes"]})
_hv = c_rv.get("/api/revision/historial", headers=_hr).json()["expedientes"]
_fv = next((x for x in _hv if x["id"] == _idr), None)
chk("revisión: el historial del revisor tiene lo que ya revisó", _fv is not None and _fv["observaciones_enviadas"] == 1 and _fv["revisado_en"], str(_hv)[:300])
chk("revisión: un operador no tiene historial de revisor", c_op.get("/api/revision/historial", headers=_ho).status_code == 403)

# --- Cotejo del Word contra los PDF guardados (carta y constancia) ---
import documentos as _docs  # noqa: E402
import services as _srv  # noqa: E402
import cotejo as _cot  # noqa: E402
_alm = {}
_orig = (_docs.configurado, _docs._subir, _docs._bajar, _docs._borrar, _srv.extraer_datos_pdf)
_LECT = {
    b"%PDF-1.4 carta": {"_tipo_documento": "carta", "numero_carta": "0587654321", "fecha_expedicion": "once de agosto de dos mil veintiséis",
        "numero_credito": "1588776655", "nombre_acreditado": "CARLOS ALBERTO SOTO VEGA", "monto_credito": "NO_ENCONTRADO",
        "fecha_liquidacion": "quince de marzo de dos mil veinticinco", "folio_real": "NO_ENCONTRADO", "numero_escritura": "NO_ENCONTRADO",
        "fecha_escritura": "NO_ENCONTRADO", "notario_origen_completo": "NO_ENCONTRADO", "datos_inmueble": "NO_ENCONTRADO", "tiene_conyuge": "No",
        "entidad_financiera": "INFONAVIT", "estado_civil": "SOLTERO", "genero": "MASCULINO", "texto_raw": "Carta de Instrucción"},
    b"%PDF-1.4 constancia": {"_tipo_documento": "constancia", "numero_carta": "NO_ENCONTRADO", "numero_credito": "1588776655",
        "nombre_acreditado": "NO_ENCONTRADO", "monto_credito": "$198,640.00", "fecha_liquidacion": "NO_ENCONTRADO", "fecha_expedicion": "NO_ENCONTRADO",
        "folio_real": "cincuenta y dos mil ochocientos diecisiete", "numero_escritura": "ocho mil ciento veinticuatro", "fecha_escritura": "NO_ENCONTRADO",
        "notario_origen_completo": "del Licenciado Roberto Diaz Mendoza, Notario Público número veinticuatro del Estado de México",
        "datos_inmueble": "EL INMUEBLE CASA, CONSTRUIDO SOBRE EL LOTE catorce, DE LA MANZANA tres", "oficina_registral": "Toluca",
        "tiene_conyuge": "No", "entidad_financiera": "INFONAVIT", "estado_civil": "SOLTERO", "texto_raw": "FOLIO REAL ELECTRÓNICO"},
}
_leidos = []
def _extraer_falso(ruta):
    with open(ruta, "rb") as f:
        k = f.read()
    _leidos.append(k)
    return dict(_LECT[k])
_docs.configurado = lambda: True
_docs._subir = lambda k, c: _alm.__setitem__(k, c)
_docs._bajar = lambda k: _alm[k]
_docs._borrar = lambda k: _alm.pop(k, None)
_srv.extraer_datos_pdf = _extraer_falso
try:
    _dpdf, _a, _s = main.leer_grupo([dict(v) for v in _LECT.values()], ["carta.pdf", "constancia.pdf"], "1588776655")
    _r = c_op.post("/api/expedientes/guardar", headers=_ho, json={"expedientes": [{"ref": "cot", "plantilla": "CDMX_AP_H_SOLTERO", "datos": _dpdf}]})
    _idc = _r.json()["resultados"][0]["expediente_id"]
    _leidos.clear()
    from database import SessionLocal as _SLc  # noqa: E402
    _db = _SLc()
    import models as _mc  # noqa: E402
    _ec = _db.get(_mc.Expediente, uuid.UUID(_idc))
    _docs.guardar_pdf(_db, _ec, "carta", "carta.pdf", b"%PDF-1.4 carta", _opr)
    _docs.guardar_pdf(_db, _ec, "constancia", "constancia.pdf", b"%PDF-1.4 constancia", _opr)
    _db.close()
    chk("cotejo: al abrir todavía no hay cotejo", c_rv.get(f"/api/revision/{_idc}", headers=_hr).json().get("alertas_pdf") is None)
    _c = c_rv.get(f"/api/revision/{_idc}/cotejo", headers=_hr).json()
    chk("cotejo: el Word coincide con los PDF", _c["estado"] == "listo" and _c["diferencias"] == [] and "Número de carta" in _c["revisados"], str(_c)[:400])
    chk("cotejo: ya se guarda (no se vuelve a leer)", c_rv.get(f"/api/revision/{_idc}", headers=_hr).json().get("alertas_pdf") == [])
    _leidos.clear()
    c_op.put(f"/api/expedientes/{_idc}/editar", headers=_ho, json={"datos": {"numero_carta": '"0587654312" (cero cinco ocho siete seis cinco cuatro tres uno dos)'}})
    _c = c_rv.get(f"/api/revision/{_idc}/cotejo", headers=_hr).json()
    chk("cotejo: detecta el número de carta distinto", [d["campo"] for d in _c["diferencias"]] == ["numero_carta"]
        and _c["diferencias"][0]["pdf"] == "0587654321" and _c["diferencias"][0]["word"] == "0587654312", str(_c.get("diferencias"))[:300])
    chk("cotejo: el PDF no se vuelve a leer (se guardó lo leído)", _leidos == [], len(_leidos))
    _fb = next(x for x in c_rv.get("/api/revision/bandeja", headers=_hr).json()["expedientes"] if x["id"] == _idc)
    chk("cotejo: la alerta sale en la bandeja", "No coincide con la carta: Número de carta" in _fb["alertas"], _fb["alertas"])
    chk("cotejo: el dueño también lo ve", c_op.get(f"/api/revision/{_idc}/cotejo", headers=_ho).json().get("estado") == "listo")
    _w = _cot.comparar({}, {"numero_carta": "0587654321", "numero_escritura": "ocho mil ciento veinticuatro"}, "carta 0587654321, escritura 8124")
    chk("cotejo: con un Word subido busca el dato dentro del Word", _w["diferencias"] == [], _w)
finally:
    _docs.configurado, _docs._subir, _docs._bajar, _docs._borrar, _srv.extraer_datos_pdf = _orig
_r = c_cm.put("/api/revision/admin/reglas", headers=_hc, json={"escritura": False})
_fb = next(x for x in c_rv.get("/api/revision/bandeja", headers=_hr).json()["expedientes"] if x["id"] == _idr)
chk("revisión: el admin apaga una alerta", not any("escritura" in a.lower() for a in _fb["alertas"]), _fb["alertas"])
c_cm.put("/api/revision/admin/reglas", headers=_hc, json={"escritura": True})

print()
if FALLAS:
    print(f"HAY {len(FALLAS)} FALLA(S): {', '.join(FALLAS)}")
    sys.exit(1)
print("TODO OK")
