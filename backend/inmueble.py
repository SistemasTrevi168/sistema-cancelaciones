"""
Redacción notarial de los datos del inmueble a partir del desglose de la constancia (los 19 puntos).

Ejemplo (desglose -> texto):
  Vivienda 12-B, Uso de suelo HABITACIONAL, Lote 8-B, Manzana X, Calle AVENIDA HACIENDA GERANIOS,
  Denominación FRACCIONAMIENTO HABITACIONAL POPULAR, Colonia HACIENDA REAL DE TULTEPEC II,
  Municipio TULTEPEC, Estado ESTADO DE MÉXICO
  ->
  LA VIVIENDA HABITACIONAL MARCADA CON EL NÚMERO Y LETRA DOCE GUION "B", CONSTRUIDA SOBRE EL LOTE OCHO GUION "B",
  MANZANA DIEZ ROMANO, UBICADA EN AVENIDA HACIENDA GERANIOS, DEL FRACCIONAMIENTO HABITACIONAL POPULAR DENOMINADO
  "HACIENDA REAL DE TULTEPEC DOS ROMANO", Y EN CUANTO POR DERECHO LE CORRESPONDA, EN EL MUNICIPIO DE TULTEPEC, ESTADO DE MÉXICO

Lo que no viene en la constancia simplemente no se escribe, tampoco lo que dice que no existe («SIN DENOMINACIÓN»,
«SIN MUNICIPIO», «S/N», «NO APLICA»…). Si un dato viene repetido en otro lugar (la manzana también dentro de la calle,
la colonia igual a la denominación…), sale una sola vez. El texto se puede corregir a mano en pantalla.

Criterios de la hoja: el interior igual al número de la vivienda no se escribe; los romanos sin comillas van a la letra
(«II» -> «DOS ROMANO») y entre comillas («"II"») tal cual; y siempre «Y EN CUANTO POR DERECHO LE CORRESPONDA» antes
del municipio.
"""
import re
from typing import Dict, Optional

import services

_ROMANO = re.compile(r"^M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$")
# Tipo de inmueble que puede venir al inicio del dato «Vivienda»: (palabra, femenino)
_TIPOS = [("DEPARTAMENTO", False), ("CASA", True), ("VIVIENDA", True), ("LOCAL", False), ("DÚPLEX", False), ("DUPLEX", False),
          ("TRIPLEX", False), ("CUADRUPLEX", False), ("TERRENO", False), ("PREDIO", False), ("LOTE", False)]
_VIAS = ("CALLE", "AVENIDA", "PRIVADA", "CERRADA", "BOULEVARD", "BULEVAR", "ANDADOR", "CIRCUITO", "PROLONGACIÓN", "PROLONGACION",
         "CALZADA", "RETORNO", "PASEO", "CAMINO", "CARRETERA", "CALLEJÓN", "CALLEJON", "EJE", "VIADUCTO", "PERIFÉRICO", "PERIFERICO",
         "GLORIETA", "PLAZA", "AUTOPISTA", "BOSQUES", "CORREDOR")
_DESARROLLOS = ("FRACCIONAMIENTO", "CONJUNTO", "UNIDAD", "DESARROLLO", "RESIDENCIAL", "COLONIA", "BARRIO", "PUEBLO", "BARRIO",
                "LOCALIDAD", "EJIDO", "RANCHERÍA", "RANCHERIA", "VILLA", "CONDOMINIO")
_SIN_DATO = {"", "NO CONSTA", "NO_ENCONTRADO", "N/A", "NA", "-", "--", "---", "NINGUNO", "NINGUNA", "SIN DATO", "NULL", "NONE", "S/N"}
# Lo que la constancia pone cuando el dato NO existe: «SIN DENOMINACIÓN», «SIN MUNICIPIO», «S/N», «NO APLICA»… no se escribe
_NO_EXISTE = re.compile(
    r"^(?:SIN\b.*|S\s*/\s*[A-Z]{1,3}\.?|N\s*/\s*[AD]|ND|SD|NO\s+(?:APLICA|CONSTA|EXISTE|TIENE|ESPECIFICAD[OA]|DEFINID[OA]|DISPONIBLE|"
    r"REGISTRAD[OA]|INDICAD[OA]|INDICA|SE\s+INDICA|ASIGNAD[OA])\b.*|SE\s+DESCONOCE|DESCONOCID[OA]|NINGUN[OA]|0+)$")


