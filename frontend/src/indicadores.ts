// Agregaciones puras de la vista «Indicadores» (F8). Demo académica con datos ficticios.
// Todo se calcula con las decisiones tal como las entrega la API (una fila por decisión):
// km_total y costo_total son de la decisión completa, así que NUNCA se suman desde las
// participaciones por móvil (un R04 de 2 móviles se contaría dos veces).
import { fechaHoraCorta } from './formato'
import type { Decision, Kpi, Modalidad, ModalidadRegistro, Origen } from './tipos'

export const CODIGOS = ['01', '02', '07', '03', '06'] as const
export const MODALIDADES: Modalidad[] = ['ASISTIDA', 'MANUAL']
/** Modalidad del despachador simulado del turno: NO es una decisión humana. */
export const MODALIDAD_AUTOMATICA = 'AUTOMATICA'
/** Opciones del filtro: las humanas y la automática. */
export const MODALIDADES_FILTRO: ModalidadRegistro[] = [...MODALIDADES, MODALIDAD_AUTOMATICA]

/** Las decisiones de personas: sin las del despachador simulado (mediana de segundos, comparaciones). */
export const humanas = (decisiones: Decision[]): Decision[] =>
  decisiones.filter((d) => d.modalidad !== MODALIDAD_AUTOMATICA)
export const ORIGENES: Origen[] = ['CASO', 'SIMULACION']

const OBJETIVO_POR_CODIGO: Record<string, number> = { '01': 15, '02': 20, '07': 45, '03': 90, '06': 180 }

/** Rótulo de lo que no es medible en «Primera llegada por clase» (cumple vacío y orden > 1). */
export const ROTULO_NO_MEDIBLE = 'punto posterior de ambulancia (orden 2)'

// ------------------------------------------------------------------ validación de la API (M6)

const esNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)
const numONulo = (v: unknown) => v === undefined || v === null || esNum(v)
const boolONulo = (v: unknown) => v === undefined || v === null || typeof v === 'boolean'
const texto = (v: unknown): v is string => typeof v === 'string' && v.length > 0

/**
 * Campos mínimos de una decisión para poder agregarla: identificadores, origen, modalidad, código,
 * orden numérico y cada medida numérica o vacía. Un campo ausente se normaliza a null (desconocido,
 * nunca 0). Devuelve null si la fila no sirve.
 */
export function normalizarDecision(x: unknown): Decision | null {
  if (typeof x !== 'object' || x === null) return null
  const d = x as Record<string, unknown>
  if (!texto(d.id_decision) || !texto(d.id_sesion) || !texto(d.fecha_hora_registro)) return null
  if (!texto(d.id_escenario) || !texto(d.id_solicitud) || !texto(d.codigo_emi)) return null
  if (d.origen !== 'CASO' && d.origen !== 'SIMULACION') return null
  if (d.modalidad !== 'ASISTIDA' && d.modalidad !== 'MANUAL' && d.modalidad !== MODALIDAD_AUTOMATICA) return null
  if (!esNum(d.orden)) return null
  const medidas = ['objetivo_min', 'segundos_decision', 'primera_llegada_min', 'llegada_ambulancia_min', 'margen_min', 'km_total', 'costo_total']
  if (!medidas.every((k) => numONulo(d[k]))) return null
  if (!boolONulo(d.cumple) || !boolONulo(d.r04_en_condiciones)) return null
  if (d.tipo_plan !== undefined && d.tipo_plan !== null && typeof d.tipo_plan !== 'string') return null
  const nn = (k: string) => (d[k] ?? null) as number | null
  return {
    ...(d as unknown as Decision),
    objetivo_min: nn('objetivo_min'),
    segundos_decision: nn('segundos_decision'),
    primera_llegada_min: nn('primera_llegada_min'),
    llegada_ambulancia_min: nn('llegada_ambulancia_min'),
    margen_min: nn('margen_min'),
    km_total: nn('km_total'),
    costo_total: nn('costo_total'),
    cumple: (d.cumple ?? null) as boolean | null,
    r04_en_condiciones: (d.r04_en_condiciones ?? null) as boolean | null,
    tipo_plan: (d.tipo_plan ?? null) as string | null,
    moviles: Array.isArray(d.moviles) ? (d.moviles as string[]) : [],
    roles: Array.isArray(d.roles) ? (d.roles as string[]) : [],
  }
}

