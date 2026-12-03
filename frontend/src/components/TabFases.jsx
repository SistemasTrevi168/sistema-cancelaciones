import { ArrowLeft, FolderOpen, FolderPlus, Loader2, Pencil, Plus, Search, Trash2, X } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api';
import { useApp } from '../AppContext';
import { avisar, confirmar } from '../ui/notificaciones';
import ChipRevision from './ChipRevision';
import Paginador from './Paginador';
import Selector from './Selector';

// Fases: carpetas donde se acomodan los expedientes del sistema (cada uno en una sola fase).
// El administrador crea, edita, elimina y mueve; el revisor solo consulta.
const POR_PAGINA = 25;
const sinAcentos = (t) => String(t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const fecha = (iso) => (iso ? new Date(iso).toLocaleDateString('es-MX') : '');
const coincide = (x, q) => sinAcentos(`${x.nombre} ${x.credito} ${x.operador_nombre}`).includes(q);

function Ventana({ titulo, onCerrar, children, ancho = 460 }) {
  const { theme } = useApp();
  return createPortal(
    <div className="fondo-modal" onMouseDown={(e) => { if (e.target === e.currentTarget) onCerrar(); }}>
      <div role="dialog" aria-modal="true" aria-label={titulo} className="modal-entrada"
        style={{ backgroundColor: theme.cardBg, color: theme.textPrimary, border: `1px solid ${theme.border}`, borderRadius: 16, padding: 22, width: `min(${ancho}px, 96vw)`, maxHeight: '88vh', display: 'flex', flexDirection: 'column', gap: 12, boxSizing: 'border-box' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <h2 style={{ margin: 0, fontSize: 18, flex: 1 }}>{titulo}</h2>
          <button type="button" onClick={onCerrar} aria-label="Cerrar" style={{ border: 'none', background: 'none', color: theme.textSecondary, cursor: 'pointer' }}><X size={18} /></button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}

export default function TabFases() {
  const { theme, cargarFases: recargarLista, setActiveTab, setRevisionAbrir } = useApp();
  const [lista, setLista] = useState(null); // {fases, sin_fase, puede_editar}
  const [abierta, setAbierta] = useState(null); // id | 'sin'
  const [detalle, setDetalle] = useState(null); // {fase, expedientes, puede_editar}
  const [busca, setBusca] = useState('');
  const [pagina, setPagina] = useState(1);
  const [form, setForm] = useState(null); // {modo:'nueva'|'editar', nombre, descripcion}
  const [agregar, setAgregar] = useState(null); // {todos:[...], marcados:{}, busca}
  const [ocupado, setOcupado] = useState(false);
  const tablaRef = useRef(null);

  const cargar = useCallback(() => api.get('/fases').then((r) => setLista(r.data)).catch(() => setLista({ fases: [], sin_fase: 0 })), []);
  const cargarDetalle = useCallback((id) => api.get(`/fases/${id}/expedientes`, { timeout: 0 }).then((r) => setDetalle(r.data))
    .catch((e) => { avisar.error(e.response?.data?.detail || 'No se pudo abrir la fase.'); setAbierta(null); }), []);
  useEffect(() => { cargar(); }, [cargar]);
  useEffect(() => { if (abierta) cargarDetalle(abierta); }, [abierta, cargarDetalle]);
  const refrescar = async () => { await cargar(); if (abierta) await cargarDetalle(abierta); recargarLista?.(); };

  const puedeEditar = !!lista?.puede_editar;
  const fasesOpc = lista?.fases || [];
  const filas = useMemo(() => {
    const q = sinAcentos(busca.trim());
    return (detalle?.expedientes || []).filter((x) => !q || coincide(x, q));
  }, [detalle, busca]);
  const paginaVista = Math.min(pagina, Math.max(1, Math.ceil(filas.length / POR_PAGINA)));

  const guardarForm = async () => {
    if (!form.nombre.trim()) { avisar.aviso('Escribe el nombre de la fase.'); return; }
    setOcupado(true);
    try {
      if (form.modo === 'editar') await api.put(`/fases/${abierta}`, { nombre: form.nombre, descripcion: form.descripcion });
      else await api.post('/fases', { nombre: form.nombre, descripcion: form.descripcion });
      avisar.exito(form.modo === 'editar' ? 'Fase actualizada.' : 'Fase creada.');
      setForm(null); await refrescar();
    } catch (e) { avisar.error(e.response?.data?.detail || 'No se pudo guardar.'); } finally { setOcupado(false); }
  };
  const eliminar = async () => {
    const n = detalle?.expedientes?.length || 0;
    if (!(await confirmar(`Sus ${n} expediente(s) no se borran: siguen en Mi Historial y quedan «Sin fase».`, { titulo: `¿Eliminar «${detalle.fase.nombre}»?`, textoConfirmar: 'Eliminar fase', peligro: true }))) return;
    try { await api.delete(`/fases/${abierta}`); avisar.exito('Fase eliminada.'); setAbierta(null); await cargar(); recargarLista?.(); }
    catch (e) { avisar.error(e.response?.data?.detail || 'No se pudo eliminar.'); }
  };
  const mover = async (ids, faseId, texto) => {
    try { await api.post('/fases/asignar', { ids, fase_id: faseId || null }); avisar.exito(texto); await refrescar(); }
    catch (e) { avisar.error(e.response?.data?.detail || 'No se pudo mover.'); }
  };
  const abrirAgregar = async () => {
    setAgregar({ todos: null, marcados: {}, busca: '' });
    try { const r = await api.get('/fases/todos/expedientes', { timeout: 0 }); setAgregar((a) => a && { ...a, todos: r.data.expedientes || [] }); }
    catch { avisar.error('No se pudo cargar la lista.'); setAgregar(null); }
  };
  const nombreFase = (id) => fasesOpc.find((f) => f.id === id)?.nombre;
  const revisar = (id) => { setRevisionAbrir?.(id); setActiveTab('revision'); };

  const tarjeta = { backgroundColor: theme.cardBg, border: `1px solid ${theme.border}`, borderRadius: 16, padding: 24 };
  const boton = (primario) => ({ display: 'inline-flex', alignItems: 'center', gap: 6, borderRadius: 10, padding: '9px 14px', fontWeight: 600, fontSize: 13.5, cursor: 'pointer', border: primario ? 'none' : `1px solid ${theme.border}`, background: primario ? theme.accent : theme.cardBg, color: primario ? '#fff' : theme.textPrimary });
  const chipFase = { fontSize: 11.5, fontWeight: 700, borderRadius: 99, padding: '2px 9px', color: '#6d28d9', background: '#f5f3ff', border: '1px solid #ddd6fe' };

  if (!lista) return <p style={{ color: theme.textSecondary, display: 'flex', gap: 8, alignItems: 'center' }}><Loader2 size={16} className="girando" /> Cargando fases…</p>;

  const ventanaForm = form && (
    <Ventana titulo={form.modo === 'editar' ? 'Editar fase' : 'Nueva fase'} onCerrar={() => setForm(null)}>
      <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13, fontWeight: 600, color: theme.textSecondary }}>Nombre de la fase
        <input autoFocus value={form.nombre} onChange={(e) => setForm({ ...form, nombre: e.target.value })} placeholder="Ej. Fase 3 · enero" maxLength={80}
          onKeyDown={(e) => { if (e.key === 'Enter') guardarForm(); }}
          style={{ border: `1px solid ${theme.border}`, borderRadius: 10, padding: 10, fontSize: 14, backgroundColor: theme.inputBg, color: theme.textPrimary }} />
      </label>
      <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 13, fontWeight: 600, color: theme.textSecondary }}>Descripción (opcional)
        <input value={form.descripcion} onChange={(e) => setForm({ ...form, descripcion: e.target.value })} placeholder="Ej. Expedientes de la notaría 168" maxLength={300}
          style={{ border: `1px solid ${theme.border}`, borderRadius: 10, padding: 10, fontSize: 14, backgroundColor: theme.inputBg, color: theme.textPrimary }} />
      </label>
      <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
        <button type="button" onClick={() => setForm(null)} style={boton(false)}>Cancelar</button>
        <button type="button" disabled={ocupado} onClick={guardarForm} style={boton(true)}>Guardar</button>
      </div>
    </Ventana>
  );

  // ---------- Todas las fases ----------
  if (!abierta) {
    return (
      <div className="tab-fases" style={tarjeta}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center', justifyContent: 'space-between' }}>
          <div>
            <h2 style={{ margin: 0, fontSize: 20, color: theme.textPrimary, display: 'flex', gap: 10, alignItems: 'center' }}><FolderOpen size={22} color={theme.accent} /> Fases</h2>
            <p style={{ margin: '4px 0 0', fontSize: 13.5, color: theme.textSecondary }}>
              Los expedientes del sistema acomodados por fase. Cada expediente está en una sola fase y sigue estando en Mi Historial.
              {!puedeEditar && ' Aquí solo consultas: los administradores acomodan las fases.'}
            </p>
          </div>
          {puedeEditar && <button type="button" onClick={() => setForm({ modo: 'nueva', nombre: `Fase ${fasesOpc.length + 1}`, descripcion: '' })} style={boton(true)}><FolderPlus size={16} /> Nueva fase</button>}
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(230px, 1fr))', gap: 14, marginTop: 20 }}>
          {fasesOpc.map((f) => (
            <button key={f.id} type="button" className="tarjeta-fase" onClick={() => { setDetalle(null); setAbierta(f.id); setBusca(''); setPagina(1); }}
              style={{ textAlign: 'left', background: theme.cardBg, border: `1px solid ${theme.border}`, borderRadius: 14, padding: 16, display: 'flex', flexDirection: 'column', gap: 10, cursor: 'pointer', color: theme.textPrimary }}>
              <span style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
                <span style={{ width: 34, height: 34, borderRadius: 9, display: 'grid', placeItems: 'center', color: '#6d28d9', background: '#f5f3ff', flexShrink: 0 }}><FolderOpen size={18} /></span>
                <b style={{ fontSize: 15, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis' }}>{f.nombre}</b>
              </span>
              <span style={{ fontSize: 12.5, color: theme.textSecondary, minHeight: 34 }}>{f.descripcion || 'Sin descripción'}</span>
              <span style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', borderTop: `1px solid ${theme.border}`, paddingTop: 10 }}>
                <span style={{ fontSize: 26, fontWeight: 800 }}>{f.expedientes}</span>
                <span style={{ fontSize: 12, color: theme.textSecondary }}>expedientes · {f.aprobados} aprobado(s)</span>
              </span>
            </button>
          ))}
          <button type="button" onClick={() => { setDetalle(null); setAbierta('sin'); setBusca(''); setPagina(1); }}
            style={{ textAlign: 'left', background: theme.subtleBg, border: `1px dashed ${theme.border}`, borderRadius: 14, padding: 16, display: 'flex', flexDirection: 'column', gap: 10, cursor: 'pointer', color: theme.textPrimary }}>
            <b style={{ fontSize: 15, color: theme.textSecondary }}>Sin fase</b>
            <span style={{ fontSize: 12.5, color: theme.textSecondary, minHeight: 34 }}>Expedientes que todavía no están en ninguna fase.</span>
            <span style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', borderTop: `1px solid ${theme.border}`, paddingTop: 10 }}>
              <span style={{ fontSize: 26, fontWeight: 800, color: theme.textSecondary }}>{lista.sin_fase || 0}</span>
              <span style={{ fontSize: 12, color: theme.textSecondary }}>expedientes</span>
            </span>
          </button>
        </div>
        {!fasesOpc.length && <p style={{ margin: '16px 0 0', fontSize: 13.5, color: theme.textSecondary }}>{puedeEditar ? 'Todavía no hay fases. Crea la primera con «Nueva fase».' : 'Todavía no hay fases.'}</p>}
        {ventanaForm}
      </div>
    );
  }

  // ---------- Una fase ----------
  const esFase = abierta !== 'sin';
  const editable = puedeEditar && detalle?.puede_editar;
  return (
    <div className="tab-fases" style={tarjeta}>
      <button type="button" onClick={() => { setAbierta(null); cargar(); }} style={boton(false)}><ArrowLeft size={15} /> Todas las fases</button>
      {!detalle ? (
        <p style={{ color: theme.textSecondary, display: 'flex', gap: 8, alignItems: 'center' }}><Loader2 size={16} className="girando" /> Abriendo…</p>
      ) : (
        <>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'flex-start', justifyContent: 'space-between', marginTop: 14 }}>
            <div style={{ minWidth: 0 }}>
              <h2 style={{ margin: 0, fontSize: 20, color: theme.textPrimary }}>{detalle.fase.nombre}</h2>
              {detalle.fase.descripcion && <p style={{ margin: '4px 0 0', fontSize: 13.5, color: theme.textSecondary }}>{detalle.fase.descripcion}</p>}
            </div>
            {editable && esFase && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                <button type="button" onClick={abrirAgregar} style={boton(true)}><Plus size={15} /> Agregar expedientes</button>
                <button type="button" onClick={() => setForm({ modo: 'editar', nombre: detalle.fase.nombre, descripcion: detalle.fase.descripcion })} style={boton(false)}><Pencil size={14} /> Editar fase</button>
                <button type="button" onClick={eliminar} style={{ ...boton(false), color: '#b91c1c', borderColor: '#fecaca' }}><Trash2 size={14} /> Eliminar</button>
              </div>
            )}
            {!editable && <span style={{ fontSize: 12, fontWeight: 600, color: '#1d4ed8', background: '#eff6ff', border: '1px solid #bfdbfe', borderRadius: 99, padding: '5px 11px' }}>Solo consulta: los revisores no cambian las fases</span>}
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', margin: '18px 0 10px' }}>
            <label className="usuarios-buscar" style={{ borderColor: theme.border, backgroundColor: theme.inputBg, flex: '1 1 260px' }}>
              <Search size={15} color={theme.textSecondary} />
              <input type="search" value={busca} onChange={(e) => { setBusca(e.target.value); setPagina(1); }} placeholder="Buscar nombre, crédito u operador…" aria-label="Buscar" style={{ color: theme.textPrimary }} />
            </label>
            <span style={{ fontSize: 13, color: theme.textSecondary }}>{detalle.expedientes.length} expediente(s)</span>
          </div>
          <div ref={tablaRef} style={{ overflowX: 'auto', scrollMarginTop: 80 }}>
            <table className="tabla-tarjetas" style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13.5 }}>
              <thead><tr style={{ textAlign: 'left', color: theme.textSecondary, fontSize: 12 }}>
                <th style={{ padding: 10 }}>Acreditado</th><th style={{ padding: 10 }}>Crédito</th><th style={{ padding: 10 }}>Operador</th><th style={{ padding: 10 }}>Fecha</th><th style={{ padding: 10 }}>Revisión</th><th style={{ padding: 10 }} />
              </tr></thead>
              <tbody>
                {filas.slice((paginaVista - 1) * POR_PAGINA, paginaVista * POR_PAGINA).map((x) => (
                  <tr key={x.id} style={{ borderTop: `1px solid ${theme.border}`, color: theme.textPrimary }}>
                    <td className="celda-titulo" style={{ padding: 10, fontWeight: 600 }}>{x.nombre || '(sin nombre)'}</td>
                    <td data-etiqueta="Crédito" style={{ padding: 10, color: theme.textSecondary }}>{x.credito}</td>
                    <td data-etiqueta="Operador" style={{ padding: 10, color: theme.textSecondary }}>{x.operador_nombre}</td>
                    <td data-etiqueta="Fecha" style={{ padding: 10, color: theme.textSecondary }}>{fecha(x.fecha)}</td>
                    <td data-etiqueta="Revisión" style={{ padding: 10 }}><ChipRevision estado={x.revision} /></td>
                    <td style={{ padding: 10, textAlign: 'right' }}>
                      {editable && (
                        <div style={{ display: 'inline-flex', gap: 6, alignItems: 'center', flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                          <Selector value="" aria-label="Mover a otra fase" onChange={(e) => { const v = e.target.value; if (v) mover([x.id], v === '__sin' ? null : v, v === '__sin' ? 'Quedó sin fase.' : `Movido a ${nombreFase(v)}.`); }}
                            style={{ border: `1px solid ${theme.border}`, borderRadius: 8, padding: '5px 6px', fontSize: 12.5, backgroundColor: theme.inputBg, color: theme.textPrimary }}>
                            <option value="">Mover a…</option>
                            {fasesOpc.filter((f) => f.id !== abierta).map((f) => <option key={f.id} value={f.id}>{f.nombre}</option>)}
                            {esFase && <option value="__sin">Sin fase</option>}
                          </Selector>
                          {esFase && <button type="button" onClick={() => mover([x.id], null, 'Quedó sin fase.')} style={{ ...boton(false), padding: '5px 8px', fontSize: 12, color: '#b91c1c' }}>Quitar</button>}
                        </div>
                      )}
                      {!editable && x.puede_revisar && <button type="button" className="boton-barra" onClick={() => revisar(x.id)} style={{ backgroundColor: theme.accent, color: '#fff', borderColor: theme.accent }}>Revisar</button>}
                    </td>
                  </tr>
                ))}
                {!filas.length && <tr><td colSpan={6} style={{ padding: 20, textAlign: 'center', color: theme.textSecondary }}>{detalle.expedientes.length ? 'Nada coincide con la búsqueda.' : 'Esta fase no tiene expedientes todavía.'}</td></tr>}
              </tbody>
            </table>
            <Paginador pagina={paginaVista} total={filas.length} porPagina={POR_PAGINA} onCambio={setPagina} destino={tablaRef} />
          </div>
        </>
      )}
      {ventanaForm}
      {agregar && (
        <Ventana titulo={`Agregar expedientes a ${detalle?.fase?.nombre || ''}`} onCerrar={() => setAgregar(null)} ancho={680}>
          <p style={{ margin: 0, fontSize: 13, color: theme.textSecondary }}>Se toman de los expedientes del sistema (no se duplican). Si alguno ya estaba en otra fase, se cambia a esta.</p>
          <label className="usuarios-buscar" style={{ borderColor: theme.border, backgroundColor: theme.inputBg, flex: '0 0 auto', width: 'auto', maxWidth: 'none' }}>
            <Search size={15} color={theme.textSecondary} />
            <input type="search" autoFocus value={agregar.busca} onChange={(e) => setAgregar({ ...agregar, busca: e.target.value })} placeholder="Buscar nombre, crédito u operador…" aria-label="Buscar" style={{ color: theme.textPrimary }} />
          </label>
          <div style={{ overflow: 'auto', border: `1px solid ${theme.border}`, borderRadius: 10, minHeight: 120, flex: '1 1 auto' }}>
            {!agregar.todos ? <p style={{ padding: 16, color: theme.textSecondary, display: 'flex', gap: 8, alignItems: 'center', margin: 0 }}><Loader2 size={16} className="girando" /> Cargando…</p> : (() => {
              const q = sinAcentos(agregar.busca.trim());
              const opciones = agregar.todos.filter((x) => x.fase_id !== abierta && (!q || coincide(x, q)));
              return (
                <>
                  {opciones.slice(0, 200).map((x) => (
                    <label key={x.id} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '9px 12px', borderBottom: `1px solid ${theme.border}`, fontSize: 13.5, cursor: 'pointer', color: theme.textPrimary }}>
                      <input type="checkbox" checked={!!agregar.marcados[x.id]} onChange={() => setAgregar({ ...agregar, marcados: { ...agregar.marcados, [x.id]: !agregar.marcados[x.id] } })} />
                      <span style={{ flex: 1, minWidth: 0 }}><b>{x.nombre || '(sin nombre)'}</b><span style={{ display: 'block', fontSize: 12, color: theme.textSecondary }}>Crédito {x.credito} · {x.operador_nombre}</span></span>
                      {x.fase_id ? <span style={chipFase}>{nombreFase(x.fase_id) || 'Otra fase'}</span> : <span style={{ fontSize: 11.5, color: theme.textSecondary }}>Sin fase</span>}
                    </label>
                  ))}
                  {opciones.length > 200 && <p style={{ padding: 10, margin: 0, fontSize: 12, color: theme.textSecondary }}>Se muestran 200 de {opciones.length}: busca para encontrar los demás.</p>}
                  {!opciones.length && <p style={{ padding: 16, margin: 0, color: theme.textSecondary }}>No hay expedientes con esa búsqueda.</p>}
                </>
              );
            })()}
          </div>
          {(() => {
            const ids = Object.keys(agregar.marcados).filter((k) => agregar.marcados[k]);
            return (
              <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', alignItems: 'center' }}>
                <span style={{ marginRight: 'auto', fontSize: 13, color: theme.textSecondary }}>{ids.length} marcado(s)</span>
                <button type="button" onClick={() => setAgregar(null)} style={boton(false)}>Cancelar</button>
                <button type="button" disabled={!ids.length} onClick={async () => { await mover(ids, abierta, `${ids.length} expediente(s) agregado(s) a ${detalle.fase.nombre}.`); setAgregar(null); }} style={{ ...boton(true), opacity: ids.length ? 1 : 0.5 }}>Agregar a la fase</button>
              </div>
            );
          })()}
        </Ventana>
      )}
    </div>
  );
}
