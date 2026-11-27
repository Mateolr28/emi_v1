import { useEffect, useState } from 'react'
import { obtenerCaso, obtenerRevision, ErrorApi } from '../api'
import { leerRegistro } from '../almacen'
import { useEnvioDecision } from '../envio'
import { etiquetaTipoPunto } from '../etiquetas'
import type { Caso, CuerpoDecision, Modalidad, Revision } from '../tipos'
import type { MapaZonas } from '../zonas'
import Mapa from './Mapa'
import PanelDecision, { type BaseCuerpo, type EstadoCasoParaBarra } from './PanelDecision'
import RevisionVista from './RevisionVista'
import TablasFlota from './TablasFlota'

export type { EstadoCasoParaBarra } from './PanelDecision'

interface Props {
  idSolicitud: string
  orden: number
  modalidad: Modalidad
  trasDecision?: string
  idSesion: string
  zonas: MapaZonas
  onEstado: (e: EstadoCasoParaBarra) => void
  /** Se llama al recibir la confirmación del servidor (para refrescar la cola). */
  onGuardado?: () => void
  onNuevo: () => void
  onContinuar: (orden: number, idDecision: string) => void
}

const CONFIRMAR_SALIDA_INCIERTA =
  'No se sabe si la decisión quedó guardada. Si sale ahora, podrá reintentar al volver a abrir esta solicitud ' +
  'mientras no cierre la pestaña. ¿Salir de todos modos?'

const BARRA_VACIA: EstadoCasoParaBarra = {
  instante: null,
  guardado: false,
  inicio: null,
  congelado: null,
  ocupado: false,
}

export default function CasoVista({
  idSolicitud,
  orden,
  modalidad,
  trasDecision,
  idSesion,
  zonas,
  onEstado,
  onGuardado,
  onNuevo,
  onContinuar,
}: Props) {
  const [caso, setCaso] = useState<Caso | null>(null)
  const [error, setError] = useState<ErrorApi | null>(null)
  const [intento, setIntento] = useState(0)

  // Decisión previa de esta sesión para este punto (solo lectura, o reintento tras recargar).
  const [previo] = useState(() => leerRegistro(idSesion, idSolicitud, orden))
  const soloLectura = previo !== null
  // Un id_decision nuevo cada vez que se abre un caso (este componente se monta por caso).
  const [idDecision] = useState(() => previo?.id_decision ?? crypto.randomUUID())
  const envio = useEnvioDecision(previo, onGuardado ? () => onGuardado() : undefined)
  const { estado } = envio

  const [resaltadas, setResaltadas] = useState<string[]>([])
  const [revision, setRevision] = useState<Revision | null>(null)
  const [cargandoRevision, setCargandoRevision] = useState(false)
  const [errorRevision, setErrorRevision] = useState<string | null>(null)

  useEffect(() => {
    let vigente = true
    obtenerCaso(idSolicitud, orden, modalidad, trasDecision)
      .then((c) => {
        if (vigente) setCaso(c)
      })
      .catch((e: unknown) => {
        if (vigente) {
          setError(e instanceof ErrorApi ? e : new ErrorApi(0, 'No se pudo cargar el caso.'))
        }
      })
    return () => {
      vigente = false
    }
  }, [idSolicitud, orden, modalidad, trasDecision, intento, soloLectura])

  // Mientras no hay caso (cargando o con error) la barra superior queda en blanco.
  const sinCaso = caso === null
  useEffect(() => {
    if (sinCaso) onEstado(BARRA_VACIA)
  }, [sinCaso, onEstado])

  const verRevision = async () => {
    if (!caso || estado.tipo !== 'guardado') return
    setCargandoRevision(true)
    setErrorRevision(null)
    try {
      setRevision(await obtenerRevision(idSolicitud, caso.orden, idDecision, idSesion))
    } catch (e) {
      setErrorRevision(e instanceof Error ? e.message : 'No se pudo cargar la revisión.')
    } finally {
      setCargandoRevision(false)
    }
  }

  if (error) {
    return (
      <div className="centro-vacio">
        <p className="aviso-error" role="alert">
          {error.message}
        </p>
        {/* 409: la solicitud no se puede abrir en este estado; reintentar no sirve. */}
        {error.estado !== 409 && (
          <button
            type="button"
            className="boton-secundario"
            onClick={() => {
              setError(null)
              setIntento((n) => n + 1)
            }}
          >
            Reintentar
          </button>
        )}
        <button type="button" className="enlace" onClick={onNuevo}>
          Volver a la cola
        </button>
      </div>
    )
  }
  if (!caso) {
    return (
      <div className="centro-vacio">
        <p className="estado-carga">Cargando caso…</p>
      </div>
    )
  }

  const armarCuerpo = (base: BaseCuerpo): CuerpoDecision => ({
    ...base,
    id_solicitud: caso.solicitud.id_solicitud,
    orden: caso.orden,
    ...(caso.orden > 1 && trasDecision ? { tras_decision: trasDecision } : {}),
  })

  return (
    <>
      <section className="centro" aria-label="Mapa y flota">
        <Mapa caso={caso} resaltadas={resaltadas} />
        <TablasFlota caso={caso} zonas={zonas} />
      </section>

      <PanelDecision
        caso={caso}
        modalidad={modalidad}
        zonas={zonas}
        idSesion={idSesion}
        idDecision={idDecision}
        envio={envio}
        armarCuerpo={armarCuerpo}
        previo={previo?.cuerpo ?? null}
        onEstado={onEstado}
        onResaltadas={setResaltadas}
        medirR02
        etiquetaSalir="Caso nuevo"
        onSalir={onNuevo}
        mensajeSalidaIncierta={CONFIRMAR_SALIDA_INCIERTA}
        accionesGuardado={
          estado.tipo === 'guardado' && (
            <>
              {!revision && (
                <button
                  type="button"
                  className="boton-primario"
                  onClick={verRevision}
                  disabled={cargandoRevision}
                >
                  {cargandoRevision ? 'Cargando revisión…' : 'Ver revisión'}
                </button>
              )}
              {estado.respuesta.siguiente_punto && (
                <button
                  type="button"
                  className="boton-secundario"
                  onClick={() => onContinuar(estado.respuesta.siguiente_punto!.orden, idDecision)}
                >
                  Continuar al punto {estado.respuesta.siguiente_punto.orden} (
                  {etiquetaTipoPunto(estado.respuesta.siguiente_punto.tipo_punto)})
                </button>
              )}
              {errorRevision && (
                <p className="aviso-error" role="alert">
                  {errorRevision}
                </p>
              )}
            </>
          )
        }
        pie={revision && <RevisionVista revision={revision} />}
      />
    </>
  )
}
