// Tipos de la API (demo académica con datos ficticios).

export type Modalidad = 'ASISTIDA' | 'MANUAL'

export interface Zona {
  id_zona: string
  municipio: string
  comuna: string
  lat: number
  lon: number
  demanda: string
}

export interface Catalogo {
  aviso: string
  zonas: Zona[]
  moviles: { id_movil: string; tipo_movil: string; id_base: string }[]
}

export interface Escenario {
  id_escenario: string
  nombre: string
  descripcion: string
  fecha_hora_inicio: string
  n_solicitudes: number
}

export interface SolicitudCola {
  id_solicitud: string
  minuto_llegada: number
  codigo: string
  id_zona: string
  municipio: string | null
  comuna: string | null
  motivo_consulta: string
  discriminador: string
}

export interface PuntoSiguiente {
  orden: number
  tipo_punto: string
  minuto: number
}

export interface MovilFlota {
  id_movil: string
  tipo_movil: string
  estado: string
  id_zona_actual: string
  lat: number | null
  lon: number | null
  min_para_liberarse: number | null
  reservada: string | null
}

export interface Asignacion {
  id_movil: string
  tipo_movil: string
  rol: string
  zona_origen: string
  estado: string
  espera_min: number
  viaje_min: number
  llegada_min: number
  distancia_km: number
  costo: number
  advertencias: string[]
  desde_solicitud_min: number
}

export interface Elegible extends Omit<Asignacion, 'rol'> {
  roles_permitidos: string[]
}

export interface Descarte {
  id_movil: string
  tipo_movil: string
  motivo: string
}

export interface Alternativa {
  posicion: number
  moviles: Asignacion[]
  llegada_primera_min: number
  cumple: boolean
  margen_min: number
  costo_total: number
  reglas: string[]
  advertencias: string[]
  explicacion: string
  apoyo_sugerido: Asignacion | null
  ambulancia_pendiente: boolean
  ventaja_r04_min: number | null
  llegada_ambulancia_min: number | null
}

export interface Recomendacion {
  alternativas: Alternativa[]
  descartadas: Descarte[]
  mensajes: string[]
}

export interface Caso {
  modalidad: Modalidad
  id_escenario: string
  solicitud: {
    id_solicitud: string
    id_zona: string
    municipio: string | null
    comuna: string | null
    lat: number | null
    lon: number | null
    minuto_llegada: number
    codigo_inicial: string
    motivo_consulta: string
    discriminador: string
  }
  orden: number
  tipo_punto: string
  minuto: number
  instante: string
  codigo_vigente: string
  objetivo_min: number
  medido_desde: string
  flota: MovilFlota[]
  elegibles: Elegible[]
  descartes: Descarte[]
  recomendacion?: Recomendacion
}

export interface MovilElegida {
  id_movil: string
  rol: string
}

export interface CuerpoDecision {
  id_decision: string
  id_sesion: string
  id_solicitud: string
  orden: number
  modalidad: Modalidad
  segundos_decision: number
  moviles: MovilElegida[]
  motivo: string | null
  tras_decision?: string
}

export interface RespuestaDecision {
  id_decision: string
  creado: boolean
  registro: Record<string, unknown>
  siguiente_punto: PuntoSiguiente | null
}

/** Evaluación de una móvil de la referencia con la fórmula del motor. */
export interface EvaluacionReferencia extends Asignacion {
  salida?: string
  preferencia?: number | null
}

export interface ReferenciaMovil {
  orden: number
  id_movil: string
  tipo_movil: string
  rol: string
  zona_origen?: string
  /** Tiempo estimado de llegada anotado en la hoja histórica del despachador. */
  tiempo_hoja_min?: number
  minuto_asignacion?: number
  justificacion: string
  comentario_coordinador: string
  /** La móvil de la referencia evaluada con la fórmula del motor en el mismo estado. */
  evaluacion?: EvaluacionReferencia | null
  /** Salvedad o motivo por el que no se pudo evaluar; null si no hay nota. */
  nota_evaluacion?: string | null
}

export interface ResumenReferencia {
  llegada_min: number | null
  km: number | null
  costo: number | null
  cumple: boolean | null
}

export interface Revision {
  referencia: ReferenciaMovil[]
  evaluacion_referencia?: ResumenReferencia
  siguiente_punto: PuntoSiguiente | null
  comparacion: {
    misma_movil: boolean
    mismo_plan: boolean
    llegada_elegida_min: number | null
    llegada_referencia_min: number | null
    /** Elegida menos referencia: negativo = su decisión llega antes. */
    diferencia_llegada_min: number | null
    cumple_elegida: boolean | null
    cumple_referencia: boolean | null
    km_elegido: number | null
    km_referencia: number | null
    costo_elegido: number | null
    costo_referencia: number | null
  }
}
