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

/** Tarifa en pesos sin la sigla: «$1.800» (para «$1.800/km»). */
export function pesos(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return '—'
  return `$${Math.round(n).toLocaleString(LOCALE, { maximumFractionDigits: 0, useGrouping: true })}`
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

// ---------------------------------------------------------------- indicadores (F8)

export const segundos = (n: number | null | undefined) =>
  n === null || n === undefined ? '—' : `${numero(n, 1)} s`

/** «25,7 %». El valor ya viene en porcentaje (0..100). */
export const porcentaje = (n: number | null | undefined, decimales = 1) =>
  n === null || n === undefined || Number.isNaN(n) ? '—' : `${numero(n, decimales)} %`

/** Cumplimiento con denominador explícito: «6/8 (75,0 %)»; sin denominador, «0/0 (—)». */
export function fraccion(n: number, den: number): string {
  return `${numero(n, 0)}/${numero(den, 0)} (${den > 0 ? porcentaje((n / den) * 100) : '—'})`
}

/** «1 decisión» / «3 decisiones»: cantidad con separador de miles y la palabra en singular o plural. */
export const plural = (n: number, uno: string, varios: string) => `${numero(n, 0)} ${n === 1 ? uno : varios}`

/** Entero con separador de miles (conteos). */
export const entero = (n: number) => numero(n, 0)

/** Eje con entero si lo es y 1 decimal si no (sin «,0» sobrante en marcas redondas). */
export const decimal = (n: number) => numero(n, Number.isInteger(n) ? 0 : 1)

/** Costo en miles de COP para el eje: «$153 mil». */
export const miles = (n: number) => `$${numero(n / 1000, Number.isInteger(n / 1000) ? 0 : 1)} mil`

/**
 * Presentación es-CO de un texto libre de la API (metas y líneas base de los KPI, que traen punto decimal
 * y «34%» pegado). Solo toca números: decimal con coma, miles con punto en enteros de 4 o más cifras
 * y un espacio antes de «%». No toca rangos («24–44»), códigos («01», ≤ 3 cifras) ni lo que ya tiene coma.
 */
export function textoEsCO(texto: string): string {
  return texto
    .replace(/\d+(?:\.\d+)?/g, (t) => {
      if (t.includes('.')) return t.replace('.', ',')
      return t.length >= 4 && !t.startsWith('0') ? t.replace(/\B(?=(\d{3})+$)/g, '.') : t
    })
    .replace(/(\d)\s*%/g, '$1 %')
}

/**
 * Valor de un KPI para mostrar: es-CO y, si el texto es un número solo (con operador ≤ ≥ y comentario
 * entre paréntesis opcional), la unidad del KPI pegada al valor («≤ 20 min», «52,9 min», «127.300 COP»).
 * Los textos compuestos («01: 25,7 %», «Reducir 10 %») ya llevan sus unidades. «índice» no es unidad.
 */
export function valorKpi(texto: string, unidad: string): string {
  const t = textoEsCO(texto)
  const m = /^([≤≥<>]\s*)?(\d[\d.,]*)(\s*\(.*\))?$/.exec(t)
  if (!m || !unidad || unidad === 'índice') return t
  const u = unidad === '%' ? ' %' : ` ${unidad}`
  return `${m[1] ?? ''}${m[2]}${u}${m[3] ?? ''}`
}

/** Fecha y hora de registro (ISO con zona) -> «26/11 16:24», sin pasar por la zona horaria del navegador. */
export function fechaHoraCorta(iso: string): string {
  const m = /^\d{4}-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(iso)
  return m ? `${m[2]}/${m[1]} ${m[3]}:${m[4]}` : iso
}

/** Hora local de una marca de tiempo: «14:05:09». */
export const horaLocal = (d: Date) =>
  d.toLocaleTimeString('es-CO', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })
