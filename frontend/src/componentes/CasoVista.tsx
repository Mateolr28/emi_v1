import { useEffect, useMemo, useRef, useState } from 'react'
import { obtenerCaso, obtenerRevision, ErrorApi } from '../api'
import { leerRegistro } from '../almacen'
import {
  ELECCION_VACIA,
  esPlanDosMoviles,
  motivoObligatorio,
  posicionSugerida,
  validarEleccion,
  type Eleccion,
} from '../decision'
import { useEnvioDecision } from '../envio'
import { etiquetaTipoPunto } from '../etiquetas'
import type { Alternativa, Caso, CuerpoDecision, Modalidad, MovilElegida, Revision } from '../tipos'
import { sustituirZonas, type MapaZonas } from '../zonas'
import EncabezadoCaso from './EncabezadoCaso'
import Mapa from './Mapa'
import ResumenEleccion from './ResumenEleccion'
import RevisionVista from './RevisionVista'
import SelectorMoviles from './SelectorMoviles'
import TablasFlota from './TablasFlota'
import TarjetaAlternativa from './TarjetaAlternativa'

export interface EstadoCasoParaBarra {
  instante: string | null
  guardado: boolean
  inicio: number | null
  congelado: number | null
  /** Envío en curso o de resultado desconocido: se bloquean modalidad, escenario y cola. */
  ocupado: boolean
}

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

