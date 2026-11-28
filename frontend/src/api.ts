import type {
  Catalogo,
  Caso,
  CasoTurno,
  CuerpoDecisionTurno,
  Despachador,
  EstadoModelos,
  EstadoTurno,
  FotoTurno,
  RespuestaDecisionTurno,
  CuerpoDecision,
  Decision,
  Indicadores,
  ResumenBanco,
  Escenario,
  Modalidad,
  RespuestaDecision,
  Revision,
  RespuestaComparacion,
  SolicitudCola,
} from './tipos'

export const MENSAJE_SIN_CONEXION = 'No se pudo conectar con el servidor local.'
export const MENSAJE_TIEMPO_AGOTADO = 'El servidor tardó demasiado en responder.'
export const MENSAJE_RESPUESTA_INESPERADA = 'Respuesta inesperada del servidor.'

/** Tiempo máximo de una lectura (GET). */
export const TIEMPO_GET_MS = 15000
/** Tiempo máximo del POST de la decisión; al agotarse el resultado es «incierto». */
export const TIEMPO_POST_MS = 20000

export class ErrorApi extends Error {
  /** 0 = sin respuesta (red caída o tiempo agotado); en otro caso, el código HTTP. */
  estado: number
  /** Código estable del servidor (p. ej. TURNO_CAMBIO), si lo envía; el texto (`message`) es para la persona. */
  codigo: string | null
  constructor(estado: number, mensaje: string, codigo: string | null = null) {
    super(mensaje)
    this.estado = estado
    this.codigo = codigo
  }
}

const esObjeto = (x: unknown): x is Record<string, unknown> =>
  typeof x === 'object' && x !== null && !Array.isArray(x)

interface Opciones {
  tiempoMs: number
  /** Comprobación mínima de la forma de una respuesta correcta. */
  validar?: (datos: unknown) => boolean
}

async function pedir<T>(
  url: string,
  init: RequestInit | undefined,
  { tiempoMs, validar }: Opciones,
): Promise<{ estado: number; datos: T }> {
  let resp: Response
  try {
    const signal = typeof AbortSignal.timeout === 'function' ? AbortSignal.timeout(tiempoMs) : undefined
    resp = await fetch(url, signal ? { ...init, signal } : init)
  } catch (e) {
    const nombre = (e as { name?: string } | null)?.name
    throw new ErrorApi(0, nombre === 'TimeoutError' || nombre === 'AbortError' ? MENSAJE_TIEMPO_AGOTADO : MENSAJE_SIN_CONEXION)
  }
  let datos: unknown = null
  let esJson = true
  try {
    datos = await resp.json()
  } catch {
    esJson = false
  }
  if (!resp.ok) {
    const detalle = esObjeto(datos) ? datos.detail : undefined
    const mensaje =
      typeof detalle === 'string' && detalle
        ? detalle
        : resp.status >= 500
          ? 'El servidor no pudo completar la operación.'
          : 'No se pudo completar la solicitud.'
    const codigo = esObjeto(datos) && typeof datos.codigo === 'string' ? datos.codigo : null
    throw new ErrorApi(resp.status, mensaje, codigo)
  }
  if (!esJson || (validar && !validar(datos))) {
    throw new ErrorApi(resp.status, MENSAJE_RESPUESTA_INESPERADA)
  }
  return { estado: resp.status, datos: datos as T }
}

async function obtener<T>(url: string, validar?: (datos: unknown) => boolean): Promise<T> {
  return (await pedir<T>(url, undefined, { tiempoMs: TIEMPO_GET_MS, validar })).datos
}

const esLista = (d: unknown) => Array.isArray(d)