/** Separa las decisiones utilizables de las inválidas (que se descartan con un aviso). */
export function validarDecisiones(lista: unknown[]): { validas: Decision[]; descartadas: number } {
  const validas: Decision[] = []
  for (const x of lista) {
    const d = normalizarDecision(x)
    if (d) validas.push(d)
  }
  return { validas, descartadas: lista.length - validas.length }
}

// ------------------------------------------------------------------ metas de los KPI (I1)

/** Meta del KPI de P90 por clase, minutos (archivo 07): KPI-01 ≤ 20 para la clase 01; KPI-02 ≤ 30 para la 02. */
const META_P90_RESPALDO: Record<string, number> = { '01': 20, '02': 30 }
/** Meta de cumplimiento (KPI-03, archivo 07): ≥ 90 % en las clases 01 y 02. */
const META_CUMPLIMIENTO_RESPALDO: Record<string, number> = { '01': 90, '02': 90 }

export interface MetasKpi {
  /** Meta del P90 de respuesta, minutos, por clase (solo 01 y 02). */
  p90: Record<string, number>
  /** Meta de cumplimiento del objetivo, %, por clase (solo 01 y 02). */
  cumplimiento: Record<string, number>
}

/**
 * Lee las metas de /api/indicadores si el texto se puede interpretar sin ambigüedad («≤ 20», «≥ 90 % en 01 y 02»);
 * si no, usa las constantes documentadas del archivo 07.
 */
export function metasKpi(kpis: Kpi[] | undefined): MetasKpi {
  const num = (s: string) => Number(s.replace(',', '.'))
  const p90 = { ...META_P90_RESPALDO }
  const cumplimiento = { ...META_CUMPLIMIENTO_RESPALDO }
  for (const [id, codigo] of [['KPI-01', '01'], ['KPI-02', '02']] as const) {
    const m = /^\s*[≤<]=?\s*(\d+(?:[.,]\d+)?)\s*(?:min)?\s*$/.exec(kpis?.find((k) => k.id_kpi === id)?.meta_referencia ?? '')
    if (m && num(m[1]) > 0) p90[codigo] = num(m[1])
  }
  const c = /^\s*[≥>]=?\s*(\d+(?:[.,]\d+)?)\s*%\s+en\s+(\d{2})\s+y\s+(\d{2})\s*$/.exec(
    kpis?.find((k) => k.id_kpi === 'KPI-03')?.meta_referencia ?? '',
  )
  if (c && num(c[1]) > 0 && num(c[1]) <= 100) {
    cumplimiento[c[2]] = num(c[1])
    cumplimiento[c[3]] = num(c[1])
  }
  return { p90, cumplimiento }
}

export interface Filtros {
  escenario: string
  codigo: string
  modalidad: string
  origen: string
}

export const SIN_FILTROS: Filtros = { escenario: '', codigo: '', modalidad: '', origen: '' }

/** Valor del filtro de modalidad que reúne las decisiones de personas (ASISTIDA y MANUAL). */
export const MODALIDAD_HUMANAS = 'HUMANAS'
/** Estado inicial de la vista: los ensayos 1 a 4 muestran solo decisiones humanas. */
export const FILTROS_INICIALES: Filtros = { ...SIN_FILTROS, modalidad: MODALIDAD_HUMANAS }

/** Qué decisiones se están mostrando según el filtro de modalidad (frase de lectura). */
export function descripcionModalidad(modalidad: string): string {
  if (modalidad === MODALIDAD_HUMANAS)
    return 'Se muestran solo las decisiones humanas (ASISTIDA y MANUAL); las del despachador simulado (AUTOMATICA) quedan fuera. Elija «Todos» o «AUTOMATICA» para verlas.'
  if (modalidad === MODALIDAD_AUTOMATICA)
    return 'Se muestran solo las decisiones del despachador simulado (AUTOMATICA): no son decisiones humanas.'
  if (modalidad === '')
    return 'Se muestran todas las decisiones, incluidas las del despachador simulado (AUTOMATICA), que no son humanas.'
  return `Se muestran solo las decisiones de la modalidad ${modalidad}.`
}