def sin_dato(v) -> bool:
    """¿El dato está vacío o dice que no existe? («», «SIN DENOMINACIÓN», «SIN MUNICIPIO», «S/N», «NO APLICA»…)"""
    t = " ".join(str(v or "").split()).strip(" :,;.-\"“”").upper()
    return t in _SIN_DATO or bool(_NO_EXISTE.match(t))


def _limpio(v) -> str:
    t = " ".join(str(v or "").split()).strip(" :,;-")
    t = t.rstrip(".") if not re.search(r"\b[A-Z]\.$", t) else t
    # «FRACCIONAMIENTO SIN DENOMINACIÓN»: se quita lo que dice que no hay dato
    t = re.sub(r"\s*\bSIN\s+(?:DENOMINACI[OÓ]N|NOMBRE|N[UÚ]MERO|DATOS?)\b\.?", "", t, flags=re.I).strip(" :,;-")
    if sin_dato(t):
        return ""
    return services.expandir_abreviaturas(t).upper()


def _norm(v) -> str:
    return re.sub(r"[^0-9A-ZÑ]", "", services.expandir_abreviaturas(str(v or "")).upper()
                  .replace("Á", "A").replace("É", "E").replace("Í", "I").replace("Ó", "O").replace("Ú", "U"))


# Datos que a veces vienen repetidos dentro de otro (p. ej. «CALLE ROBLES MANZANA 5» con Manzana: 5)
_REPETIBLES = [("4_lote", r"LOTE"), ("5_manzana", r"MANZANA"), ("6_supermanzana", r"SUPERMANZANA"), ("7_etapa", r"ETAPA"),
               ("12_seccion", r"SECCI[OÓ]N"), ("14_sector", r"SECTOR"), ("3_no_interior", r"(?:N[UÚ]MERO\s+)?INTERIOR"),
               ("8_condominio", r"CONDOMINIO")]
_CON_TEXTO = ["1_vivienda", "9_calle", "11_denominacion_del_inmueble", "13_colonia", "14_sector", "8_condominio", "18_observaciones"]


def quitar_repetidos(puntos: Dict[str, str]) -> Dict[str, str]:
    """
    Si un dato (lote, manzana, etapa…) ya tiene su lugar y además viene escrito dentro de otro (calle, colonia,
    denominación…), se quita de ahí para que en el texto salga una sola vez. Lo mismo si la denominación y la colonia
    dicen lo mismo.
    """
    p = {k: _limpio(v) for k, v in (puntos or {}).items()}
    for clave, palabra in _REPETIBLES:
        valor = p.get(clave) or ""
        if not valor:
            continue
        for otro in _CON_TEXTO:
            if otro == clave or not p.get(otro):
                continue
            nuevo = re.sub(rf"[,;]?\s*\b{palabra}\s*(?:N[UÚ]MERO\s+|NO\.?\s*|#\s*)?{re.escape(valor)}(?![0-9A-Z])", "", p[otro]).strip(" ,;-")
            if nuevo != p[otro]:
                p[otro] = re.sub(r"\s{2,}", " ", nuevo)
    den, col = p.get("11_denominacion_del_inmueble") or "", p.get("13_colonia") or ""
    if den and col:
        nd, nc = _norm(den), _norm(col)
        if nd == nc or (nc and nd.endswith(nc) and len(nd) > len(nc)):
            # «FRACCIONAMIENTO LAS FLORES» y «LAS FLORES»: la denominación queda solo con el tipo («FRACCIONAMIENTO»)
            resto = den[: len(den) - len(col)].strip(" ,-") if den.upper().endswith(col.upper()) else ""
            p["11_denominacion_del_inmueble"] = "" if nd == nc else resto
        elif nd and nc.startswith(nd):
            # La colonia ya trae la denominación completa («FRACCIONAMIENTO HABITACIONAL LAS FLORES»)
            p["11_denominacion_del_inmueble"] = ""
    for k in ("9_calle", "13_colonia"):
        if p.get(k) and p.get("15_municipio") and _norm(p[k]) == _norm(p["15_municipio"]) and k == "9_calle":
            p[k] = ""  # una calle que solo repite el municipio no es calle
    return p


