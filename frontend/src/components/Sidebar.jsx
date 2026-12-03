import { useLayoutEffect, useRef, useState } from 'react';
import {
  BarChart3, ClipboardCheck, FolderOpen, Edit3, Home, FileSpreadsheet, FileStack, LayoutDashboard, UserCog, FileText, FolderPlus, History, Inbox, LogOut, Moon, Share2, Sun, Users, Send
} from 'lucide-react';
import { useApp } from '../AppContext';
import Avatar from './Avatar';
import CampanaNotificaciones from './CampanaNotificaciones';

export default function Sidebar() {
  const navRef = useRef(null);
  const [indicador, setIndicador] = useState({ x: 0, y: 0, w: 0, h: 0 });
  const {
    activeTab,
    currentUser,
    esAdmin,
    esRevisor,
    verCompartidos,
    isDarkMode,
    setActiveTab,
    setShowLogoutModal,
    theme,
    toggleTheme,
    puedeServidor,
    notificaciones,
  } = useApp();

  // Mide la pestaña activa para mover el indicador
  useLayoutEffect(() => {
    const medir = () => {
      const nav = navRef.current;
      const activo = nav?.querySelector(`[data-tab="${activeTab}"]`);
      if (!nav || !activo) return setIndicador((i) => ({ ...i, w: 0 }));
      setIndicador({ x: activo.offsetLeft, y: activo.offsetTop, w: activo.offsetWidth, h: activo.offsetHeight });
    };
    medir();
    const obs = new ResizeObserver(medir);
    if (navRef.current) obs.observe(navRef.current);
    window.addEventListener('resize', medir);
    return () => { obs.disconnect(); window.removeEventListener('resize', medir); };
  }, [activeTab]);

  return (
<aside className="barra-lateral" aria-label="Menú principal" style={{
            width: '280px',
            backgroundColor: theme.cardBg,
            borderRight: `1px solid ${theme.border}`,
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            padding: '24px 16px',
            boxSizing: 'border-box',
            position: 'sticky',
            top: 0,
            height: '100vh',
            overflowY: 'auto'
          }}>
            <div>
              {/* Logo / Título del Sistema */}
              <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '32px', paddingLeft: '8px' }}>
                <div style={{ backgroundColor: `${theme.accent}${isDarkMode ? '33' : '14'}`, padding: '10px', borderRadius: '12px', display: 'flex', alignItems: 'center' }}>
                  <FileText color={theme.accent} size={24} />
                </div>
                <div>
                  <h1 style={{ color: theme.textPrimary, margin: '0 0 2px 0', fontSize: '16px', fontWeight: '700', letterSpacing: '-0.3px' }}>
                    Cancelación de Hipotecas
                  </h1>
                  <p style={{ color: theme.textSecondary, margin: 0, fontSize: '11px', fontWeight: '500' }}>
                    {esRevisor ? 'Portal de revisión' : 'Gestión Notarial'}
                  </p>
                </div>
              </div>

              {/* NAVEGACIÓN VERTICAL (TABS) */}
              <nav ref={navRef} className="barra-lateral-nav" style={{ display: 'flex', flexDirection: 'column', gap: '6px', position: 'relative' }}>
                {/* Fondo azul que se desliza hasta la pestaña activa */}
                <span
                  aria-hidden="true"
                  className="nav-indicador"
                  style={{
                    backgroundColor: theme.accent,
                    transform: `translate(${indicador.x}px, ${indicador.y}px)`,
                    width: `${indicador.w}px`,
                    height: `${indicador.h}px`,
                    opacity: indicador.w ? 1 : 0,
                  }}
                />
                {!esRevisor && (
                  <>
                <button
                  onClick={() => setActiveTab('single')}
                  data-tab="single"
                  aria-current={activeTab === 'single' ? 'page' : undefined}
                  className="nav-item"
                  style={{
                    width: '100%',
                    padding: '12px 14px',
                    borderRadius: '10px',
                    border: 'none',
                    backgroundColor: 'transparent',
                    color: activeTab === 'single' ? '#fff' : theme.textSecondary,
                    fontWeight: '600',
                    fontSize: '14px',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '12px',
                    textAlign: 'left',
                    transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                  }}
                >
                  <FileText size={18} /> Caso Individual
                </button>

                <button
                  onClick={() => setActiveTab('batch')}
                  data-tab="batch"
                  aria-current={activeTab === 'batch' ? 'page' : undefined}
                  className="nav-item"
                  style={{
                    width: '100%',
                    padding: '12px 14px',
                    borderRadius: '10px',
                    border: 'none',
                    backgroundColor: 'transparent',
                    color: activeTab === 'batch' ? '#fff' : theme.textSecondary,
                    fontWeight: '600',
                    fontSize: '14px',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '12px',
                    textAlign: 'left',
                    transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                  }}
                >
                  <FolderPlus size={18} /> Carga Masiva (PDFs)
                </button>

                <button
                  onClick={() => setActiveTab('manual')}
                  data-tab="manual"
                  aria-current={activeTab === 'manual' ? 'page' : undefined}
                  className="nav-item"
                  style={{
                    width: '100%',
                    padding: '12px 14px',
                    borderRadius: '10px',
                    border: 'none',
                    backgroundColor: 'transparent',
                    color: activeTab === 'manual' ? '#fff' : theme.textSecondary,
                    fontWeight: '600',
                    fontSize: '14px',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '12px',
                    textAlign: 'left',
                    transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                  }}
                >
                  <Edit3 size={18} /> Captura Manual
                </button>

                <button
                  onClick={() => setActiveTab('excel')}
                  data-tab="excel"
                  aria-current={activeTab === 'excel' ? 'page' : undefined}
                  className="nav-item"
                  style={{
                    width: '100%',
                    padding: '12px 14px',
                    borderRadius: '10px',
                    border: 'none',
                    backgroundColor: 'transparent',
                    color: activeTab === 'excel' ? '#fff' : theme.textSecondary,
                    fontWeight: '600',
                    fontSize: '14px',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '12px',
                    textAlign: 'left',
                    transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                  }}
                >
                  <FileSpreadsheet size={18} /> {puedeServidor?.('datos_complementarios') ? 'Datos complementarios' : 'Carga Excel / Lote'}
                </button>

                {puedeServidor?.('testimonios') && (
                  <button
                    onClick={() => setActiveTab('testimonios')}
                    data-tab="testimonios"
                    aria-current={activeTab === 'testimonios' ? 'page' : undefined}
                    className="nav-item"
                    style={{
                      width: '100%',
                      padding: '12px 14px',
                      borderRadius: '10px',
                      border: 'none',
                      backgroundColor: 'transparent',
                      color: activeTab === 'testimonios' ? '#fff' : theme.textSecondary,
                      fontWeight: '600',
                      fontSize: '14px',
                      cursor: 'pointer',
                      display: 'flex',
                      alignItems: 'center',
                      gap: '12px',
                      textAlign: 'left',
                      transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                    }}
                  >
                    <FileStack size={18} /> Convertir a Testimonios
                  </button>
                )}

                <button
                  onClick={() => setActiveTab('history')}
                  data-tab="history"
                  aria-current={activeTab === 'history' ? 'page' : undefined}
                  className="nav-item"
                  style={{
                    width: '100%',
                    padding: '12px 14px',
                    borderRadius: '10px',
                    border: 'none',
                    backgroundColor: 'transparent',
                    color: activeTab === 'history' ? '#fff' : theme.textSecondary,
                    fontWeight: '600',
                    fontSize: '14px',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '12px',
                    textAlign: 'left',
                    transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                  }}
                >
                  <History size={18} /> Mi Historial
                </button>

                  </>
                )}
                {esRevisor && puedeServidor?.('revision') && (
                  <button
                    onClick={() => setActiveTab('inicio_revisor')}
                    data-tab="inicio_revisor"
                    aria-current={activeTab === 'inicio_revisor' ? 'page' : undefined}
                    className="nav-item"
                    style={{
                      width: '100%',
                      padding: '12px 14px',
                      borderRadius: '10px',
                      border: 'none',
                      backgroundColor: 'transparent',
                      color: activeTab === 'inicio_revisor' ? '#fff' : theme.textSecondary,
                      fontWeight: '600',
                      fontSize: '14px',
                      cursor: 'pointer',
                      display: 'flex',
                      alignItems: 'center',
                      gap: '12px',
                      textAlign: 'left',
                      transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                    }}
                  >
                    <Home size={18} /> Inicio
                  </button>
                )}
                {esRevisor && puedeServidor?.('revision') && (
                  <button
                    onClick={() => setActiveTab('revision')}
                    data-tab="revision"
                    aria-current={activeTab === 'revision' ? 'page' : undefined}
                    className="nav-item"
                    style={{
                      width: '100%',
                      padding: '12px 14px',
                      borderRadius: '10px',
                      border: 'none',
                      backgroundColor: 'transparent',
                      color: activeTab === 'revision' ? '#fff' : theme.textSecondary,
                      fontWeight: '600',
                      fontSize: '14px',
                      cursor: 'pointer',
                      display: 'flex',
                      alignItems: 'center',
                      gap: '12px',
                      textAlign: 'left',
                      transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                    }}
                  >
                    <ClipboardCheck size={18} /> Bandeja de revisión
                    {(notificaciones?.lista || []).some((x) => !x.leida && x.tipo === 'revision' && x.datos?.accion === 'corregido') && <span className="punto-nuevo" title="Hay expedientes corregidos por revisar" />}
                  </button>
                )}
                {esRevisor && puedeServidor?.('fases') && (
                  <button
                    onClick={() => setActiveTab('fases')}
                    data-tab="fases"
                    aria-current={activeTab === 'fases' ? 'page' : undefined}
                    className="nav-item"
                    style={{ width: '100%', padding: '12px 14px', borderRadius: '10px', border: 'none', backgroundColor: 'transparent', color: activeTab === 'fases' ? '#fff' : theme.textSecondary, fontWeight: '600', fontSize: '14px', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '12px', textAlign: 'left', transition: 'color 0.25s ease', position: 'relative', zIndex: 1 }}
                  >
                    <FolderOpen size={18} /> Fases
                  </button>
                )}
                {esRevisor && puedeServidor?.('revision') && (
                  <button
                    onClick={() => setActiveTab('historial_revision')}
                    data-tab="historial_revision"
                    aria-current={activeTab === 'historial_revision' ? 'page' : undefined}
                    className="nav-item"
                    style={{
                      width: '100%',
                      padding: '12px 14px',
                      borderRadius: '10px',
                      border: 'none',
                      backgroundColor: 'transparent',
                      color: activeTab === 'historial_revision' ? '#fff' : theme.textSecondary,
                      fontWeight: '600',
                      fontSize: '14px',
                      cursor: 'pointer',
                      display: 'flex',
                      alignItems: 'center',
                      gap: '12px',
                      textAlign: 'left',
                      transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                    }}
                  >
                    <History size={18} /> Mis revisiones
                  </button>
                )}
                {!esRevisor && verCompartidos && (
                  <>
                <button
                  onClick={() => setActiveTab('compartidos')}
                  data-tab="compartidos"
                  aria-current={activeTab === 'compartidos' ? 'page' : undefined}
                  className="nav-item"
                  style={{
                    width: '100%',
                    padding: '12px 14px',
                    borderRadius: '10px',
                    border: 'none',
                    backgroundColor: 'transparent',
                    color: activeTab === 'compartidos' ? '#fff' : theme.textSecondary,
                    fontWeight: '600',
                    fontSize: '14px',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '12px',
                    textAlign: 'left',
                    transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                  }}
                >
                  <Inbox size={18} /> Compartidos conmigo
                  {(notificaciones?.lista || []).some((x) => !x.leida && String(x.tipo).startsWith('compartir')) && <span className="punto-nuevo" title="Te compartieron expedientes nuevos" />}
                </button>

                  </>
                )}

                {esAdmin && (
                  <>
                    <div style={{ height: '1px', backgroundColor: theme.border, margin: '12px 0' }} />
                    <span style={{ fontSize: '11px', fontWeight: '700', color: theme.textSecondary, textTransform: 'uppercase', paddingLeft: '14px', marginBottom: '4px', letterSpacing: '0.5px' }}>Administración</span>
                    
                    {puedeServidor?.('fases') && (
                    <button
                      onClick={() => setActiveTab('fases')}
                      data-tab="fases"
                      aria-current={activeTab === 'fases' ? 'page' : undefined}
                      className="nav-item"
                      style={{ width: '100%', padding: '12px 14px', borderRadius: '10px', border: 'none', backgroundColor: 'transparent', color: activeTab === 'fases' ? '#fff' : theme.textSecondary, fontWeight: '600', fontSize: '14px', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '12px', textAlign: 'left', transition: 'color 0.25s ease', position: 'relative', zIndex: 1 }}
                    >
                      <FolderOpen size={18} /> Fases
                    </button>
                    )}
                    {puedeServidor?.('panel_admin') && (
                    <button
                      onClick={() => setActiveTab('panel')}
                      data-tab="panel"
                      aria-current={activeTab === 'panel' ? 'page' : undefined}
                      className="nav-item"
                      style={{
                        width: '100%',
                        padding: '12px 14px',
                        borderRadius: '10px',
                        border: 'none',
                        backgroundColor: 'transparent',
                        color: activeTab === 'panel' ? '#fff' : theme.textSecondary,
                        fontWeight: '600',
                        fontSize: '14px',
                        cursor: 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '12px',
                        textAlign: 'left',
                        transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                      }}
                    >
                      <LayoutDashboard size={18} /> Panel de inicio
                    </button>
                    )}
                    <button
                      onClick={() => setActiveTab('kpis')}
                      data-tab="kpis"
                      aria-current={activeTab === 'kpis' ? 'page' : undefined}
                      className="nav-item"
                      style={{
                        width: '100%',
                        padding: '12px 14px',
                        borderRadius: '10px',
                        border: 'none',
                        backgroundColor: 'transparent',
                        color: activeTab === 'kpis' ? '#fff' : theme.textSecondary,
                        fontWeight: '600',
                        fontSize: '14px',
                        cursor: 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '12px',
                        textAlign: 'left',
                        transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                      }}
                    >
                      <BarChart3 size={18} /> Reportes por Persona
                    </button>
                    {puedeServidor?.('compartir_solo_admin') && (
                    <button
                      onClick={() => setActiveTab('repartir')}
                      data-tab="repartir"
                      aria-current={activeTab === 'repartir' ? 'page' : undefined}
                      className="nav-item"
                      style={{
                        width: '100%',
                        padding: '12px 14px',
                        borderRadius: '10px',
                        border: 'none',
                        backgroundColor: 'transparent',
                        color: activeTab === 'repartir' ? '#fff' : theme.textSecondary,
                        fontWeight: '600',
                        fontSize: '14px',
                        cursor: 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '12px',
                        textAlign: 'left',
                        transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                      }}
                    >
                      <Send size={18} /> Repartir expedientes
                    </button>
                    )}
                    {puedeServidor?.('registro_compartidos') && (
                    <button
                      onClick={() => setActiveTab('registro')}
                      data-tab="registro"
                      aria-current={activeTab === 'registro' ? 'page' : undefined}
                      className="nav-item"
                      style={{
                        width: '100%',
                        padding: '12px 14px',
                        borderRadius: '10px',
                        border: 'none',
                        backgroundColor: 'transparent',
                        color: activeTab === 'registro' ? '#fff' : theme.textSecondary,
                        fontWeight: '600',
                        fontSize: '14px',
                        cursor: 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '12px',
                        textAlign: 'left',
                        transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                      }}
                    >
                      <Share2 size={18} /> Expedientes compartidos
                    </button>
                    )}
                    <button
                      onClick={() => setActiveTab('users')}
                  data-tab="users"
                  aria-current={activeTab === 'users' ? 'page' : undefined}
                  className="nav-item"
                      style={{
                        width: '100%',
                        padding: '12px 14px',
                        borderRadius: '10px',
                        border: 'none',
                        backgroundColor: 'transparent',
                        color: activeTab === 'users' ? '#fff' : theme.textSecondary,
                        fontWeight: '600',
                        fontSize: '14px',
                        cursor: 'pointer',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '12px',
                        textAlign: 'left',
                        transition: 'color 0.25s ease', position: 'relative', zIndex: 1
                      }}
                    >
                      <Users size={18} /> Usuarios
                    </button>
                  </>
                )}
              </nav>
            </div>

            {/* Footer de la Barra Lateral (Perfil y Tema) */}
            <div style={{ borderTop: `1px solid ${theme.border}`, paddingTop: '16px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px' }}>
                <button
                  type="button"
                  onClick={() => setActiveTab('perfil')}
                  className={`perfil-mini ${activeTab === 'perfil' ? 'activo' : ''}`}
                  title="Mi perfil"
                  style={{ borderColor: activeTab === 'perfil' ? theme.accent : 'transparent' }}
                >
                  <Avatar usuario={currentUser} tam={38} color={theme.accent} />
                  <span style={{ textAlign: 'left', minWidth: 0 }}>
                    <span style={{ display: 'block', fontSize: '13px', fontWeight: '600', color: theme.textPrimary, maxWidth: '130px', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{currentUser?.nombre_mostrar || currentUser?.username}</span>
                    <span style={{ display: 'block', fontSize: '10px', color: theme.textSecondary, textTransform: 'uppercase' }}>{currentUser?.es_admin ? 'admin' : (currentUser?.role || 'operador')} · Mi perfil</span>
                  </span>
                </button>
                <button
                  type="button"
                  role="switch"
                  aria-checked={isDarkMode}
                  onClick={toggleTheme}
                  className={`interruptor-tema ${isDarkMode ? 'oscuro' : ''}`}
                  title={isDarkMode ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro'}
                  aria-label="Modo oscuro"
                >
                  <span className="interruptor-icono sol"><Sun size={13} /></span>
                  <span className="interruptor-icono luna"><Moon size={13} /></span>
                  <span className="interruptor-perilla">{isDarkMode ? <Moon size={12} /> : <Sun size={12} />}</span>
                </button>
              </div>

              <div style={{ display: 'flex', gap: '8px', marginBottom: '8px' }}>
              <button
                onClick={() => setActiveTab('perfil')}
                className="boton-lateral"
                style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px', backgroundColor: activeTab === 'perfil' ? `${theme.accent}1f` : theme.subtleBg, color: activeTab === 'perfil' ? theme.accent : theme.textPrimary, border: `1px solid ${activeTab === 'perfil' ? theme.accent : theme.border}`, padding: '10px', borderRadius: '10px', cursor: 'pointer', fontWeight: '600', fontSize: '13px' }}
              >
                <UserCog size={16} /> Mi perfil
              </button>
              {puedeServidor?.('notificaciones') && <CampanaNotificaciones className="campana-lateral" />}
              </div>

              <button
                onClick={() => setShowLogoutModal(true)}
                className="boton-lateral"
                style={{ width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px', backgroundColor: isDarkMode ? '#450a0a' : '#fff1f2', color: '#dc2626', border: '1px solid #fecdd3', padding: '10px', borderRadius: '10px', cursor: 'pointer', fontWeight: '600', fontSize: '13px' }}
              >
                <LogOut size={16} /> Cerrar Sesión
              </button>
            </div>
          </aside>
  );
}

