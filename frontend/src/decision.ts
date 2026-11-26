import type { Alternativa, Caso, Elegible, MovilElegida, Modalidad } from './tipos'

const CLAVE_SESION = 'torre.id_sesion'
const MARCA_PESTANA = 'torre-despacho'

/**
 * Un UUID por pestaña. Se guarda en sessionStorage, que se conserva al recargar pero se COPIA al
 * duplicar la pestaña. Para no compartir sesión entre pestañas duplicadas se deja una marca en
 * window.name: si sessionStorage trae un id pero window.name no tiene la marca, es una pestaña
 * nueva con el almacenamiento copiado, así que se genera un id nuevo.
 * Límite: si el navegador también copiara window.name al duplicar, no se podría distinguir.
 */
export function obtenerIdSesion(): string {
  try {
    const guardado = sessionStorage.getItem(CLAVE_SESION)
    if (guardado && window.name === MARCA_PESTANA) return guardado
    const nuevo = crypto.randomUUID()
    sessionStorage.setItem(CLAVE_SESION, nuevo)
    window.name = MARCA_PESTANA
    return nuevo
  } catch {
    return crypto.randomUUID()
  }
}

export interface Eleccion {
  moviles: MovilElegida[]
  pendiente: boolean
  /** De dónde viene la elección: tarjeta de alternativa (posición) o selección propia. */
  fuente: 'alternativa' | 'propia' | null
  posicion: number | null
}

export const ELECCION_VACIA: Eleccion = {
  moviles: [],
  pendiente: false,
  fuente: null,
  posicion: null,
}

const clave = (ms: MovilElegida[]) =>
  ms
    .map((m) => m.id_movil)
    .sort()
    .join('|')

/** Posición de la alternativa sugerida cuyo conjunto de móviles coincide, o null. */
export function posicionSugerida(moviles: MovilElegida[], alternativas: Alternativa[]): number | null {
  if (moviles.length === 0) return null
  const k = clave(moviles)
  const alt = alternativas.find((a) => clave(a.moviles) === k)
  return alt ? alt.posicion : null
}

/** El motivo es obligatorio si es pendiente, o en ASISTIDA si la elección no es una alternativa. */
export function motivoObligatorio(
  eleccion: Eleccion,
  modalidad: Modalidad,
  alternativas: Alternativa[],
): boolean {
  if (eleccion.pendiente) return true
  if (modalidad !== 'ASISTIDA' || eleccion.moviles.length === 0) return false
  return posicionSugerida(eleccion.moviles, alternativas) === null
}

/**
 * Devuelve un mensaje de error del cliente o null si la elección es enviable.
 * Refleja la regla del servidor (casos.evaluar_eleccion / construir_registro): un plan de dos
 * móviles es exactamente una VMD (primer respondiente) más una ambulancia (TAM o TAB), y el
 * motivo es obligatorio para pendiente o para una elección fuera de las alternativas en ASISTIDA.
 * El servidor valida de nuevo: esta comprobación solo evita viajes inútiles.
 */
export function validarEleccion(
  eleccion: Eleccion,
  motivo: string,
  modalidad: Modalidad,
  alternativas: Alternativa[],
  elegibles: Elegible[],
): string | null {
  if (!eleccion.pendiente && eleccion.moviles.length === 0) {
    return 'Elija una móvil o marque «Dejar pendiente / sin asignar».'
  }
  if (eleccion.moviles.length === 2) {
    const tipos = eleccion.moviles.map(
      (m) => elegibles.find((e) => e.id_movil === m.id_movil)?.tipo_movil,
    )
    const vmd = tipos.filter((t) => t === 'VMD').length
    const ambulancias = tipos.filter((t) => t === 'TAM' || t === 'TAB').length
    if (vmd !== 1 || ambulancias !== 1) {
      return 'Un plan de dos móviles es una VMD (primer respondiente) más una ambulancia.'
    }
  }
  if (motivoObligatorio(eleccion, modalidad, alternativas) && motivo.trim() === '') {
    return eleccion.pendiente
      ? 'El motivo es obligatorio cuando se deja el caso pendiente.'
      : 'El motivo es obligatorio cuando se elige una móvil distinta de las alternativas propuestas.'
  }
  return null
}

export function esPlanDosMoviles(caso: Caso): boolean {
  return (
    (caso.tipo_punto === 'PRINCIPAL' || caso.tipo_punto === 'REASIGNACION') &&
    (caso.codigo_vigente === '01' || caso.codigo_vigente === '02')
  )
}
