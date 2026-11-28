// Tipos de la API (demo académica con datos ficticios).

export type Modalidad = 'ASISTIDA' | 'MANUAL'
/** Lo que puede traer el registro: además de las humanas, la del despachador simulado del turno. */
export type ModalidadRegistro = Modalidad | 'AUTOMATICA'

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
  /** F7: quién estimó el viaje; «modelo» = IA (la fórmula queda en `viaje_formula_min`). */
  estimador_viaje?: 'formula' | 'modelo'
  viaje_formula_min?: number | null
  /** Por qué el modelo no se aplicó a esta móvil (segmento sin mejora, fuera de rango) o «forzado». */
  estimador_viaje_motivo?: string | null
  /** Compatibilidad del tipo de móvil con el código (solo en las alternativas de ASISTIDA). */
  preferencia?: Preferencia
  /** Tarifas del catálogo con las que se calculó el costo. */
  costo_km?: number | null
  costo_hora?: number | null
}

export type Preferencia =
  | 'PREFERIDA'
  | 'PERMITIDA'
  | 'NO_RECOMENDADA'
  | 'SOLO_ESTABILIZACION'
  | 'NO_PERMITIDA'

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
  /** Llegada de la primera móvil si el viaje se estimara con la fórmula (igual a la llegada si decide la fórmula). */
  llegada_formula_min?: number
  cumple_formula?: boolean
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
  /** Solo se muestra en ASISTIDA (en MANUAL no se revela nada del ranking). */
  posible_traslado?: boolean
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

/** Quién decide en el turno: la persona o el despachador simulado (elige la recomendación n.º 1). */
export type Despachador = 'persona' | 'automatico'

/** Una decisión aplicada en el turno (la del despachador simulado o la de la persona). */
export interface DecisionFeed {
  id_decision: string
  /** Minuto del reloj simulado en que se tomó. */
  minuto: number
  id_llamada: string
  codigo: string
  moviles: { id_movil: string; rol: string; tipo_movil: string }[]
  /** Sin móviles: la llamada quedó pendiente (ver `motivo`). */
  pendiente: boolean
  tipo_plan: string
  /** Llegada estimada de la primera móvil, en minutos desde la solicitud (None si pendiente). */
  llegada_min: number | null
  llegada_ambulancia_min: number | null
  /** Espera de la llamada hasta esta decisión. */
  espera_min: number
  cumple: boolean | null
  /** true: la tomó el despachador simulado (no es una decisión humana). */
  automatica: boolean
  modalidad: string
  motivo: string | null
}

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
  /** Decisiones tomadas por el despachador simulado (ausente en servidores antiguos). */
  decisiones_automaticas?: number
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
  /** Ausentes en servidores antiguos: se interpreta como «persona». */
  despachador?: Despachador
  segundos_por_decision?: number
  /** Minuto en que el despachador simulado queda libre (null con la persona). */
  despachador_libre_en?: number | null
  rotulo_despachador?: string | null
  /** Las 20 decisiones más recientes, la más nueva primero. */
  ultimas_decisiones?: DecisionFeed[]
  /** Solo en la respuesta de avanzar: las decisiones tomadas en ese avance. */
  decisiones_avance?: DecisionFeed[]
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

// ---------------------------------------------------------------- modelos IA (F7)

export interface MetricasGrupo {
  n: number
  mae_modelo: number
  mae_referencia: number
  /** Solo el viaje: híbrido, fórmula, referencia fuerte y si el código usa IA. */
  mae_hibrido?: number
  mae_formula?: number
  mae_mediana_cociente?: number
  usa_ia?: boolean
}

export interface SeleccionSegmentos {
  corte_interno: string
  n_entrenamiento_interno: number
  n_validacion_interno: number
  grupos: Record<
    string,
    { codigos: string[]; n: number; mae_modelo: number | null; mae_formula: number | null; activo: boolean }
  >
}

