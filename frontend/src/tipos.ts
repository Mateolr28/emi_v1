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

// ---------------------------------------------------------------- simulación de turno (F6)

export type FotoTurno = 'ESC-02' | 'ESC-04'

export interface RelojTurno {
  minuto: number
  instante: string
  inicio: string
  duracion_min: number
  limite_min: number
  prorroga: boolean
}

export interface LlamadaCola {
  posicion: number
  id_llamada: string
  minuto_llegada: number
  hora_solicitud: string
  codigo: string
  objetivo_min: number
  espera_min: number
  excede_objetivo: boolean
  meta_r02_min: number | null
  excede_meta_r02: boolean | null
  id_zona: string
  comuna: string | null
  municipio: string | null
  lat: number | null
  lon: number | null
  motivo_consulta: string
  discriminador: string
  intentos_previos: number
  motivo_pendiente: string | null
  /** Volvió a la cola por un desvío R06 (se reabre como REASIGNACION). */
  reasignada: boolean
  /** Nota del servidor (desvío R06, decisión guardada sin aplicar). */
  observacion: string | null
}

export interface MovilTurno {
  id_movil: string
  tipo_movil: string
  estado: string
  id_zona_actual: string
  lat: number | null
  lon: number | null
  min_para_liberarse: number | null
  servicio_actual: { id_llamada: string; estado: string } | null
  reservada_para: string | null
}

export interface MetricasCodigo {
  llegadas: number
  despachadas: number
  pendientes: number
  /** Despachadas con cumplimiento medible. */
  medidas: number
  /** Pendientes que ya exceden el objetivo (cuentan como incumplidas en el denominador). */
  pendientes_vencidas: number
  cumplen_objetivo: number
  /** medidas + pendientes_vencidas */
  denominador_objetivo: number
  pct_cumple: number | null
  /** Solo despachadas, hasta la asignación. */
  espera_asignacion_media_min: number | null
  /** Solo pendientes, hasta ahora. */
  espera_actual_media_min: number | null
  meta_r02_min?: number
  cumplen_r02?: number
  /** despachadas + pendientes con espera > meta R02 (solo 01 y 02). */
  denominador_r02?: number
}

export interface MetricasTurno {
  llamadas_llegadas: number
  resueltas_telefono: number
  rotulo_resueltas_telefono: string
  rotulo_r02: string
  despachadas: number
  pendientes: number
  pendientes_exceden_objetivo: number
  decisiones_guardadas: number
  /** Suma completa de cada decisión guardada. */
  km_comprometidos: number
  costo_comprometido: number
  /** Descuenta el tramo no recorrido por una móvil desviada (R06). */
  km_efectivos: number
  costo_efectivo: number
  /** Iguales a los efectivos. */
  km_acumulados: number
  costo_acumulado: number
  por_codigo: Record<string, MetricasCodigo>
  ocupacion: Record<string, { ocupadas: number; activas: number }>
}

export interface EstadoTurno {
  id_turno: string
  foto: FotoTurno
  semilla: number
  n_llamadas: number
  id_escenario: string
  aviso: string
  /** Sube en cada avance y en cada decisión aplicada (concurrencia optimista). */
  version: number
  rotulos: string[]
  reloj: RelojTurno
  terminado: boolean
  cola: LlamadaCola[]
  flota: MovilTurno[]
  metricas: MetricasTurno
}

export interface CuerpoDecisionTurno {
  id_decision: string
  id_sesion: string
  id_llamada: string
  modalidad: Modalidad
  segundos_decision: number
  moviles: MovilElegida[]
  motivo: string | null
  /** `version` de la llamada abierta; si el turno cambió, el servidor responde TURNO_CAMBIO. */
  version_vista: number
}

export interface RespuestaDecisionTurno {
  id_decision: string
  creado: boolean
  registro: Record<string, unknown>
  estado: EstadoTurno
}

/** Caso de una llamada del turno: la misma forma que un caso por escenario, más datos del turno. */
export interface CasoTurno extends Caso {
  id_turno: string
  version: number
  espera_min: number
  duracion_operativa: string
}
