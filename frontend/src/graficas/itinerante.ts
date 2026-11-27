// Tabindex itinerante: una gráfica es UNA parada de tabulador. La fila activa tiene tabindex 0 y las
// demás -1; las flechas arriba/abajo (y Inicio/Fin) mueven el foco entre las filas de esa gráfica.
import { useCallback, useState } from 'react'
import type { KeyboardEvent } from 'react'

export function useItinerante(total: number) {
  const [activa, setActiva] = useState(0)
  const actual = Math.min(activa, Math.max(0, total - 1)) // si cambian las filas (filtros), no queda fuera de rango
  const alTeclear = useCallback((e: KeyboardEvent<HTMLElement>) => {
    const origen = e.target as HTMLElement
    if (!origen.hasAttribute('data-fila')) return
    const filas = [...e.currentTarget.querySelectorAll<HTMLElement>('[data-fila]')]
    const i = filas.indexOf(origen)
    let destino: number
    if (e.key === 'ArrowDown') destino = Math.min(filas.length - 1, i + 1)
    else if (e.key === 'ArrowUp') destino = Math.max(0, i - 1)
    else if (e.key === 'Home') destino = 0
    else if (e.key === 'End') destino = filas.length - 1
    else return
    e.preventDefault()
    filas[destino]?.focus()
  }, [])
  return { tabIndexDe: (i: number) => (i === actual ? 0 : -1), activar: setActiva, alTeclear }
}
