import { ArrowRight, History, Loader2, Search } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { useApp } from '../AppContext';
import { ESTADOS_REVISION } from '../revisionEstados';
import ChipRevision from './ChipRevision';
import Paginador from './Paginador';

const POR_PAGINA = 25;

// Historial del revisor: los expedientes que YA revisó (aprobó o les mandó observaciones al operador).
// Solo para consultar y volver a abrir la revisión: el revisor nunca edita el expediente.
const sinAcentos = (t) => String(t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

const fecha = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return `${d.toLocaleDateString('es-MX', { day: '2-digit', month: '2-digit', year: 'numeric' })} ${d.toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit' })}`;
};

export default function TabHistorialRevision() {
  const { theme, setActiveTab, setRevisionAbrir } = useApp();
  const [datos, setDatos] = useState(null);
  const [buscar, setBuscar] = useState('');
  const [estado, setEstado] = useState('');
  const [pagina, setPagina] = useState(1);
  const tablaRef = useRef(null);

  useEffect(() => {
    api.get('/revision/historial', { timeout: 0 }).then((r) => setDatos(r.data.expedientes || [])).catch(() => setDatos([]));
  }, []);

  const filas = useMemo(() => {
    const palabras = sinAcentos(buscar).split(/\s+/).filter(Boolean);
    return (datos || []).filter((x) => {
      if (estado && x.revision !== estado) return false;
      const texto = sinAcentos(`${x.nombre} ${x.credito} ${x.operador_nombre}`);
      return palabras.every((p) => texto.includes(p));
    });
  }, [datos, buscar, estado]);

  const paginaVista = Math.min(pagina, Math.max(1, Math.ceil(filas.length / POR_PAGINA)));
  const abrir = (id) => { setRevisionAbrir(id); setActiveTab('revision'); };
  const cuenta = (k) => (datos || []).filter((x) => x.revision === k).length;
  const tarjeta = { backgroundColor: theme.cardBg, border: `1px solid ${theme.border}`, borderRadius: 16, padding: 20 };

  if (!datos) return <p style={{ color: theme.textSecondary, display: 'flex', gap: 8, alignItems: 'center' }}><Loader2 size={16} className="girando" /> Cargando tus revisiones…</p>;
  return (
    <div className="tab-historial-revision" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={tarjeta}>
        <h2 style={{ margin: 0, fontSize: 21, color: theme.textPrimary, display: 'flex', gap: 10, alignItems: 'center' }}><History size={22} color={theme.accent} /> Mis revisiones</h2>
        <p style={{ margin: '4px 0 0', fontSize: 13.5, color: theme.textSecondary }}>
          Los expedientes que ya revisaste: los que aprobaste y los que regresaste con observaciones para que el operador los corrija. Aquí solo los consultas; no se editan.
        </p>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 14 }}>
          <button type="button" onClick={() => { setEstado(''); setPagina(1); }} className="boton-barra"
            style={!estado ? { backgroundColor: theme.accent, color: '#fff', borderColor: theme.accent } : { backgroundColor: theme.cardBg, color: theme.textPrimary, borderColor: theme.border }}>
            Todos · {datos.length}
          </button>
          {['con_observaciones', 'corregido', 'aprobado', 'pendiente'].map((k) => (
            <button key={k} type="button" onClick={() => { setEstado(k); setPagina(1); }} className="boton-barra"
              style={estado === k ? { backgroundColor: ESTADOS_REVISION[k].color, color: '#fff', borderColor: ESTADOS_REVISION[k].color } : { backgroundColor: theme.cardBg, color: ESTADOS_REVISION[k].color, borderColor: theme.border }}>
              {ESTADOS_REVISION[k].texto} · {cuenta(k)}
            </button>
          ))}
        </div>
        <label style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 12, border: `1px solid ${theme.border}`, borderRadius: 10, padding: '0 12px', backgroundColor: theme.inputBg }}>
          <Search size={16} color={theme.textSecondary} />
          <input value={buscar} onChange={(e) => { setBuscar(e.target.value); setPagina(1); }} placeholder="Buscar por nombre, crédito u operador…"
            style={{ flex: 1, border: 'none', outline: 'none', padding: '10px 0', background: 'transparent', color: theme.textPrimary, fontSize: 14, fontFamily: 'inherit' }} />
        </label>
      </div>

      <section style={tarjeta} ref={tablaRef}>
        <div style={{ overflowX: 'auto' }}>
          <table className="tabla-tarjetas" style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13.5 }}>
            <thead><tr style={{ textAlign: 'left', color: theme.textSecondary, fontSize: 12 }}>
              <th style={{ padding: 8 }}>Acreditado</th><th style={{ padding: 8 }}>No. Crédito</th><th style={{ padding: 8 }}>Operador</th>
              <th style={{ padding: 8 }}>Estado</th><th style={{ padding: 8 }}>Observaciones</th><th style={{ padding: 8 }}>Revisado</th><th style={{ padding: 8 }} />
            </tr></thead>
            <tbody>
              {filas.slice((paginaVista - 1) * POR_PAGINA, paginaVista * POR_PAGINA).map((x) => (
                <tr key={x.id} style={{ borderTop: `1px solid ${theme.border}`, color: theme.textPrimary }}>
                  <td className="celda-titulo" style={{ padding: 8, fontWeight: 600 }}>{x.nombre || '(sin nombre)'}</td>
                  <td data-etiqueta="No. Crédito" style={{ padding: 8 }}>{x.credito}</td>
                  <td data-etiqueta="Operador" style={{ padding: 8 }}>{x.operador_nombre}</td>
                  <td data-etiqueta="Estado" style={{ padding: 8 }}><ChipRevision estado={x.revision} /></td>
                  <td data-etiqueta="Observaciones" style={{ padding: 8, color: theme.textSecondary }}>
                    {x.observaciones_enviadas ? `${x.observaciones_enviadas} enviada(s) · ${x.observaciones_cerradas} cerrada(s)` : 'Ninguna'}
                  </td>
                  <td data-etiqueta="Revisado" style={{ padding: 8, color: theme.textSecondary }}>{fecha(x.revisado_en)}</td>
                  <td style={{ padding: 8, textAlign: 'right' }}>
                    {x.puede_revisar
                      ? <button type="button" className="boton-barra" onClick={() => abrir(x.id)} style={{ backgroundColor: theme.cardBg, color: theme.textPrimary, borderColor: theme.border }}>Ver revisión <ArrowRight size={14} /></button>
                      : <span style={{ fontSize: 12, color: theme.textSecondary }} title="Ya no tienes asignado a este operador ni te lo compartieron">Sin acceso</span>}
                  </td>
                </tr>
              ))}
              {!filas.length && (
                <tr><td colSpan={7} style={{ padding: 16, textAlign: 'center', color: theme.textSecondary }}>
                  {datos.length ? 'Ninguno coincide con la búsqueda.' : 'Todavía no has revisado expedientes. Cuando apruebes uno o lo envíes con observaciones aparecerá aquí.'}
                </td></tr>
              )}
            </tbody>
          </table>
        </div>
        <Paginador pagina={paginaVista} total={filas.length} porPagina={POR_PAGINA} onCambio={setPagina} destino={tablaRef} />
      </section>
    </div>
  );
}
