import { AlertTriangle, ArrowLeft, CheckCircle2, FileSearch, PencilLine, RefreshCw, ClipboardCheck, FileText, Loader2, MessageSquarePlus, RotateCcw, Search, Send, Trash2, X } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { useApp } from '../AppContext';
import { etiquetaDe } from '../camposExpediente';
import { avisar, confirmar } from '../ui/notificaciones';
import { COLORES_SUBRAYADO } from '../ui/subrayados';
import Paginador from './Paginador';
import Selector from './Selector';
import VisorDocumentos from './VisorDocumentos';
import WordMarcado from './WordMarcado';
import ChipRevision from './ChipRevision';
import { ESTADOS_REVISION } from '../revisionEstados';

// Revisión de expedientes: bandeja del revisor (los de sus operadores asignados; el admin ve todos) y la pantalla
// para revisar uno: el Word y los PDF con subrayados, las alertas del sistema, las observaciones y la decisión.

const ESTADOS_OBS = {
  pendiente: { texto: 'Pendiente', color: '#b45309', fondo: '#fffbeb' },
  atendida: { texto: 'Atendida', color: '#1d4ed8', fondo: '#eff6ff' },
  cerrada: { texto: 'Cerrada', color: '#15803d', fondo: '#f0fdf4' },
};
const CAMPOS = ['nombre_acreditado', 'nombre_conyuge', 'numero_credito', 'monto_credito', 'numero_escritura', 'fecha_escritura',
  'notario_origen_completo', 'folio_real', 'oficina_registral', 'datos_inmueble', 'numero_carta', 'fecha_expedicion', 'fecha_liquidacion', 'plantilla_seleccionada'];
