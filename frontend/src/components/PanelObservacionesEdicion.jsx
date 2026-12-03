import { ChevronDown, ChevronUp, ClipboardCheck } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { api } from '../api';
import { useApp } from '../AppContext';
import ChipRevision from './ChipRevision';
import ObservacionesDueno from './ObservacionesDueno';

// Mientras el dueño corrige un expediente (Caso Individual en edición): las observaciones del revisor a la vista,
// en un recuadro que se puede minimizar. Ahí mismo marca cada una como atendida.
export default function PanelObservacionesEdicion({ expedienteId }) {
  const { theme, abrirRevision } = useApp();
  const [d, setD] = useState(null);
  const [abierto, setAbierto] = useState(true);

  const cargar = useCallback(() => api.get(`/revision/${expedienteId}`).then((r) => setD(r.data)).catch(() => setD(null)), [expedienteId]);
  useEffect(() => { cargar(); }, [cargar]);

  const obs = d?.observaciones || [];
  if (!d || !obs.length || d.estado === 'aprobado') return null;
  const pendientes = obs.filter((o) => o.estado === 'pendiente').length;
  return (
    <aside className={`panel-obs-edicion ${abierto ? 'abierto' : ''}`} aria-label="Observaciones del revisor"
      style={{ backgroundColor: theme.cardBg, border: `1px solid ${pendientes ? '#fcd34d' : theme.border}`, color: theme.textPrimary }}>
      <button type="button" className="panel-obs-edicion-cabeza" onClick={() => setAbierto((v) => !v)} aria-expanded={abierto}
        style={{ backgroundColor: pendientes ? '#fffbeb' : theme.subtleBg, color: theme.textPrimary }}>
        <ClipboardCheck size={17} color={pendientes ? '#b45309' : '#15803d'} />
        <span style={{ flex: 1, minWidth: 0, textAlign: 'left' }}>
          <b style={{ fontSize: 13.5 }}>Observaciones del revisor</b>
          <span style={{ display: 'block', fontSize: 12, color: theme.textSecondary }}>
            {pendientes ? `${pendientes} por corregir` : 'Todas atendidas'}{d.revisor ? ` · ${d.revisor}` : ''}
          </span>
        </span>
        <ChipRevision estado={d.estado} />
        {abierto ? <ChevronDown size={17} /> : <ChevronUp size={17} />}
      </button>
      {abierto && (
        <div className="panel-obs-edicion-cuerpo">
          {(d.marcas_word || []).length > 0 && (
            <button type="button" className="enlace-pequeno" onClick={() => abrirRevision?.(expedienteId)} style={{ color: theme.accent, marginBottom: 8 }}>
              Ver los subrayados del revisor en el Word ({d.marcas_word.length})
            </button>
          )}
          <ObservacionesDueno id={expedienteId} d={d} recargar={cargar} compacto />
        </div>
      )}
    </aside>
  );
}
