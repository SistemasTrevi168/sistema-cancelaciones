import { renderAsync } from 'docx-preview';
import { Highlighter, Loader2, Trash2 } from 'lucide-react';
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
  raiz.querySelectorAll('mark[data-marca]').forEach((m) => {
    const padre = m.parentNode;
    while (m.firstChild) padre.insertBefore(m.firstChild, m);
    padre.removeChild(m);
    padre.normalize();
  });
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
  const fin = inicio + marca.texto.length;
  let pos = 0;
  for (const t of nodos) {
    const a = pos; const b = pos + t.textContent.length;
    pos = b;
    if (b <= inicio || a >= fin) continue;
    let nodo = t;
    const i0 = Math.max(inicio, a) - a; const i1 = Math.min(fin, b) - a;
    if (i0 > 0) nodo = nodo.splitText(i0);
    if (i1 - i0 < nodo.textContent.length) nodo.splitText(i1 - i0);
    const m = document.createElement('mark');
    m.dataset.marca = marca.id;
    m.title = marca.titulo || 'Subrayado del revisor';
    m.style.backgroundColor = colorSubrayado(marca.color);
    m.style.color = 'inherit';
    m.style.borderRadius = '2px';
    m.style.cursor = 'pointer';
    if (seleccionada) m.style.outline = '2px solid #0f172a';
    nodo.parentNode.insertBefore(m, nodo);
    m.appendChild(nodo);
  }
  return true;
}

export default function WordMarcado({ expedienteId, marcas = [], editable = false, color = 'amarillo', onMarcas, seleccion, onSeleccion, titulos = {} }) {
  const { theme } = useApp();
  const caja = useRef(null);
  const [estado, setEstado] = useState('cargando'); // cargando | listo | error
  const [boton, setBoton] = useState(null); // { x, y, texto, n }
  const [noEncontradas, setNoEncontradas] = useState(0);

  useEffect(() => {
    let vivo = true;
    api.get(`/revision/${expedienteId}/word`, { responseType: 'arraybuffer', timeout: 0 })
      .then(async (r) => {
        if (!vivo || !caja.current) return;
        caja.current.innerHTML = '';
        await renderAsync(r.data, caja.current, null, { inWrapper: true, breakPages: true });
        if (vivo) setEstado('listo');
      })
      .catch(() => { if (vivo) setEstado('error'); });
    return () => { vivo = false; };
  }, [expedienteId]);

  // Cada vez que cambian los subrayados se vuelven a dibujar
  useEffect(() => {
    if (estado !== 'listo' || !caja.current) return;
    quitarMarcas(caja.current);
    let faltan = 0;
    marcas.forEach((m) => { if (!aplicarMarca(caja.current, { ...m, titulo: titulos[m.id] }, m.id === seleccion)) faltan += 1; });
    setNoEncontradas(faltan);
  }, [estado, marcas, seleccion, titulos]);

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

  const marcaSel = marcas.find((m) => m.id === seleccion);
  return (
    <div className="word-marcado" style={{ position: 'relative' }}>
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
      {estado === 'cargando' && (
        <div style={{ padding: '40px', textAlign: 'center', color: theme.textSecondary, display: 'flex', gap: 8, justifyContent: 'center', alignItems: 'center' }}>
          <Loader2 size={18} className="girando" /> Abriendo el Word…
        </div>
      )}
      {estado === 'error' && <div style={{ padding: '30px', textAlign: 'center', color: '#b91c1c' }}>No se pudo abrir el Word de este expediente.</div>}
      <div ref={caja} className="word-marcado-documento" onMouseUp={alSoltar} onClick={alDarClic}
        style={{ display: estado === 'listo' ? 'block' : 'none', backgroundColor: '#e2e8f0', maxHeight: '75vh', overflow: 'auto', userSelect: 'text' }} />
      {boton && (
        <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={subrayar}
          style={{ position: 'fixed', left: boton.x, top: Math.max(8, boton.y - 42), transform: 'translateX(-50%)', zIndex: 60, display: 'inline-flex', alignItems: 'center', gap: 6, border: 'none', borderRadius: 9, padding: '7px 12px', backgroundColor: '#0f172a', color: '#fff', fontWeight: 600, fontSize: 13, cursor: 'pointer', boxShadow: '0 6px 16px rgba(15,23,42,.25)' }}>
          <Highlighter size={14} /> Subrayar
        </button>
      )}
    </div>
  );
}
