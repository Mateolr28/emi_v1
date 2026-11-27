import { useCallback, useEffect, useRef, useState } from 'react'
import { ErrorApi, guardarDecision } from './api'
import { guardarCuerpo, guardarRespuesta, olvidarCuerpo, type RegistroDecision } from './almacen'
import type { CuerpoDecision, RespuestaDecision } from './tipos'

/**
 * Máquina de envío de la decisión.
 *
 *  inactivo   -> aún no se ha enviado nada (se puede editar).
 *  enviando   -> POST en curso.
 *  incierto   -> no se sabe si el servidor guardó (sin conexión, tiempo agotado, 5xx, respuesta
 *                ilegible). Bloquea la edición; solo «Reintentar» con el cuerpo IDÉNTICO
 *                (mismo id_decision, id_sesion y segundos): el servidor es idempotente.
 *  rechazado  -> el servidor rechazó de forma definitiva (400, 403, 422, 409 normal): se muestra
 *                el mensaje y se puede editar y reenviar con el mismo id_decision.
 *  terminal   -> no hay nada más que enviar (ya hay decisión de la sesión, solicitud cancelada,
 *                o quedó guardada con otro contenido): solo «Volver a la cola».
 *  guardado   -> 200/201 recibido.
 */
export type EstadoEnvio<R = RespuestaDecision> =
  | { tipo: 'inactivo' }
  | { tipo: 'enviando' }
  | { tipo: 'incierto'; mensaje: string }
  | { tipo: 'rechazado'; mensaje: string }
  | { tipo: 'terminal'; mensaje: string; codigo?: string }
  | { tipo: 'guardado'; respuesta: R }

export type ResultadoError =
  | { tipo: 'incierto'; mensaje: string }
  | { tipo: 'rechazado'; mensaje: string }
  | { tipo: 'terminal'; mensaje: string; codigo?: string }

const SUFIJO_INCIERTO =
  ' No se sabe si la decisión quedó guardada: pulse «Reintentar» (se enviará exactamente la misma decisión).'

export const MENSAJE_GUARDADA_OTRO_CONTENIDO =
  'La decisión ya quedó guardada con otro contenido en un intento anterior. No se puede editar ni reenviar: vuelva a la cola.'

/**
 * Clasifica un error de la API. `huboIncierto`: ya hubo un intento sin respuesta conocida, de
 * modo que este envío es un REINTENTO (un 409 «contenido distinto» significa entonces que un
 * intento anterior sí se guardó, con otro contenido).
 *
 * La clasificación usa el `codigo` estable del servidor cuando existe y, como respaldo, el texto
 * del mensaje (servidores sin códigos).
 *
 * Se consideran inciertos todos los 5xx (también un 500 con `detail`: el servidor pudo guardar
 * y fallar después) y las respuestas 2xx ilegibles.
 */
export function clasificarError(err: ErrorApi, huboIncierto: boolean): ResultadoError {
  const { estado, message } = err
  if (estado === 0 || (estado >= 200 && estado < 300) || estado >= 500) {
    return { tipo: 'incierto', mensaje: message + SUFIJO_INCIERTO }
  }
  if (estado === 409) {
    if (
      err.codigo === 'DUPLICADO_SESION' ||
      err.codigo === 'SOLICITUD_CANCELADA' ||
      /cancelad/i.test(message) ||
      /ya registr[oó] una decisi[oó]n/i.test(message)
    ) {
      return { tipo: 'terminal', mensaje: message }
    }
    if ((err.codigo === 'CONFLICTO_ID' || /contenido distinto/i.test(message)) && huboIncierto) {
      return { tipo: 'terminal', mensaje: MENSAJE_GUARDADA_OTRO_CONTENIDO }
    }
  }
  return { tipo: 'rechazado', mensaje: message }
}

function estadoInicial(previo: RegistroDecision | null): EstadoEnvio {
  if (!previo) return { tipo: 'inactivo' }
  if (previo.respuesta) return { tipo: 'guardado', respuesta: previo.respuesta }
  return {
    tipo: 'incierto',
    mensaje: 'Había una decisión enviada sin confirmación de recibo.' + SUFIJO_INCIERTO,
  }
}

