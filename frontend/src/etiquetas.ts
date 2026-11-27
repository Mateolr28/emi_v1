import type { SolicitudCola } from './tipos'

export const DESCRIPCION_CODIGO: Record<string, string> = {
  '01': 'Emergencia - 15 min',
  '02': 'Urgencia - 20 min',
  '07': 'Priorizado - 45 min',
  '03': 'Consulta - 90 min',
  '06': 'Consulta banal - 180 min',
}

// R01: gravedad decreciente.
export const ORDEN_CODIGO = ['01', '02', '07', '03', '06']

export const TIPO_PUNTO: Record<string, string> = {
  PRINCIPAL: 'Primera respuesta',
  REASIGNACION: 'Reasignación',
  PLAN_AMBULANCIA: 'Ambulancia del plan R04',
  APOYO_MEDICO: 'Apoyo médico',
  TRASLADO: 'Traslado',
}

export const ESTADO_MOVIL: Record<string, string> = {
  DISPONIBLE: 'Disponible',
  RETORNANDO: 'Retornando',
  EN_RUTA: 'En ruta',
  EN_ATENCION: 'En atención',
  EN_TRASLADO: 'En traslado',
  FUERA_SERVICIO: 'Fuera de servicio',
}

export const ROL: Record<string, string> = {
  ATENCION: 'Atención',
  ATENCION_Y_TRASLADO: 'Atención y traslado',
  PRIMER_RESPONDIENTE_ESTABILIZACION: 'Primer respondiente (estabilización)',
  APOYO_MEDICO: 'Apoyo médico',
  TRASLADO: 'Traslado',
}

export const PREFERENCIA: Record<string, string> = {
  PREFERIDA: 'Preferida',
  PERMITIDA: 'Permitida',
  NO_RECOMENDADA: 'No recomendada',
  SOLO_ESTABILIZACION: 'Solo estabilización',
}

export const etiquetaPreferencia = (p: string | undefined) => (p ? (PREFERENCIA[p] ?? null) : null)

export const etiquetaTipoPunto = (t: string) => TIPO_PUNTO[t] ?? t
export const etiquetaEstado = (e: string) => ESTADO_MOVIL[e] ?? e
export const etiquetaRol = (r: string) => ROL[r] ?? r

/** Orden de la cola por R01: código 01>02>07>03>06 y luego minuto de llegada. */
export function ordenarCola(solicitudes: SolicitudCola[]): SolicitudCola[] {
  const rango = (c: string) => {
    const i = ORDEN_CODIGO.indexOf(c)
    return i === -1 ? ORDEN_CODIGO.length : i
  }
  return [...solicitudes].sort(
    (a, b) =>
      rango(a.codigo) - rango(b.codigo) ||
      a.minuto_llegada - b.minuto_llegada ||
      a.id_solicitud.localeCompare(b.id_solicitud),
  )
}

// ---------------------------------------------------------------- indicadores (F8)

export const AVISO_BANCO =
  'Contiene la comparación con las decisiones de referencia; consúltelo después de los ensayos.'
export const ROTULO_LINEA_BASE =
  'Línea base ficticia calculada sobre el histórico; no es resultado del ensayo'
export const ROTULO_DEMO = 'Demo académica con datos ficticios'