def _palabras(n: int) -> str:
    return " ".join(str(services.numero_a_palabras_generico(n)).upper().split())


def numero_con_letra(valor: str, permitir_romano: bool = True) -> (str, bool):
    """
    '12-B' -> ('DOCE GUION "B"', True)    '2' -> ('DOS', False)    'X' -> ('DIEZ ROMANO', False)
    '12B' -> ('DOCE "B"', True)           'A' -> ('"A"', True)     '8-1' -> ('OCHO GUION UNO', False)
    Devuelve el texto y si lleva letra (para escribir «NÚMERO Y LETRA»).
    """
    v = _limpio(valor)
    v = re.sub(r"^(?:N[UÚ]MERO|N[UÚ]M\.?|NO\.?|#)\s*", "", v)
    if not v:
        return "", False
    if re.fullmatch(r'["“][^"“”]+["”]', v):
        return '"' + v[1:-1].strip() + '"', False  # entre comillas («"II"»): tal cual
    if permitir_romano and re.fullmatch(r"[IVXL]{1,6}", v) and _ROMANO.match(v):
        n = services.romano_a_entero(v)
        if n:
            return f"{_palabras(n)} ROMANO", False
    partes = []
    letra = False
    for i, trozo in enumerate(re.split(r"\s*([\-/])\s*|\s+", v)):
        if trozo is None or trozo == "":
            continue
        if trozo == "-":
            partes.append("GUION"); continue
        if trozo == "/":
            partes.append("DIAGONAL"); continue
        # «12B» -> 12 y B
        for pieza in re.findall(r"\d+|[A-ZÁÉÍÓÚÑ]+|[^\dA-ZÁÉÍÓÚÑ]+", trozo):
            if pieza.isdigit():
                partes.append(_palabras(int(pieza)))
            elif re.fullmatch(r"[A-ZÑ]{1,2}", pieza):
                partes.append(f'"{pieza}"'); letra = True
            else:
                partes.append(pieza)
    return " ".join(partes), letra


def _tipo_y_numero(vivienda: str):
    """'DEPARTAMENTO 2' -> ('DEPARTAMENTO', False, '2');  '12-B' -> ('VIVIENDA', True, '12-B')."""
    v = _limpio(vivienda)
    for palabra, fem in _TIPOS:
        m = re.match(rf"^(?:{palabra})\b\s*(.*)$", v)
        if m:
            return palabra, fem, m.group(1).strip()
    return "VIVIENDA", True, v


def _entre_comillas(nombre: str) -> str:
    n = nombre.strip()
    if re.fullmatch(r'["“][^"“”]*["”]', n):
        n = n[1:-1].strip()
    elif re.search(r'["“”]', n):
        return n.replace("“", '"').replace("”", '"')  # ya trae comillas dentro («HACIENDA REAL "II"»): tal cual
    return f'"{n}"' if n else ""


def _nucleo(valor: str) -> str:
    """Lo que identifica al número: «DEPARTAMENTO 202» -> «202», «12-B» -> «12B»."""
    v = _limpio(valor)
    v = re.sub(r"^\D*?(?=\d)", "", v) if re.search(r"\d", v) else re.sub(r"^(?:N[UÚ]MERO|NO\.?|#)\s*", "", v)
    return _norm(v)