/** Forma mínima de un caso: lo que la vista necesita para no fallar al dibujarlo. */
export function esCaso(d: unknown): boolean {
  if (!esObjeto(d) || !esObjeto(d.solicitud)) return false
  return (
    typeof d.solicitud.id_solicitud === 'string' &&
    typeof d.orden === 'number' &&
    typeof d.tipo_punto === 'string' &&
    typeof d.codigo_vigente === 'string' &&
    typeof d.instante === 'string' &&
    typeof d.objetivo_min === 'number' &&
    Array.isArray(d.flota) &&
    Array.isArray(d.elegibles) &&
    Array.isArray(d.descartes)
  )
}

const esRespuestaDecision = (d: unknown) =>
  esObjeto(d) && typeof d.id_decision === 'string' && d.id_decision !== ''

const esRevision = (d: unknown) =>
  esObjeto(d) && Array.isArray(d.referencia) && esObjeto(d.comparacion)

export const obtenerCatalogo = () =>
  obtener<Catalogo>('/api/catalogo', (d) => esObjeto(d) && Array.isArray(d.zonas))
export const obtenerModelos = () =>
  obtener<EstadoModelos>('/api/modelos', (d) => esObjeto(d) && esObjeto(d.viaje) && esObjeto(d.duracion))
export const obtenerEscenarios = () => obtener<Escenario[]>('/api/escenarios', esLista)
export const obtenerSolicitudes = (idEscenario: string) =>
  obtener<SolicitudCola[]>(`/api/escenarios/${encodeURIComponent(idEscenario)}/solicitudes`, esLista)

export function obtenerCaso(
  idSolicitud: string,
  orden: number,
  modalidad: Modalidad,
  trasDecision?: string,
): Promise<Caso> {
  const q = new URLSearchParams({ orden: String(orden), modalidad })
  if (trasDecision) q.set('tras_decision', trasDecision)
  return obtener<Caso>(`/api/casos/${encodeURIComponent(idSolicitud)}?${q}`, esCaso)
}

export async function guardarDecision(
  cuerpo: CuerpoDecision,
): Promise<{ estado: number; datos: RespuestaDecision }> {
  return pedir<RespuestaDecision>(
    '/api/decisiones',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(cuerpo),
    },
    { tiempoMs: TIEMPO_POST_MS, validar: esRespuestaDecision },
  )
}

export function obtenerRevision(
  idSolicitud: string,
  orden: number,
  idDecision: string,
  idSesion: string,
): Promise<Revision> {
  const q = new URLSearchParams({
    orden: String(orden),
    id_decision: idDecision,
    id_sesion: idSesion,
  })
  return obtener<Revision>(`/api/casos/${encodeURIComponent(idSolicitud)}/revision?${q}`, esRevision)
}

// ---------------------------------------------------------------- simulación de turno (F6)

const esEstadoTurno = (d: unknown): boolean =>
  esObjeto(d) &&
  typeof d.id_turno === 'string' &&
  typeof d.version === 'number' &&
  esObjeto(d.reloj) &&
  typeof d.reloj.minuto === 'number' &&
  Array.isArray(d.cola) &&
  Array.isArray(d.flota) &&
  esObjeto(d.metricas)

const JSON_POST = { 'Content-Type': 'application/json' }

export async function crearTurno(
  foto: FotoTurno,
  nLlamadas: number,
  semilla: number,
  despachador: Despachador = 'persona',
  segundosPorDecision = 60,
): Promise<{ id_turno: string; estado: EstadoTurno }> {
  const { datos } = await pedir<{ id_turno: string; estado: EstadoTurno }>(
    '/api/turnos',
    {
      method: 'POST',
      headers: JSON_POST,
      body: JSON.stringify({
        foto,
        n_llamadas: nLlamadas,
        semilla,
        despachador,
        segundos_por_decision: segundosPorDecision,
      }),
    },
    {
      tiempoMs: TIEMPO_GET_MS,
      validar: (d) => esObjeto(d) && typeof d.id_turno === 'string' && esEstadoTurno(d.estado),
    },
  )
  return datos
}

export const obtenerTurno = (idTurno: string) =>
  obtener<EstadoTurno>(`/api/turnos/${encodeURIComponent(idTurno)}`, esEstadoTurno)