/** Elección que corresponde a una decisión ya enviada (modo solo lectura / reintento). */
function eleccionDeCuerpo(cuerpo: CuerpoDecision, alternativas: Alternativa[]): Eleccion {
  const posicion = posicionSugerida(cuerpo.moviles, alternativas)
  return {
    moviles: cuerpo.moviles,
    pendiente: cuerpo.moviles.length === 0,
    fuente: cuerpo.moviles.length === 0 ? null : posicion !== null ? 'alternativa' : 'propia',
    posicion,
  }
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
  const envio = useEnvioDecision(previo, onGuardado)
  const { estado } = envio

  const [inicio, setInicio] = useState<number | null>(null)
  const [congelado, setCongelado] = useState<number | null>(previo?.cuerpo.segundos_decision ?? null)
  const segundosRef = useRef<number | null>(previo?.cuerpo.segundos_decision ?? null)

  const [eleccion, setEleccion] = useState<Eleccion>(ELECCION_VACIA)
  const [motivo, setMotivo] = useState('')
  const [errorCliente, setErrorCliente] = useState<string | null>(null)
  const [revision, setRevision] = useState<Revision | null>(null)
  const [cargandoRevision, setCargandoRevision] = useState(false)
  const [errorRevision, setErrorRevision] = useState<string | null>(null)

  const refTitulo = useRef<HTMLHeadingElement>(null)
  const refEstado = useRef<HTMLElement | null>(null)
  const fijarEstado = (el: HTMLElement | null) => {
    refEstado.current = el
  }
  const tipoAnterior = useRef(estado.tipo)

  useEffect(() => {
    let vigente = true
    obtenerCaso(idSolicitud, orden, modalidad, trasDecision)
      .then((c) => {
        if (!vigente) return
        setCaso(c)
        // El cronómetro arranca al cargar el caso; un punto ya decidido no tiene cronómetro.
        if (!soloLectura) setInicio(performance.now())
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

  // Al abrir un caso, el foco va a su título.
  const hayCaso = caso !== null
  useEffect(() => {
    if (hayCaso) refTitulo.current?.focus()
  }, [hayCaso])

  // Tras confirmar, el foco va al bloque de estado (la respuesta del servidor).
  useEffect(() => {
    const antes = tipoAnterior.current
    tipoAnterior.current = estado.tipo
    if (antes === 'enviando' && estado.tipo !== 'enviando') refEstado.current?.focus()
  }, [estado.tipo])

  useEffect(() => {
    onEstado({
      instante: caso?.instante ?? null,
      guardado: estado.tipo === 'guardado',
      inicio,
      congelado,
      ocupado: envio.ocupado,
    })
  }, [caso, estado.tipo, envio.ocupado, inicio, congelado, onEstado])

  const alternativas = useMemo(() => caso?.recomendacion?.alternativas ?? [], [caso])
  const bloqueado = !envio.editable
  const eleccionVista = previo ? eleccionDeCuerpo(previo.cuerpo, alternativas) : eleccion
  const motivoVista = previo ? (previo.cuerpo.motivo ?? '') : motivo
  const exigeMotivo = caso ? motivoObligatorio(eleccionVista, modalidad, alternativas) : false
  const posSugerida = posicionSugerida(eleccionVista.moviles, alternativas)
  const resaltadas = eleccionVista.moviles.map((m) => m.id_movil)

  const elegirAlternativa = (posicion: number) => {
    const alt = alternativas.find((a) => a.posicion === posicion)
    if (!alt) return
    setErrorCliente(null)
    setEleccion({
      moviles: alt.moviles.map((m) => ({ id_movil: m.id_movil, rol: m.rol })),
      pendiente: false,
      fuente: 'alternativa',
      posicion,
    })
  }

  const elegirPropia = (moviles: MovilElegida[]) => {
    setErrorCliente(null)
    setEleccion({ moviles, pendiente: false, fuente: 'propia', posicion: null })
  }

  const alternarPendiente = (marcado: boolean) => {
    setErrorCliente(null)
    setEleccion(
      marcado ? { moviles: [], pendiente: true, fuente: null, posicion: null } : ELECCION_VACIA,
    )
  }

  const confirmar = () => {
    if (!caso || !envio.editable) return
    const msg = validarEleccion(eleccion, motivo, modalidad, alternativas, caso.elegibles)
    if (msg) {
      setErrorCliente(msg)
      return
    }
    setErrorCliente(null)
    // Se congela en el PRIMER intento de confirmar; no cambia en reenvíos.
    if (segundosRef.current === null) {
      const inicioMs = inicio ?? performance.now()
      const s = Math.round(((performance.now() - inicioMs) / 1000) * 100) / 100
      segundosRef.current = Math.min(86400, s) // el servidor admite como máximo 86400 s
      setCongelado(segundosRef.current)
    }
    envio.enviar({
      id_decision: idDecision,
      id_sesion: idSesion,
      id_solicitud: caso.solicitud.id_solicitud,
      orden: caso.orden,
      modalidad,
      segundos_decision: segundosRef.current,
      moviles: eleccion.pendiente ? [] : eleccion.moviles,
      motivo: motivo.trim() === '' ? null : motivo.trim(),
      ...(caso.orden > 1 && trasDecision ? { tras_decision: trasDecision } : {}),
    })
  }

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

  const nuevo = () => {
    if (estado.tipo === 'incierto' && !window.confirm(CONFIRMAR_SALIDA_INCIERTA)) return
    onNuevo()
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

  const selector = (
    <SelectorMoviles
      elegibles={caso.elegibles}
      eleccion={eleccionVista}
      zonas={zonas}
      permitirPlan={esPlanDosMoviles(caso)}
      deshabilitado={bloqueado}
      onCambiar={elegirPropia}
    />
  )
  const mensajeEstado =
    estado.tipo === 'incierto' || estado.tipo === 'rechazado' || estado.tipo === 'terminal'
      ? estado.mensaje
      : null

  return (
    <>
      <section className="centro" aria-label="Mapa y flota">
        <Mapa caso={caso} resaltadas={resaltadas} />
        <TablasFlota caso={caso} zonas={zonas} />
      </section>

      <aside className="derecha" aria-label="Recomendación y decisión">
        <EncabezadoCaso caso={caso} refTitulo={refTitulo} />

        {modalidad === 'ASISTIDA' ? (
          <section aria-label="Alternativas recomendadas">
            <h3>Alternativas del motor</h3>
            {alternativas.length === 0 && (
              <p className="aviso-info">
                El motor no tiene alternativas para este punto. Elija una móvil elegible o deje el caso
                pendiente.
              </p>
            )}
            {(caso.recomendacion?.mensajes ?? []).map((m, i) => (
              <p key={`${i}-${m}`} className="aviso-info">
                {sustituirZonas(m, zonas)}
              </p>
            ))}
            {alternativas.slice(0, 3).map((alt) => (
              <TarjetaAlternativa
                key={alt.posicion}
                alt={alt}
                caso={caso}
                zonas={zonas}
                seleccionada={
                  eleccionVista.fuente === 'alternativa' && eleccionVista.posicion === alt.posicion
                }
                deshabilitada={bloqueado}
                onSeleccionar={() => elegirAlternativa(alt.posicion)}
              />
            ))}
            <details className="otra-movil">
              <summary>Elegir otra móvil elegible</summary>
              {selector}
            </details>
          </section>
        ) : (
          <section aria-label="Elegibles">
            <h3>Móviles elegibles (ordenadas por id)</h3>
            {selector}
          </section>
        )}

        <section className="decision" aria-label="Decisión">
          <label className="casilla">
            <input
              type="checkbox"
              checked={eleccionVista.pendiente}
              disabled={bloqueado}
              onChange={(e) => alternarPendiente(e.target.checked)}
            />
            Dejar pendiente / sin asignar
          </label>

          <ResumenEleccion
            caso={caso}
            eleccion={eleccionVista}
            modalidad={modalidad}
            posSugerida={posSugerida}
          />

          <label htmlFor="motivo" className="etiqueta-campo">
            Motivo {exigeMotivo ? '(obligatorio)' : '(opcional)'}
          </label>
          <textarea
            id="motivo"
            rows={3}
            maxLength={1000}
            value={motivoVista}
            disabled={bloqueado}
            aria-required={exigeMotivo}
            aria-invalid={errorCliente !== null && exigeMotivo && motivo.trim() === ''}
            onChange={(e) => setMotivo(e.target.value)}
          />

          {errorCliente && (
            <p className="aviso-error" role="alert">
              {errorCliente}
            </p>
          )}
          {mensajeEstado && (
            <p
              className="aviso-error"
              role="alert"
              tabIndex={-1}
              ref={fijarEstado}
            >
              {mensajeEstado}
            </p>
          )}

          {estado.tipo === 'guardado' ? (
            <div
              className="guardado"
              role="status"
              tabIndex={-1}
              ref={fijarEstado}
            >
              <p>
                <strong>Decisión guardada · ID {estado.respuesta.id_decision}</strong>
              </p>
              <p className="detalle">
                {soloLectura
                  ? 'Este punto ya estaba decidido en esta sesión: se muestra en solo lectura.'
                  : 'La edición del caso quedó bloqueada.'}
              </p>
              <div className="acciones">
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
                <button type="button" className="boton-secundario" onClick={onNuevo}>
                  Caso nuevo
                </button>
              </div>
              {errorRevision && (
                <p className="aviso-error" role="alert">
                  {errorRevision}
                </p>
              )}
            </div>
          ) : (
            <div className="acciones">
              {estado.tipo === 'incierto' ? (
                <>
                  <button type="button" className="boton-primario" onClick={envio.reintentar}>
                    Reintentar
                  </button>
                  <button type="button" className="boton-secundario" onClick={nuevo}>
                    Caso nuevo
                  </button>
                </>
              ) : estado.tipo === 'terminal' ? (
                <>
                  <button type="button" className="boton-primario" disabled>
                    Confirmar decisión
                  </button>
                  <button type="button" className="boton-secundario" onClick={onNuevo}>
                    Volver a la cola
                  </button>
                </>
              ) : (
                <>
                  <button
                    type="button"
                    className="boton-primario"
                    onClick={confirmar}
                    disabled={estado.tipo === 'enviando'}
                  >
                    {estado.tipo === 'enviando' ? 'Guardando…' : 'Confirmar decisión'}
                  </button>
                  <button
                    type="button"
                    className="boton-secundario"
                    onClick={onNuevo}
                    disabled={estado.tipo === 'enviando'}
                  >
                    Caso nuevo
                  </button>
                </>
              )}
            </div>
          )}
        </section>

        {revision && <RevisionVista revision={revision} />}
      </aside>
    </>
  )
}
