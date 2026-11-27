// Escala lineal con marcas «redondas» (0 / 10 / 20 ...). Un solo eje por gráfica.

export interface Escala {
  max: number
  ticks: number[]
}

const PASOS = [1, 2, 2.5, 5, 10]
const PASOS_ENTEROS = [1, 2, 5, 10]

/** `entero`: las marcas son números enteros (conteos). */
export function escalaNice(maximo: number, objetivoMarcas = 4, entero = false): Escala {
  if (!Number.isFinite(maximo) || maximo <= 0) return { max: 1, ticks: [0, 1] }
  const crudo = maximo / objetivoMarcas
  const mag = entero ? Math.max(1, 10 ** Math.floor(Math.log10(crudo))) : 10 ** Math.floor(Math.log10(crudo))
  const f = crudo / mag
  const pasos = entero ? PASOS_ENTEROS : PASOS
  const paso = (pasos.find((p) => f <= p) ?? 10) * mag
  const n = Math.max(1, Math.ceil(maximo / paso - 1e-9))
  const ticks = Array.from({ length: n + 1 }, (_, i) => Number((i * paso).toFixed(10)))
  return { max: ticks[n], ticks }
}

/** Posición (0..100) de un valor dentro de la escala. */
export const posicion = (valor: number, escala: Escala) =>
  Math.min(100, Math.max(0, (valor / escala.max) * 100))

/** Pocas barras: valor en la punta de todas. Muchas: solo la mayor y la menor (el resto, en tooltip y tabla). */
export function indicesEtiquetados(valores: (number | null)[], limite = 10): Set<number> {
  if (valores.length <= limite) return new Set(valores.map((_, i) => i))
  const idx = valores.map((v, i) => [v, i] as const).filter((x): x is [number, number] => x[0] !== null)
  if (idx.length === 0) return new Set() // todo sin dato: nada que etiquetar
  const ord = [...idx].sort((a, b) => a[0] - b[0])
  return new Set([ord[0][1], ord[ord.length - 1][1]])
}
