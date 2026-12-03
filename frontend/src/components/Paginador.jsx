import { ChevronLeft, ChevronRight } from 'lucide-react';
import { useApp } from '../AppContext';

// Páginas de una tabla (mismo estilo que Mi Historial). pagina empieza en 1.
export default function Paginador({ pagina, total, porPagina, onCambio, etiqueta = 'expedientes', destino }) {
  const { theme } = useApp();
  const paginas = Math.max(1, Math.ceil(total / porPagina));
  if (total <= porPagina) return null;
  const ir = (n) => {
    onCambio(Math.min(Math.max(1, n), paginas));
    destino?.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };
  return (
    <nav className="paginacion-lote" aria-label="Páginas" style={{ borderColor: theme.border, color: theme.textSecondary }}>
      <span>{(pagina - 1) * porPagina + 1}–{Math.min(pagina * porPagina, total)} de {total} {etiqueta}</span>
      <div className="paginacion-botones">
        <button type="button" onClick={() => ir(pagina - 1)} disabled={pagina === 1} aria-label="Página anterior" style={{ borderColor: theme.border, backgroundColor: theme.cardBg, color: theme.textPrimary }}><ChevronLeft size={15} /></button>
        {Array.from({ length: paginas }, (_, i) => i + 1)
          .filter((n) => n === 1 || n === paginas || Math.abs(n - pagina) <= 1)
          .map((n, i, lista) => (
            <span key={n} style={{ display: 'contents' }}>
              {i > 0 && n - lista[i - 1] > 1 && <span className="paginacion-puntos">…</span>}
              <button type="button" onClick={() => ir(n)} aria-current={n === pagina ? 'page' : undefined}
                style={{ borderColor: n === pagina ? theme.accent : theme.border, backgroundColor: n === pagina ? theme.accent : theme.cardBg, color: n === pagina ? '#fff' : theme.textPrimary }}>
                {n}
              </button>
            </span>
          ))}
        <button type="button" onClick={() => ir(pagina + 1)} disabled={pagina === paginas} aria-label="Página siguiente" style={{ borderColor: theme.border, backgroundColor: theme.cardBg, color: theme.textPrimary }}><ChevronRight size={15} /></button>
      </div>
      <span />
    </nav>
  );
}
