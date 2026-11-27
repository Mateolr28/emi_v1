import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react'
import { obtenerCatalogo, obtenerEscenarios, obtenerSolicitudes } from './api'
import BarraSuperior, { type Vista } from './componentes/BarraSuperior'
import CasoVista, { type EstadoCasoParaBarra } from './componentes/CasoVista'
import PanelModelos from './componentes/PanelModelos'
// Carga diferida: las gráficas de Indicadores no se descargan hasta abrir esa vista.
const IndicadoresVista = lazy(() => import('./componentes/IndicadoresVista'))
import TurnoVista from './componentes/TurnoVista'
import Cola, { type EstadoCarga } from './componentes/Cola'
import { leerRegistro, solicitudesDecididas } from './almacen'
import { obtenerIdSesion } from './decision'
import type { Catalogo, Escenario, Modalidad, SolicitudCola } from './tipos'
import { mapaDeZonas } from './zonas'

interface Apertura {
  idSolicitud: string
  orden: number
  trasDecision?: string
  n: number // contador: cada apertura es un caso nuevo (nuevo id_decision)
}

const ESTADO_BARRA_VACIO: EstadoCasoParaBarra = {
  instante: null,
  guardado: false,
  inicio: null,
  congelado: null,
  ocupado: false,
}

function mensaje(e: unknown) {
  return e instanceof Error ? e.message : 'Ocurrió un error inesperado.'
}