export interface ModeloIA {
  nombre: string
  activo: boolean
  /** Por qué está inactivo (null si está activo). */
  motivo: string | null
  corte: string | null
  n_entrenamiento: number | null
  n_validacion: number | null
  mae_modelo: number | null
  mae_referencia: number | null
  mejora: number | null
  mejora_pct: number | null
  referencia: string | null
  objetivo: string | null
  variables: string[]
  por_tipo_movil: Record<string, MetricasGrupo>
  por_codigo: Record<string, MetricasGrupo>
  mae_mediana_linea_tiempo_actual: number | null
  entrenado_en: string | null
  semilla: number | null
  version_sklearn: string | null
  /** Identificador corto del modelo (fecha de entrenamiento + sha256 corto). */
  id_modelo?: string | null
  /** Solo el viaje (híbrido por código). */
  mae_hibrido?: number | null
  mae_modelo_puro?: number | null
  mae_formula?: number | null
  mae_referencia_fuerte?: number | null
  segmentos_activos?: string[]
  grupos_activos?: string[]
  seleccion_segmentos?: SeleccionSegmentos | null
}

export interface EstadoModelos {
  modo_viaje: 'formula' | 'modelo' | 'auto'
  modo_viaje_valor_invalido?: string | null
  viaje_en_uso: 'formula' | 'modelo'
  viaje_forzado?: boolean
  /** Códigos de clasificación cuyo viaje estima la IA (el resto usa la fórmula). */
  viaje_segmentos_ia?: string[]
  viaje_segmentos_formula?: string[]
  efectos?: string
  duracion_en_uso: 'mediana' | 'modelo'
  viaje: ModeloIA
  duracion: ModeloIA
  rotulo: string
  aviso: string
  alcance: string
}

// ---------------------------------------------------------------- indicadores y gráficas (F8)

export type Origen = 'CASO' | 'SIMULACION'

/** Una decisión del registro (GET /api/decisiones). Un valor desconocido es null, nunca 0. */
export interface Decision {
  id_decision: string
  id_sesion: string
  fecha_hora_registro: string
  origen: Origen
  id_escenario: string
  id_solicitud: string
  orden: number
  codigo_emi: string
  objetivo_min: number | null
  modalidad: ModalidadRegistro
  segundos_decision: number | null
  tipo_plan: string | null
  r04_en_condiciones: boolean | null
  moviles: string[]
  roles: string[]
  primera_llegada_min: number | null
  llegada_ambulancia_min: number | null
  cumple: boolean | null
  margen_min: number | null
  /** Total de la decisión completa (no se repite por móvil). */
  km_total: number | null
  costo_total: number | null
  motivo?: string | null
  /** Una entrada por móvil; `cumple_r02` solo en decisiones de CASO con código 01/02. */
  detalle?: DetalleDecision[]
}

export interface DetalleDecision {
  id_movil?: string
  estimador_viaje?: string | null
  cumple_r02?: boolean | null
}

/** Una decisión de la sesión frente a la referencia en el mismo estado (GET /api/decisiones/comparacion). */
export interface ComparacionDecision {
  id_decision: string
  id_escenario: string
  id_solicitud: string
  orden: number
  codigo: string
  modalidad: ModalidadRegistro
  tipo_plan: string | null
  estimador_viaje: string | null
  elegido: ResultadoComparado
  referencia: ResultadoComparado
  misma_movil: boolean
}

export interface ResultadoComparado {
  moviles: string[]
  llegada_min: number | null
  cumple: boolean | null
  km: number | null
  costo: number | null
}

export interface RespuestaComparacion {
  id_sesion: string
  aviso: string
  comparaciones: ComparacionDecision[]
}

export interface FilaBanco {
  id_escenario: string
  n_solicitudes: number
  cumple_ref: number
  cumple_motor: number
  no_atendidas_ref: number
  no_atendidas_motor: number
  km_ref: number | null
  km_motor: number | null
  costo_ref: number | null
  costo_motor: number | null
  llegada_media_ref_min: number | null
  llegada_media_motor_min: number | null
}

export interface ResumenBanco {
  politica: string
  rotulo_ref: string
  escenarios: FilaBanco[]
  total: FilaBanco
  /** Bloque aparte del traslado (escala distinta: no entra en el total). */
  traslado?: FilaBanco | null
  aviso: string
  rotulo_demo: string
  rotulo_viaje: string
}

export interface Kpi {
  id_kpi: string
  nombre: string
  definicion: string
  unidad: string
  meta_referencia: string
  linea_base_ficticia: string
  rotulo?: string
}

export interface LineaBaseClase {
  clasificacion: string
  descripcion: string
  escala_manchester: string
  servicios: number | null
  tiempo_objetivo_min: number | null
  tr_p90_min: number | null
  pct_cumple_objetivo: number | null
}

export interface Indicadores {
  rotulo: string
  aviso: string
  nota: string
  kpis: Kpi[]
  linea_base_por_clasificacion: LineaBaseClase[]
}
