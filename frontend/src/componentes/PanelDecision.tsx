import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  ELECCION_VACIA,
  esPlanDosMoviles,
  motivoObligatorio,
  posicionSugerida,
  validarEleccion,
  type Eleccion,
} from '../decision'
import type { EnvioDecision } from '../envio'
import type { Alternativa, Caso, CuerpoDecision, Modalidad, MovilElegida } from '../tipos'
import { sustituirZonas, type MapaZonas } from '../zonas'
import EncabezadoCaso from './EncabezadoCaso'
import ResumenEleccion from './ResumenEleccion'
import SelectorMoviles from './SelectorMoviles'
import TarjetaAlternativa from './TarjetaAlternativa'

export interface EstadoCasoParaBarra {
  instante: string | null
  guardado: boolean
  inicio: number | null
  congelado: number | null
  /** Envío en curso o de resultado desconocido: se bloquean modalidad, escenario y cola. */
  ocupado: boolean
  /** R02 aplica a este caso (código 01/02 en el caso por escenario): el cronómetro avisa al pasar de 2 min. */
  r02?: boolean
}

/** Campos comunes del cuerpo de una decisión; cada vista añade los suyos (solicitud o llamada). */
export interface BaseCuerpo {
  id_decision: string
  id_sesion: string
  modalidad: Modalidad
  segundos_decision: number
  moviles: MovilElegida[]
  motivo: string | null
}

interface Props<C, R extends { id_decision: string }> {
  caso: Caso
  modalidad: Modalidad
  zonas: MapaZonas
  idSesion: string
  idDecision: string
  envio: EnvioDecision<C, R>
  armarCuerpo: (base: BaseCuerpo) => C
  /** Decisión previa de la sesión (solo lectura o reintento tras recargar); solo en los casos. */
  previo?: CuerpoDecision | null
  onEstado: (e: EstadoCasoParaBarra) => void
  /** Ids de las móviles elegidas, para resaltarlas en el mapa. */
  onResaltadas?: (ids: string[]) => void
  /** Texto del botón que abandona el punto («Caso nuevo», «Cerrar llamada»). */
  etiquetaSalir: string
  onSalir: () => void
  mensajeSalidaIncierta: string
  /** Botones adicionales del bloque «Decisión guardada» (revisión, continuar). */
  accionesGuardado?: ReactNode
  /** Botones extra del estado terminal (p. ej. «Reabrir llamada» si el turno cambió). */
  accionesTerminal?: ReactNode
  /** Contenido bajo el bloque de decisión (revisión de referencia). */
  pie?: ReactNode
  /** Caso por escenario: en códigos 01/02 el cronómetro mide R02 (segundos reales, meta 120 s). */
  medirR02?: boolean
}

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

/**
 * Panel derecho de decisión (alternativas, elegibles, motivo, confirmación). Lo comparten el caso
 * por escenario y la llamada del turno; se monta cuando el caso ya está cargado, de modo que el
 * cronómetro arranca al montarse y se congela en el primer intento de confirmar.
 */
