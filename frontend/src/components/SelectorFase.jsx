import { FolderOpen } from 'lucide-react';
import { useApp } from '../AppContext';
import Selector from './Selector';

// Al generar (Caso Individual, Carga Masiva, Captura Manual, Excel): en qué fase se guarda lo nuevo.
// Se recuerda para los siguientes expedientes. No se muestra si todavía no hay fases.
export default function SelectorFase({ id = 'fase-al-generar', compacto = false }) {
  const { theme, fases, faseElegida, setFaseElegida, puedeServidor, edicionSingle } = useApp();
  if (!puedeServidor?.('fases') || !(fases || []).length) return null;
  const enEdicion = !!edicionSingle && id === 'fase-individual';
  if (enEdicion) return null;
  return (
    <div className="selector-fase" style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: compacto ? 200 : 240 }}>
      <label htmlFor={id} style={{ fontSize: 11.5, fontWeight: 700, letterSpacing: '.06em', color: theme.textSecondary, display: 'flex', gap: 6, alignItems: 'center' }}>
        <FolderOpen size={13} /> FASE
      </label>
      <Selector id={id} value={faseElegida || ''} onChange={(e) => setFaseElegida(e.target.value)} className="selector-plantilla"
        style={{ borderColor: faseElegida ? '#7c3aed' : theme.border, backgroundColor: theme.inputBg, color: theme.textPrimary }}>
        <option value="">Sin fase (acomodar después)</option>
        {fases.map((f) => <option key={f.id} value={f.id}>{f.nombre}</option>)}
      </Selector>
    </div>
  );
}