const POR_PAGINA = 25;
const FILTROS = [['todos', 'Todos'], ['pendiente', 'Pendientes'], ['con_observaciones', 'Con observaciones'], ['corregido', 'Corregidos'], ['aprobado', 'Aprobados']];
const norm = (t) => String(t || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
const fecha = (iso) => { const d = iso ? new Date(iso) : null; return d && !Number.isNaN(d.getTime()) ? d.toLocaleDateString('es-MX') : ''; };

export default function TabRevision() {
  const { theme, revisionAbrir, setRevisionAbrir } = useApp();
  const [datos, setDatos] = useState(null); // {expedientes, operadores, sin_asignar}
  const [operador, setOperador] = useState('');
  const [filtro, setFiltro] = useState('todos');
  const [busca, setBusca] = useState('');
  const [abierto, setAbierto] = useState(null); // id
  const [pagina, setPagina] = useState(1);
  const tablaRef = useRef(null);

  const cargar = () => api.get('/revision/bandeja', { params: operador ? { operador } : {}, timeout: 0 })
    .then((r) => setDatos(r.data)).catch((e) => { setDatos({ expedientes: [], operadores: [] }); avisar.error(e.response?.data?.detail || 'No se pudo cargar la bandeja.'); });
  useEffect(() => { cargar(); }, [operador]); // eslint-disable-line react-hooks/exhaustive-deps

  const lista = useMemo(() => (datos?.expedientes || [])
    .filter((x) => filtro === 'todos' || x.revision === filtro)
    .filter((x) => !busca.trim() || norm(`${x.nombre} ${x.credito} ${x.operador_nombre}`).includes(norm(busca.trim()))), [datos, filtro, busca]);
  const cuenta = (k) => (datos?.expedientes || []).filter((x) => k === 'todos' || x.revision === k).length;
  const paginaVista = Math.min(pagina, Math.max(1, Math.ceil(lista.length / POR_PAGINA)));
  const filtrar = (k) => { setFiltro(k); setPagina(1); };

  // Desde una notificación se abre ese expediente
  const idAbierto = abierto || revisionAbrir;
  if (idAbierto) return <RevisionExpediente key={idAbierto} id={idAbierto} onVolver={() => { setAbierto(null); setRevisionAbrir?.(null); cargar(); }} />;

  const tarjeta = { backgroundColor: theme.cardBg, border: `1px solid ${theme.border}`, borderRadius: 16, padding: 20 };
  return (
    <div className="tab-revision" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={tarjeta}>
        <h2 style={{ margin: 0, fontSize: 20, color: theme.textPrimary, display: 'flex', gap: 10, alignItems: 'center' }}><ClipboardCheck size={22} color={theme.accent} /> Bandeja de revisión</h2>
        <p style={{ margin: '4px 0 0', fontSize: 13, color: theme.textSecondary }}>Expedientes de tus operadores asignados. El sistema marca las posibles fallas; tú revisas, subrayas y haces observaciones sin cambiar el expediente.</p>
        {datos?.sin_asignar && (
          <div style={{ marginTop: 14, padding: '12px 14px', borderRadius: 12, backgroundColor: '#fffbeb', color: '#92400e', border: '1px solid #fde68a', fontSize: 13.5 }}>
            Todavía no tienes operadores asignados. Pídele a un administrador que te los asigne en Usuarios → Revisores.
          </div>
        )}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 12, marginTop: 16 }}>
          {[['pendiente', 'Por revisar'], ['con_observaciones', 'Con observaciones'], ['corregido', 'Corregidos, por confirmar'], ['aprobado', 'Aprobados']].map(([k, t]) => (
            <div key={k} style={{ border: `1px solid ${theme.border}`, borderRadius: 12, padding: 12 }}>
              <div style={{ fontSize: 11.5, fontWeight: 700, color: ESTADOS_REVISION[k].color }}>{t.toUpperCase()}</div>
              <div style={{ fontSize: 26, fontWeight: 700, color: theme.textPrimary }}>{datos ? cuenta(k) : '…'}</div>
            </div>
          ))}
        </div>
      </div>

      <div style={tarjeta}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', marginBottom: 12 }}>
          {FILTROS.map(([k, t]) => (
            <button key={k} type="button" className={`chip-dato chip-filtro-lote ${filtro === k ? 'activo' : ''}`} aria-pressed={filtro === k} onClick={() => filtrar(k)}
              style={{ backgroundColor: theme.subtleBg, borderColor: theme.border, color: theme.textPrimary }}>{t} <b>{datos ? cuenta(k) : ''}</b></button>
          ))}
          <Selector value={operador} onChange={(e) => { setOperador(e.target.value); setPagina(1); }} aria-label="Operador"
            style={{ border: `1px solid ${theme.border}`, borderRadius: 8, backgroundColor: theme.inputBg, color: theme.textPrimary, fontSize: 13, padding: '6px 8px' }}>
            <option value="">Todos los operadores</option>
            {(datos?.operadores || []).map((o) => <option key={o.usuario} value={o.usuario}>{o.nombre}</option>)}
          </Selector>
          <label className="usuarios-buscar" style={{ borderColor: theme.border, backgroundColor: theme.inputBg, marginLeft: 'auto' }}>
            <Search size={15} color={theme.textSecondary} />
            <input type="search" value={busca} onChange={(e) => { setBusca(e.target.value); setPagina(1); }} placeholder="Buscar nombre, crédito u operador…" aria-label="Buscar" style={{ color: theme.textPrimary }} />
            {busca && <button type="button" className="quitar-archivo" onClick={() => setBusca('')} aria-label="Limpiar búsqueda"><X size={13} /></button>}
          </label>
        </div>
        {!datos ? (
          <p style={{ color: theme.textSecondary, display: 'flex', gap: 8, alignItems: 'center' }}><Loader2 size={16} className="girando" /> Cargando…</p>
        ) : (
          <div ref={tablaRef} style={{ overflowX: 'auto', scrollMarginTop: 80 }}>
            <table className="tabla-tarjetas tabla-revision" style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13.5 }}>
              <thead><tr style={{ textAlign: 'left', color: theme.textSecondary, fontSize: 12 }}>
                <th style={{ padding: 10 }}>Acreditado</th><th style={{ padding: 10 }}>Operador</th><th style={{ padding: 10 }}>Crédito</th><th style={{ padding: 10 }}>Fecha</th><th style={{ padding: 10 }}>Alertas del sistema</th><th style={{ padding: 10 }}>Revisión</th><th />
              </tr></thead>
              <tbody>
                {lista.slice((paginaVista - 1) * POR_PAGINA, paginaVista * POR_PAGINA).map((x) => (
                  <tr key={x.id} style={{ borderTop: `1px solid ${theme.border}` }}>
                    <td className="celda-titulo" style={{ padding: 10, fontWeight: 600, color: theme.textPrimary }}>{x.nombre || '(sin nombre)'}</td>
                    <td data-etiqueta="Operador" style={{ padding: 10, color: theme.textSecondary }}>{x.operador_nombre}</td>
                    <td data-etiqueta="Crédito" style={{ padding: 10, color: theme.textSecondary }}>{x.credito}</td>
                    <td data-etiqueta="Fecha" style={{ padding: 10, color: theme.textSecondary }}>{fecha(x.fecha)}</td>
                    <td data-etiqueta="Alertas" style={{ padding: 10 }}>
                      {x.alertas.length === 0 ? <span style={{ color: '#15803d', fontSize: 12, fontWeight: 600 }}>Sin alertas</span> : (
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                          {x.alertas.slice(0, 3).map((a) => <span key={a} style={{ fontSize: 11, fontWeight: 600, background: '#fef2f2', color: '#b91c1c', border: '1px solid #fecaca', borderRadius: 99, padding: '2px 8px' }}>{a}</span>)}
                          {x.alertas.length > 3 && <span style={{ fontSize: 11, color: theme.textSecondary }}>+{x.alertas.length - 3}</span>}
                        </div>
                      )}
                    </td>
                    <td data-etiqueta="Revisión" style={{ padding: 10 }}><ChipRevision estado={x.revision} extra={x.pendientes ? `${x.pendientes} pend.` : (x.atendidas ? `${x.atendidas} atendida(s)` : '')} /></td>
                    <td style={{ padding: 10, textAlign: 'right' }}>
                      <button type="button" className="boton-barra" onClick={() => setAbierto(x.id)} style={{ backgroundColor: theme.accent, color: '#fff', borderColor: theme.accent }}>Revisar</button>
                    </td>
                  </tr>
                ))}
                {!lista.length && <tr><td colSpan={7} style={{ padding: 20, textAlign: 'center', color: theme.textSecondary }}>No hay expedientes con ese filtro.</td></tr>}
              </tbody>
            </table>
            <Paginador pagina={paginaVista} total={lista.length} porPagina={POR_PAGINA} onCambio={setPagina} destino={tablaRef} />
          </div>
        )}
      </div>
    </div>
  );
}

