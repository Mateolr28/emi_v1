import { useCallback, useEffect, useRef, useState } from 'react'
import { ErrorApi, avanzarTurno, crearTurno, obtenerTurno } from './api'
import type { DatosTurno } from './componentes/FormularioTurno'
import type { EstadoTurno } from './tipos'

export const CLAVE_TURNO = 'torre.turno'

function leerIdTurno(): string | null {
  try {
    return sessionStorage.getItem(CLAVE_TURNO)
  } catch {
    return null
  }
}

function guardarIdTurno(id: string | null) {
  try {
    if (id) sessionStorage.setItem(CLAVE_TURNO, id)
    else sessionStorage.removeItem(CLAVE_TURNO)
  } catch {
    // sin almacenamiento: el turno no sobrevive a una recarga
  }
}

const mensajeDe = (e: unknown, defecto: string) => (e instanceof Error ? e.message : defecto)

/**
 * Ciclo de vida del turno en el cliente: crear, recuperar por id (tras recargar), releer y avanzar
 * el reloj. El avance lleva la `version` leída (`desde_version`): si el turno cambió, el servidor
 * responde TURNO_CAMBIO y aquí se relee el estado (así un reintento no avanza dos veces).
 * Un 404 (turno descartado o servidor reiniciado) vuelve al formulario con el mensaje del servidor
 * y avisa con `alReiniciar` para que la vista limpie su propio estado.
 */
export function useTurno(alReiniciar?: () => void) {
  const [idTurno, setIdTurno] = useState<string | null>(leerIdTurno)
  const [estado, setEstadoReact] = useState<EstadoTurno | null>(null)
  const [cargando, setCargando] = useState(idTurno !== null)
  const [errorCarga, setErrorCarga] = useState<string | null>(null)
  const [mensajeFormulario, setMensajeFormulario] = useState<string | null>(null)
  const [creando, setCreando] = useState(false)
  const [reintentoCarga, setReintentoCarga] = useState(0)
  const [avanzando, setAvanzando] = useState(false)
  const [errorAvance, setErrorAvance] = useState<string | null>(null)
  const avanzandoRef = useRef(false)
  const estadoRef = useRef<EstadoTurno | null>(null)
  const alReiniciarRef = useRef(alReiniciar)
  useEffect(() => {
    alReiniciarRef.current = alReiniciar
  })

  const setEstado = useCallback((e: EstadoTurno | null) => {
    estadoRef.current = e
    setEstadoReact(e)
  }, [])

  const reiniciar = useCallback(
    (mensaje: string | null) => {
      guardarIdTurno(null)
      setIdTurno(null)
      setEstado(null)
      setCargando(false)
      setErrorCarga(null)
      setErrorAvance(null)
      setMensajeFormulario(mensaje)
      alReiniciarRef.current?.() // la vista limpia lo suyo (llamada abierta, reproducción, anuncios)
    },
    [setEstado],
  )

  // Carga del turno guardado (p. ej. tras recargar la página). Si ya no existe, vuelve al formulario.
  useEffect(() => {
    if (!idTurno || estado !== null) return
    let vigente = true
    obtenerTurno(idTurno)
      .then((e) => {
        if (!vigente) return
        setEstado(e)
        setCargando(false)
        setErrorCarga(null)
      })
      .catch((e: unknown) => {
        if (!vigente) return
        if (e instanceof ErrorApi && e.estado === 404) {
          reiniciar(e.message)
        } else {
          setCargando(false)
          setErrorCarga(mensajeDe(e, 'No se pudo cargar el turno.'))
        }
      })
    return () => {
      vigente = false
    }
  }, [idTurno, estado, reintentoCarga, reiniciar, setEstado])

  /** Crea el turno; devuelve su estado inicial (null si falló: el mensaje queda en el formulario). */
  const iniciar = useCallback(
    async (d: DatosTurno): Promise<EstadoTurno | null> => {
      setCreando(true)
      setMensajeFormulario(null)
      try {
        const r = await crearTurno(d.foto, d.nLlamadas, d.semilla)
        guardarIdTurno(r.id_turno)
        setIdTurno(r.id_turno)
        setEstado(r.estado)
        setCargando(false)
        return r.estado
      } catch (e) {
        setMensajeFormulario(mensajeDe(e, 'No se pudo crear el turno.'))
        return null
      } finally {
        setCreando(false)
      }
    },
    [setEstado],
  )

  const refrescar = useCallback(async () => {
    if (!idTurno) return
    try {
      setEstado(await obtenerTurno(idTurno))
    } catch (e) {
      if (e instanceof ErrorApi && e.estado === 404) reiniciar(e.message)
      else setErrorAvance(mensajeDe(e, 'No se pudo actualizar el turno.'))
    }
  }, [idTurno, reiniciar, setEstado])

  /** Avanza el reloj; devuelve el estado nuevo, o null si no se avanzó (error, 409 o en curso). */
  const avanzar = useCallback(
    async (minutos: number): Promise<EstadoTurno | null> => {
      const actual = estadoRef.current
      if (!idTurno || !actual || avanzandoRef.current) return null
      avanzandoRef.current = true
      setAvanzando(true)
      setErrorAvance(null)
      try {
        const e = await avanzarTurno(idTurno, minutos, actual.version)
        setEstado(e)
        return e
      } catch (e) {
        if (e instanceof ErrorApi && e.estado === 404) {
          reiniciar(e.message)
        } else if (e instanceof ErrorApi && e.estado === 409) {
          setErrorAvance(e.message) // TURNO_CAMBIO o TURNO_TERMINADO: se relee el turno
          void refrescar()
        } else {
          setErrorAvance(mensajeDe(e, 'No se pudo avanzar el reloj.'))
        }
        return null
      } finally {
        avanzandoRef.current = false
        setAvanzando(false)
      }
    },
    [idTurno, reiniciar, refrescar, setEstado],
  )

  const reintentarCarga = useCallback(() => {
    setErrorCarga(null)
    setCargando(true)
    setReintentoCarga((n) => n + 1)
  }, [])

  return {
    idTurno,
    estado,
    setEstado,
    cargando,
    errorCarga,
    mensajeFormulario,
    creando,
    avanzando,
    errorAvance,
    iniciar,
    refrescar,
    avanzar,
    reiniciar,
    reintentarCarga,
  }
}
