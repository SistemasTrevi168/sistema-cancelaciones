import { AlertTriangle, CheckCircle2, Download, FileStack, FolderOpen, Info, Loader2, Upload } from 'lucide-react';
import { useRef, useState } from 'react';
import { api } from '../api';
import { useApp } from '../AppContext';
import { avisar } from '../ui/notificaciones';

// Convertir a Testimonios: se suben Word (de fuera del sistema o descargados y modificados) y se regresan con el
// formato de testimonio (el de la macro de la notaría) en un ZIP. Si un Word es de un expediente del sistema,
// su Word del sistema se vuelve a generar con la plantilla actual (lo que se descargue después sale de la plantilla más reciente).

const POR = { marca: 'por la marca del sistema', nombre: 'por el nombre del acreditado' };
const LOTE = 40; // se mandan de 40 en 40 para no hacer una sola petición enorme

// Archivos de una carpeta arrastrada (con sus subcarpetas)
const leerEntrada = (entrada) => new Promise((resolver) => {
  if (!entrada) { resolver([]); return; }
  if (entrada.isFile) { entrada.file((f) => resolver([f]), () => resolver([])); return; }
  if (!entrada.isDirectory) { resolver([]); return; }
  const lector = entrada.createReader();
  const todos = [];
  const leer = () => lector.readEntries(async (lista) => {
    if (!lista.length) { resolver((await Promise.all(todos.map(leerEntrada))).flat()); return; }
    todos.push(...lista);
    leer();
  }, () => resolver([]));
  leer();
});
const archivosDeArrastre = async (dt) => {
  const entradas = [...(dt.items || [])].map((it) => (it.webkitGetAsEntry ? it.webkitGetAsEntry() : null)).filter(Boolean);
  if (!entradas.length) return [...(dt.files || [])];
  return (await Promise.all(entradas.map(leerEntrada))).flat();
};