function RevisionExpediente({ id, onVolver }) {
  const { theme, puedeServidor } = useApp();
  const [d, setD] = useState(null);
  const [vista, setVista] = useState('word');
  const [color, setColor] = useState('amarillo');
  const [marcas, setMarcas] = useState([]);
  const [seleccion, setSeleccion] = useState(null);
  const [campo, setCampo] = useState('');
  const [texto, setTexto] = useState('');
  const [ligar, setLigar] = useState(true);
  const [pdfs, setPdfs] = useState(null); // File[] | 'sin' | null
  const [ocupado, setOcupado] = useState(false);

  // Cotejo del Word contra la carta y la constancia guardadas
  const [cotejo, setCotejo] = useState(null); // null | { estado: 'cargando' | 'listo' | 'sin_pdf' | 'sin_almacen' | 'error', ... }
  const cotejar = (forzar = false) => {
    setCotejo({ estado: 'cargando' });
    api.get(`/revision/${id}/cotejo`, { params: forzar ? { forzar: 1 } : {}, timeout: 0 })
      .then((r) => setCotejo(r.data))
      .catch(() => setCotejo({ estado: 'error', mensaje: 'No se pudo comparar con los PDF.' }));
  };
  const cargar = () => api.get(`/revision/${id}`).then((r) => {
    setD(r.data); setMarcas(r.data.marcas_word || []);
    if (!r.data.cotejo_activo) setCotejo(null);
    else if (Array.isArray(r.data.alertas_pdf)) setCotejo({ estado: 'listo', alertas: r.data.alertas_pdf });
    else cotejar();
  }).catch((e) => avisar.error(e.response?.data?.detail || 'No se pudo abrir el expediente.'));
  useEffect(() => { cargar(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  // Los PDF guardados (carta y constancia), si el almacenamiento está configurado
  const conAlmacen = puedeServidor('documentos');
  useEffect(() => {
    if (vista !== 'pdf' || pdfs !== null || !conAlmacen) return;
    (async () => {
      try {
        const r = await api.get(`/expedientes/${id}/documentos`);
        const docs = r.data?.documentos || [];
        const archivos = [];
        for (const doc of docs) {
          const b = await api.get(`/documentos/${doc.id}/archivo`, { responseType: 'blob', timeout: 0 });
          archivos.push(new File([b.data], doc.nombre || `${doc.tipo}.pdf`, { type: 'application/pdf' }));
        }
        setPdfs(archivos.length ? archivos : 'sin');
      } catch { setPdfs('sin'); }
    })();
  }, [vista, pdfs, id, conAlmacen]);

  const guardarMarcas = async (nuevas) => {
    setMarcas(nuevas);
    try { await api.put(`/revision/${id}/marcas-word`, { marcas: nuevas }); } catch { avisar.error('No se pudo guardar el subrayado.'); }
  };
  const obs = d?.observaciones || [];
  const todasAlertas = [...(d?.alertas || []), ...(cotejo?.estado === 'listo' ? (cotejo.alertas || []) : [])];
  const numeroDe = Object.fromEntries(obs.map((o, i) => [o.id, i + 1]));
  const titulos = Object.fromEntries(obs.filter((o) => o.marca?.id).map((o) => [o.marca.id, `Observación ${numeroDe[o.id]}: ${o.texto}`]));
  const marcaSel = marcas.find((m) => m.id === seleccion);

  const agregar = async () => {
    if (!texto.trim()) { avisar.aviso('Escribe la observación.'); return; }
    setOcupado(true);
    try {
      await api.post(`/revision/${id}/observaciones`, { campo: campo ? etiquetaDe(campo) : '', texto, documento: ligar && marcaSel ? 'word' : '', marca: ligar && marcaSel ? marcaSel : null });
      setTexto(''); setCampo('');
      await cargar();
    } catch (e) { avisar.error(e.response?.data?.detail || 'No se pudo agregar.'); } finally { setOcupado(false); }
  };
  // Corregir o eliminar una observación (también ya enviada)
  const [editando, setEditando] = useState(null); // { id, texto }
  const guardarEdicion = async () => {
    if (!editando?.texto.trim()) { avisar.aviso('Escribe la observación.'); return; }
    setOcupado(true);
    try { await api.put(`/revision/observaciones/${editando.id}`, { texto: editando.texto }); setEditando(null); avisar.exito('Observación corregida.'); await cargar(); }
    catch (e) { avisar.error(e.response?.data?.detail || 'No se pudo guardar.'); } finally { setOcupado(false); }
  };
  const eliminar = async (o) => {
    if (o.enviada && !(await confirmar('Se quita también para el dueño del expediente.', { titulo: '¿Eliminar esta observación?', textoConfirmar: 'Eliminar', peligro: true }))) return;
    await accion(() => api.delete(`/revision/observaciones/${o.id}`), 'Observación eliminada.');
  };
  const accion = async (fn, ok) => {
    setOcupado(true);
    try { await fn(); await cargar(); if (ok) avisar.exito(ok); } catch (e) { avisar.error(e.response?.data?.detail || 'No se pudo.'); } finally { setOcupado(false); }
  };
  const decidir = async (decision) => {
    const nuevas = obs.filter((o) => o.estado === 'pendiente' && !o.enviada).length;
    const texto2 = decision === 'aprobar'
      ? 'Se aprobará el expediente y se cerrarán sus observaciones. Al dueño le llega el aviso.'
      : `Se enviarán ${nuevas || 'las'} observación(es) al dueño del expediente (${d.operador_nombre}). Le llega un aviso para corregirlo.`;
    if (!(await confirmar(texto2, { titulo: decision === 'aprobar' ? 'Aprobar' : 'Enviar con observaciones', textoConfirmar: decision === 'aprobar' ? 'Aprobar' : 'Enviar' }))) return;
    accion(() => api.post(`/revision/${id}/decision`, { decision }), decision === 'aprobar' ? 'Expediente aprobado.' : 'Observaciones enviadas.');
  };

  if (!d) return <p style={{ color: theme.textSecondary, display: 'flex', gap: 8, alignItems: 'center' }}><Loader2 size={16} className="girando" /> Abriendo…</p>;
  const ex = d.expediente || {};
  const dx = ex.datos_extraidos || {};
  const abiertas = obs.filter((o) => o.estado === 'pendiente').length;
  const tarjeta = { backgroundColor: theme.cardBg, border: `1px solid ${theme.border}`, borderRadius: 16 };
  const pestana = (k) => ({ borderRadius: 9, padding: '7px 12px', fontWeight: 600, fontSize: 13, cursor: 'pointer', border: `1px solid ${vista === k ? theme.accent : theme.border}`, backgroundColor: vista === k ? theme.accent : theme.cardBg, color: vista === k ? '#fff' : theme.textPrimary });

  return (
    <div className="revision-expediente" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center' }}>
        <button type="button" className="boton-barra" onClick={onVolver} style={{ backgroundColor: theme.cardBg, color: theme.textPrimary, borderColor: theme.border }}><ArrowLeft size={15} /> Bandeja</button>
        <div style={{ minWidth: 0 }}>
          <h2 style={{ margin: 0, fontSize: 19, color: theme.textPrimary }}>{dx.nombre_acreditado || '(sin nombre)'}</h2>
          <div style={{ fontSize: 13, color: theme.textSecondary }}>Crédito {ex.numero_credito} · hecho por <b>{d.operador_nombre}</b> el {ex.fecha}{d.revisor ? ` · última revisión: ${d.revisor}` : ''}</div>
        </div>
        <div className="revision-cabeza-chips">
          <ChipRevision estado={d.estado} />
          <span style={{ fontSize: 12, fontWeight: 600, color: '#1d4ed8', background: '#eff6ff', border: '1px solid #bfdbfe', borderRadius: 99, padding: '4px 10px' }}>Solo lectura: aquí no se cambian datos ni el Word</span>
        </div>
      </div>

      <div className="revision-cuerpo" style={{ display: 'flex', flexWrap: 'wrap', gap: 14, alignItems: 'flex-start' }}>
        <section className="revision-visor" style={{ ...tarjeta, flex: '999 1 600px', minWidth: 0, overflow: 'hidden' }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center', padding: 10, borderBottom: `1px solid ${theme.border}` }}>
            <button type="button" onClick={() => setVista('word')} style={pestana('word')}><FileText size={13} /> Word de Folios</button>
            <button type="button" onClick={() => setVista('pdf')} style={pestana('pdf')}>Carta y constancia (PDF)</button>
            {vista === 'word' && (
              <span style={{ marginLeft: 'auto', display: 'inline-flex', gap: 6, alignItems: 'center', fontSize: 12, color: theme.textSecondary }}>
                Color
                {COLORES_SUBRAYADO.map((c) => (
                  <button key={c.id} type="button" aria-label={`Subrayar en ${c.nombre}`} aria-pressed={color === c.id} onClick={() => setColor(c.id)}
                    style={{ width: 22, height: 22, borderRadius: '50%', cursor: 'pointer', backgroundColor: c.color, border: color === c.id ? '3px solid #0f172a' : '1px solid #cbd5e1' }} />
                ))}
              </span>
            )}
          </div>
          {vista === 'word' ? (
            <>
              <div style={{ padding: '6px 12px', fontSize: 12, color: theme.textSecondary }}>Selecciona texto del Word y da «Subrayar». Da clic en un subrayado para ligarlo a una observación o quitarlo.</div>
              <WordMarcado key={id} expedienteId={id} marcas={marcas} editable={d.puede_revisar} color={color} onMarcas={guardarMarcas} seleccion={seleccion} onSeleccion={setSeleccion} titulos={titulos} />
            </>
          ) : !conAlmacen ? (
            <p style={{ padding: 20, color: theme.textSecondary }}>El almacenamiento de PDF no está configurado en el sistema.</p>
          ) : pdfs === null ? (
            <p style={{ padding: 20, color: theme.textSecondary, display: 'flex', gap: 8, alignItems: 'center' }}><Loader2 size={16} className="girando" /> Abriendo los PDF…</p>
          ) : pdfs === 'sin' ? (
            <p style={{ padding: 20, color: theme.textSecondary }}>Este expediente no tiene PDF guardados en el sistema.</p>
          ) : (
            <div className="revision-visor-pdf" style={{ padding: 8 }}><VisorDocumentos archivos={pdfs} actos={[]} destino={null} /></div>
          )}
        </section>

        <aside style={{ flex: '1 1 360px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div style={{ ...tarjeta, padding: 14, borderColor: todasAlertas.length ? '#fecaca' : theme.border }}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', fontWeight: 700, fontSize: 14, color: todasAlertas.length ? '#b91c1c' : '#15803d' }}>
              {todasAlertas.length ? <AlertTriangle size={16} /> : <CheckCircle2 size={16} />} Alertas del sistema ({todasAlertas.length})
            </div>
            {todasAlertas.length === 0 && cotejo?.estado !== 'cargando' && <div style={{ fontSize: 13, color: theme.textSecondary, marginTop: 6 }}>El sistema no encontró posibles fallas.</div>}
            <ul style={{ listStyle: 'none', margin: '8px 0 0', padding: 0, display: 'flex', flexDirection: 'column', gap: 6 }}>
              {todasAlertas.map((a) => (
                <li key={`${a.id}-${a.campo || ''}`} style={{ fontSize: 13, background: '#fef2f2', color: '#7f1d1d', borderRadius: 9, padding: '8px 10px' }}>
                  <b>{a.titulo}.</b> {a.detalle}
                  {a.id === 'pdf' && d.puede_revisar && (
                    <button type="button" onClick={() => { setCampo(CAMPOS.includes(a.campo) ? a.campo : ''); setTexto(`${a.titulo}. ${a.detalle}`); }}
                      style={{ display: 'inline-flex', alignItems: 'center', gap: 4, marginLeft: 6, border: '1px solid #fecaca', background: '#fff', color: '#b91c1c', borderRadius: 7, padding: '2px 7px', fontSize: 11.5, fontWeight: 600, cursor: 'pointer' }}
                      title="Pasar esta diferencia a una observación">
                      <PencilLine size={12} /> Anotar
                    </button>
                  )}
                </li>
              ))}
            </ul>
            {cotejo && (
              <div style={{ marginTop: 10, paddingTop: 10, borderTop: `1px solid ${theme.border}`, fontSize: 12, color: theme.textSecondary, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                {cotejo.estado === 'cargando' && <><Loader2 size={14} className="girando" /> Comparando el Word con la carta y la constancia… (si están escaneadas puede tardar)</>}
                {cotejo.estado === 'listo' && (
                  <>
                    <FileSearch size={14} />
                    <span style={{ flex: '1 1 200px', minWidth: 0 }}>
                      Comparado con los PDF{cotejo.revisados ? `: ${cotejo.revisados.length} datos revisados` : ''}{cotejo.word_subido ? ' (Word subido por el personal)' : ''}.
                      {cotejo.sin_leer?.length ? ` No se pudo leer del PDF: ${cotejo.sin_leer.join(', ')}.` : ''}
                    </span>
                  </>
                )}
                {cotejo.estado === 'sin_pdf' && <><FileSearch size={14} /> <span style={{ flex: 1 }}>No tiene PDF guardados: no se puede comparar con la carta ni la constancia.</span></>}
                {cotejo.estado === 'sin_almacen' && <><FileSearch size={14} /> <span style={{ flex: 1 }}>El almacenamiento de PDF no está configurado: no se compara con los PDF.</span></>}
                {cotejo.estado === 'error' && <><AlertTriangle size={14} color="#b45309" /> <span style={{ flex: 1, color: '#b45309' }}>{cotejo.mensaje || 'No se pudo comparar con los PDF.'}</span></>}
                {cotejo.estado !== 'cargando' && cotejo.estado !== 'sin_almacen' && (
                  <button type="button" onClick={() => cotejar(true)} style={{ display: 'inline-flex', alignItems: 'center', gap: 4, border: `1px solid ${theme.border}`, background: theme.cardBg, color: theme.textPrimary, borderRadius: 7, padding: '3px 8px', fontSize: 11.5, cursor: 'pointer' }}>
                    <RefreshCw size={12} /> Volver a comparar
                  </button>
                )}
              </div>
            )}
          </div>

          <div style={{ ...tarjeta, padding: 14, display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div style={{ fontWeight: 700, fontSize: 14, color: theme.textPrimary }}>Observaciones ({obs.length})</div>
            {obs.map((o) => {
              const e = ESTADOS_OBS[o.estado] || ESTADOS_OBS.pendiente;
              return (
                <div key={o.id} style={{ border: `1px solid ${theme.border}`, borderRadius: 10, padding: 10, fontSize: 13, color: theme.textPrimary }}>
                  <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                    <span style={{ width: 20, height: 20, borderRadius: '50%', background: theme.accent, color: '#fff', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', fontSize: 11, fontWeight: 700 }}>{numeroDe[o.id]}</span>
                    <b>{o.campo || 'General'}</b>
                    <span style={{ marginLeft: 'auto', fontSize: 11, fontWeight: 700, color: e.color, background: e.fondo, borderRadius: 99, padding: '2px 8px' }}>{o.enviada || o.estado !== 'pendiente' ? e.texto : 'Sin enviar'}</span>
                  </div>
                  {editando?.id === o.id ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6, margin: '6px 0' }}>
                      <textarea rows={3} value={editando.texto} onChange={(ev) => setEditando({ ...editando, texto: ev.target.value })} aria-label="Corregir la observación" autoFocus
                        style={{ border: `1px solid ${theme.border}`, borderRadius: 8, padding: 8, backgroundColor: theme.inputBg, color: theme.textPrimary, font: 'inherit', fontSize: 13, resize: 'vertical' }} />
                      <div style={{ display: 'flex', gap: 6 }}>
                        <button type="button" disabled={ocupado} onClick={guardarEdicion} style={{ border: 'none', background: theme.accent, color: '#fff', borderRadius: 8, padding: '5px 10px', fontSize: 12, fontWeight: 600, cursor: 'pointer' }}>Guardar</button>
                        <button type="button" onClick={() => setEditando(null)} style={{ border: `1px solid ${theme.border}`, background: theme.cardBg, color: theme.textPrimary, borderRadius: 8, padding: '5px 10px', fontSize: 12, cursor: 'pointer' }}>Cancelar</button>
                      </div>
                    </div>
                  ) : <div style={{ margin: '6px 0' }}>{o.texto}</div>}
                  {o.marca?.texto && (
                    <button type="button" onClick={() => { setVista('word'); setSeleccion(o.marca.id); }} style={{ border: 'none', background: 'none', padding: 0, color: theme.accent, cursor: 'pointer', fontSize: 12, textAlign: 'left' }}>
                      Subrayado: «{o.marca.texto.length > 70 ? `${o.marca.texto.slice(0, 70)}…` : o.marca.texto}»
                    </button>
                  )}
                  {o.respuesta && <div style={{ fontSize: 12, color: '#1d4ed8', marginTop: 4 }}>Respuesta de {o.atendida_por}: {o.respuesta}</div>}
                  {d.puede_revisar && (
                    <div style={{ display: 'flex', gap: 6, marginTop: 6, flexWrap: 'wrap' }}>
                      {o.estado !== 'cerrada' && editando?.id !== o.id && <button type="button" disabled={ocupado} onClick={() => setEditando({ id: o.id, texto: o.texto })} style={{ border: `1px solid ${theme.border}`, background: theme.cardBg, color: theme.textPrimary, borderRadius: 8, padding: '4px 8px', fontSize: 12, cursor: 'pointer', display: 'inline-flex', gap: 4, alignItems: 'center' }}><PencilLine size={12} /> Editar</button>}
                      <button type="button" disabled={ocupado} onClick={() => eliminar(o)} style={{ border: `1px solid ${theme.border}`, background: theme.cardBg, color: '#b91c1c', borderRadius: 8, padding: '4px 8px', fontSize: 12, cursor: 'pointer', display: 'inline-flex', gap: 4, alignItems: 'center' }}><Trash2 size={12} /> Eliminar</button>
                      {o.estado === 'atendida' && <button type="button" disabled={ocupado} onClick={() => accion(() => api.post(`/revision/observaciones/${o.id}/cerrar`), 'Observación cerrada.')} style={{ border: 'none', background: '#15803d', color: '#fff', borderRadius: 8, padding: '4px 8px', fontSize: 12, cursor: 'pointer' }}>Confirmar y cerrar</button>}
                      {o.estado !== 'pendiente' && <button type="button" disabled={ocupado} onClick={() => accion(() => api.post(`/revision/observaciones/${o.id}/reabrir`), 'Observación reabierta: se le avisó al dueño.')} style={{ border: `1px solid ${theme.border}`, background: theme.cardBg, color: theme.textPrimary, borderRadius: 8, padding: '4px 8px', fontSize: 12, cursor: 'pointer', display: 'inline-flex', gap: 4, alignItems: 'center' }}><RotateCcw size={12} /> Reabrir</button>}
                    </div>
                  )}
                </div>
              );
            })}
            {d.puede_revisar && (
              <>
                <label htmlFor="obs-campo" style={{ fontSize: 12, fontWeight: 600, color: theme.textSecondary, marginTop: 4 }}>Dato</label>
                <Selector id="obs-campo" value={campo} onChange={(e) => setCampo(e.target.value)} style={{ border: `1px solid ${theme.border}`, borderRadius: 8, padding: 8, backgroundColor: theme.inputBg, color: theme.textPrimary, fontSize: 13 }}>
                  <option value="">General</option>
                  {CAMPOS.map((c) => <option key={c} value={c}>{etiquetaDe(c)}</option>)}
                </Selector>
                <label htmlFor="obs-texto" style={{ fontSize: 12, fontWeight: 600, color: theme.textSecondary }}>Observación</label>
                <textarea id="obs-texto" rows={3} value={texto} onChange={(e) => setTexto(e.target.value)} placeholder="Qué hay que corregir…"
                  style={{ border: `1px solid ${theme.border}`, borderRadius: 8, padding: 8, backgroundColor: theme.inputBg, color: theme.textPrimary, font: 'inherit', fontSize: 13, resize: 'vertical' }} />
                {marcaSel && (
                  <label style={{ display: 'flex', gap: 6, alignItems: 'center', fontSize: 12.5, color: theme.textPrimary }}>
                    <input type="checkbox" checked={ligar} onChange={(e) => setLigar(e.target.checked)} /> Ligar al subrayado «{marcaSel.texto.slice(0, 40)}{marcaSel.texto.length > 40 ? '…' : ''}»
                  </label>
                )}
                <button type="button" disabled={ocupado} onClick={agregar} className="boton-barra" style={{ backgroundColor: theme.subtleBg, color: theme.textPrimary, borderColor: theme.border, justifyContent: 'center' }}>
                  <MessageSquarePlus size={15} /> Agregar observación
                </button>
              </>
            )}
          </div>

          {d.puede_revisar && (
            <div className="revision-decision" style={{ display: 'flex', gap: 8, '--fondo-decision': theme.cardBg, '--borde-decision': theme.border }}>
              <button type="button" disabled={ocupado} onClick={() => decidir('aprobar')} style={{ flex: 1, border: 'none', borderRadius: 10, padding: 12, fontWeight: 700, fontSize: 14, cursor: 'pointer', backgroundColor: '#15803d', color: '#fff', display: 'inline-flex', gap: 6, alignItems: 'center', justifyContent: 'center' }}><CheckCircle2 size={16} /> Aprobar</button>
              <button type="button" disabled={ocupado || !abiertas} onClick={() => decidir('observaciones')} title={abiertas ? '' : 'Agrega al menos una observación'}
                style={{ flex: 1.4, border: 'none', borderRadius: 10, padding: 12, fontWeight: 700, fontSize: 14, cursor: abiertas ? 'pointer' : 'not-allowed', backgroundColor: abiertas ? '#b45309' : '#e2e8f0', color: abiertas ? '#fff' : '#64748b', display: 'inline-flex', gap: 6, alignItems: 'center', justifyContent: 'center' }}>
                <Send size={15} /> Enviar con observaciones ({abiertas})
              </button>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
