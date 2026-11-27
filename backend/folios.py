"""
Segundo Word de cada expediente: el formato de TESTIMONIO (en el sistema el Word normal se llama «Folios»).

Se arma a partir del Word ya terminado (el de la plantilla o el que subió el personal), con los cambios que hace
la macro de la notaría (tomados del ejemplo 19155 GARCIA SERRATO ISMAEL):
  · Márgenes: superior 4.5 cm, izquierdo y derecho 3.5 cm (inferior igual); encabezado a 2.5 cm.
  · Letra: todo el texto en Arial 7 (el Word de Folios va en 9); el encabezado (número de página y escritura) en Arial 9.
  · Encabezado: número de página arriba a la derecha y, dos renglones abajo, el número de escritura («… ESP.»),
    en Arial 9. Sin pie de página (el número de página ya va arriba) y el mismo encabezado en todas las hojas.
  · Guiones: el tabulador inicial con guiones va a 1.25 cm y el final a 14.5 cm (para el ancho nuevo). Los títulos
    (A N T E C E D E N T E S, C L Á U S U L A S…) llevan guiones hasta 6.25 cm en lugar de ir centrados.
  · Se quita lo que no va en el testimonio: las firmas, la nota de «notas complementarias» y los renglones vacíos
    que hay entre el punto «VI.- Que leí este instrumento…» y «…FIRMA.- EL SELLO DE AUTORIZAR».
  · Los párrafos que en la plantilla quedaron partidos en dos renglones (datos de registro y «ES PRIMER
    TESTIMONIO…») se juntan en uno.
  · Datos de registro: si el libro, la partida y la fecha de registro quedaron en blanco, se quita esa parte
    («…Oficina Registral de X, actualmente en el Folio Real Electrónico número …»).
"""
import copy
import re

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

MARGEN_SUPERIOR = 2551   # twips (4.5 cm)
MARGEN_LADOS = 1984      # 3.5 cm
MARGEN_INFERIOR = 1701   # 3 cm
ENCABEZADO = 1417        # 2.5 cm
PIE = 567
TAB_INICIO = 709         # guiones del inicio del párrafo
TAB_FINAL = 8220         # guiones del final del renglón
TAB_TITULO = 3543        # guiones antes de los títulos
TAMANO_ENCABEZADO = 18   # medios puntos (9 pt)


def _sin_texto(texto: str) -> bool:
    return not re.sub(r"[\s_\-–—…]+", "", texto or "")


def _texto_runs(par) -> str:
    return "".join(r.text for r in par.runs)


def _ajustar_tabs(par):
    ppr = par._p.pPr
    if ppr is None:
        return
    tabs = ppr.find(qn("w:tabs"))
    if tabs is None:
        return
    titulo = False
    for t in tabs.findall(qn("w:tab")):
        val, pos = t.get(qn("w:val")), int(t.get(qn("w:pos")) or 0)
        if val == "right" and pos > TAB_FINAL - 200:
            t.set(qn("w:pos"), str(TAB_FINAL))
        elif val == "left" and t.get(qn("w:leader")) == "hyphen":
            if pos < 1500:
                t.set(qn("w:pos"), str(TAB_INICIO))
            elif pos >= 3000:
                t.set(qn("w:pos"), str(TAB_TITULO))
                titulo = True
    if titulo:
        jc = ppr.find(qn("w:jc"))
        if jc is not None and jc.get(qn("w:val")) == "center":
            ppr.remove(jc)


def _quitar_firmas(doc) -> int:
    """Quita lo que hay entre «VI.- Que leí este instrumento…» y «…EL SELLO DE AUTORIZAR» (firmas, notas, vacíos)."""
    ps = doc.paragraphs
    fin = next((i for i, p in enumerate(ps) if "SELLO DE AUTORIZAR" in p.text), None)
    if fin is None:
        return 0
    ini = None
    for i in range(fin - 1, -1, -1):
        if re.search(r"Que\s+le[ií]\s+este\s+instrumento", ps[i].text):
            ini = i
            break
    if ini is None:
        return 0
    quitados = 0
    for p in ps[ini + 1:fin]:
        if p._p.find(".//" + qn("w:sectPr")) is not None:
            continue  # nunca se quita un salto de sección
        p._p.getparent().remove(p._p)
        quitados += 1
    return quitados