export default function TabTestimonios() {
  const { theme, esRevisor } = useApp();
  const [subiendo, setSubiendo] = useState(false);
  const [arrastrando, setArrastrando] = useState(false);
  const [actualizar, setActualizar] = useState(true);
  const [res, setRes] = useState(null); // {resultados, convertidos, actualizados, zip}
  const input = useRef(null);
  const inputCarpeta = useRef(null);
  const [progreso, setProgreso] = useState(null); // {hechos, total}

  const subir = async (lista) => {
    const archivos = [...(lista || [])];
    // Los «~$archivo.docx» son temporales de Word (archivo abierto): se ignoran
    const words = archivos.filter((f) => /\.docx$/i.test(f.name) && !f.name.startsWith('~$'));
    const viejos = archivos.filter((f) => /\.doc$/i.test(f.name)).length;
    if (!words.length) {
      avisar.aviso(viejos ? 'Los .doc viejos no se pueden leer: ábrelos en Word y guárdalos como .docx.' : 'No encontré Word (.docx) para convertir.');
      return;
    }
    setSubiendo(true);
    setRes(null);
    const total = { resultados: [], convertidos: 0, actualizados: 0, zips: [] };
    try {
      for (let i = 0; i < words.length; i += LOTE) {
        setProgreso({ hechos: i, total: words.length });
        const fd = new FormData();
        words.slice(i, i + LOTE).forEach((f) => fd.append('files', f, f.webkitRelativePath || f.name));
        fd.append('actualizar', actualizar && !esRevisor ? 'true' : 'false');
        const r = await api.post('/testimonios/convertir', fd, { timeout: 0 });
        const d = r.data || {};
        total.resultados.push(...(d.resultados || []));
        total.convertidos += d.convertidos || 0;
        total.actualizados += d.actualizados || 0;
        if (d.zip) { total.zips.push(d.zip); bajarZip(d.zip, words.length > LOTE ? total.zips.length : 0); }
        setRes({ ...total });
      }
      if (total.convertidos) avisar.exito(`Listo: ${total.convertidos} Word convertido(s) a testimonio${total.actualizados ? `; ${total.actualizados} también se actualizaron en el sistema` : ''}.`);
      else avisar.aviso('No se pudo convertir ninguno. Revisa el detalle.');
      if (viejos) avisar.aviso(`${viejos} archivo(s) .doc no se pudieron leer: ábrelos en Word y guárdalos como .docx.`);
    } catch (err) {
      avisar.error(err.response?.data?.detail || 'No se pudieron convertir los Word.');
    } finally {
      setSubiendo(false);
      setProgreso(null);
      if (input.current) input.current.value = '';
      if (inputCarpeta.current) inputCarpeta.current.value = '';
    }
  };

  const bajarZip = async (token, parte = 0) => {
    try {
      const r = await api.get(`/testimonios/zip/${token}`, { responseType: 'blob' });
      const url = window.URL.createObjectURL(new Blob([r.data]));
      const a = document.createElement('a');
      a.href = url; a.download = parte ? `Testimonios_parte_${parte}.zip` : 'Testimonios.zip';
      document.body.appendChild(a); a.click(); a.remove();
      window.URL.revokeObjectURL(url);
    } catch {
      avisar.error('Ese ZIP ya no está disponible; vuelve a subir los Word.');
    }
  };

  const tarjeta = { backgroundColor: theme.cardBg, borderRadius: '16px', border: `1px solid ${theme.border}`, padding: '22px' };

  return (
    <div className="tab-testimonios" style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div style={tarjeta}>
        <h2 style={{ margin: '0 0 4px', fontSize: '20px', color: theme.textPrimary, display: 'flex', alignItems: 'center', gap: '10px' }}>
          <FileStack size={22} color="#6d28d9" /> Convertir a Testimonios
        </h2>
        <p style={{ margin: 0, fontSize: '13px', color: theme.textSecondary }}>
          Sube los Word (hechos fuera del sistema, o descargados y modificados) y te los regreso con el <b>formato de testimonio</b> en un ZIP:
          márgenes y guiones del testimonio, número de página y número de escritura arriba, sin firmas ni notas complementarias.
        </p>

        <div
          className={`zona-testimonios ${arrastrando ? 'arrastrando' : ''}`}
          onDragOver={(e) => { e.preventDefault(); setArrastrando(true); }}
          onDragLeave={() => setArrastrando(false)}
          onDrop={async (e) => { e.preventDefault(); setArrastrando(false); subir(await archivosDeArrastre(e.dataTransfer)); }}
          style={{ marginTop: '16px', border: `2px dashed ${arrastrando ? '#6d28d9' : theme.border}`, borderRadius: '14px', padding: '28px 16px', textAlign: 'center', backgroundColor: theme.dropzoneBg }}>
          {subiendo ? (
            <p style={{ margin: 0, color: theme.textSecondary, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px' }}>
              <Loader2 size={18} className="girando" /> Convirtiendo los Word…{progreso && progreso.total > LOTE ? ` (${progreso.hechos} de ${progreso.total})` : ''}
            </p>
          ) : (
            <>
              <Upload size={26} color="#6d28d9" />
              <p style={{ margin: '8px 0 12px', color: theme.textPrimary, fontWeight: 600 }}>Arrastra aquí los Word o una carpeta, o elígelos</p>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', justifyContent: 'center' }}>
                <button type="button" className="boton-barra" onClick={() => input.current?.click()} style={{ backgroundColor: '#6d28d9', color: '#fff', borderColor: '#6d28d9' }}>
                  <FileStack size={15} /> Elegir Word (.docx)
                </button>
                <button type="button" className="boton-barra boton-carpeta" onClick={() => inputCarpeta.current?.click()} style={{ backgroundColor: theme.cardBg, color: theme.textPrimary, borderColor: theme.border }}>
                  <FolderOpen size={15} /> Elegir carpeta
                </button>
              </div>
              <input ref={input} type="file" accept=".docx" multiple hidden onChange={(e) => subir(e.target.files)} />
              <input ref={inputCarpeta} type="file" multiple hidden webkitdirectory="" directory="" onChange={(e) => subir(e.target.files)} />
              <p style={{ margin: '10px 0 0', fontSize: '12px', color: theme.textSecondary }}>De una carpeta se toman todos los Word (.docx), también los de sus subcarpetas.</p>
            </>
          )}
        </div>

        {!esRevisor && (
          <label style={{ display: 'flex', alignItems: 'flex-start', gap: '8px', marginTop: '12px', fontSize: '13px', color: theme.textPrimary, cursor: 'pointer' }}>
            <input type="checkbox" checked={actualizar} onChange={(e) => setActualizar(e.target.checked)} style={{ marginTop: 2 }} />
            <span>
              <b>Actualizar los que estén en el sistema</b>
              <span style={{ color: theme.textSecondary }}> · si un Word es de un expediente del sistema (por su marca o por el nombre del acreditado), su Word del sistema se vuelve a generar con la plantilla actual (la más reciente), sin duplicar nada. Si tenía un Word subido, se deja de usar.</span>
            </span>
          </label>
        )}
      </div>

      {res && (
        <div style={tarjeta}>
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
            <span className="chip-dato chip-ok">{res.convertidos} convertido(s)</span>
            {res.actualizados > 0 && <span className="chip-dato" style={{ backgroundColor: theme.subtleBg, borderColor: theme.border, color: theme.textPrimary }}>{res.actualizados} actualizado(s) en el sistema</span>}
            {res.resultados.length - res.convertidos > 0 && <span className="chip-dato chip-falta">{res.resultados.length - res.convertidos} con error</span>}
            {res.zip && (
              <button type="button" className="boton-barra" onClick={() => bajarZip(res.zip)} style={{ backgroundColor: '#6d28d9', color: '#fff', borderColor: '#6d28d9', marginLeft: 'auto' }}>
                <Download size={15} /> Descargar otra vez (ZIP)
              </button>
            )}
          </div>
          <ul style={{ listStyle: 'none', margin: 0, padding: 0, fontSize: '12.5px' }}>
            {res.resultados.map((r, i) => (
              <li key={`${r.archivo}-${i}`} style={{ display: 'flex', gap: '8px', alignItems: 'flex-start', padding: '6px 0', borderTop: `1px solid ${theme.border}` }}>
                {r.estado === 'convertido' ? <CheckCircle2 size={15} color="#15803d" style={{ flexShrink: 0, marginTop: 2 }} /> : <AlertTriangle size={15} color="#b45309" style={{ flexShrink: 0, marginTop: 2 }} />}
                <span style={{ color: theme.textPrimary, minWidth: 0, overflowWrap: 'anywhere' }}>
                  <b>{r.archivo}</b>{r.salida && <span style={{ color: theme.textSecondary }}> → {r.salida}</span>}
                  {r.expediente && (
                    <span style={{ display: 'block', color: theme.textSecondary }}>
                      Expediente del sistema: {r.expediente.nombre}{r.expediente.credito ? ` (crédito ${r.expediente.credito})` : ''} · {POR[r.por] || r.por}
                      {r.actualizado ? ' · su Word del sistema quedó con la plantilla actual.' : ' · no se cambió en el sistema.'}
                    </span>
                  )}
                  {r.varios && <span style={{ display: 'block', color: '#b45309' }}>Hay {r.varios.length} expedientes con ese nombre: se convirtió, pero no se cambió ninguno en el sistema.</span>}
                  {r.estado === 'convertido' && !r.expediente && !r.varios && <span style={{ display: 'block', color: theme.textSecondary }}>No está en el sistema: solo se convirtió.</span>}
                  {r.detalle && <span style={{ display: 'block', color: r.estado === 'convertido' ? '#b45309' : '#b91c1c' }}>{r.detalle}</span>}
                </span>
              </li>
            ))}
          </ul>
          <p style={{ margin: '10px 0 0', fontSize: '12px', color: theme.textSecondary, display: 'flex', gap: '6px', alignItems: 'center' }}>
            <Info size={14} /> En Mi Historial cada expediente también tiene su botón «Testimonio» para descargarlo directo.
          </p>
        </div>
      )}
    </div>
  );
}