const presente = (n: number | null | undefined): n is number =>
  typeof n === 'number' && Number.isFinite(n)

export function mediana(valores: (number | null | undefined)[]): number | null {
  const v = valores.filter(presente).sort((a, b) => a - b)
  if (v.length === 0) return null
  const m = Math.floor(v.length / 2)
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2
}

export function media(valores: (number | null | undefined)[]): number | null {
  const v = valores.filter(presente)
  return v.length === 0 ? null : v.reduce((a, b) => a + b, 0) / v.length
}

/** Un filtro vacío no filtra. Los filtros solo reducen: nunca cambian un valor. */
export function filtrar(decisiones: Decision[], f: Filtros): Decision[] {
  return decisiones.filter(
    (d) =>
      (!f.escenario || d.id_escenario === f.escenario) &&
      (!f.codigo || d.codigo_emi === f.codigo) &&
      (!f.modalidad ||
        (f.modalidad === MODALIDAD_HUMANAS
          ? d.modalidad !== MODALIDAD_AUTOMATICA
          : d.modalidad === f.modalidad)) &&
      (!f.origen || d.origen === f.origen),
  )
}

/** Escenarios presentes en las decisiones (orden alfabético; los de turno al final). */
export function escenariosPresentes(decisiones: Decision[]): string[] {
  return [...new Set(decisiones.map((d) => d.id_escenario))].sort((a, b) => {
    const ta = a.startsWith('TURNO-')
    const tb = b.startsWith('TURNO-')
    return ta === tb ? a.localeCompare(b) : ta ? 1 : -1
  })
}

// ------------------------------------------------------------------ 1. ensayos

export interface FilaModalidad {
  modalidad: Modalidad
  n: number
  medianaSeg: number | null
}

export interface FilaEscenarioModalidad {
  escenario: string
  porModalidad: Record<Modalidad, { n: number; medianaSeg: number | null }>
}

export interface ResumenEnsayos {
  total: number
  /** Decisiones del despachador simulado (modalidad AUTOMATICA): cuentan en el total, no en los tiempos. */
  automaticas: number
  porOrigen: Record<Origen, number>
  /** Mediana de segundos de las decisiones HUMANAS (los segundos de las automáticas son un parámetro). */
  medianaSeg: number | null
  porModalidad: FilaModalidad[]
  porEscenario: FilaEscenarioModalidad[]
}

export function resumenEnsayos(todas: Decision[]): ResumenEnsayos {
  const decisiones = humanas(todas)
  const porModalidad = MODALIDADES.map((modalidad) => {
    const ds = decisiones.filter((d) => d.modalidad === modalidad)
    return { modalidad, n: ds.length, medianaSeg: mediana(ds.map((d) => d.segundos_decision)) }
  })
  const porEscenario = escenariosPresentes(decisiones).map((escenario) => {
    const ds = decisiones.filter((d) => d.id_escenario === escenario)
    const por = (m: Modalidad) => {
      const x = ds.filter((d) => d.modalidad === m)
      return { n: x.length, medianaSeg: mediana(x.map((d) => d.segundos_decision)) }
    }
    return { escenario, porModalidad: { ASISTIDA: por('ASISTIDA'), MANUAL: por('MANUAL') } }
  })
  return {
    total: todas.length,
    automaticas: todas.length - decisiones.length,
    porOrigen: {
      CASO: todas.filter((d) => d.origen === 'CASO').length,
      SIMULACION: todas.filter((d) => d.origen === 'SIMULACION').length,
    },
    medianaSeg: mediana(decisiones.map((d) => d.segundos_decision)),
    porModalidad,
    porEscenario,
  }
}

// ------------------------------------------------------------------ 2. clase

export interface PuntoLlegada {
  id: string
  llegada: number
  /** Llegada como % del objetivo de la clase (100 = justo en el objetivo; la igualdad cumple). */
  pctObjetivo: number
}