def _estado(valor: str) -> str:
    e = _limpio(valor).replace("MEXICO", "MÉXICO")
    if e in ("MÉXICO", "EDO. DE MÉXICO", "EDO DE MÉXICO", "EDOMEX"):
        return "ESTADO DE MÉXICO"
    if e in ("DISTRITO FEDERAL", "D.F.", "DF", "CDMX", "CIUDAD DE MÉXICO"):
        return "CIUDAD DE MÉXICO"
    return e


_ACENTOS = {"INTERES": "INTERÉS", "NUCLEO": "NÚCLEO", "MODULO": "MÓDULO", "NUMERO": "NÚMERO", "SECCION": "SECCIÓN",
            "UNICO": "ÚNICO", "PUBLICO": "PÚBLICO", "MEXICO": "MÉXICO"}
_TIPO_EN_DENOMINACION = re.compile(r"^(?:(?:LA|EL)\s+)?(VIVIENDA|CASA|DEPARTAMENTO|LOCAL|D[UÚ]PLEX|TRIPLEX|CUADRUPLEX|TERRENO|PREDIO)\b\s*(.*)$")
_PARTES_DENOMINACION = r"N[UÚ]CLEO|EDIFICIO|TORRE|BLOQUE|M[OÓ]DULO|ENTRADA|NIVEL|PISO|LOTE|MANZANA|SUPERMANZANA|ETAPA|SECCI[OÓ]N|SECTOR|INTERIOR|ANDADOR|PRIVADA|CONDOMINIO"


def _con_acentos(t: str) -> str:
    return re.sub(r"[A-ZÁÉÍÓÚÑ]+", lambda m: _ACENTOS.get(m.group(0), m.group(0)), t)


def _descripcion_en_denominacion(denominacion: str) -> Optional[Dict[str, object]]:
    """
    Algunas constancias traen en «Denominación» la descripción completa del inmueble:
      «LA VIVIENDA DE INTERES SOCIAL NUMERO 003 NUCLEO 16 MANZANA B EDIFICIO 52 DEL MODULO HABITACIONAL JOSE MARIA MORELOS Y PAVON»
    Se separa en: tipo (VIVIENDA), descripción (DE INTERÉS SOCIAL), número (003) y lo demás, ya con letra:
      ['NÚCLEO DIECISÉIS', 'MANZANA "B"', 'EDIFICIO CINCUENTA Y DOS', 'DEL MÓDULO HABITACIONAL JOSÉ MARÍA MORELOS Y PAVÓN']
    """
    m = _TIPO_EN_DENOMINACION.match(denominacion or "")
    if not m:
        return None
    tipo, resto = m.group(1), m.group(2).strip()
    descripcion = ""
    d = re.match(r"^(DE\s+INTER[EÉ]S\s+SOCIAL|DE\s+TIPO\s+[A-ZÁÉÍÓÚÑ]+|TIPO\s+[A-ZÁÉÍÓÚÑ]+|POPULAR|RESIDENCIAL|HABITACIONAL|UNIFAMILIAR|MULTIFAMILIAR)\b\s*(.*)$", resto)
    if d:
        descripcion, resto = d.group(1), d.group(2)
    numero = ""
    n = re.match(r"^(?:MARCAD[AO]\s+CON\s+EL\s+)?(?:N[UÚ]MERO|NO\.?|NUM\.?|#)\s*([0-9]+[A-Z]?(?:-[0-9A-Z]+)?)\b\s*(.*)$", resto)
    if n:
        numero, resto = n.group(1), n.group(2)
    trozos = []
    # «DEL MÓDULO HABITACIONAL …», «DE LA UNIDAD …»: lo que sigue es el nombre del desarrollo
    cola = re.search(r"\b(DEL|DE\s+LA|DE\s+LOS|DE\s+LAS|EN\s+EL|EN\s+LA)\s+.+$", resto)
    cuerpo = resto[:cola.start()].strip() if cola else resto
    for m2 in re.finditer(rf"\b({_PARTES_DENOMINACION})\s+([0-9A-Z\-]{{1,8}})\b", cuerpo):
        trozos.append(f"{m2.group(1)} {numero_con_letra(m2.group(2))[0]}")
    sobrante = re.sub(rf"\b({_PARTES_DENOMINACION})\s+([0-9A-Z\-]{{1,8}})\b", "", cuerpo).strip(" ,;-")
    if sobrante:
        trozos.append(sobrante)
    if cola:
        trozos.append(cola.group(0).strip())
    return {"tipo": tipo, "descripcion": _con_acentos(descripcion), "numero": numero, "trozos": [_con_acentos(t) for t in trozos]}


