import { createPortal } from 'react-dom';
import { CheckCircle2, ClipboardCheck, Loader2, Pencil, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import { useApp } from '../AppContext';
import { avisar } from '../ui/notificaciones';
import ChipRevision from './ChipRevision';
import ObservacionesDueno from './ObservacionesDueno';
import WordMarcado from './WordMarcado';

// Para el dueño del expediente (operador o administrador): las observaciones del revisor. Corrige, marca cada una
// como atendida (con una respuesta opcional) y regresa el expediente a revisión.
export default function ModalRevision({ id, onCerrar, onCambio }) {
  const { theme, iniciarEdicionSingle } = useApp();
  const [d, setD] = useState(null);
  const [verWord, setVerWord] = useState(false);

  const cargar = () => api.get(`/revision/${id}`).then((r) => setD(r.data)).catch((e) => { avisar.error(e.response?.data?.detail || 'No se pudo abrir.'); onCerrar(); });
  useEffect(() => { cargar(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const tecla = (e) => { if (e.key === 'Escape') onCerrar(); };
    window.addEventListener('keydown', tecla);
    return () => window.removeEventListener('keydown', tecla);
  }, [onCerrar]);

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
            <ObservacionesDueno id={id} d={d} recargar={cargar} onCambio={onCambio} />
          </>
        )}
      </div>
    </div>,
    document.body,
  );
}
