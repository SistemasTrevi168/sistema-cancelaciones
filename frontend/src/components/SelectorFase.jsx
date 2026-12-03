import { FolderOpen } from 'lucide-react';
import { useApp } from '../AppContext';
import Selector from './Selector';

// Al generar (Caso Individual, Carga Masiva, Captura Manual, Excel): en qué fase se guarda lo nuevo.
// Se recuerda para los siguientes expedientes. Sin fases todavía, se ve desactivada con un aviso.
export default function SelectorFase({ id = 'fase-al-generar', compacto = false, grande = false }) {
  const { theme, fases, faseElegida, setFaseElegida, puedeServidor, edicionSingle, esAdmin, setActiveTab } = useApp();
  if (!puedeServidor?.('fases')) return null;
  const enEdicion = !!edicionSingle && id === 'fase-individual';
  if (enEdicion) return null;
  const sinFases = !(fases || []).length;
  return (
    <div className="selector-fase" style={{ display: 'flex', flexDirection: 'column', gap: grande ? 0 : 6, minWidth: compacto ? 200 : 240 }}>
      {grande
        ? <label htmlFor={id} className="carga-subtitulo" style={{ color: theme.textSecondary, display: 'flex', gap: 6, alignItems: 'center' }}><FolderOpen size={13} /> Fase</label>
        : (
          <label htmlFor={id} style={{ fontSize: 11.5, fontWeight: 700, letterSpacing: '.06em', color: theme.textSecondary, display: 'flex', gap: 6, alignItems: 'center' }}>
            <FolderOpen size={13} /> FASE
          </label>
        )}
      <Selector id={id} value={faseElegida || ''} onChange={(e) => setFaseElegida(e.target.value)} className={`selector-plantilla${grande ? ' selector-grande' : ''}`} disabled={sinFases}
        style={{ borderColor: faseElegida ? '#7c3aed' : theme.border, backgroundColor: theme.inputBg, color: theme.textPrimary }}>
        <option value="">{sinFases ? 'Todavía no hay fases' : 'Sin fase (acomodar después)'}</option>
        {(fases || []).map((f) => <option key={f.id} value={f.id}>{f.nombre}</option>)}
      </Selector>
      {sinFases && (
        <span style={{ fontSize: 12, color: theme.textSecondary }}>
          {esAdmin
            ? <>Crea las fases en <button type="button" className="enlace-pequeno" onClick={() => setActiveTab('fases')} style={{ color: theme.accent, padding: 0 }}>Fases</button> para poder elegirlas aquí.</>
            : 'Cuando el administrador cree fases, aquí eliges en cuál se guarda.'}
        </span>
      )}
    </div>
  );
}
