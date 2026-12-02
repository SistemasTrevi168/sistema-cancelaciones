import { createPortal } from 'react-dom';
import { CheckCircle2, ClipboardCheck, Loader2, Pencil, Send, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import { useApp } from '../AppContext';
import { avisar } from '../ui/notificaciones';
import ChipRevision from './ChipRevision';
import WordMarcado from './WordMarcado';

// Para el dueño del expediente (operador o administrador): las observaciones del revisor. Corrige, marca cada una
// como atendida (con una respuesta opcional) y regresa el expediente a revisión.
export default function ModalRevision({ id, onCerrar, onCambio }) {
  const { theme, iniciarEdicionSingle } = useApp();
  const [d, setD] = useState(null);
  const [respuestas, setRespuestas] = useState({});
  const [verWord, setVerWord] = useState(false);
  const [ocupado, setOcupado] = useState(false);

  const cargar = () => api.get(`/revision/${id}`).then((r) => setD(r.data)).catch((e) => { avisar.error(e.response?.data?.detail || 'No se pudo abrir.'); onCerrar(); });
  useEffect(() => { cargar(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const tecla = (e) => { if (e.key === 'Escape') onCerrar(); };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, [onCerrar]);

  const atender = async (o) => {
    setOcupado(true);
    try { await api.post(`/revision/observaciones/${o.id}/atender`, { respuesta: respuestas[o.id] || '' }); await cargar(); onCambio?.(); }
    catch (e) { avisar.error(e.response?.data?.detail || 'No se pudo.'); } finally { setOcupado(false); }
  };
  const regresar = async () => {
    setOcupado(true);
    try { await api.post(`/revision/${id}/regresar`); avisar.exito('Listo: regresó a revisión como «Corregido».'); await cargar(); onCambio?.(); }
    catch (e) { avisar.error(e.response?.data?.detail || 'No se pudo.'); } finally { setOcupado(false); }
  };

  const obs = d?.observaciones || [];
  const pendientes = obs.filter((o) => o.estado === 'pendiente').length;
  const numero = Object.fromEntries(obs.map((o, i) => [o.id, i + 1]));
  return createPortal(
    <div className="fondo-modal" onMouseDown={(e) => { if (e.target === e.currentTarget) onCerrar(); }}>
      <div className="modal-entrada modal-revision" role="dialog" aria-modal="true" aria-labelledby="titulo-revision"
        style={{ backgroundColor: theme.cardBg, border: `1px solid ${theme.border}`, color: theme.textPrimary, borderRadius: 16, width: 'min(860px, 96vw)', maxHeight: '92vh', overflow: 'auto', padding: 20, boxSizing: 'border-box' }}>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginBottom: 12 }}>
          <ClipboardCheck size={20} color={theme.accent} />
          <div style={{ minWidth: 0, flex: 1 }}>
            <h2 id="titulo-revision" style={{ margin: 0, fontSize: 17 }}>Revisión · {d?.expediente?.datos_extraidos?.nombre_acreditado || '…'}</h2>
            {d && <div style={{ fontSize: 12.5, color: theme.textSecondary }}>{d.revisor ? `Revisado por ${d.revisor}` : 'En revisión'}</div>}
          </div>
          {d && <ChipRevision estado={d.estado} />}
          <button type="button" onClick={onCerrar} aria-label="Cerrar" style={{ border: 'none', background: 'none', color: theme.textSecondary, cursor: 'pointer' }}><X size={18} /></button>
        </div>
        {!d ? <p style={{ display: 'flex', gap: 8, alignItems: 'center', color: theme.textSecondary }}><Loader2 size={16} className="girando" /> Abriendo…</p> : (
          <>
            {d.estado === 'aprobado' && <div style={{ padding: '10px 12px', borderRadius: 10, background: '#f0fdf4', color: '#15803d', border: '1px solid #bbf7d0', fontSize: 13.5, marginBottom: 10, display: 'flex', gap: 6, alignItems: 'center' }}><CheckCircle2 size={15} /> Expediente aprobado.</div>}
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
              {d.es_dueno && iniciarEdicionSingle && (
                <button type="button" className="boton-barra" onClick={() => { onCerrar(); iniciarEdicionSingle(d.expediente); }} style={{ backgroundColor: theme.accent, color: '#fff', borderColor: theme.accent }}><Pencil size={14} /> Corregir el expediente</button>
              )}
              {(d.marcas_word || []).length > 0 && (
                <button type="button" className="boton-barra" onClick={() => setVerWord((v) => !v)} style={{ backgroundColor: theme.cardBg, color: theme.textPrimary, borderColor: theme.border }}>
                  {verWord ? 'Ocultar el Word' : `Ver los subrayados en el Word (${d.marcas_word.length})`}
                </button>
              )}
            </div>
            {verWord && <div style={{ border: `1px solid ${theme.border}`, borderRadius: 12, overflow: 'hidden', marginBottom: 12 }}><WordMarcado key={id} expedienteId={id} marcas={d.marcas_word} /></div>}
            {obs.length === 0 && <p style={{ color: theme.textSecondary, fontSize: 13.5 }}>No hay observaciones.</p>}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {obs.map((o) => (
                <div key={o.id} style={{ border: `1px solid ${o.estado === 'pendiente' ? '#fde68a' : theme.border}`, background: o.estado === 'pendiente' ? '#fffbeb55' : 'transparent', borderRadius: 12, padding: 12, fontSize: 13.5 }}>
                  <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                    <span style={{ width: 22, height: 22, borderRadius: '50%', background: theme.accent, color: '#fff', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', fontSize: 11, fontWeight: 700 }}>{numero[o.id]}</span>
                    <b>{o.campo || 'General'}</b>
                    <span style={{ fontSize: 12, color: theme.textSecondary }}>· {o.revisor_nombre}</span>
                    <span style={{ marginLeft: 'auto', fontSize: 11.5, fontWeight: 700, borderRadius: 99, padding: '2px 8px', color: o.estado === 'pendiente' ? '#b45309' : (o.estado === 'atendida' ? '#1d4ed8' : '#15803d'), background: o.estado === 'pendiente' ? '#fffbeb' : (o.estado === 'atendida' ? '#eff6ff' : '#f0fdf4') }}>
                      {o.estado === 'pendiente' ? 'Pendiente' : o.estado === 'atendida' ? 'Atendida' : 'Cerrada'}
                    </span>
                  </div>
                  <div style={{ margin: '6px 0' }}>{o.texto}</div>
                  {o.marca?.texto && <div style={{ fontSize: 12, color: theme.textSecondary }}>Subrayado en el Word: «{o.marca.texto}»</div>}
                  {o.respuesta && <div style={{ fontSize: 12.5, color: '#1d4ed8', marginTop: 4 }}>Tu respuesta: {o.respuesta}</div>}
                  {o.estado === 'pendiente' && d.es_dueno && (
                    <div style={{ display: 'flex', gap: 8, marginTop: 8, flexWrap: 'wrap' }}>
                      <input aria-label="Respuesta" value={respuestas[o.id] || ''} onChange={(e) => setRespuestas((r) => ({ ...r, [o.id]: e.target.value }))} placeholder="Respuesta (opcional): qué corregiste"
                        style={{ flex: '1 1 260px', border: `1px solid ${theme.border}`, borderRadius: 8, padding: 8, backgroundColor: theme.inputBg, color: theme.textPrimary, font: 'inherit', fontSize: 13 }} />
                      <button type="button" disabled={ocupado} onClick={() => atender(o)} style={{ border: 'none', background: '#15803d', color: '#fff', borderRadius: 8, padding: '8px 12px', fontWeight: 600, fontSize: 13, cursor: 'pointer' }}>Marcar como atendida</button>
                    </div>
                  )}
                </div>
              ))}
            </div>
            {d.es_dueno && d.estado === 'con_observaciones' && (
              <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', borderTop: `1px solid ${theme.border}`, marginTop: 14, paddingTop: 12 }}>
                <span style={{ fontSize: 12.5, color: theme.textSecondary, flex: '1 1 280px' }}>Cuando todas estén atendidas, regrésalo: le llega el aviso al revisor.</span>
                <button type="button" disabled={ocupado || pendientes > 0} onClick={regresar}
                  style={{ border: 'none', borderRadius: 10, padding: '10px 14px', fontWeight: 700, fontSize: 13.5, display: 'inline-flex', gap: 6, alignItems: 'center', cursor: pendientes ? 'not-allowed' : 'pointer', background: pendientes ? '#e2e8f0' : theme.accent, color: pendientes ? '#64748b' : '#fff' }}>
                  <Send size={14} /> Regresar a revisión{pendientes ? ` (faltan ${pendientes})` : ''}
                </button>
              </div>
            )}
          </>
        )}
      </div>
    </div>,
    document.body,
  );
}
