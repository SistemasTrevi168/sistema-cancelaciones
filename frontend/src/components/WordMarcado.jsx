import { renderAsync } from 'docx-preview';
import { ChevronDown, ChevronUp, Highlighter, List, Loader2, Maximize2, Minimize2, Search, Trash2, ZoomIn, ZoomOut } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { useApp } from '../AppContext';
import { colorSubrayado } from '../ui/subrayados';

// El Word oficial del expediente, tal como se ve, con los subrayados del revisor.
// Un subrayado se guarda como el texto marcado y qué aparición de ese texto es ({ id, texto, n, color }):
// así se vuelve a encontrar cada vez que se abre el Word. editable: el revisor puede subrayar y quitar.

const nodosDeTexto = (raiz) => {
  const salida = [];
  // Solo el texto del documento (docx-preview mete también sus estilos como texto de <style>)
  const recorrido = document.createTreeWalker(raiz, NodeFilter.SHOW_TEXT, {
    acceptNode: (t) => (t.parentElement?.closest('style, script') ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
  });
  let n;
  while ((n = recorrido.nextNode())) if (n.textContent) salida.push(n);
  return salida;
};

// Posición (en el texto completo) del inicio de un nodo + desplazamiento
const posicionGlobal = (nodos, nodo, offset) => {
  let total = 0;
  for (const t of nodos) {
    if (t === nodo) return total + offset;
    total += t.textContent.length;
  }
  return -1;
};

const contarAntes = (texto, buscado, hasta) => {
  let n = 0; let i = texto.indexOf(buscado);
  while (i !== -1 && i < hasta) { n += 1; i = texto.indexOf(buscado, i + 1); }
  return n;
};

function quitarMarcas(raiz) {
  raiz.querySelectorAll('mark[data-marca], mark[data-busqueda]').forEach((m) => {
    const padre = m.parentNode;
    while (m.firstChild) padre.insertBefore(m.firstChild, m);
    padre.removeChild(m);
    padre.normalize();
  });
}

// Envuelve el texto entre inicio y fin (posiciones en el texto completo) con <mark> hechos por «crear»
function envolver(nodos, inicio, fin, crear) {
  let pos = 0;
  const hechos = [];
  for (const t of nodos) {
    const a = pos; const b = pos + t.textContent.length;
    pos = b;
    if (b <= inicio || a >= fin) continue;
    let nodo = t;
    const i0 = Math.max(inicio, a) - a; const i1 = Math.min(fin, b) - a;
    if (i0 > 0) nodo = nodo.splitText(i0);
    if (i1 - i0 < nodo.textContent.length) nodo.splitText(i1 - i0);
    const m = crear();
    nodo.parentNode.insertBefore(m, nodo);
    m.appendChild(nodo);
    hechos.push(m);
  }
  return hechos;
}

function aplicarMarca(raiz, marca, seleccionada) {
  const nodos = nodosDeTexto(raiz);
  const completo = nodos.map((t) => t.textContent).join('');
  let inicio = -1; let desde = 0;
  for (let k = 0; k <= (marca.n || 0); k += 1) {
    inicio = completo.indexOf(marca.texto, desde);
    if (inicio === -1) return false;
    desde = inicio + 1;
  }
  envolver(nodos, inicio, inicio + marca.texto.length, () => {
    const m = document.createElement('mark');
    m.dataset.marca = marca.id;
    m.title = marca.titulo || 'Subrayado del revisor';
    m.style.backgroundColor = colorSubrayado(marca.color);
    m.style.color = 'inherit';
    m.style.borderRadius = '2px';
    m.style.cursor = 'pointer';
    if (seleccionada) m.style.outline = '2px solid #0f172a';
    return m;
  });
  return true;
}

// Para buscar sin importar mayúsculas ni acentos (letra por letra, para no mover las posiciones)
const simple = (t) => Array.from(t, (c) => c.normalize('NFD')[0].toLowerCase()).join('');

// Resalta todas las apariciones de lo buscado; regresa cuántas hay y la marca de la actual
function marcarBusqueda(raiz, buscado, actual) {
  const q = simple(buscado.trim());
  if (q.length < 2) return { total: 0, elemento: null };
  const nodos = nodosDeTexto(raiz);
  const completo = simple(nodos.map((t) => t.textContent).join(''));
  const posiciones = [];
  let i = completo.indexOf(q);
  while (i !== -1) { posiciones.push(i); i = completo.indexOf(q, i + q.length); }
  let elemento = null;
  // De atrás para adelante: así envolver no cambia las posiciones que faltan
  for (let k = posiciones.length - 1; k >= 0; k -= 1) {
    const actualEs = k === actual % posiciones.length;
    const hechos = envolver(nodosDeTexto(raiz), posiciones[k], posiciones[k] + q.length, () => {
      const m = document.createElement('mark');
      m.dataset.busqueda = '1';
      m.style.backgroundColor = actualEs ? '#f97316' : 'rgba(250, 204, 21, .45)';
      m.style.color = 'inherit';
      m.style.borderRadius = '2px';
      return m;
    });
    if (actualEs) elemento = hechos[0] || null;
  }
  return { total: posiciones.length, elemento };
}

export default function WordMarcado({ expedienteId, marcas = [], editable = false, color = 'amarillo', onMarcas, seleccion, onSeleccion, titulos = {} }) {
  const { theme, isDarkMode } = useApp();
  const caja = useRef(null);
  const zona = useRef(null);
  const anchoPagina = useRef(0);
  const [estado, setEstado] = useState('cargando'); // cargando | listo | error
  const [boton, setBoton] = useState(null); // { x, y, texto, n }
  const [noEncontradas, setNoEncontradas] = useState(0);
  const [escalaManual, setEscalaManual] = useState(null); // null = ajustada al ancho
  const [escalaAjuste, setEscalaAjuste] = useState(1);
  const [amplio, setAmplio] = useState(false);
  const [busqueda, setBusqueda] = useState('');
  const [actual, setActual] = useState(0);
  const [encontrados, setEncontrados] = useState(0);
  const [verLista, setVerLista] = useState(false);
  const irA = useRef(null); // subrayado al que hay que llevar la vista (desde la lista)
  const escala = escalaManual ?? escalaAjuste;

  useEffect(() => {
    let vivo = true;
    api.get(`/revision/${expedienteId}/word`, { responseType: 'arraybuffer', timeout: 0 })
      .then(async (r) => {
        if (!vivo || !caja.current) return;
        caja.current.innerHTML = '';
        await renderAsync(r.data, caja.current, null, { inWrapper: true, breakPages: true });
        // Ancho real de la hoja (antes de cualquier zoom) para ajustarla al ancho del visor
        anchoPagina.current = caja.current.querySelector('section.docx')?.offsetWidth || 816;
        if (vivo) setEstado('listo');
      })
      .catch(() => { if (vivo) setEstado('error'); });
    return () => { vivo = false; };
  }, [expedienteId]);

  // Ajustar al ancho: la hoja completa siempre cabe (como en el visor de los PDF)
  useEffect(() => {
    if (estado !== 'listo' || !zona.current) return undefined;
    const medir = () => {
      const disponible = (zona.current?.clientWidth || 0) - 32;
      if (disponible > 0 && anchoPagina.current) setEscalaAjuste(Math.max(0.3, Math.min(1.5, +(disponible / anchoPagina.current).toFixed(3))));
    };
    medir();
    const obs = new ResizeObserver(medir);
    obs.observe(zona.current);
    return () => obs.disconnect();
  }, [estado, amplio]);

  // Esc sale de pantalla completa
  useEffect(() => {
    if (!amplio) return undefined;
    const tecla = (e) => { if (e.key === 'Escape') setAmplio(false); };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, [amplio]);

  // Cada vez que cambian los subrayados o la búsqueda se vuelven a dibujar
  useEffect(() => {
    if (estado !== 'listo' || !caja.current) return;
    quitarMarcas(caja.current);
    let faltan = 0;
    marcas.forEach((m) => { if (!aplicarMarca(caja.current, { ...m, titulo: titulos[m.id] }, m.id === seleccion)) faltan += 1; });
    setNoEncontradas(faltan);
    const { total, elemento } = marcarBusqueda(caja.current, busqueda, actual);
    setEncontrados(total);
    if (irA.current) {
      caja.current.querySelector(`mark[data-marca="${irA.current}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' });
      irA.current = null;
    } else elemento?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }, [estado, marcas, seleccion, titulos, busqueda, actual]);

  const alSoltar = useCallback(() => {
    if (!editable || !caja.current) return;
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) { setBoton(null); return; }
    const rango = sel.getRangeAt(0);
    if (!caja.current.contains(rango.commonAncestorContainer)) { setBoton(null); return; }
    const nodos = nodosDeTexto(caja.current);
    const completo = nodos.map((t) => t.textContent).join('');
    const ini = posicionGlobal(nodos, rango.startContainer, rango.startOffset);
    const fin = posicionGlobal(nodos, rango.endContainer, rango.endOffset);
    if (ini < 0 || fin <= ini) { setBoton(null); return; }
    const texto = completo.slice(ini, fin);
    if (texto.trim().length < 2 || texto.length > 500) { setBoton(null); return; }
    const r = rango.getBoundingClientRect();
    setBoton({ x: r.left + r.width / 2, y: r.top, texto, n: contarAntes(completo, texto, ini) });
  }, [editable]);

  const subrayar = () => {
    if (!boton) return;
    const nueva = { id: Math.random().toString(36).slice(2, 10), texto: boton.texto, n: boton.n, color };
    onMarcas?.([...marcas, nueva]);
    onSeleccion?.(nueva.id);
    window.getSelection()?.removeAllRanges();
    setBoton(null);
  };

  const alDarClic = (e) => {
    const m = e.target.closest?.('mark[data-marca]');
    if (m) onSeleccion?.(m.dataset.marca === seleccion ? null : m.dataset.marca);
  };

  const cambiarBusqueda = (v) => { setBusqueda(v); setActual(0); };
  const siguiente = (paso) => { if (encontrados) setActual((a) => (a + paso + encontrados) % encontrados); };
  const marcaSel = marcas.find((m) => m.id === seleccion);
  const btn = { background: theme.cardBg, border: `1px solid ${theme.border}`, color: theme.textPrimary, borderRadius: 8, padding: 6, cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6, fontSize: 12, fontWeight: 600 };
  return (
    <section className={`word-marcado visor-embebido ${amplio ? 'visor-pantalla-completa' : ''}`}
      style={{ position: amplio ? 'fixed' : 'relative', backgroundColor: theme.cardBg, borderRadius: amplio ? 12 : 0 }}>
      {/* Barra: buscar y zoom (como el visor de los PDF) */}
      <header style={{ padding: '8px 10px', borderBottom: `1px solid ${theme.border}`, backgroundColor: theme.subtleBg, display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
        <div style={{ flex: 1, minWidth: 170, display: 'flex', alignItems: 'center', gap: 6, border: `1px solid ${theme.border}`, borderRadius: 8, padding: '0 8px', backgroundColor: theme.inputBg }}>
          <Search size={14} color={theme.textSecondary} />
          <input value={busqueda} onChange={(e) => cambiarBusqueda(e.target.value)} placeholder="Buscar en el Word…"
            onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); siguiente(e.shiftKey ? -1 : 1); } }}
            style={{ border: 'none', outline: 'none', background: 'transparent', color: theme.textPrimary, padding: '6px 0', fontSize: 13, width: '100%' }} />
          {busqueda.trim().length >= 2 && (
            <span style={{ fontSize: 11.5, color: theme.textSecondary, whiteSpace: 'nowrap' }}>{encontrados ? `${(actual % encontrados) + 1} de ${encontrados}` : 'Sin resultados'}</span>
          )}
        </div>
        {encontrados > 1 && (
          <>
            <button type="button" style={btn} title="Anterior (Shift + Enter)" onClick={() => siguiente(-1)}><ChevronUp size={15} /></button>
            <button type="button" style={btn} title="Siguiente (Enter)" onClick={() => siguiente(1)}><ChevronDown size={15} /></button>
          </>
        )}
        {marcas.length > 0 && (
          <button type="button" style={{ ...btn, padding: '6px 10px', backgroundColor: verLista ? theme.subtleBg : theme.cardBg }} aria-expanded={verLista} onClick={() => setVerLista((v) => !v)} title="Ver la lista de lo subrayado en el Word">
            <List size={15} /> {marcas.length} subrayado{marcas.length === 1 ? '' : 's'}
          </button>
        )}
        <button type="button" style={btn} title="Alejar" onClick={() => setEscalaManual(Math.max(0.3, +(escala - 0.1).toFixed(2)))}><ZoomOut size={15} /></button>
        <button type="button" style={{ ...btn, minWidth: 50 }} title="Ajustar al ancho" onClick={() => setEscalaManual(null)}>{Math.round(escala * 100)}%</button>
        <button type="button" style={btn} title="Acercar" onClick={() => setEscalaManual(Math.min(3, +(escala + 0.1).toFixed(2)))}><ZoomIn size={15} /></button>
        <button type="button" style={btn} title={amplio ? 'Salir de pantalla completa (Esc)' : 'Pantalla completa'} onClick={() => { setAmplio(!amplio); setBoton(null); }}>{amplio ? <Minimize2 size={15} /> : <Maximize2 size={15} />}</button>
      </header>
      {verLista && marcas.length > 0 && (
        <div style={{ maxHeight: 180, overflowY: 'auto', borderBottom: `1px solid ${theme.border}`, backgroundColor: theme.cardBg }}>
          {marcas.map((m, i) => (
            <div key={m.id} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 12px', fontSize: 12.5, borderTop: i ? `1px solid ${theme.border}` : 'none', backgroundColor: m.id === seleccion ? theme.subtleBg : 'transparent' }}>
              <span style={{ width: 12, height: 12, borderRadius: 3, backgroundColor: colorSubrayado(m.color), flexShrink: 0 }} />
              <button type="button" onClick={() => { irA.current = m.id; onSeleccion?.(m.id); }} title="Ir a este subrayado"
                style={{ flex: 1, minWidth: 0, textAlign: 'left', border: 'none', background: 'none', padding: 0, cursor: 'pointer', color: theme.textPrimary, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', font: 'inherit' }}>
                «{m.texto}»{titulos[m.id] ? <span style={{ color: theme.textSecondary }}> · {titulos[m.id]}</span> : null}
              </button>
              {editable && (
                <button type="button" onClick={() => { onMarcas?.(marcas.filter((x) => x.id !== m.id)); if (seleccion === m.id) onSeleccion?.(null); }} aria-label="Quitar subrayado" title="Quitar subrayado"
                  style={{ display: 'inline-flex', border: `1px solid ${theme.border}`, background: theme.cardBg, color: '#b91c1c', borderRadius: 7, padding: 4, cursor: 'pointer' }}>
                  <Trash2 size={13} />
                </button>
              )}
            </div>
          ))}
        </div>
      )}
      {editable && marcaSel && (
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', padding: '8px 12px', fontSize: '12.5px', borderBottom: `1px solid ${theme.border}`, backgroundColor: theme.subtleBg, color: theme.textPrimary }}>
          <span style={{ width: 12, height: 12, borderRadius: 3, backgroundColor: colorSubrayado(marcaSel.color), flexShrink: 0 }} />
          <span style={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>Subrayado seleccionado: «{marcaSel.texto}»</span>
          <button type="button" onClick={() => { onMarcas?.(marcas.filter((m) => m.id !== seleccion)); onSeleccion?.(null); }}
            style={{ display: 'inline-flex', alignItems: 'center', gap: 4, border: `1px solid ${theme.border}`, background: theme.cardBg, color: '#b91c1c', borderRadius: 8, padding: '4px 8px', cursor: 'pointer', fontSize: 12 }}>
            <Trash2 size={13} /> Quitar subrayado
          </button>
        </div>
      )}
      {noEncontradas > 0 && (
        <div style={{ padding: '6px 12px', fontSize: '12px', color: '#b45309', backgroundColor: '#fffbeb' }}>
          {noEncontradas} subrayado(s) ya no se encuentran en el Word (el texto cambió al corregirlo).
        </div>
      )}
      <div ref={zona} className="word-visor-paginas" onScroll={() => boton && setBoton(null)}
        style={{ backgroundColor: isDarkMode ? '#0b1220' : '#e2e8f0', height: amplio ? 'auto' : '72vh', flex: amplio ? 1 : 'none' }}>
        {estado === 'cargando' && (
          <div style={{ padding: '40px', textAlign: 'center', color: theme.textSecondary, display: 'flex', gap: 8, justifyContent: 'center', alignItems: 'center' }}>
            <Loader2 size={18} className="girando" /> Abriendo el Word…
          </div>
        )}
        {estado === 'error' && <div style={{ padding: '30px', textAlign: 'center', color: '#b91c1c' }}>No se pudo abrir el Word de este expediente.</div>}
        <div ref={caja} className="word-marcado-documento" onMouseUp={alSoltar} onClick={alDarClic}
          style={{ display: estado === 'listo' ? 'block' : 'none', zoom: escala, userSelect: 'text' }} />
      </div>
      {boton && (
        <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={subrayar}
          style={{ position: 'fixed', left: boton.x, top: Math.max(8, boton.y - 42), transform: 'translateX(-50%)', zIndex: 1700, display: 'inline-flex', alignItems: 'center', gap: 6, border: 'none', borderRadius: 9, padding: '7px 12px', backgroundColor: '#0f172a', color: '#fff', fontWeight: 600, fontSize: 13, cursor: 'pointer', boxShadow: '0 6px 16px rgba(15,23,42,.25)' }}>
          <Highlighter size={14} /> Subrayar
        </button>
      )}
    </section>
  );
}