export default function App() {
  const [idSesion] = useState(() => obtenerIdSesion())
  const [versionAlmacen, setVersionAlmacen] = useState(0)
  const [reintento, setReintento] = useState(0)
  const [catalogo, setCatalogo] = useState<EstadoCarga<Catalogo>>({
    cargando: true,
    error: null,
    datos: null,
  })
  const [escenarios, setEscenarios] = useState<EstadoCarga<Escenario[]>>({
    cargando: true,
    error: null,
    datos: null,
  })
  const [idEscenario, setIdEscenario] = useState('ESC-01')
  const [solicitudes, setSolicitudes] = useState<EstadoCarga<SolicitudCola[]>>({
    cargando: true,
    error: null,
    datos: null,
  })
  const [modalidad, setModalidad] = useState<Modalidad>('ASISTIDA')
  const [apertura, setApertura] = useState<Apertura | null>(null)
  const [modelosAbierto, setModelosAbierto] = useState(false)
  const [barra, setBarra] = useState<EstadoCasoParaBarra>(ESTADO_BARRA_VACIO)
  const [vista, setVista] = useState<Vista>('caso')
  const [llamadaAbierta, setLlamadaAbierta] = useState(false)

  useEffect(() => {
    let vigente = true
    obtenerCatalogo()
      .then((datos) => vigente && setCatalogo({ cargando: false, error: null, datos }))
      .catch((e) => vigente && setCatalogo({ cargando: false, error: mensaje(e), datos: null }))
    obtenerEscenarios()
      .then((datos) => vigente && setEscenarios({ cargando: false, error: null, datos }))
      .catch((e) => vigente && setEscenarios({ cargando: false, error: mensaje(e), datos: null }))
    return () => {
      vigente = false
    }
  }, [reintento])

  useEffect(() => {
    let vigente = true
    obtenerSolicitudes(idEscenario)
      .then((datos) => vigente && setSolicitudes({ cargando: false, error: null, datos }))
      .catch((e) => vigente && setSolicitudes({ cargando: false, error: mensaje(e), datos: null }))
    return () => {
      vigente = false
    }
  }, [idEscenario, reintento])

  const zonas = useMemo(() => mapaDeZonas(catalogo.datos?.zonas ?? []), [catalogo.datos])
  const decididas = useMemo(
    () => {
      void versionAlmacen // cada guardado incrementa la versión y fuerza la relectura
      return solicitudesDecididas(idSesion)
    },
    [idSesion, versionAlmacen],
  )
  const onGuardado = useCallback(() => setVersionAlmacen((n) => n + 1), [])
  const onEstado = useCallback((e: EstadoCasoParaBarra) => setBarra(e), [])

  const cerrarCaso = useCallback(() => {
    setApertura(null)
    setBarra(ESTADO_BARRA_VACIO)
  }, [])

  const reintentarTodo = () => {
    setCatalogo({ cargando: true, error: null, datos: null })
    setEscenarios({ cargando: true, error: null, datos: null })
    setSolicitudes({ cargando: true, error: null, datos: null })
    setReintento((n) => n + 1)
  }

  const cambiarEscenario = (id: string) => {
    setSolicitudes({ cargando: true, error: null, datos: null })
    setIdEscenario(id)
    cerrarCaso()
  }

  const abrirSolicitud = (s: SolicitudCola) => {
    // Un punto ya decidido se reabre con la modalidad con la que se decidió.
    const previo = leerRegistro(idSesion, s.id_solicitud, 1)
    if (previo) setModalidad(previo.cuerpo.modalidad)
    setApertura((a) => ({ idSolicitud: s.id_solicitud, orden: 1, n: (a?.n ?? 0) + 1 }))
  }

  const claveCaso = apertura
    ? `${apertura.idSolicitud}|${apertura.orden}|${apertura.trasDecision ?? ''}|${modalidad}|${apertura.n}`
    : null

  // La modalidad solo cambia desde la cola, sin caso abierto (y nunca durante un envío).
  const modalidadBloqueada = apertura !== null || llamadaAbierta || barra.ocupado
  const ayudaModalidad = barra.ocupado
    ? 'No se puede cambiar la modalidad mientras la decisión se guarda o está sin confirmar.'
    : llamadaAbierta
      ? 'La modalidad queda fija mientras hay una llamada abierta: ciérrela o decídala para cambiarla.'
      : apertura !== null
        ? 'La modalidad queda fija mientras hay un caso abierto: vuelva a la cola (Caso nuevo) para cambiarla.'
        : vista === 'turno'
          ? 'La modalidad se aplica a la llamada que abra desde la cola del turno.'
          : 'La modalidad se aplica a la solicitud que abra desde la cola.'

  // Cambiar de vista descarta el caso o la llamada en curso: solo se permite sin envío, caso ni llamada abiertos.
  const vistaBloqueada = barra.ocupado || apertura !== null || llamadaAbierta
  const ayudaVista = barra.ocupado
    ? 'Hay una decisión en curso o sin confirmar.'
    : llamadaAbierta
      ? 'Hay una llamada abierta: ciérrela o decídala para cambiar de vista.'
      : 'Hay un caso abierto: vuelva a la cola (Caso nuevo) para cambiar de vista.'

  const cambiarVista = (v: Vista) => {
    cerrarCaso()
    setLlamadaAbierta(false)
    setVista(v)
  }

  return (
    <div className="app">
      <BarraSuperior
        vista={vista}
        onVista={cambiarVista}
        vistaBloqueada={vistaBloqueada}
        ayudaVista={ayudaVista}
        instante={barra.instante}
        modalidad={modalidad}
        modalidadBloqueada={modalidadBloqueada}
        ayudaModalidad={ayudaModalidad}
        onModalidad={setModalidad}
        onModelos={() => setModelosAbierto(true)}
        inicio={barra.inicio}
        congelado={barra.congelado}
        r02={vista === 'caso' && barra.r02 === true}
      />
      {vista === 'indicadores' ? (
        <Suspense
          fallback={
            <main className="indicadores">
              <p className="estado-carga">Cargando indicadores…</p>
            </main>
          }
        >
          <IndicadoresVista idSesion={idSesion} />
        </Suspense>
      ) : vista === 'turno' ? (
        <TurnoVista
          modalidad={modalidad}
          idSesion={idSesion}
          zonas={zonas}
          onEstado={onEstado}
          onAbierta={setLlamadaAbierta}
        />
      ) : (
        <main className="torre">
          <Cola
            escenarios={escenarios}
            idEscenario={idEscenario}
            onEscenario={cambiarEscenario}
            solicitudes={solicitudes}
            abierta={apertura?.idSolicitud ?? null}
            decididas={decididas}
            ocupado={barra.ocupado}
            onAbrir={abrirSolicitud}
            onReintentar={reintentarTodo}
          />
          {catalogo.error ? (
            <div className="centro-vacio" role="alert">
              <p className="aviso-error">{catalogo.error}</p>
              <p>Verifique que la API esté en marcha (puerto 8000) y reintente.</p>
              <button type="button" className="boton-primario" onClick={reintentarTodo}>
                Reintentar
              </button>
            </div>
          ) : catalogo.cargando ? (
            <div className="centro-vacio">
              <p className="estado-carga">Cargando catálogo…</p>
            </div>
          ) : apertura && claveCaso ? (
            <CasoVista
              key={claveCaso}
              idSolicitud={apertura.idSolicitud}
              orden={apertura.orden}
              trasDecision={apertura.trasDecision}
              modalidad={modalidad}
              idSesion={idSesion}
              zonas={zonas}
              onEstado={onEstado}
              onGuardado={onGuardado}
              onNuevo={cerrarCaso}
              onContinuar={(orden, idDecision) =>
                setApertura((a) =>
                  a ? { ...a, orden, trasDecision: idDecision, n: a.n + 1 } : a,
                )
              }
            />
          ) : (
            <div className="centro-vacio">
              <h2>Seleccione una solicitud de la cola</h2>
              <p>
                Elija una solicitud para ver el mapa, la flota y {modalidad === 'ASISTIDA'
                  ? 'las alternativas recomendadas'
                  : 'las móviles elegibles'}
                .
              </p>
            </div>
          )}
        </main>
      )}
      {modelosAbierto && <PanelModelos onCerrar={() => setModelosAbierto(false)} />}
    </div>
  )
}