export interface EnvioDecision<C = CuerpoDecision, R = RespuestaDecision> {
  estado: EstadoEnvio<R>
  /** Primer envío (o reenvío tras un rechazo definitivo). */
  enviar: (cuerpo: C) => void
  /** Reenvía exactamente el último cuerpo. */
  reintentar: () => void
  /** Operación en curso o de resultado desconocido (bloquea modalidad, escenario y cola). */
  ocupado: boolean
  /** La persona puede editar la elección. */
  editable: boolean
}

/**
 * Cómo se envía y se recuerda una decisión. Por defecto es la de los casos por escenario
 * (`/api/decisiones` con copia en sessionStorage); el turno usa su propia URL y no guarda copia
 * (el reintento tras un 5xx usa el cuerpo en memoria, idéntico).
 */
export interface ControladorEnvio<C, R> {
  enviar: (cuerpo: C) => Promise<{ datos: R }>
  /** Clasificación propia de un error; si devuelve null se usa `clasificarError`. */
  clasificar?: (err: ErrorApi, huboIncierto: boolean) => ResultadoError | null
  guardarCuerpo?: (cuerpo: C) => void
  guardarRespuesta?: (cuerpo: C, respuesta: R) => void
  olvidarCuerpo?: (cuerpo: C) => void
}

const CONTROLADOR_CASOS: ControladorEnvio<CuerpoDecision, RespuestaDecision> = {
  enviar: guardarDecision,
  guardarCuerpo,
  guardarRespuesta,
  olvidarCuerpo,
}

export function useEnvioDecision<C = CuerpoDecision, R = RespuestaDecision>(
  previo: RegistroDecision | null,
  onGuardado?: (respuesta: R) => void,
  controlador: ControladorEnvio<C, R> = CONTROLADOR_CASOS as unknown as ControladorEnvio<C, R>,
): EnvioDecision<C, R> {
  const [estado, setEstado] = useState<EstadoEnvio<R>>(
    () => estadoInicial(previo) as EstadoEnvio<R>,
  )
  const cuerpoRef = useRef<C | null>((previo?.cuerpo as C | undefined) ?? null)
  const ctrl = useRef(controlador)
  useEffect(() => {
    ctrl.current = controlador
  })
  const enviandoRef = useRef(false)
  const huboIncierto = useRef(previo !== null && previo.respuesta === null)
  const alGuardar = useRef(onGuardado)
  useEffect(() => {
    alGuardar.current = onGuardado
  })

  const post = useCallback(async (cuerpo: C) => {
    if (enviandoRef.current) return
    enviandoRef.current = true
    setEstado({ tipo: 'enviando' })
    try {
      const { datos } = await ctrl.current.enviar(cuerpo)
      ctrl.current.guardarRespuesta?.(cuerpo, datos)
      huboIncierto.current = false
      setEstado({ tipo: 'guardado', respuesta: datos })
      alGuardar.current?.(datos)
    } catch (e) {
      const err = e instanceof ErrorApi ? e : new ErrorApi(0, 'No se pudo guardar la decisión.')
      const r =
        ctrl.current.clasificar?.(err, huboIncierto.current) ??
        clasificarError(err, huboIncierto.current)
      if (r.tipo === 'incierto') huboIncierto.current = true
      else ctrl.current.olvidarCuerpo?.(cuerpo)
      setEstado(r)
    } finally {
      enviandoRef.current = false
    }
  }, [])

  const enviar = useCallback(
    (cuerpo: C) => {
      if (enviandoRef.current) return
      cuerpoRef.current = cuerpo
      ctrl.current.guardarCuerpo?.(cuerpo) // antes de enviar, para poder reintentar tras una recarga
      void post(cuerpo)
    },
    [post],
  )

  const reintentar = useCallback(() => {
    if (cuerpoRef.current) void post(cuerpoRef.current) // exactamente el mismo cuerpo
  }, [post])

  return {
    estado,
    enviar,
    reintentar,
    ocupado: estado.tipo === 'enviando' || estado.tipo === 'incierto',
    editable: estado.tipo === 'inactivo' || estado.tipo === 'rechazado',
  }
}