/** `desdeVersion`: la versión del turno que se leyó; si cambió, el servidor responde TURNO_CAMBIO. */
export async function avanzarTurno(
  idTurno: string,
  minutos: number,
  desdeVersion: number,
  llamadasAbiertas: string[] = [],
): Promise<EstadoTurno> {
  const { datos } = await pedir<EstadoTurno>(
    `/api/turnos/${encodeURIComponent(idTurno)}/avanzar`,
    {
      method: 'POST',
      headers: JSON_POST,
      body: JSON.stringify({
        minutos,
        desde_version: desdeVersion,
        // el despachador simulado no toca las llamadas que la persona tiene abiertas
        ...(llamadasAbiertas.length > 0 ? { llamadas_abiertas: llamadasAbiertas } : {}),
      }),
    },
    { tiempoMs: TIEMPO_GET_MS, validar: esEstadoTurno },
  )
  return datos
}

/** Cambia en caliente quién decide (persona o despachador simulado). */
export async function cambiarDespachadorTurno(
  idTurno: string,
  despachador: Despachador,
  desdeVersion: number,
  segundosPorDecision?: number,
): Promise<EstadoTurno> {
  const { datos } = await pedir<EstadoTurno>(
    `/api/turnos/${encodeURIComponent(idTurno)}/despachador`,
    {
      method: 'POST',
      headers: JSON_POST,
      body: JSON.stringify({
        despachador,
        desde_version: desdeVersion,
        ...(segundosPorDecision === undefined ? {} : { segundos_por_decision: segundosPorDecision }),
      }),
    },
    { tiempoMs: TIEMPO_GET_MS, validar: esEstadoTurno },
  )
  return datos
}

export function obtenerCasoTurno(
  idTurno: string,
  idLlamada: string,
  modalidad: Modalidad,
): Promise<CasoTurno> {
  const q = new URLSearchParams({ modalidad })
  return obtener<CasoTurno>(
    `/api/turnos/${encodeURIComponent(idTurno)}/llamadas/${encodeURIComponent(idLlamada)}?${q}`,
    (d) => esCaso(d) && typeof (d as { version?: unknown }).version === 'number',
  )
}

const esRespuestaDecisionTurno = (d: unknown) =>
  esRespuestaDecision(d) && esObjeto(d) && esEstadoTurno(d.estado)

export function guardarDecisionTurno(
  idTurno: string,
  cuerpo: CuerpoDecisionTurno,
): Promise<{ estado: number; datos: RespuestaDecisionTurno }> {
  return pedir<RespuestaDecisionTurno>(
    `/api/turnos/${encodeURIComponent(idTurno)}/decisiones`,
    { method: 'POST', headers: JSON_POST, body: JSON.stringify(cuerpo) },
    { tiempoMs: TIEMPO_POST_MS, validar: esRespuestaDecisionTurno },
  )
}

// ---------------------------------------------------------------- indicadores (F8)

export const obtenerDecisiones = () => obtener<Decision[]>('/api/decisiones', esLista)

/** Solo lectura: los puntos que ESTA sesión ya decidió frente a la referencia en el mismo estado. */
export const obtenerComparacion = (idSesion: string) =>
  obtener<RespuestaComparacion>(
    `/api/decisiones/comparacion?${new URLSearchParams({ id_sesion: idSesion })}`,
    (d) => esObjeto(d) && Array.isArray(d.comparaciones),
  )

export const obtenerBanco = () =>
  obtener<ResumenBanco>(
    '/api/banco/resumen?politica=referencia',
    (d) => esObjeto(d) && Array.isArray(d.escenarios) && esObjeto(d.total),
  )

export const obtenerIndicadores = () =>
  obtener<Indicadores>(
    '/api/indicadores',
    (d) => esObjeto(d) && Array.isArray(d.kpis) && Array.isArray(d.linea_base_por_clasificacion),
  )
