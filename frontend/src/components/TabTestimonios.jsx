import { AlertTriangle, CheckCircle2, Download, FileStack, Info, Loader2, Upload } from 'lucide-react';
import { useRef, useState } from 'react';
import { api } from '../api';
import { useApp } from '../AppContext';
import { avisar } from '../ui/notificaciones';

// Convertir a Testimonios: se suben Word (de fuera del sistema o descargados y modificados) y se regresan con el
// formato de testimonio (el de la macro de la notaría) en un ZIP. Si un Word es de un expediente del sistema,
// ese Word queda como el Word de su expediente (así lo que se descargue después sale de ese mismo Word).

const POR = { marca: 'por la marca del sistema', nombre: 'por el nombre del acreditado' };

export default function TabTestimonios() {
  const { theme, esRevisor } = useApp();
  const [subiendo, setSubiendo] = useState(false);
  const [arrastrando, setArrastrando] = useState(false);
  const [actualizar, setActualizar] = useState(true);
  const [res, setRes] = useState(null); // {resultados, convertidos, actualizados, zip}
  const input = useRef(null);

  const subir = async (lista) => {
    const archivos = [...(lista || [])];
    const words = archivos.filter((f) => /\.docx$/i.test(f.name));
    if (!words.length) {
      avisar.aviso(archivos.some((f) => /\.doc$/i.test(f.name)) ? 'Los .doc viejos no se pueden leer: ábrelos en Word y guárdalos como .docx.' : 'Elige uno o varios Word (.docx).');
      return;
    }
    setSubiendo(true);
    try {
      const fd = new FormData();
      words.forEach((f) => fd.append('files', f));
      fd.append('actualizar', actualizar && !esRevisor ? 'true' : 'false');
      const r = await api.post('/testimonios/convertir', fd, { timeout: 0 });
      setRes(r.data);
      const d = r.data || {};
      if (d.convertidos) avisar.exito(`Listo: ${d.convertidos} Word convertido(s) a testimonio${d.actualizados ? `; ${d.actualizados} también se actualizaron en el sistema` : ''}.`);
      else avisar.aviso('No se pudo convertir ninguno. Revisa el detalle.');
      if (d.zip) bajarZip(d.zip);
    } catch (err) {
      avisar.error(err.response?.data?.detail || 'No se pudieron convertir los Word.');
    } finally {
      setSubiendo(false);
      if (input.current) input.current.value = '';
    }
  };

  const bajarZip = async (token) => {
    try {
      const r = await api.get(`/testimonios/zip/${token}`, { responseType: 'blob' });
      const url = window.URL.createObjectURL(new Blob([r.data]));
      const a = document.createElement('a');
      a.href = url; a.download = 'Testimonios.zip';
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
          onDrop={(e) => { e.preventDefault(); setArrastrando(false); subir(e.dataTransfer.files); }}
          style={{ marginTop: '16px', border: `2px dashed ${arrastrando ? '#6d28d9' : theme.border}`, borderRadius: '14px', padding: '28px 16px', textAlign: 'center', backgroundColor: theme.dropzoneBg }}>
          {subiendo ? (
            <p style={{ margin: 0, color: theme.textSecondary, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px' }}><Loader2 size={18} className="girando" /> Convirtiendo los Word…</p>
          ) : (
            <>
              <Upload size={26} color="#6d28d9" />
              <p style={{ margin: '8px 0 12px', color: theme.textPrimary, fontWeight: 600 }}>Arrastra aquí los Word o elígelos</p>
              <button type="button" className="boton-barra" onClick={() => input.current?.click()} style={{ backgroundColor: '#6d28d9', color: '#fff', borderColor: '#6d28d9' }}>
                <FileStack size={15} /> Elegir Word (.docx)
              </button>
              <input ref={input} type="file" accept=".docx" multiple hidden onChange={(e) => subir(e.target.files)} />
            </>
          )}
        </div>

        {!esRevisor && (
          <label style={{ display: 'flex', alignItems: 'flex-start', gap: '8px', marginTop: '12px', fontSize: '13px', color: theme.textPrimary, cursor: 'pointer' }}>
            <input type="checkbox" checked={actualizar} onChange={(e) => setActualizar(e.target.checked)} style={{ marginTop: 2 }} />
            <span>
              <b>Actualizar los que estén en el sistema</b>
              <span style={{ color: theme.textSecondary }}> · si un Word es de un expediente del sistema (por su marca o por el nombre del acreditado), ese Word queda como el Word de su expediente; así sus descargas de Folios y Testimonio salen de él, sin duplicar nada.</span>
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
                      {r.actualizado ? ' · quedó como el Word de ese expediente.' : ' · no se cambió en el sistema.'}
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