_PALABRAS_REGISTRO = [r"en\s+el\s+libro\s+primero", r"en\s+el\s+libro\s+segundo", r"secci[oó]n\s+primera",
                      r"volumen\s+n[uú]mero", r"y\s+bajo\s+la\s+partida\s+n[uú]mero", r"el\s+d[ií]a"]


def _juntar_continuacion(doc, marcador: str):
    """
    En las plantillas algunos párrafos quedaron partidos en varios renglones (donde va un dato que se llena a mano).
    Junta los que siguen al que tiene el marcador y no empiezan con tabulador, hasta el que termina en tabulador.
    """
    ps = doc.paragraphs
    i = next((k for k, p in enumerate(ps) if marcador in p.text), None)
    if i is None:
        return None
    par = ps[i]
    # Renglones que siguen y no empiezan con tabulador: son continuación del mismo párrafo
    k = i + 1
    while k < len(ps) and not _texto_runs(par).rstrip(" ").endswith("\t") and ps[k].text and not ps[k].text.startswith("\t") \
            and ps[k]._p.find(".//" + qn("w:sectPr")) is None:
        sig = ps[k]
        for r in list(sig._p):
            if r.tag != qn("w:pPr"):
                par._p.append(r)
        sig._p.getparent().remove(sig._p)
        ps = doc.paragraphs
    return par


def _datos_de_registro(doc) -> bool:
    """Junta los renglones partidos de «DATOS DE REGISTRO» y quita el libro/partida/fecha si quedaron en blanco."""
    par = _juntar_continuacion(doc, "DATOS DE REGISTRO")
    if par is None:
        return False
    texto = _texto_runs(par)
    m = re.search(r",\s*en\s+el\s+libro\s+primero.*?el\s+d[ií]a[^,]*(?=,\s*actualmente)", texto, re.S | re.I)
    if not m:
        return False
    resto = m.group(0)
    for w in _PALABRAS_REGISTRO:
        resto = re.sub(w, "", resto, flags=re.I)
    if not re.fullmatch(r"[\s_,\.…]*", resto):
        return False  # ya tiene los datos: se deja como está
    from complementarios import _reemplazar_en_parrafo
    _reemplazar_en_parrafo(par, m.start(), m.end(), "")
    return True


def _run(texto=None, campo=None, tamano=TAMANO_ENCABEZADO):
    """Run en Arial (texto o parte de un campo)."""
    r = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    fuentes = OxmlElement("w:rFonts")
    for a in ("w:ascii", "w:hAnsi", "w:cs"):
        fuentes.set(qn(a), "Arial")
    rpr.append(fuentes)
    for etiqueta in ("w:sz", "w:szCs"):
        e = OxmlElement(etiqueta)
        e.set(qn("w:val"), str(tamano))
        rpr.append(e)
    r.append(rpr)
    if campo == "begin" or campo == "separate" or campo == "end":
        f = OxmlElement("w:fldChar")
        f.set(qn("w:fldCharType"), campo)
        r.append(f)
    elif campo == "instr":
        t = OxmlElement("w:instrText")
        t.set(qn("xml:space"), "preserve")
        t.text = " PAGE   \\* MERGEFORMAT "
        r.append(t)
    elif texto is not None:
        t = OxmlElement("w:t")
        t.set(qn("xml:space"), "preserve")
        t.text = texto
        r.append(t)
    return r


def _parrafo_encabezado(modelo, runs):
    p = OxmlElement("w:p")
    ppr = OxmlElement("w:pPr")
    if modelo is not None and modelo.pPr is not None and modelo.pPr.find(qn("w:pStyle")) is not None:
        ppr.append(copy.deepcopy(modelo.pPr.find(qn("w:pStyle"))))
    jc = OxmlElement("w:jc")
    jc.set(qn("w:val"), "right")
    ppr.append(jc)
    p.append(ppr)
    for r in runs:
        p.append(r)
    return p