export interface FilaClase {
  codigo: string
  objetivo: number
  /** Todas las decisiones de la clase. */
  n: number
  /** Decisiones con cumplimiento medible (denominador). Los puntos, la mediana y la tabla usan solo estas. */
  medidas: number
  cumplen: number
  /** tipo_plan PENDIENTE: cuentan aparte, fuera del denominador. */
  pendientes: number
  /** Ni pendientes ni medibles (cumple vacío), p. ej. el punto posterior de ambulancia de un R04 (orden 2). */
  sinMedir: number
  pctCumple: number | null
  medianaLlegada: number | null
  minLlegada: number | null
  maxLlegada: number | null
  puntos: PuntoLlegada[]
}

export function porClase(decisiones: Decision[]): FilaClase[] {
  return CODIGOS.map((codigo) => {
    const ds = decisiones.filter((d) => d.codigo_emi === codigo)
    const pend = ds.filter((d) => d.tipo_plan === 'PENDIENTE')
    // Solo decisiones medibles: puntos, mediana, tabla y denominador cuentan lo mismo.
    const medidas = ds.filter((d) => d.tipo_plan !== 'PENDIENTE' && typeof d.cumple === 'boolean')
    const cumplen = medidas.filter((d) => d.cumple === true).length
    const objetivo = ds.find((d) => presente(d.objetivo_min))?.objetivo_min ?? OBJETIVO_POR_CODIGO[codigo]
    const llegadas = medidas.filter((d) => presente(d.primera_llegada_min))
    const valores = llegadas.map((d) => d.primera_llegada_min as number)
    return {
      codigo,
      objetivo,
      n: ds.length,
      medidas: medidas.length,
      cumplen,
      pendientes: pend.length,
      sinMedir: ds.length - medidas.length - pend.length,
      pctCumple: medidas.length ? (cumplen / medidas.length) * 100 : null,
      medianaLlegada: mediana(valores),
      minLlegada: valores.length ? Math.min(...valores) : null,
      maxLlegada: valores.length ? Math.max(...valores) : null,
      puntos: llegadas.map((d) => ({
        id: d.id_decision,
        llegada: d.primera_llegada_min as number,
        pctObjetivo: ((d.primera_llegada_min as number) / (d.objetivo_min ?? objetivo)) * 100,
      })),
    }
  })
}

// ------------------------------------------------------------------ 3. R04

/** Filas que se dibujan: más de 40 hacen ilegible la gráfica; la tabla las trae todas. */
export const MAX_R04 = 40

export interface FilaR04 {
  id: string
  escenario: string
  solicitud: string
  /** Fecha y hora local del registro («26/11 16:24»), para distinguir decisiones del mismo punto. */
  registrada: string
  codigo: string
  modalidad: ModalidadRegistro
  objetivo: number | null
  /** Primera llegada (la VMD): con ella se mide el cumplimiento. */
  primera: number | null
  /** Llegada de la ambulancia, por separado (del propio plan o, en dos pasos, de la decisión de orden 2). */
  ambulancia: number | null
  cumple: boolean | null
  enCondiciones: boolean | null
}

/**
 * Un plan R04 puede registrarse de una vez (VMD y ambulancia en la misma decisión) o en dos pasos: la VMD
 * sola en orden 1 y la ambulancia en una decisión posterior (orden > 1) de la MISMA sesión y solicitud.
 * En el segundo caso se empareja por (id_sesion, id_solicitud) y se toma la primera llegada de ese punto.
 */
