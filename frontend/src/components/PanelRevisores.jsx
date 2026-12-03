import { ClipboardCheck, Loader2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../api';
import { useApp } from '../AppContext';
import { avisar } from '../ui/notificaciones';

// Usuarios → Revisores (solo administradores): a qué operadores revisa cada revisor y qué revisa el sistema solo.
// El tipo de usuario (Operador / Revisor / Administrador) se sigue cambiando en la tabla de usuarios.
export default function PanelRevisores({ recargar }) {
  const { theme } = useApp();
  const [c, setC] = useState(null);
  const [guardando, setGuardando] = useState('');

  const cargar = () => api.get('/revision/admin/config').then((r) => setC(r.data)).catch(() => setC({ revisores: [], operadores: [], reglas: [] }));
  useEffect(() => { cargar(); }, [recargar]);

  const alternar = async (rev, op) => {
    const lista = rev.operadores.includes(op) ? rev.operadores.filter((x) => x !== op) : [...rev.operadores, op];
    setGuardando(rev.usuario);
    try {
      const r = await api.put('/revision/admin/asignaciones', { revisor: rev.usuario, operadores: lista });
      setC((x) => ({ ...x, revisores: x.revisores.map((v) => (v.usuario === rev.usuario ? { ...v, operadores: r.data.operadores, todos: r.data.todos } : v)) }));
    } catch (e) { avisar.error(e.response?.data?.detail || 'No se pudo guardar.'); } finally { setGuardando(''); }
  };
  // Todo el sistema: revisa todos los expedientes (también los de usuarios nuevos)
  const alternarTodos = async (rev) => {
    setGuardando(rev.usuario);
    try {
      const r = await api.put('/revision/admin/asignaciones', rev.todos ? { revisor: rev.usuario, operadores: [] } : { revisor: rev.usuario, todos: true });
      setC((x) => ({ ...x, revisores: x.revisores.map((v) => (v.usuario === rev.usuario ? { ...v, operadores: r.data.operadores, todos: r.data.todos } : v)) }));
    } catch (e) { avisar.error(e.response?.data?.detail || 'No se pudo guardar.'); } finally { setGuardando(''); }
  };
  const regla = async (g) => {
    try {
      const r = await api.put('/revision/admin/reglas', { [g.id]: !g.on });
      setC((x) => ({ ...x, reglas: x.reglas.map((y) => ({ ...y, on: !!r.data.reglas[y.id] })) }));
    } catch { avisar.error('No se pudo guardar.'); }
  };

  const tarjeta = { backgroundColor: theme.cardBg, border: `1px solid ${theme.border}`, borderRadius: 16, padding: 20, marginTop: 20 };
  return (
    <div className="panel-revisores" style={tarjeta}>
      <h3 style={{ margin: 0, fontSize: 17, color: theme.textPrimary, display: 'flex', gap: 8, alignItems: 'center' }}><ClipboardCheck size={19} color={theme.accent} /> Revisores</h3>
      <p style={{ margin: '4px 0 14px', fontSize: 13, color: theme.textSecondary }}>
        Para hacer revisor a alguien, cambia su tipo a «Revisor» en la tabla de arriba. Aquí eliges qué operadores revisa, o «Todos los expedientes» del sistema. Ve todos sus expedientes (también los nuevos), le llega un aviso cuando hay nuevos y solo puede observar, no cambiar.
      </p>
      {!c ? <p style={{ color: theme.textSecondary, display: 'flex', gap: 8, alignItems: 'center' }}><Loader2 size={16} className="girando" /> Cargando…</p> : (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 16, alignItems: 'flex-start' }}>
          <div style={{ flex: '999 1 520px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 12 }}>
            {c.revisores.length === 0 && <div style={{ fontSize: 13.5, color: theme.textSecondary, border: `1px dashed ${theme.border}`, borderRadius: 12, padding: 14 }}>Todavía no hay usuarios de tipo «Revisor».</div>}
            {c.revisores.map((rev) => (
              <div key={rev.usuario} style={{ border: `1px solid ${theme.border}`, borderRadius: 12, padding: 14 }}>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 10, color: theme.textPrimary }}>
                  <b style={{ fontSize: 14 }}>{rev.nombre}</b>
                  <span style={{ fontSize: 12, color: theme.textSecondary }}>· {rev.todos ? 'revisa todos los expedientes del sistema' : `revisa a ${rev.operadores.length} operador(es)`}</span>
                  {guardando === rev.usuario && <Loader2 size={14} className="girando" />}
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                  <button type="button" aria-pressed={!!rev.todos} disabled={!!guardando} onClick={() => alternarTodos(rev)}
                    title="Revisa todos los expedientes del sistema, también los de usuarios nuevos"
                    style={{ borderRadius: 99, padding: '6px 12px', fontSize: 13, fontWeight: 700, cursor: 'pointer', border: rev.todos ? '1px solid #7c3aed' : '1px dashed #c4b5fd', backgroundColor: rev.todos ? '#7c3aed' : theme.cardBg, color: rev.todos ? '#fff' : '#7c3aed' }}>
                    {rev.todos ? '✓' : '+'} Todos los expedientes
                  </button>
                  {!rev.todos && c.operadores.map((op) => {
                    const on = rev.operadores.includes(op.usuario);
                    return (
                      <button key={op.usuario} type="button" aria-pressed={on} disabled={!!guardando} onClick={() => alternar(rev, op.usuario)}
                        style={{ borderRadius: 99, padding: '6px 12px', fontSize: 13, fontWeight: 600, cursor: 'pointer', border: on ? `1px solid ${theme.accent}` : `1px dashed ${theme.border}`, backgroundColor: on ? theme.accent : theme.cardBg, color: on ? '#fff' : theme.textSecondary }}>
                        {on ? '✓' : '+'} {op.nombre}{op.admin ? ' (admin)' : ''}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
          <div style={{ flex: '1 1 300px', minWidth: 0, border: `1px solid ${theme.border}`, borderRadius: 12, padding: 14 }}>
            <div style={{ fontWeight: 700, fontSize: 14, color: theme.textPrimary }}>Lo que el sistema revisa solo</div>
            <div style={{ fontSize: 12.5, color: theme.textSecondary, margin: '2px 0 8px' }}>Alertas que ven los revisores en la bandeja y al revisar.</div>
            {c.reglas.map((g) => (
              <label key={g.id} style={{ display: 'flex', gap: 8, alignItems: 'flex-start', fontSize: 13, padding: '8px 0', borderTop: `1px solid ${theme.border}`, cursor: 'pointer', color: theme.textPrimary }}>
                <input type="checkbox" checked={g.on} onChange={() => regla(g)} style={{ marginTop: 2 }} />
                <span><b>{g.titulo}</b><span style={{ display: 'block', color: theme.textSecondary }}>{g.detalle}</span></span>
              </label>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
