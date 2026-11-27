import { useCallback, useEffect, useState } from 'react'

/** Intervalo del avance automático: 1 min simulado cada 2 s reales. */
export const INTERVALO_REPRODUCCION_MS = 2000

interface Opciones {
  /** Puede reproducirse (sin llamada abierta y con el turno en marcha). */
  habilitada: boolean
  /** Hay un avance en vuelo: no se programa otro. */
  avanzando: boolean
  /** Cambia con cada avance (reprograma el temporizador). */
  version: number | null
  /** Avanza 1 minuto; devuelve false si no se pudo (la reproducción se pausa). */
  avanzar: () => Promise<boolean>
}

/**
 * Avance automático del reloj. Un solo temporizador a la vez: se reprograma tras cada respuesta y
 * se cancela al pausar, al deshabilitarse (llamada abierta, turno terminado) y al desmontar.
 */
export function useReproduccion({ habilitada, avanzando, version, avanzar }: Opciones) {
  const [reproduciendo, setReproduciendo] = useState(false)
  const activa = reproduciendo && habilitada

  useEffect(() => {
    if (!activa || avanzando || version === null) return
    const id = setTimeout(() => {
      void avanzar().then((ok) => {
        if (!ok) setReproduciendo(false)
      })
    }, INTERVALO_REPRODUCCION_MS)
    return () => clearTimeout(id)
  }, [activa, avanzando, version, avanzar])

  const alternar = useCallback(() => setReproduciendo((r) => !r), [])
  const pausar = useCallback(() => setReproduciendo(false), [])
  return { reproduciendo, activa, alternar, pausar }
}
