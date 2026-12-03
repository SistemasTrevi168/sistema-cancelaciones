import { ClipboardCheck, Eye, Loader2, Search, X } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { useApp } from '../AppContext';
import ChipRevision from './ChipRevision';
import Paginador from './Paginador';
import Selector from './Selector';

// Mi Historial → Revisiones: todo lo que pasó en la revisión de mis expedientes (quién, qué y cuándo).
// El administrador, con «De todos», ve las de todos los expedientes.
const POR_PAGINA = 25;
const GRUPOS = [
  ['todas', 'Todas', null],
  ['observaciones', 'Observaciones enviadas', ['observaciones']],
  ['aprobado', 'Aprobados', ['aprobado']],
  ['cambios', 'Cambios del revisor', ['editada', 'eliminada', 'reabierta', 'cerrada']],
  ['correcciones', 'Correcciones del dueño', ['atendida', 'corregido']],
];
const COLOR = {
  observaciones: ['#b45309', '#fffbeb', '#fde68a'], aprobado: ['#15803d', '#f0fdf4', '#bbf7d0'], cerrada: ['#15803d', '#f0fdf4', '#bbf7d0'],
  reabierta: ['#b91c1c', '#fef2f2', '#fecaca'], eliminada: ['#b91c1c', '#fef2f2', '#fecaca'], editada: ['#7c3aed', '#f5f3ff', '#ddd6fe'],
  atendida: ['#1d4ed8', '#eff6ff', '#bfdbfe'], corregido: ['#1d4ed8', '#eff6ff', '#bfdbfe'],
};
const sinAcentos = (t) => String(t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const fechaHora = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return { dia: d.toLocaleDateString('es-MX', { day: '2-digit', month: '2-digit', year: 'numeric' }), hora: d.toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit' }) };
};

function Detalle({ e, theme }) {
  const d = e.detalle || {};
  const pre = (c) => (c ? <b>{c}: </b> : null);
  if (e.accion === 'observaciones') {
    const lista = d.observaciones || [];
    return <ul style={{ margin: 0, paddingLeft: 18 }}>{lista.map((o, i) => <li key={i}>{pre(o.campo)}{o.texto}</li>)}</ul>;
  }
  if (e.accion === 'editada') return <span>{pre(d.campo)}<s style={{ color: theme.textSecondary }}>{d.antes}</s> → {d.texto}</span>;
  if (e.accion === 'atendida') return <span>{pre(d.campo)}{d.texto}{d.respuesta ? <span style={{ display: 'block', color: '#1d4ed8' }}>Respuesta: {d.respuesta}</span> : null}</span>;
  if (d.texto) return <span>{pre(d.campo)}{d.texto}</span>;
  if (e.accion === 'aprobado') return <span style={{ color: theme.textSecondary }}>El expediente quedó aprobado.</span>;
  if (e.accion === 'corregido') return <span style={{ color: theme.textSecondary }}>Todas las observaciones atendidas: regresó al revisor.</span>;
  return null;
}

export default function TabRevisionesDueno({ barra, deTodos = false }) {
  const { theme, abrirRevision } = useApp();
  const [datos, setDatos] = useState(null);
  const [grupo, setGrupo] = useState('todas');
  const [quien, setQuien] = useState('');
  const [buscar, setBuscar] = useState('');
  const [pagina, setPagina] = useState(1);
  const tablaRef = useRef(null);

  useEffect(() => {
    let vivo = true;
    api.get('/revision/mis-revisiones', { params: deTodos ? { todos: 1 } : {}, timeout: 0 })
      .then((r) => { if (vivo) setDatos(r.data.eventos || []); }).catch(() => { if (vivo) setDatos([]); });
    return () => { vivo = false; };
  }, [deTodos]);

  const personas = useMemo(() => [...new Map((datos || []).map((e) => [e.actor, e.actor_nombre])).entries()].sort((a, b) => a[1].localeCompare(b[1])), [datos]);
  const filas = useMemo(() => {
    const acciones = GRUPOS.find((g) => g[0] === grupo)?.[2];
    const palabras = sinAcentos(buscar).split(/\s+/).filter(Boolean);
    return (datos || []).filter((e) => (!acciones || acciones.includes(e.accion)) && (!quien || e.actor === quien)
      && palabras.every((p) => sinAcentos(`${e.nombre} ${e.credito} ${e.actor_nombre} ${e.dueno_nombre}`).includes(p)));
  }, [datos, grupo, quien, buscar]);
  const cuenta = (g) => { const a = GRUPOS.find((x) => x[0] === g)?.[2]; return (datos || []).filter((e) => !a || a.includes(e.accion)).length; };
  const paginaVista = Math.min(pagina, Math.max(1, Math.ceil(filas.length / POR_PAGINA)));
  const cambiar = (fn) => (v) => { fn(v); setPagina(1); };

  return (
    <div className="tab-revisiones-dueno" style={{ backgroundColor: theme.cardBg, padding: 24, borderRadius: 16, border: `1px solid ${theme.border}` }}>
      {barra}
      <h2 style={{ fontSize: 18, fontWeight: 700, margin: '0 0 4px', color: theme.textPrimary, display: 'flex', alignItems: 'center', gap: 8 }}>
        <ClipboardCheck size={20} color={theme.accent} /> Revisiones de {deTodos ? 'todos los expedientes' : 'mis expedientes'}
      </h2>
      <p style={{ margin: '0 0 14px', fontSize: 13, color: theme.textSecondary }}>
        Quién revisó cada expediente, cuándo y qué hizo: observaciones enviadas, cambios, aprobaciones y lo que se corrigió.
      </p>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', marginBottom: 12 }}>
        {GRUPOS.map(([k, t]) => (
          <button key={k} type="button" className={`chip-dato chip-filtro-lote ${grupo === k ? 'activo' : ''}`} aria-pressed={grupo === k} onClick={() => cambiar(setGrupo)(k)}
            style={{ backgroundColor: theme.subtleBg, borderColor: theme.border, color: theme.textPrimary }}>{t} <b>{datos ? cuenta(k) : ''}</b></button>
        ))}
        <Selector value={quien} onChange={(e) => cambiar(setQuien)(e.target.value)} aria-label="Quién"
          style={{ border: `1px solid ${theme.border}`, borderRadius: 8, backgroundColor: theme.inputBg, color: theme.textPrimary, fontSize: 13, padding: '6px 8px' }}>
          <option value="">Todas las personas</option>
          {personas.map(([u, n]) => <option key={u} value={u}>{n}</option>)}
        </Selector>
        <label className="usuarios-buscar" style={{ borderColor: theme.border, backgroundColor: theme.inputBg, marginLeft: 'auto' }}>
          <Search size={15} color={theme.textSecondary} />
          <input type="search" value={buscar} onChange={(e) => cambiar(setBuscar)(e.target.value)} placeholder="Buscar nombre, crédito o persona…" aria-label="Buscar" style={{ color: theme.textPrimary }} />
          {buscar && <button type="button" className="quitar-archivo" onClick={() => cambiar(setBuscar)('')} aria-label="Limpiar búsqueda"><X size={13} /></button>}
        </label>
      </div>
      {!datos ? (
        <p style={{ color: theme.textSecondary, display: 'flex', gap: 8, alignItems: 'center' }}><Loader2 size={16} className="girando" /> Cargando…</p>
      ) : (
        <div ref={tablaRef} style={{ overflowX: 'auto', scrollMarginTop: 80 }}>
          <table className="tabla-tarjetas" style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13.5 }}>
            <thead><tr style={{ textAlign: 'left', color: theme.textSecondary, fontSize: 12 }}>
              <th style={{ padding: 10 }}>Fecha</th><th style={{ padding: 10 }}>Expediente</th><th style={{ padding: 10 }}>Quién</th>
              <th style={{ padding: 10 }}>Qué hizo</th><th style={{ padding: 10 }}>Estado actual</th><th />
            </tr></thead>
            <tbody>
              {filas.slice((paginaVista - 1) * POR_PAGINA, paginaVista * POR_PAGINA).map((e, i) => {
                const f = fechaHora(e.en); const [c, fondo, borde] = COLOR[e.accion] || ['#334155', '#f1f5f9', '#e2e8f0'];
                return (
                  <tr key={`${e.expediente_id}-${e.en}-${i}`} style={{ borderTop: `1px solid ${theme.border}`, color: theme.textPrimary, verticalAlign: 'top' }}>
                    <td data-etiqueta="Fecha" style={{ padding: 10, whiteSpace: 'nowrap' }}>{f.dia}<span style={{ display: 'block', fontSize: 12, color: theme.textSecondary }}>{f.hora}</span></td>
                    <td className="celda-titulo" style={{ padding: 10, fontWeight: 600 }}>{e.nombre || '(sin nombre)'}
                      <span style={{ display: 'block', fontSize: 12, fontWeight: 400, color: theme.textSecondary }}>Crédito {e.credito}{deTodos ? ` · de ${e.dueno_nombre}` : ''}</span></td>
                    <td data-etiqueta="Quién" style={{ padding: 10 }}>{e.actor_nombre}
                      <span style={{ display: 'block', fontSize: 11.5, color: theme.textSecondary }}>{e.es_revisor ? 'Revisor' : 'Dueño del expediente'}</span></td>
                    <td data-etiqueta="Qué hizo" style={{ padding: 10, minWidth: 260 }}>
                      <span style={{ display: 'inline-block', fontSize: 11.5, fontWeight: 700, color: c, background: fondo, border: `1px solid ${borde}`, borderRadius: 99, padding: '2px 9px', marginBottom: 4 }}>{e.accion_texto}</span>
                      <div style={{ fontSize: 12.5 }}><Detalle e={e} theme={theme} /></div>
                    </td>
                    <td data-etiqueta="Estado actual" style={{ padding: 10 }}><ChipRevision estado={e.estado_actual} /></td>
                    <td style={{ padding: 10, textAlign: 'right' }}>
                      <button type="button" className="boton-barra" onClick={() => abrirRevision?.(e.expediente_id)} title="Ver las observaciones y el Word con los subrayados"
                        style={{ backgroundColor: theme.cardBg, color: theme.textPrimary, borderColor: theme.border }}><Eye size={14} /> Ver</button>
                    </td>
                  </tr>
                );
              })}
              {!filas.length && (
                <tr><td colSpan={6} style={{ padding: 20, textAlign: 'center', color: theme.textSecondary }}>
                  {datos.length ? 'Nada coincide con los filtros.' : 'Todavía no hay revisiones de tus expedientes.'}
                </td></tr>
              )}
            </tbody>
          </table>
          <Paginador pagina={paginaVista} total={filas.length} porPagina={POR_PAGINA} onCambio={setPagina} destino={tablaRef} etiqueta="movimientos" />
        </div>
      )}
    </div>
  );
}
