import { useEffect, useMemo, useState } from 'react';
import { CheckSquare, Loader2, RefreshCw, Search, Send, Share2, Square, UserMinus, Users } from 'lucide-react';
import { api } from '../api';
import { useApp } from '../AppContext';
import { avisar, confirmar } from '../ui/notificaciones';
import { ESTADOS, colorEstado, infoEstado } from '../estadosExpediente';
import Selector from './Selector';

// «Repartir expedientes» (solo administradores): los operadores ya no comparten entre ellos; el administrador
// elige de quién son los expedientes, cuáles (o todos, también los que haga después) y con quién se comparten.
const POR_PAGINA = 25;
const ROL = { admin: 'Administrador', operador: 'Operador', revisor: 'Revisor' };
const normal = (t) => String(t || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');

export default function TabRepartir() {
  const { theme, isDarkMode, currentUser, abrirCompartir } = useApp();
  const yo = currentUser?.username;
  const [gente, setGente] = useState(null); // usuarios con su conteo de expedientes
  const [directorio, setDirectorio] = useState([]); // a quién se le puede compartir
  const [dueno, setDueno] = useState('');
  const [exps, setExps] = useState(null);
  const [todos, setTodos] = useState([]); // quién tiene acceso a TODOS los de ese dueño
  const [version, setVersion] = useState(0);
  const [busca, setBusca] = useState('');
  const [estado, setEstado] = useState('');
  const [soloSin, setSoloSin] = useState(false);
  const [marcados, setMarcados] = useState({});
  const [para, setPara] = useState({});
  const [cuantos, setCuantos] = useState(POR_PAGINA);
  const [enviando, setEnviando] = useState(false);
  const recargar = () => setVersion((v) => v + 1);

  useEffect(() => {
    let vivo = true;
    Promise.all([api.get('/admin/usuarios'), api.get('/compartir/directorio')])
      .then(([u, d]) => {
        if (!vivo) return;
        setGente((u.data || []).filter((x) => x.activo !== false || x.expedientes > 0));
        setDirectorio(d.data || []);
      })
      .catch(() => { if (vivo) { setGente([]); avisar.error('No se pudo cargar la lista de personas.'); } });
    return () => { vivo = false; };
  }, []);

  useEffect(() => {
    if (!dueno) return undefined;
    let vivo = true;
    Promise.all([api.get('/expedientes', { params: { usuario: dueno } }), api.get('/compartir/todos', { params: { propietario: dueno } })])
      .then(([e, t]) => { if (vivo) { setExps(e.data || []); setTodos(t.data || []); } })
      .catch(() => { if (vivo) { setExps([]); avisar.error('No se pudieron cargar sus expedientes.'); } });
    return () => { vivo = false; };
  }, [dueno, version]);

  const elegirDueno = (u) => { setDueno(u); setExps(null); setMarcados({}); setPara({}); setCuantos(POR_PAGINA); setBusca(''); setEstado(''); setSoloSin(false); };

  const nombreDe = (u) => (gente || []).find((g) => g.username === u)?.nombre_mostrar || (directorio.find((d) => d.usuario === u)?.nombre) || u;
  const conExpedientes = useMemo(() => [...(gente || [])].filter((g) => g.expedientes > 0)
    .sort((a, b) => (a.nombre_mostrar || a.username).localeCompare(b.nombre_mostrar || b.username)), [gente]);
  const destinos = directorio.filter((d) => d.usuario !== dueno);
  const visibles = useMemo(() => (exps || []).filter((x) => {
    if (estado && x.estado !== estado) return false;
    if (soloSin && (x.compartido_con || []).length) return false;
    if (!busca.trim()) return true;
    const q = normal(busca.trim());
    return [x.acreditado, x.numero_credito].some((t) => normal(t).includes(q));
  }), [exps, estado, soloSin, busca]);
  const ids = Object.keys(marcados).filter((k) => marcados[k]);
  const elegidos = Object.keys(para).filter((k) => para[k]);
  const todosMarcados = visibles.length > 0 && visibles.every((x) => marcados[x.id]);
  const marcarTodos = () => setMarcados((m) => {
    const n = { ...m };
    visibles.forEach((x) => { n[x.id] = !todosMarcados; });
    return n;
  });

  const enviar = async (modoTodos) => {
    if (!elegidos.length) { avisar.aviso('Elige con quién se van a compartir.'); return; }
    const nombres = elegidos.map(nombreDe).join(', ');
    if (modoTodos && !(await confirmar(`${nombres} verá(n) todos los expedientes de ${nombreDe(dueno)}, también los que haga después.`, { titulo: '¿Compartir todos sus expedientes?', textoConfirmar: 'Compartir todos' }))) return;
    setEnviando(true);
    try {
      const r = await api.post('/compartir', modoTodos ? { todos: true, propietario: dueno, usuarios: elegidos } : { ids, usuarios: elegidos });
      avisar.exito(modoTodos
        ? `Listo: ${nombres} ya ve(n) todos los expedientes de ${nombreDe(dueno)}.`
        : `Listo: se compartieron ${ids.length} expediente(s) con ${nombres}${r.data?.nuevos === 0 ? ' (ya los tenían)' : ''}.`);
      setMarcados({});
      recargar();
    } catch (err) {
      avisar.error(err.response?.data?.detail || 'No se pudo compartir.');
    } finally {
      setEnviando(false);
    }
  };

  const quitarTodo = async (u) => {
    if (!(await confirmar(`${nombreDe(u)} dejará de ver todos los expedientes de ${nombreDe(dueno)} (los que se le compartieron uno por uno los sigue viendo).`, { titulo: '¿Quitar el acceso a todo?', textoConfirmar: 'Quitar acceso', peligro: true }))) return;
    try {
      await api.post('/compartir/quitar', { todos: true, propietario: dueno, usuarios: [u] });
      avisar.exito(`Listo: ${nombreDe(u)} ya no tiene acceso a todos.`);
      recargar();
    } catch (err) {
      avisar.error(err.response?.data?.detail || 'No se pudo quitar el acceso.');
    }
  };

  const tarjeta = { backgroundColor: theme.cardBg, borderColor: theme.border };
  const campo = { borderColor: theme.border, backgroundColor: theme.inputBg, color: theme.textPrimary };

  return (
    <div className="repartir">
      <div className="carga-encabezado">
        <h2 style={{ color: theme.textPrimary }}><Share2 size={20} color={theme.accent} /> Repartir expedientes</h2>
        <p style={{ color: theme.textSecondary }}>
          Comparte los expedientes que hizo una persona con operadores, revisores u otros administradores. Solo los administradores pueden compartir: los operadores ya no se comparten expedientes entre ellos.
        </p>
      </div>

      {/* 1. De quién */}
      <section className="repartir-paso" style={tarjeta}>
        <h3 style={{ color: theme.textPrimary }}><span className="repartir-num" style={{ backgroundColor: theme.accent }}>1</span> ¿De quién son los expedientes?</h3>
        {!gente ? (
          <p style={{ color: theme.textSecondary }}><Loader2 size={15} className="girando" /> Cargando…</p>
        ) : (
          <Selector id="repartir-dueno" value={dueno} onChange={(e) => elegirDueno(e.target.value)} className="selector-plantilla" style={campo}>
            <option value="" disabled>Elige a una persona…</option>
            {conExpedientes.map((g) => (
              <option key={g.username} value={g.username}>{g.nombre_mostrar || g.username}{g.username === yo ? ' (tú)' : ''} · {ROL[g.rol] || g.rol} · {g.expedientes} expediente(s)</option>
            ))}
          </Selector>
        )}
        {dueno && todos.length > 0 && (
          <div className="repartir-todos" style={{ borderColor: theme.border, backgroundColor: theme.subtleBg }}>
            <Users size={15} color={theme.accent} style={{ flexShrink: 0 }} />
            <span style={{ color: theme.textSecondary }}>Ya ven <b style={{ color: theme.textPrimary }}>todos</b> sus expedientes:</span>
            {todos.map((t) => (
              <span key={t.usuario} className="repartir-chip" style={{ borderColor: theme.border, color: theme.textPrimary, backgroundColor: theme.cardBg }}>
                {t.nombre}
                <button type="button" title={`Quitar a ${t.nombre}`} onClick={() => quitarTodo(t.usuario)}><UserMinus size={13} /></button>
              </span>
            ))}
          </div>
        )}
      </section>

      {dueno && (
        <>
          {/* 2. Cuáles */}
          <section className="repartir-paso" style={tarjeta}>
            <h3 style={{ color: theme.textPrimary }}>
              <span className="repartir-num" style={{ backgroundColor: theme.accent }}>2</span> ¿Cuáles?
              <button type="button" className="enlace-pequeno" onClick={recargar} title="Actualizar"><RefreshCw size={13} /></button>
            </h3>
            <div className="repartir-filtros">
              <div className="repartir-buscar" style={campo}>
                <Search size={14} color={theme.textSecondary} />
                <input value={busca} onChange={(e) => { setBusca(e.target.value); setCuantos(POR_PAGINA); }} placeholder="Buscar por acreditado o crédito…" style={{ color: theme.textPrimary }} />
              </div>
              <Selector id="repartir-estado" value={estado} onChange={(e) => setEstado(e.target.value)} className="selector-plantilla" style={campo}>
                <option value="">Todos los estados</option>
                {ESTADOS.map((e) => <option key={e.id} value={e.id}>{e.nombre || e.id}</option>)}
              </Selector>
              <label className="repartir-check" style={{ color: theme.textSecondary }}>
                <input type="checkbox" checked={soloSin} onChange={(e) => setSoloSin(e.target.checked)} /> Solo los que no están compartidos
              </label>
            </div>
            {!exps ? (
              <p style={{ color: theme.textSecondary }}><Loader2 size={15} className="girando" /> Cargando expedientes…</p>
            ) : visibles.length === 0 ? (
              <p style={{ color: theme.textSecondary }}>No hay expedientes con esos filtros.</p>
            ) : (
              <>
                <button type="button" className="repartir-marcar" onClick={marcarTodos} style={{ color: theme.accent }}>
                  {todosMarcados ? <CheckSquare size={16} /> : <Square size={16} />} {todosMarcados ? 'Quitar marcas' : `Marcar los ${visibles.length} que se ven`}
                </button>
                <ul className="repartir-lista">
                  {visibles.slice(0, cuantos).map((x) => {
                    const e = infoEstado(x.estado);
                    return (
                      <li key={x.id} className={marcados[x.id] ? 'marcado' : ''} style={{ borderColor: marcados[x.id] ? theme.accent : theme.border }}>
                        <label>
                          <input type="checkbox" checked={!!marcados[x.id]} onChange={(ev) => setMarcados((m) => ({ ...m, [x.id]: ev.target.checked }))} />
                          <span className="repartir-exp">
                            <strong style={{ color: theme.textPrimary }}>{x.acreditado}</strong>
                            <small style={{ color: theme.textSecondary }}>Crédito {x.numero_credito} · {x.fecha} {x.hora}</small>
                          </span>
                          <span className="repartir-estado" style={colorEstado(x.estado, isDarkMode)}>{e.nombre || x.estado}</span>
                        </label>
                        {(x.compartido_con || []).length > 0 && (
                          <button type="button" className="repartir-con" onClick={() => abrirCompartir({ ids: [x.id], titulo: x.acreditado, onListo: recargar })}
                            title="Ver o quitar quién lo tiene" style={{ color: theme.textSecondary }}>
                            <Share2 size={12} /> {(x.compartido_con || []).map((g) => g.nombre).join(', ')}
                          </button>
                        )}
                      </li>
                    );
                  })}
                </ul>
                {visibles.length > cuantos && (
                  <button type="button" className="boton-barra" onClick={() => setCuantos((c) => c + POR_PAGINA)} style={{ ...campo, margin: '8px auto 0' }}>
                    Ver más ({visibles.length - cuantos})
                  </button>
                )}
              </>
            )}
          </section>

          {/* 3. Con quién */}
          <section className="repartir-paso" style={tarjeta}>
            <h3 style={{ color: theme.textPrimary }}><span className="repartir-num" style={{ backgroundColor: theme.accent }}>3</span> ¿Con quién?</h3>
            <div className="repartir-destinos">
              {destinos.map((d) => (
                <button key={d.usuario} type="button" aria-pressed={!!para[d.usuario]} onClick={() => setPara((p) => ({ ...p, [d.usuario]: !p[d.usuario] }))}
                  style={para[d.usuario] ? { backgroundColor: theme.accent, borderColor: theme.accent, color: '#fff' } : { borderColor: theme.border, color: theme.textPrimary, backgroundColor: theme.cardBg }}>
                  {d.nombre} <small>{ROL[d.rol] || d.rol}</small>
                </button>
              ))}
            </div>
            <div className="repartir-acciones">
              <button type="button" className="boton-barra" disabled={enviando || !ids.length || !elegidos.length} onClick={() => enviar(false)}
                style={{ backgroundColor: theme.accent, borderColor: theme.accent, color: '#fff', opacity: (!ids.length || !elegidos.length) ? 0.55 : 1 }}>
                {enviando ? <Loader2 size={15} className="girando" /> : <Send size={15} />} Compartir {ids.length} marcado(s){elegidos.length ? ` con ${elegidos.length} persona(s)` : ''}
              </button>
              <button type="button" className="boton-barra" disabled={enviando || !elegidos.length} onClick={() => enviar(true)}
                style={{ ...campo, opacity: elegidos.length ? 1 : 0.55 }} title="También los que haga después">
                <Users size={15} color={theme.accent} /> Compartir todos los de {nombreDe(dueno)}
              </button>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
