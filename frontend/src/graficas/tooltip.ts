// Contexto del tooltip de una gráfica. Una sola burbuja por gráfica; la muestran el ratón y el foco.
import { createContext, useCallback, useContext, useMemo } from 'react'
import type { FocusEvent, PointerEvent } from 'react'

export interface LineaTip {
  /** Color de la marca de la serie (una llave corta junto al nombre). */
  color?: string
  nombre: string
  valor: string
}

export interface ContenidoTip {
  titulo: string
  lineas: LineaTip[]
}

export interface ControlTip {
  mostrar: (el: Element, clientX: number | null, contenido: ContenidoTip) => void
  ocultar: () => void
}

export const ContextoTip = createContext<ControlTip>({ mostrar: () => {}, ocultar: () => {} })

/** Props de ratón y foco para que una marca muestre su tooltip (los textos van como texto, nunca como HTML). */
export function useMarca(contenido: ContenidoTip) {
  const { mostrar, ocultar } = useContext(ContextoTip)
  const alEntrar = useCallback(
    (e: PointerEvent<HTMLElement>) => mostrar(e.currentTarget, e.clientX, contenido),
    [mostrar, contenido],
  )
  const alFocalizar = useCallback(
    (e: FocusEvent<HTMLElement>) => mostrar(e.currentTarget, null, contenido),
    [mostrar, contenido],
  )
  return useMemo(
    () => ({
      onPointerEnter: alEntrar,
      onPointerMove: alEntrar,
      onPointerLeave: ocultar,
      onFocus: alFocalizar,
      onBlur: ocultar,
    }),
    [alEntrar, alFocalizar, ocultar],
  )
}

export const textoTip = (c: ContenidoTip) =>
  `${c.titulo}: ${c.lineas.map((l) => `${l.nombre} ${l.valor}`).join('; ')}`