def redactar_inmueble(puntos: Dict[str, str]) -> str:
    """Texto notarial del inmueble con los puntos que sí vienen. Vacío si no hay datos."""
    puntos = quitar_repetidos(puntos)
    g = lambda k: _limpio(puntos.get(k))
    if not any(g(k) for k in puntos):
        return ""
    # ¿La denominación trae la descripción completa del inmueble? (tipo, número, núcleo, edificio, módulo…)
    desc = _descripcion_en_denominacion(g("11_denominacion_del_inmueble"))
    vivienda = g("1_vivienda")
    if desc:
        if not vivienda and (desc["numero"] or desc["tipo"]):
            vivienda = f"{desc['tipo']} {desc['numero']}".strip()
        elif desc["tipo"] and vivienda and not _TIPO_EN_DENOMINACION.match(vivienda):
            vivienda = f"{desc['tipo']} {vivienda}"  # «003» -> «VIVIENDA 003»
    tipo, femenino, numero = _tipo_y_numero(vivienda)
    articulo = "LA" if femenino else "EL"
    o_a = "A" if femenino else "O"
    uso = g("2_uso_de_suelo")
    if desc and desc["descripcion"]:
        uso = f"{uso} {desc['descripcion']}".strip() if desc["descripcion"] not in uso else uso
    partes = []

    if vivienda:
        num, letra = numero_con_letra(numero, permitir_romano=False)
        inicio = f"{articulo} {tipo}" + (f" {uso}" if uso else "")
        if num and re.search(r"\d|\"", num + numero):
            inicio += f" MARCAD{o_a} CON EL NÚMERO{' Y LETRA' if letra else ''} {num}"
        elif numero:
            inicio += f" {numero}"
        partes.append(inicio)
    else:
        femenino, o_a = False, "O"
        partes.append("EL INMUEBLE" + (f" DE USO {uso}" if uso else ""))

    # El interior igual al número de la vivienda no se escribe
    if g("3_no_interior") and not (numero and _nucleo(g("3_no_interior")) == _nucleo(numero)):
        partes.append(f"INTERIOR {numero_con_letra(g('3_no_interior'), False)[0]}")
    sector = g("14_sector")
    if sector:
        m = re.match(r"^(EDIFICIO|TORRE|BLOQUE|M[OÓ]DULO)\s+(.+)$", sector)
        if m:
            partes.append(f"DEL {m.group(1)} {_valor_letra(m.group(2))}")
        else:
            partes.append(f"SECTOR {_valor_letra(sector)}")
    if g("4_lote"):
        lote = f"CONSTRUID{o_a} SOBRE EL LOTE {numero_con_letra(g('4_lote'))[0]}"
        if not vivienda and len(partes) == 1:
            partes[0] += " " + lote  # «EL INMUEBLE CONSTRUIDO SOBRE EL LOTE …»
        else:
            partes.append(lote)
    if g("5_manzana"):
        partes.append(f"MANZANA {numero_con_letra(g('5_manzana'))[0]}")
    if g("6_supermanzana"):
        partes.append(f"SUPERMANZANA {numero_con_letra(g('6_supermanzana'))[0]}")
    if g("7_etapa"):
        partes.append(f"ETAPA {numero_con_letra(g('7_etapa'))[0]}")
    if g("12_seccion"):
        partes.append(f"SECCIÓN {numero_con_letra(g('12_seccion'))[0]}")
    if g("8_condominio"):
        c = g("8_condominio")
        partes.append(f"DEL CONDOMINIO {_valor_letra(c) if re.fullmatch(r'[\dA-Z\-]{1,6}', c) else _entre_comillas(c)}")

    calle = g("9_calle")
    if calle:
        via = calle if calle.split(" ")[0] in _VIAS else f"CALLE {calle}"
        texto = f"UBICAD{o_a} EN {via}"
        if g("10_no_exterior"):
            num, letra = numero_con_letra(g("10_no_exterior"), False)
            texto += f" NÚMERO{' Y LETRA' if letra else ''} {num}"
        partes.append(texto)
    elif g("10_no_exterior"):
        num, letra = numero_con_letra(g("10_no_exterior"), False)
        partes.append(f"NÚMERO{' Y LETRA' if letra else ''} EXTERIOR {num}")

    denominacion = g("11_denominacion_del_inmueble")
    colonia = g("13_colonia")
    if desc:
        # Lo demás de la descripción (núcleo, edificio, módulo…), sin repetir lo que ya se escribió
        ya = {_norm(x) for x in partes}
        partes.extend(t for t in desc["trozos"] if _norm(t) not in ya and not any(_norm(t) in y for y in ya))
        denominacion = ""
    condominio_regimen = bool(re.search(r"R[EÉ]GIMEN|PROPIEDAD\s+EN\s+CONDOMINIO", denominacion))
    if condominio_regimen:
        partes.append(f"SUJET{o_a} AL RÉGIMEN DE PROPIEDAD EN CONDOMINIO")
        denominacion = ""
    if denominacion and colonia:
        partes.append(f"DEL {denominacion} DENOMINADO {_entre_comillas(colonia)}")
    elif colonia:
        primera = colonia.split(" ")[0]
        if primera in _DESARROLLOS:
            # «FRACCIONAMIENTO LAS FLORES» -> DEL FRACCIONAMIENTO DENOMINADO "LAS FLORES"
            resto = colonia[len(primera):].strip()
            art = "DE LA" if primera in ("COLONIA", "UNIDAD", "LOCALIDAD", "RANCHERÍA", "RANCHERIA", "VILLA") else "DEL"
            partes.append(f"{art} {primera} {_entre_comillas(resto)}" if primera == "COLONIA" else f"{art} {primera} DENOMINAD{'A' if art == 'DE LA' else 'O'} {_entre_comillas(resto)}")
        else:
            partes.append(f"DE LA COLONIA {_entre_comillas(colonia)}")
    elif denominacion:
        partes.append(f"DEL {denominacion}")

    estado = _estado(g("17_estado"))
    municipio = g("15_municipio")
    if municipio:
        cdmx = estado == "CIUDAD DE MÉXICO"
        lugar = f"EN LA ALCALDÍA {municipio}" if cdmx else f"EN EL MUNICIPIO DE {municipio}"
        partes.append(lugar + (f", {estado}" if estado else ""))
    elif estado:
        partes.append(f"EN EL {estado}" if estado.startswith("ESTADO") else f"EN {estado}")

    # Cada parte una sola vez (si dos datos acabaron diciendo lo mismo)
    vistas, unicas = set(), []
    for parte in partes:
        if parte and _norm(parte) not in vistas:
            vistas.add(_norm(parte))
            unicas.append(parte)
    texto = re.sub(r"\s{2,}", " ", ", ".join(unicas)).strip()
    # Romanos sin comillas a la letra y «Y EN CUANTO POR DERECHO LE CORRESPONDA» antes del municipio
    return services.asegurar_corresponda(services.romanos_a_letra(texto))


def _valor_letra(valor: str) -> str:
    """'J' -> '"J"';  '3' -> 'TRES';  'NORTE' -> 'NORTE'."""
    v = _limpio(valor)
    if re.fullmatch(r"[\d\-A-Z/]{1,6}", v) and (re.search(r"\d", v) or len(v) <= 2):
        return numero_con_letra(v, permitir_romano=False)[0]
    return v
