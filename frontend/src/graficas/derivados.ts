// Texto alternativo y tabla derivados de los MISMOS datos que dibuja la gráfica
// (así «Ver tabla» y la gráfica no pueden discrepar).
import type { FilaBarras } from './BarrasH'
import type { FilaPuntos } from './Puntos'
import type { DatosTabla } from './TablaDatos'

const nombreFila = (f: { etiqueta: string; detalle?: string }) =>
  f.detalle ? `${f.etiqueta} (${f.detalle})` : f.etiqueta

export function altBarras(descripcion: string, filas: FilaBarras[]): string {
  const cuerpo = filas
    .map((f) => `${nombreFila(f)}: ${f.barras.map((b) => `${b.serie.nombre} ${b.texto}`).join(', ')}`)
    .join('; ')
  return `${descripcion}. Barras horizontales sobre un solo eje. ${cuerpo || 'Sin datos'}.`
}

export function tablaBarras(caption: string, primera: string, filas: FilaBarras[]): DatosTabla {
  const series = filas[0]?.barras.map((b) => b.serie.nombre) ?? []
  return {
    caption,
    columnas: [primera, ...series],
    filas: filas.map((f) => [nombreFila(f), ...f.barras.map((b) => b.texto)]),
  }
}

export function altPuntos(descripcion: string, filas: FilaPuntos[]): string {
  const cuerpo = filas
    .map((f) => `${nombreFila(f)}: ${f.puntos.map((p) => `${p.serie.nombre} ${p.texto}`).join(', ') || 'sin puntos'}`)
    .join('; ')
  return `${descripcion}. Puntos sobre un solo eje horizontal. ${cuerpo || 'Sin datos'}.`
}
