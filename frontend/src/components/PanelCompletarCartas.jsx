import { AlertTriangle, CheckCircle2, ChevronDown, ChevronUp, Download, FileCheck2, FileText, Loader2, Mail, Search, Upload, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { useApp } from '../AppContext';
import { avisar } from '../ui/notificaciones';
import Selector from './Selector';

// Expedientes que se proyectaron solo con la constancia:
//   1) el personal descarga su Word, lo modifica y lo sube aquí → queda como el Word de ese expediente (no se duplica);
//   2) cuando llega la carta de instrucción, se sube aquí → se completa su expediente y sus datos se escriben en ESE Word.

const LUGARES = { 'fecha de la carta': 'fecha de la carta', 'número de carta': 'número de carta', 'fecha de liquidación': 'fecha de liquidación', 'número de crédito': 'número de crédito' };
const POR = { marca: 'por la marca del sistema', nombre: 'por el nombre', credito: 'por el número de crédito', elegido: 'elegido a mano' };
const norm = (t) => String(t || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');

export default function PanelCompletarCartas() {
  const { theme, descargarZipIds, descargandoZipIds } = useApp();
  const [pend, setPend] = useState(null); // {expedientes, sin_carta}
  const [verLista, setVerLista] = useState(false);
  const [busca, setBusca] = useState('');
  const [subiendo, setSubiendo] = useState(''); // 'words' | 'cartas' | ''
  const [resultados, setResultados] = useState([]); // [{tipo, ...resultado}]
  const [elegir, setElegir] = useState({}); // índice -> expediente_id
  const [listos, setListos] = useState([]); // expedientes completados o actualizados ahora
  const inWords = useRef(null);
  const inCartas = useRef(null);

  const cargar = () => api.get('/completar/pendientes').then((r) => setPend(r.data)).catch(() => setPend({ expedientes: [], sin_carta: 0 }));
  useEffect(() => { cargar(); }, []);

  const subir = async (tipo, lista, expedienteId = '', reemplazar = null) => {
    const ext = tipo === 'words' ? /\.docx$/i : /\.pdf$/i;
    const files = [...(lista || [])].filter((f) => ext.test(f.name));
    if (!files.length) { avisar.aviso(tipo === 'words' ? 'Elige uno o varios Word (.docx).' : 'Elige una o varias cartas (PDF).'); return; }
    setSubiendo(tipo);
    try {
      const fd = new FormData();
      files.forEach((f) => fd.append('files', f));
      if (expedienteId) fd.append('expediente_id', expedienteId);
      const r = await api.post(`/completar/${tipo}`, fd, { timeout: 0 });
      // Cada resultado guarda su archivo, por si hay que asignarlo a mano
      const nuevos = (r.data?.resultados || []).map((x, i) => ({ ...x, tipo, archivoOriginal: files.find((f) => f.name === x.archivo) || files[i] }));
      const ok = nuevos.filter((x) => ['actualizado', 'completado'].includes(x.estado));
      setListos((l) => [...new Set([...l, ...ok.map((x) => x.expediente.id)])]);
      setResultados((prev) => (reemplazar !== null ? prev.map((x, i) => (i === reemplazar ? nuevos[0] : x)) : [...prev, ...nuevos]));
      if (ok.length === nuevos.length) avisar.exito(tipo === 'words' ? `Listo: ${ok.length} Word guardado(s) en su expediente.` : `Listo: ${ok.length} expediente(s) completado(s) con su carta.`);
      else avisar.aviso(`${ok.length} de ${nuevos.length} listos. Revisa los que faltan abajo.`);
      cargar();
    } catch (err) {
      avisar.error(err.response?.data?.detail || 'No se pudieron subir.');
    } finally {
      setSubiendo('');
      if (inWords.current) inWords.current.value = '';
      if (inCartas.current) inCartas.current.value = '';
    }
  };

  const asignar = (i) => {
    const r = resultados[i];
    const f = r?.archivoOriginal;
    if (!f || !elegir[i]) return;
    subir(r.tipo, [f], elegir[i], i);
    setElegir((e) => { const n = { ...e }; delete n[i]; return n; });
  };

  const lista = (pend?.expedientes || []).filter((e) => !busca.trim() || norm(`${e.nombre} ${e.credito} ${e.folio}`).includes(norm(busca.trim())));
  const conWord = (pend?.expedientes || []).filter((e) => e.word_subido && !e.con_carta).length;
  const tarjeta = { backgroundColor: theme.cardBg, borderRadius: '16px', border: `1px solid ${theme.border}`, padding: '22px' };
  const zona = { flex: '1 1 260px', border: `1px dashed ${theme.border}`, borderRadius: '12px', padding: '14px', backgroundColor: theme.dropzoneBg, display: 'flex', flexDirection: 'column', gap: '8px' };

  return (
    <div className="panel-completar-cartas" style={tarjeta}>
      <h2 style={{ margin: '0 0 4px', fontSize: '18px', color: theme.textPrimary, display: 'flex', alignItems: 'center', gap: '10px' }}>
        <FileCheck2 size={21} color={theme.accent} /> Completar con las cartas de instrucción
      </h2>
      <p style={{ margin: 0, fontSize: '13px', color: theme.textSecondary }}>
        Para los expedientes que se proyectaron <b>solo con la constancia</b>: sube aquí los Word que modificaron (se quedan como el Word de su expediente, sin duplicarlo) y, cuando lleguen, las <b>cartas de instrucción</b>: cada carta se va con su expediente y sus datos se escriben en el Word que subieron.
      </p>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', margin: '12px 0' }}>
        <span className="chip-dato chip-falta">{pend ? pend.sin_carta : '…'} sin carta</span>
        {conWord > 0 && <span className="chip-dato" style={{ backgroundColor: theme.subtleBg, borderColor: theme.border, color: theme.textPrimary }}>{conWord} con su Word subido, esperando carta</span>}
        {pend?.expedientes?.length > 0 && (
          <button type="button" className="enlace-pequeno" onClick={() => setVerLista((v) => !v)} style={{ color: theme.accent, display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
            {verLista ? <ChevronUp size={14} /> : <ChevronDown size={14} />} {verLista ? 'Ocultar' : 'Ver'} expedientes
          </button>
        )}
      </div>

      {verLista && (
        <div className="lista-pendientes-carta" style={{ border: `1px solid ${theme.border}`, borderRadius: '12px', padding: '8px 12px', marginBottom: '12px' }}>
          <label className="usuarios-buscar" style={{ borderColor: theme.border, backgroundColor: theme.inputBg, margin: '4px 0 8px' }}>
            <Search size={15} color={theme.textSecondary} />
            <input type="search" value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Buscar nombre, crédito o folio…" aria-label="Buscar expediente" style={{ color: theme.textPrimary }} />
            {busca && <button type="button" className="quitar-archivo" onClick={() => setBusca('')} aria-label="Limpiar búsqueda"><X size={13} /></button>}
          </label>
          <ul style={{ listStyle: 'none', margin: 0, padding: 0, maxHeight: 320, overflowY: 'auto', fontSize: '12.5px' }}>
            {lista.slice(0, 200).map((e) => (
              <li key={e.id} style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 10px', alignItems: 'center', padding: '6px 0', borderTop: `1px solid ${theme.border}` }}>
                <span style={{ flex: '1 1 220px', minWidth: 0, color: theme.textPrimary, overflowWrap: 'anywhere' }}>
                  <b>{e.nombre || '(sin nombre)'}</b>
                  <span style={{ color: theme.textSecondary }}> · {e.credito ? `crédito ${e.credito}` : 'sin crédito'}{e.folio ? ` · folio ${String(e.folio).split(' ')[0]}` : ''} · de {e.dueno} · {e.fecha}</span>
                </span>
                {e.con_carta ? <span className="chip-dato chip-ok"><CheckCircle2 size={12} /> Con carta</span> : <span className="chip-dato chip-falta"><Mail size={12} /> Sin carta</span>}
                {e.word_subido && <span className="chip-dato chip-word-subido" title={`Subido por ${e.word_subido.subido_por}`} style={{ backgroundColor: theme.subtleBg, borderColor: theme.border, color: theme.textPrimary }}><FileText size={12} /> Word subido</span>}
              </li>
            ))}
            {!lista.length && <li style={{ padding: '10px 0', color: theme.textSecondary }}>No hay expedientes con esa búsqueda.</li>}
          </ul>
        </div>
      )}

      <div className="zonas-completar" style={{ display: 'flex', flexWrap: 'wrap', gap: '12px' }}>
        <div style={zona}
          onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); subir('words', e.dataTransfer.files); }}>
          <div style={{ fontSize: '13px', color: theme.textPrimary }}><b>1. Word modificados</b>
            <span style={{ color: theme.textSecondary }}> · el sistema reconoce de qué expediente es cada uno (por su marca o por el nombre del acreditado).</span>
          </div>
          <button type="button" className="boton-barra boton-subir-word-modificado" disabled={!!subiendo} onClick={() => inWords.current?.click()}
            style={{ backgroundColor: theme.cardBg, color: theme.textPrimary, borderColor: theme.border, alignSelf: 'flex-start' }}>
            {subiendo === 'words' ? <Loader2 size={15} className="girando" /> : <Upload size={15} />} Subir Word (.docx)
          </button>
          <input ref={inWords} type="file" accept=".docx" multiple hidden onChange={(e) => subir('words', e.target.files)} />
        </div>
        <div style={zona}
          onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); subir('cartas', e.dataTransfer.files); }}>
          <div style={{ fontSize: '13px', color: theme.textPrimary }}><b>2. Cartas de instrucción</b>
            <span style={{ color: theme.textSecondary }}> · cada una se busca por su número de crédito (o por el nombre) y completa su expediente.</span>
          </div>
          <button type="button" className="boton-barra boton-subir-cartas" disabled={!!subiendo} onClick={() => inCartas.current?.click()}
            style={{ backgroundColor: theme.accent, color: '#fff', borderColor: theme.accent, alignSelf: 'flex-start' }}>
            {subiendo === 'cartas' ? <Loader2 size={15} className="girando" /> : <Upload size={15} />} Subir cartas (PDF)
          </button>
          <input ref={inCartas} type="file" accept=".pdf" multiple hidden onChange={(e) => subir('cartas', e.target.files)} />
        </div>
      </div>

      {resultados.length > 0 && (
        <div className="resultados-completar" style={{ marginTop: '14px' }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
            <b style={{ fontSize: '13px', color: theme.textPrimary }}>Resultado</b>
            <button type="button" className="enlace-pequeno" onClick={() => { setResultados([]); setElegir({}); }} style={{ color: theme.accent }}>Limpiar</button>
            {listos.length > 0 && (
              <button type="button" className="boton-barra" disabled={descargandoZipIds} onClick={() => descargarZipIds(listos, 'Expedientes_completados')}
                style={{ backgroundColor: theme.cardBg, color: theme.textPrimary, borderColor: theme.border, marginLeft: 'auto' }}>
                {descargandoZipIds ? <Loader2 size={15} className="girando" /> : <Download size={15} />} Descargar sus Word ({listos.length})
              </button>
            )}
          </div>
          <ul style={{ listStyle: 'none', margin: 0, padding: 0, fontSize: '12.5px' }}>
            {resultados.map((r, i) => {
              const ok = ['actualizado', 'completado'].includes(r.estado);
              return (
                <li key={`${r.archivo}-${i}`} style={{ display: 'flex', gap: '8px', alignItems: 'flex-start', padding: '6px 0', borderTop: `1px solid ${theme.border}` }}>
                  {ok ? <CheckCircle2 size={15} color="#15803d" style={{ flexShrink: 0, marginTop: 2 }} /> : <AlertTriangle size={15} color="#b45309" style={{ flexShrink: 0, marginTop: 2 }} />}
                  <span style={{ color: theme.textPrimary, minWidth: 0, overflowWrap: 'anywhere', flex: 1 }}>
                    <span className="chip-dato" style={{ backgroundColor: theme.subtleBg, borderColor: theme.border, color: theme.textSecondary, marginRight: 6, padding: '1px 6px', fontSize: '11px' }}>{r.tipo === 'words' ? 'Word' : 'Carta'}</span>
                    <b>{r.archivo}</b>
                    {r.expediente && <> → {r.expediente.nombre}{r.expediente.credito ? ` (crédito ${r.expediente.credito})` : ''}{r.por ? <span style={{ color: theme.textSecondary }}> · {POR[r.por] || r.por}</span> : null}</>}
                    {r.estado === 'completado' && (
                      <span style={{ display: 'block', color: theme.textSecondary }}>
                        {r.word_subido ? `Se escribió en su Word subido: ${(r.lugares || []).map((l) => LUGARES[l] || l).join(', ') || 'nada (no se encontraron los espacios en blanco)'}` : 'No tenía Word subido: se volvió a generar con la plantilla.'}
                        {r.trabajador === 2 ? ' · Carta del trabajador dos.' : ''}
                        {r.carta_guardada ? ' · La carta quedó guardada con el expediente.' : ''}
                      </span>
                    )}
                    {r.estado === 'actualizado' && (
                      <span style={{ display: 'block', color: theme.textSecondary }}>
                        Ahora es el Word de este expediente (en Mi Historial, el ZIP y los compartidos).
                        {r.lugares_carta?.length ? ` Como ya tenía carta, se le escribió: ${r.lugares_carta.join(', ')}.` : ''}
                      </span>
                    )}
                    {r.detalle && <span style={{ display: 'block', color: ok ? theme.textSecondary : '#b45309' }}>{r.detalle}</span>}
                    {r.estado === 'varios' && (
                      <span style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginTop: 4 }}>
                        <Selector value={elegir[i] || ''} onChange={(e) => setElegir((x) => ({ ...x, [i]: e.target.value }))} aria-label="Elegir expediente"
                          style={{ border: `1px solid ${theme.border}`, borderRadius: '8px', backgroundColor: theme.inputBg, color: theme.textPrimary, fontSize: '12px', padding: '5px 8px', maxWidth: 340 }}>
                          <option value="">Elige el expediente…</option>
                          {(r.candidatos || []).map((o) => <option key={o.id} value={o.id}>{o.nombre} · {o.credito || 'sin crédito'} · {o.dueno} · {o.fecha}{o.con_carta ? ' · ya con carta' : ''}</option>)}
                        </Selector>
                        <button type="button" className="boton-barra" disabled={!elegir[i] || !!subiendo} onClick={() => asignar(i)}
                          style={{ backgroundColor: theme.accent, color: '#fff', borderColor: theme.accent, padding: '4px 10px' }}>Asignar</button>
                      </span>
                    )}
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}
