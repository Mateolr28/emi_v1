import type { ErrorApi } from './api'
import type { ResultadoError } from './envio'
import type { EstadoTurno, LlamadaCola, MovilFlota, MovilTurno } from './tipos'

// Lógica pura de la simulación de turno: filtros, conversiones y textos.

export const TIPOS_MOVIL = ['TAM', 'TAB', 'VMD'] as const

export interface GrupoEstado {
  id: string
  etiqueta: string
  estados: string[]
}

/** Los estados se agrupan para filtrar (disponible/retornando, en ruta, atención/traslado, fuera). */
export const GRUPOS_ESTADO: GrupoEstado[] = [
  { id: 'LIBRE', etiqueta: 'Disponible / retornando', estados: ['DISPONIBLE', 'RETORNANDO'] },
  { id: 'EN_RUTA', etiqueta: 'En ruta', estados: ['EN_RUTA'] },
  { id: 'ATENDIENDO', etiqueta: 'En atención / traslado', estados: ['EN_ATENCION', 'EN_TRASLADO'] },
  { id: 'FUERA', etiqueta: 'Fuera de servicio', estados: ['FUERA_SERVICIO'] },
]

export const CODIGOS_COLA = ['01', '02', '07', '03', '06']

export interface Filtros {
  tipos: Set<string>
  grupos: Set<string>
  codigos: Set<string>
}

export const filtrosIniciales = (): Filtros => ({
  tipos: new Set(TIPOS_MOVIL),
  grupos: new Set(GRUPOS_ESTADO.map((g) => g.id)),
  codigos: new Set(CODIGOS_COLA),
})

export function grupoDeEstado(estado: string): string | null {
  return GRUPOS_ESTADO.find((g) => g.estados.includes(estado))?.id ?? null
}

export function filtrarFlota(flota: MovilTurno[], f: Filtros): MovilTurno[] {
  return flota.filter((m) => {
    const g = grupoDeEstado(m.estado)
    return f.tipos.has(m.tipo_movil) && (g === null || f.grupos.has(g))
  })
}

export const filtrarCola = (cola: LlamadaCola[], f: Filtros): LlamadaCola[] =>
  cola.filter((l) => f.codigos.has(l.codigo))

/** Alterna un valor de un conjunto sin mutar el original. */
export function alternar(conjunto: Set<string>, valor: string): Set<string> {
  const nuevo = new Set(conjunto)
  if (nuevo.has(valor)) nuevo.delete(valor)
  else nuevo.add(valor)
  return nuevo
}

/** Forma de móvil que usan el mapa y su colocación (la reserva se llama `reservada`). */
export const aMovilFlota = (m: MovilTurno): MovilFlota => ({
  id_movil: m.id_movil,
  tipo_movil: m.tipo_movil,
  estado: m.estado,
  id_zona_actual: m.id_zona_actual,
  lat: m.lat,
  lon: m.lon,
  min_para_liberarse: m.min_para_liberarse,
  reservada: m.reservada_para,
})

/** «n/den (pct %)»; con denominador 0 o porcentaje desconocido no se inventa un valor. */
export function textoCumplimiento(
  n: number,
  denominador: number,
  pct: number | null,
  formato: (x: number) => string,
): string {
  return pct === null || denominador === 0
    ? `${n}/${denominador} (—)`
    : `${n}/${denominador} (${formato(pct)} %)`
}

/** Cada cuántos minutos simulados se anuncia el avance a los lectores de pantalla. */
export const MINUTOS_ANUNCIO = 15

/** Errores del servidor con los que un intento de decisión ya no tiene salida (no se reintenta). */
export const CODIGOS_TERMINALES_TURNO = [
  'LLAMADA_NO_EN_COLA',
  'LLAMADA_YA_DESPACHADA',
  'TURNO_NO_EXISTE',
  'TURNO_TERMINADO',
  'TURNO_CAMBIO',
]

/**
 * Clasificación de los errores de decisión del turno por `codigo` estable. Sin código (servidor
 * antiguo) un 404 también es terminal; el resto cae en la clasificación por texto del caso.
 */
export function clasificarErrorTurno(err: ErrorApi): ResultadoError | null {
  if (err.codigo !== null && CODIGOS_TERMINALES_TURNO.includes(err.codigo)) {
    return { tipo: 'terminal', mensaje: err.message, codigo: err.codigo }
  }
  if (err.codigo === null && err.estado === 404) return { tipo: 'terminal', mensaje: err.message }
  return null
}

/** Rótulo obligatorio mientras decide el despachador simulado (actor de la simulación). */
export const ROTULO_DESPACHADOR_SIMULADO =
  'Despachador simulado: elige la recomendación n.º 1 del motor; no es una decisión humana'

/** Segundos simulados por decisión del despachador simulado (mismos límites que la API). */
export const SEGUNDOS_DECISION = { min: 10, max: 600, defecto: 60 } as const

/** Minutos simulados por tick de la reproducción (1×, 2× y 5×). */
export const VELOCIDADES = [1, 2, 5] as const

/** Un servidor antiguo no envía `despachador`: se interpreta como «persona». */
export const esAutomatico = (e: Pick<EstadoTurno, 'despachador'>): boolean =>
  e.despachador === 'automatico'