export default function PanelDecision<C, R extends { id_decision: string }>({
  caso,
  modalidad,
  zonas,
  idSesion,
  idDecision,
  envio,
  armarCuerpo,
  previo = null,
  onEstado,
  onResaltadas,
  etiquetaSalir,
  onSalir,
  mensajeSalidaIncierta,
  accionesGuardado,
  accionesTerminal,
  pie,
  medirR02 = false,
}: Props<C, R>) {
  const soloLectura = previo !== null
  const { estado } = envio

  const [inicio] = useState<number | null>(() => (soloLectura ? null : performance.now()))
  const [congelado, setCongelado] = useState<number | null>(previo?.segundos_decision ?? null)
  const segundosRef = useRef<number | null>(previo?.segundos_decision ?? null)

  const [eleccion, setEleccion] = useState<Eleccion>(ELECCION_VACIA)
  const [motivo, setMotivo] = useState('')
  const [errorCliente, setErrorCliente] = useState<string | null>(null)

  const refTitulo = useRef<HTMLHeadingElement>(null)
  const refEstado = useRef<HTMLElement | null>(null)
  const fijarEstado = (el: HTMLElement | null) => {
    refEstado.current = el
  }
  const tipoAnterior = useRef(estado.tipo)

  // Al abrir un caso, el foco va a su título.
  useEffect(() => {
    refTitulo.current?.focus()
  }, [])

  // Tras confirmar, el foco va al bloque de estado (la respuesta del servidor).
  useEffect(() => {
    const antes = tipoAnterior.current
    tipoAnterior.current = estado.tipo
    if (antes === 'enviando' && estado.tipo !== 'enviando') refEstado.current?.focus()
  }, [estado.tipo])

  useEffect(() => {
    onEstado({
      instante: caso.instante,
      guardado: estado.tipo === 'guardado',
      inicio,
      congelado,
      ocupado: envio.ocupado,
      r02: medirR02 && (caso.codigo_vigente === '01' || caso.codigo_vigente === '02'),
    })
  }, [caso.instante, caso.codigo_vigente, estado.tipo, envio.ocupado, inicio, congelado, medirR02, onEstado])

  const alternativas = useMemo(() => caso.recomendacion?.alternativas ?? [], [caso])
  const bloqueado = !envio.editable
  const eleccionVista = previo ? eleccionDeCuerpo(previo, alternativas) : eleccion
  const motivoVista = previo ? (previo.motivo ?? '') : motivo
  const exigeMotivo = motivoObligatorio(eleccionVista, modalidad, alternativas)
  const posSugerida = posicionSugerida(eleccionVista.moviles, alternativas)
  const resaltadas = eleccionVista.moviles.map((m) => m.id_movil)

  const claveResaltadas = resaltadas.join('|')
  useEffect(() => {
    onResaltadas?.(claveResaltadas === '' ? [] : claveResaltadas.split('|'))
  }, [claveResaltadas, onResaltadas])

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
    if (!envio.editable) return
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
    envio.enviar(
      armarCuerpo({
        id_decision: idDecision,
        id_sesion: idSesion,
        modalidad,
        segundos_decision: segundosRef.current,
        moviles: eleccion.pendiente ? [] : eleccion.moviles,
        motivo: motivo.trim() === '' ? null : motivo.trim(),
      }),
    )
  }

  const salir = () => {
    if (estado.tipo === 'incierto' && !window.confirm(mensajeSalidaIncierta)) return
    onSalir()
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
          <p className="aviso-error" role="alert" tabIndex={-1} ref={fijarEstado}>
            {mensajeEstado}
          </p>
        )}

        {estado.tipo === 'guardado' ? (
          <div className="guardado" role="status" tabIndex={-1} ref={fijarEstado}>
            <p>
              <strong>
                Decisión guardada · ID{' '}
                <span className="id-decision">{estado.respuesta.id_decision}</span>
              </strong>
            </p>
            <p className="detalle">
              {soloLectura
                ? 'Este punto ya estaba decidido en esta sesión: se muestra en solo lectura.'
                : 'La edición del caso quedó bloqueada.'}
            </p>
            <div className="acciones">
              {accionesGuardado}
              <button type="button" className="boton-secundario" onClick={onSalir}>
                {etiquetaSalir}
              </button>
            </div>
          </div>
        ) : (
          <div className="acciones">
            {estado.tipo === 'incierto' ? (
              <>
                <button type="button" className="boton-primario" onClick={envio.reintentar}>
                  Reintentar
                </button>
                <button type="button" className="boton-secundario" onClick={salir}>
                  {etiquetaSalir}
                </button>
              </>
            ) : estado.tipo === 'terminal' ? (
              <>
                <button type="button" className="boton-primario" disabled>
                  Confirmar decisión
                </button>
                {accionesTerminal}
                <button type="button" className="boton-secundario" onClick={onSalir}>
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
                  onClick={onSalir}
                  disabled={estado.tipo === 'enviando'}
                >
                  {etiquetaSalir}
                </button>
              </>
            )}
          </div>
        )}
      </section>

      {pie}
    </aside>
  )
}
