import { AlertTriangle, ArrowRight, ClipboardCheck, Loader2, RotateCcw, Users } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import { useApp } from '../AppContext';
import { ESTADOS_REVISION } from '../revisionEstados';
import ChipRevision from './ChipRevision';

// Panel de inicio del revisor: cómo va su revisión, por operador, y lo que tiene que atender primero.
export default function TabRevisorInicio() {
  const { theme, currentUser, setActiveTab, setRevisionAbrir } = useApp();
  const [datos, setDatos] = useState(null);

  useEffect(() => {
    api.get('/revision/bandeja', { timeout: 0 }).then((r) => setDatos(r.data)).catch(() => setDatos({ expedientes: [], operadores: [] }));
  }, []);

  const exps = useMemo(() => datos?.expedientes || [], [datos]);
  const cuenta = (k) => exps.filter((x) => x.revision === k).length;
  const porOperador = useMemo(() => (datos?.operadores || []).map((o) => {
    const suyos = exps.filter((x) => x.operador === o.usuario);
    const n = (k) => suyos.filter((x) => x.revision === k).length;
    return { ...o, total: suyos.length, pendiente: n('pendiente'), con_observaciones: n('con_observaciones'), corregido: n('corregido'), aprobado: n('aprobado'), alertas: suyos.filter((x) => x.alertas.length).length };
  }), [datos, exps]);
  const corregidos = exps.filter((x) => x.revision === 'corregido').slice(0, 6);
  const conAlertas = exps.filter((x) => x.revision === 'pendiente' && x.alertas.length).slice(0, 6);
  const abrir = (id) => { setRevisionAbrir(id); setActiveTab('revision'); };
  const nombre = (currentUser?.nombre_mostrar || currentUser?.username || '').split(' ')[0];

  const tarjeta = { backgroundColor: theme.cardBg, border: `1px solid ${theme.border}`, borderRadius: 16, padding: 20 };
  if (!datos) return <p style={{ color: theme.textSecondary, display: 'flex', gap: 8, alignItems: 'center' }}><Loader2 size={16} className="girando" /> Cargando tu panel…</p>;
  return (
    <div className="tab-revisor-inicio" style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={tarjeta}>
        <h2 style={{ margin: 0, fontSize: 21, color: theme.textPrimary, display: 'flex', gap: 10, alignItems: 'center' }}><ClipboardCheck size={22} color={theme.accent} /> Hola{nombre ? `, ${nombre}` : ''}</h2>
        <p style={{ margin: '4px 0 0', fontSize: 13.5, color: theme.textSecondary }}>
          Este es tu panel de revisión. Revisas los expedientes de {porOperador.length} operador(es) (asignados o que te compartieron); no cambias sus datos, solo haces observaciones o los apruebas.
        </p>
        {datos.sin_asignar && (
          <div style={{ marginTop: 14, padding: '12px 14px', borderRadius: 12, backgroundColor: '#fffbeb', color: '#92400e', border: '1px solid #fde68a', fontSize: 13.5 }}>
            Todavía no tienes operadores asignados ni expedientes compartidos. Pídele a un administrador que te los asigne o te los comparta.
          </div>
        )}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: 12, marginTop: 16 }}>
          {[['pendiente', 'Por revisar'], ['corregido', 'Corregidos, por confirmar'], ['con_observaciones', 'Esperando al operador'], ['aprobado', 'Aprobados']].map(([k, t]) => (
            <button key={k} type="button" onClick={() => setActiveTab('revision')} style={{ textAlign: 'left', border: `1px solid ${theme.border}`, borderRadius: 12, padding: 14, background: theme.cardBg, cursor: 'pointer' }}>
              <div style={{ fontSize: 11.5, fontWeight: 700, color: ESTADOS_REVISION[k].color }}>{t.toUpperCase()}</div>
              <div style={{ fontSize: 28, fontWeight: 700, color: theme.textPrimary }}>{cuenta(k)}</div>
            </button>
          ))}
        </div>
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 16, alignItems: 'flex-start' }}>
        <section style={{ ...tarjeta, flex: '1 1 380px', minWidth: 0 }}>
          <h3 style={{ margin: '0 0 10px', fontSize: 15, color: theme.textPrimary, display: 'flex', gap: 8, alignItems: 'center' }}><RotateCcw size={16} color="#1d4ed8" /> Corregidos: confírmalos</h3>
          {corregidos.length === 0 && <p style={{ margin: 0, fontSize: 13, color: theme.textSecondary }}>Nada por confirmar.</p>}
          {corregidos.map((x) => (
            <div key={x.id} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '8px 0', borderTop: `1px solid ${theme.border}` }}>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ fontWeight: 600, fontSize: 13.5, color: theme.textPrimary }}>{x.nombre}</div>
                <div style={{ fontSize: 12, color: theme.textSecondary }}>{x.operador_nombre} · {x.atendidas} atendida(s)</div>
              </div>
              <button type="button" className="boton-barra" onClick={() => abrir(x.id)} style={{ backgroundColor: theme.accent, color: '#fff', borderColor: theme.accent }}>Revisar <ArrowRight size={14} /></button>
            </div>
          ))}
        </section>
        <section style={{ ...tarjeta, flex: '1 1 380px', minWidth: 0 }}>
          <h3 style={{ margin: '0 0 10px', fontSize: 15, color: theme.textPrimary, display: 'flex', gap: 8, alignItems: 'center' }}><AlertTriangle size={16} color="#b91c1c" /> Con alertas del sistema</h3>
          {conAlertas.length === 0 && <p style={{ margin: 0, fontSize: 13, color: theme.textSecondary }}>Ningún pendiente con alertas.</p>}
          {conAlertas.map((x) => (
            <div key={x.id} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '8px 0', borderTop: `1px solid ${theme.border}` }}>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ fontWeight: 600, fontSize: 13.5, color: theme.textPrimary }}>{x.nombre}</div>
                <div style={{ fontSize: 12, color: '#b91c1c' }}>{x.alertas.slice(0, 2).join(' · ')}{x.alertas.length > 2 ? ` · +${x.alertas.length - 2}` : ''}</div>
              </div>
              <button type="button" className="boton-barra" onClick={() => abrir(x.id)} style={{ backgroundColor: theme.cardBg, color: theme.textPrimary, borderColor: theme.border }}>Revisar</button>
            </div>
          ))}
        </section>
      </div>

      <section style={tarjeta}>
        <h3 style={{ margin: '0 0 10px', fontSize: 15, color: theme.textPrimary, display: 'flex', gap: 8, alignItems: 'center' }}><Users size={16} color={theme.accent} /> Por operador</h3>
        <div style={{ overflowX: 'auto' }}>
          <table className="tabla-tarjetas" style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13.5 }}>
            <thead><tr style={{ textAlign: 'left', color: theme.textSecondary, fontSize: 12 }}>
              <th style={{ padding: 8 }}>Operador</th><th style={{ padding: 8 }}>Expedientes</th><th style={{ padding: 8 }}>Por revisar</th><th style={{ padding: 8 }}>Con alertas</th><th style={{ padding: 8 }}>Con observaciones</th><th style={{ padding: 8 }}>Corregidos</th><th style={{ padding: 8 }}>Aprobados</th>
            </tr></thead>
            <tbody>
              {porOperador.map((o) => (
                <tr key={o.usuario} style={{ borderTop: `1px solid ${theme.border}`, color: theme.textPrimary }}>
                  <td className="celda-titulo" style={{ padding: 8, fontWeight: 600 }}>{o.nombre}</td>
                  <td data-etiqueta="Expedientes" style={{ padding: 8 }}>{o.total}</td>
                  <td data-etiqueta="Por revisar" style={{ padding: 8 }}>{o.pendiente}</td>
                  <td data-etiqueta="Con alertas" style={{ padding: 8, color: o.alertas ? '#b91c1c' : theme.textSecondary }}>{o.alertas}</td>
                  <td data-etiqueta="Con observaciones" style={{ padding: 8 }}>{o.con_observaciones ? <ChipRevision estado="con_observaciones" extra={String(o.con_observaciones)} /> : 0}</td>
                  <td data-etiqueta="Corregidos" style={{ padding: 8 }}>{o.corregido}</td>
                  <td data-etiqueta="Aprobados" style={{ padding: 8 }}>{o.aprobado}</td>
                </tr>
              ))}
              {!porOperador.length && <tr><td colSpan={7} style={{ padding: 16, textAlign: 'center', color: theme.textSecondary }}>Sin operadores asignados.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