export function planesR04(decisiones: Decision[]): FilaR04[] {
  const posteriores = new Map<string, Decision[]>()
  for (const d of decisiones) {
    if (d.orden > 1 && d.tipo_plan !== 'PENDIENTE' && presente(d.primera_llegada_min)) {
      const k = `${d.id_sesion}|${d.id_solicitud}`
      posteriores.set(k, [...(posteriores.get(k) ?? []), d])
    }
  }
  return decisiones
    .filter((d) => d.tipo_plan === 'R04')
    .map((d) => {
      const siguiente = (posteriores.get(`${d.id_sesion}|${d.id_solicitud}`) ?? [])
        .filter((p) => p.orden > d.orden)
        .sort((a, b) => a.orden - b.orden)[0]
      return {
        id: d.id_decision,
        escenario: d.id_escenario,
        solicitud: d.id_solicitud,
        registrada: fechaHoraCorta(d.fecha_hora_registro),
        codigo: d.codigo_emi,
        modalidad: d.modalidad,
        objetivo: d.objetivo_min,
        primera: d.primera_llegada_min,
        ambulancia: d.llegada_ambulancia_min ?? siguiente?.primera_llegada_min ?? null,
        cumple: d.cumple,
        enCondiciones: d.r04_en_condiciones,
      }
    })
}

// ------------------------------------------------------------------ 4. km y costo

export interface FilaKmCosto {
  codigo: string
  /** Decisiones con móvil (km y costo conocidos); las pendientes no tienen ruta. */
  n: number
  kmTotal: number
  costoTotal: number
  kmMedio: number | null
  costoMedio: number | null
}

const conRuta = (d: Decision) => presente(d.km_total) && presente(d.costo_total)

function agrega(codigo: string, ds: Decision[]): FilaKmCosto {
  const x = ds.filter(conRuta)
  const kmTotal = x.reduce((a, d) => a + (d.km_total as number), 0)
  const costoTotal = x.reduce((a, d) => a + (d.costo_total as number), 0)
  return {
    codigo,
    n: x.length,
    kmTotal,
    costoTotal,
    kmMedio: x.length ? kmTotal / x.length : null,
    costoMedio: x.length ? costoTotal / x.length : null,
  }
}

export function kmCostoPorClase(decisiones: Decision[]): { filas: FilaKmCosto[]; total: FilaKmCosto } {
  return {
    filas: CODIGOS.map((c) =>
      agrega(
        c,
        decisiones.filter((d) => d.codigo_emi === c),
      ),
    ),
    total: agrega('Total', decisiones),
  }
}

/** Etiqueta corta de una decisión: «ESC-04-S01», o «TURNO-ESC-02-7 · T001» en la simulación (id_solicitud = turno:llamada). */
export function etiquetaSolicitud(escenario: string, solicitud: string): string {
  const i = solicitud.lastIndexOf(':')
  return i < 0 ? solicitud : `${escenario} · ${solicitud.slice(i + 1)}`
}

// ------------------------------------------------------------------ R02 y viaje por IA (auditoría final)

/** Meta de R02: paso a despacho en 120 s o menos (códigos 01 y 02). */
export const META_R02_SEG = 120

export interface ResumenR02 {
  /** Decisiones de origen CASO en 01/02 con móvil asignada (las pendientes no despachan). */
  den: number
  cumplen: number
}

/**
 * R02 del caso por escenario: usa `cumple_r02` guardado en el detalle de la decisión; si el registro es
 * anterior y no lo trae, aplica la misma regla a los segundos de decisión. Las decisiones de turno
 * (SIMULACION) se excluyen: su R02 se mide con el reloj simulado, no con los segundos de la persona.
 */
export function resumenR02(decisiones: Decision[]): ResumenR02 {
  let den = 0
  let cumplen = 0
  for (const d of decisiones) {
    if (d.origen !== 'CASO' || (d.codigo_emi !== '01' && d.codigo_emi !== '02') || d.moviles.length === 0) continue
    const guardado = d.detalle?.find((x) => typeof x.cumple_r02 === 'boolean')?.cumple_r02
    const cumple = typeof guardado === 'boolean' ? guardado : d.segundos_decision === null ? null : d.segundos_decision <= META_R02_SEG
    if (cumple === null) continue
    den += 1
    if (cumple) cumplen += 1
  }
  return { den, cumplen }
}

/** Decisiones en las que el viaje de alguna móvil lo estimó el modelo IA (detalle[].estimador_viaje). */
export const decisionesConViajeIA = (decisiones: Decision[]): number =>
  decisiones.filter((d) => d.detalle?.some((x) => x.estimador_viaje === 'modelo')).length
