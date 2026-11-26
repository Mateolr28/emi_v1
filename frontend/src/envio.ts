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
export type EstadoEnvio =
  | { tipo: 'inactivo' }
  | { tipo: 'enviando' }
  | { tipo: 'incierto'; mensaje: string }
  | { tipo: 'rechazado'; mensaje: string }
  | { tipo: 'terminal'; mensaje: string }
  | { tipo: 'guardado'; respuesta: RespuestaDecision }

export type ResultadoError =
  | { tipo: 'incierto'; mensaje: string }
  | { tipo: 'rechazado'; mensaje: string }
  | { tipo: 'terminal'; mensaje: string }

const SUFIJO_INCIERTO =
  ' No se sabe si la decisión quedó guardada: pulse «Reintentar» (se enviará exactamente la misma decisión).'

export const MENSAJE_GUARDADA_OTRO_CONTENIDO =
  'La decisión ya quedó guardada con otro contenido en un intento anterior. No se puede editar ni reenviar: vuelva a la cola.'

/**
 * Clasifica un error de la API. `huboIncierto`: ya hubo un intento sin respuesta conocida, de
 * modo que este envío es un REINTENTO (un 409 «contenido distinto» significa entonces que un
 * intento anterior sí se guardó, con otro contenido).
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
    if (/cancelad/i.test(message) || /ya registr[oó] una decisi[oó]n/i.test(message)) {
      return { tipo: 'terminal', mensaje: message }
    }
    if (/contenido distinto/i.test(message) && huboIncierto) {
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

export interface EnvioDecision {
  estado: EstadoEnvio
  /** Primer envío (o reenvío tras un rechazo definitivo). */
  enviar: (cuerpo: CuerpoDecision) => void
  /** Reenvía exactamente el último cuerpo. */
  reintentar: () => void
  /** Operación en curso o de resultado desconocido (bloquea modalidad, escenario y cola). */
  ocupado: boolean
  /** La persona puede editar la elección. */
  editable: boolean
}

export function useEnvioDecision(
  previo: RegistroDecision | null,
  onGuardado?: () => void,
): EnvioDecision {
  const [estado, setEstado] = useState<EstadoEnvio>(() => estadoInicial(previo))
  const cuerpoRef = useRef<CuerpoDecision | null>(previo?.cuerpo ?? null)
  const enviandoRef = useRef(false)
  const huboIncierto = useRef(previo !== null && previo.respuesta === null)
  const alGuardar = useRef(onGuardado)
  useEffect(() => {
    alGuardar.current = onGuardado
  })

  const post = useCallback(async (cuerpo: CuerpoDecision) => {
    if (enviandoRef.current) return
    enviandoRef.current = true
    setEstado({ tipo: 'enviando' })
    try {
      const { datos } = await guardarDecision(cuerpo)
      guardarRespuesta(cuerpo, datos)
      huboIncierto.current = false
      setEstado({ tipo: 'guardado', respuesta: datos })
      alGuardar.current?.()
    } catch (e) {
      const err = e instanceof ErrorApi ? e : new ErrorApi(0, 'No se pudo guardar la decisión.')
      const r = clasificarError(err, huboIncierto.current)
      if (r.tipo === 'incierto') huboIncierto.current = true
      else olvidarCuerpo(cuerpo)
      setEstado(r)
    } finally {
      enviandoRef.current = false
    }
  }, [])

  const enviar = useCallback(
    (cuerpo: CuerpoDecision) => {
      if (enviandoRef.current) return
      cuerpoRef.current = cuerpo
      guardarCuerpo(cuerpo) // antes de enviar, para poder reintentar tras una recarga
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