def _encabezado(doc):
    """Número de página arriba a la derecha y, dos renglones abajo, el número de escritura («… ESP.»)."""
    s = doc.sections[0]
    hdr = s.header
    hdr.is_linked_to_previous = False
    el = hdr._element
    lineas = [p.text.strip() for p in hdr.paragraphs if p.text.strip()]
    modelo = hdr.paragraphs[0]._p if hdr.paragraphs else None
    for hijo in list(el):
        el.remove(hijo)
    el.append(_parrafo_encabezado(modelo, [_run(campo="begin"), _run(campo="instr"), _run(campo="separate"), _run("1"), _run(campo="end")]))
    el.append(_parrafo_encabezado(modelo, []))
    el.append(_parrafo_encabezado(modelo, []))
    for linea in lineas or [""]:
        el.append(_parrafo_encabezado(modelo, [_run(linea)] if linea else []))


def _seccion(doc):
    for s in doc.sections:
        sp = s._sectPr
        for ref in sp.findall(qn("w:headerReference")):
            if ref.get(qn("w:type")) in ("first", "even"):
                sp.remove(ref)
        for ref in sp.findall(qn("w:footerReference")):
            sp.remove(ref)
        tp = sp.find(qn("w:titlePg"))
        if tp is not None:
            sp.remove(tp)
        mar = sp.find(qn("w:pgMar"))
        if mar is not None:
            mar.set(qn("w:top"), str(MARGEN_SUPERIOR))
            mar.set(qn("w:bottom"), str(MARGEN_INFERIOR))
            mar.set(qn("w:left"), str(MARGEN_LADOS))
            mar.set(qn("w:right"), str(MARGEN_LADOS))
            mar.set(qn("w:header"), str(ENCABEZADO))
            mar.set(qn("w:footer"), str(PIE))
    # Mismo encabezado en hojas pares e impares
    ajustes = doc.settings.element
    eo = ajustes.find(qn("w:evenAndOddHeaders"))
    if eo is not None:
        ajustes.remove(eo)


TAMANO_CUERPO = 14  # medios puntos (7 pt): todo el texto del testimonio (el encabezado va en 9)


def _tamano_cuerpo(doc, tamano=TAMANO_CUERPO):
    """Todo el texto del testimonio en 7 pt (las plantillas de Folios van en 9). El encabezado se arma aparte, en 9."""
    cuerpo = doc.element.body
    for et in (qn("w:sz"), qn("w:szCs")):
        for e in cuerpo.iter(et):
            e.set(qn("w:val"), str(tamano))
    # Los textos sin tamaño propio tomarían el del estilo: también se fijan (en el orden que pide Word)
    from docx.shared import Pt
    pars = list(doc.paragraphs) + [p for t in doc.tables for f in t.rows for c in f.cells for p in c.paragraphs]
    for p in pars:
        for r in p.runs:
            if r.text and r.font.size is None:
                r.font.size = Pt(tamano / 2)
            # Todo en Arial (si el Word que subieron trae otra letra)
            if r.text and r.font.name != "Arial":
                r.font.name = "Arial"
                rpr = r._r.get_or_add_rPr()
                rpr.rFonts.set(qn("w:cs"), "Arial")


def convertir_a_folios(ruta_entrada: str, ruta_salida: str) -> dict:
    """Arma el Word para folios a partir del Word terminado. Regresa lo que se hizo (para revisar)."""
    doc = Document(ruta_entrada)
    hecho = {"firmas_quitadas": _quitar_firmas(doc), "registro_simplificado": _datos_de_registro(doc)}
    _juntar_continuacion(doc, "ES PRIMER TESTIMONIO")
    for p in doc.paragraphs:
        _ajustar_tabs(p)
    for t in doc.tables:
        for fila in t.rows:
            for c in fila.cells:
                for p in c.paragraphs:
                    _ajustar_tabs(p)
    _tamano_cuerpo(doc)
    _encabezado(doc)
    _seccion(doc)
    doc.save(ruta_salida)
    return hecho
