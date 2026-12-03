import { Send } from 'lucide-react';
import { useState } from 'react';
import { api } from '../api';
import { useApp } from '../AppContext';
import { avisar } from '../ui/notificaciones';

// Las observaciones del revisor para el dueño del expediente: marca cada una como atendida (con respuesta opcional).
// Al atender la última, el expediente regresa solo al revisor como «Corregido» (y le llega el aviso).
// Se usa en la ventana de revisión y en el recuadro que se ve mientras se corrige el expediente.
export default function ObservacionesDueno({ id, d, recargar, onCambio, compacto = false }) {
  const { theme } = useApp();
  const [respuestas, setRespuestas] = useState({});
  const [ocupado, setOcupado] = useState(false);

  const atender = async (o) => {
    setOcupado(true);
    try {
      const r = await api.post(`/revision/observaciones/${o.id}/atender`, { respuesta: respuestas[o.id] || '' });
      if (r.data?.regresado) avisar.exito('Listo: ya atendiste todas. Regresó al revisor como «Corregido».');
      await recargar?.(); onCambio?.();
    } catch (e) { avisar.error(e.response?.data?.detail || 'No se pudo.'); } finally { setOcupado(false); }
  };
  const regresar = async () => {
    setOcupado(true);
    try { await api.post(`/revision/${id}/regresar`); avisar.exito('Listo: regresó a revisión como «Corregido».'); await recargar?.(); onCambio?.(); }
    catch (e) { avisar.error(e.response?.data?.detail || 'No se pudo.'); } finally { setOcupado(false); }
  };

  const obs = d?.observaciones || [];
  const pendientes = obs.filter((o) => o.estado === 'pendiente').length;
  const numero = Object.fromEntries(obs.map((o, i) => [o.id, i + 1]));
  const t = compacto ? 13 : 13.5;
  return (
    <>
            {obs.length === 0 && <p style={{ color: theme.textSecondary, fontSize: t }}>No hay observaciones.</p>}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {obs.map((o) => (
                <div key={o.id} style={{ border: `1px solid ${o.estado === 'pendiente' ? '#fde68a' : theme.border}`, background: o.estado === 'pendiente' ? '#fffbeb55' : 'transparent', borderRadius: 12, padding: 12, fontSize: t }}>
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
                <span style={{ fontSize: 12.5, color: theme.textSecondary, flex: '1 1 280px' }}>Al marcar la última como atendida, regresa solo al revisor como «Corregido» y le llega el aviso.</span>
                <button type="button" disabled={ocupado || pendientes > 0} onClick={regresar}
                  style={{ border: 'none', borderRadius: 10, padding: '10px 14px', fontWeight: 700, fontSize: 13.5, display: 'inline-flex', gap: 6, alignItems: 'center', cursor: pendientes ? 'not-allowed' : 'pointer', background: pendientes ? '#e2e8f0' : theme.accent, color: pendientes ? '#64748b' : '#fff' }}>
                  <Send size={14} /> Regresar a revisión{pendientes ? ` (faltan ${pendientes})` : ''}
                </button>
              </div>
            )}
    </>
  );
}
