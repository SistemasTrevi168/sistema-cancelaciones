import { ClipboardCheck } from 'lucide-react';
import { ESTADOS_REVISION } from '../revisionEstados';

// Estado de la revisión de un expediente (Pendiente, Con observaciones, Corregido, Aprobado)
export default function ChipRevision({ estado, extra, onClick, title }) {
  const e = ESTADOS_REVISION[estado] || ESTADOS_REVISION.pendiente;
  const estilo = { display: 'inline-flex', alignItems: 'center', gap: 4, borderRadius: 99, padding: '3px 9px', fontSize: 11.5, fontWeight: 700, color: e.color, backgroundColor: e.fondo, border: `1px solid ${e.borde}`, cursor: onClick ? 'pointer' : 'default', fontFamily: 'inherit', lineHeight: 1.4 };
  return onClick
    ? <button type="button" onClick={onClick} title={title} style={{ ...estilo, fontSize: 11.5, fontWeight: 700 }}><ClipboardCheck size={11} /> {e.texto}{extra ? ` · ${extra}` : ''}</button>
    : <span style={estilo} title={title}><ClipboardCheck size={11} /> {e.texto}{extra ? ` · ${extra}` : ''}</span>;
}
