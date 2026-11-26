// Formato es-CO: coma decimal; 1 decimal en minutos y km; COP sin decimales.

const LOCALE = 'es-CO'

export function numero(n: number | null | undefined, decimales = 1): string {
  if (n === null || n === undefined || Number.isNaN(n)) return '—'
  return n.toLocaleString(LOCALE, {
    minimumFractionDigits: decimales,
    maximumFractionDigits: decimales,
    useGrouping: true,
  })
}

export const minutos = (n: number | null | undefined) =>
  n === null || n === undefined ? '—' : `${numero(n, 1)} min`

export const kilometros = (n: number | null | undefined) =>
  n === null || n === undefined ? '—' : `${numero(n, 1)} km`

export function cop(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return '—'
  return `$${Math.round(n).toLocaleString(LOCALE, { maximumFractionDigits: 0, useGrouping: true })} COP`
}

/** Cronómetro mm:ss a partir de segundos. */
export function reloj(segundos: number): string {
  const s = Math.max(0, Math.floor(segundos))
  const mm = String(Math.floor(s / 60)).padStart(2, '0')
  const ss = String(s % 60).padStart(2, '0')
  return `${mm}:${ss}`
}

/** Instante del escenario (ISO sin zona) -> «28/03/2026 21:01». */
export function instanteEscenario(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(iso)
  return m ? `${m[3]}/${m[2]}/${m[1]} ${m[4]}:${m[5]}` : iso
}

/** Texto del margen frente al objetivo. Un exceso < 0,05 min se vería «0,0 min»: se dice «menos de 0,1 min». */
export function textoMargen(alt: { cumple: boolean; margen_min: number }): string {
  const abs = Math.abs(alt.margen_min)
  if (alt.cumple) return `Cumple el objetivo con ${numero(abs, 1)} min de margen`
  return abs < 0.05
    ? 'Excede el objetivo en menos de 0,1 min'
    : `Excede el objetivo en ${numero(abs, 1)} min`
}

/** Diferencia de llegada (elegida menos referencia): negativo = su decisión llega antes. */
export function textoDiferencia(d: number | null | undefined): string {
  if (d === null || d === undefined || Number.isNaN(d)) return '—'
  if (Math.abs(d) < 0.05) return 'Misma llegada'
  const n = `${numero(Math.abs(d), 1)} min`
  return d < 0 ? `Su decisión llega ${n} antes` : `Su decisión llega ${n} después`
}
