import { describe, expect, it } from 'vitest'
import { cop, decimal, fechaHoraCorta, fraccion, kilometros, miles, minutos, porcentaje, segundos, textoEsCO, valorKpi } from '../formato'
import { escalaNice, indicesEtiquetados } from '../graficas/escala'
import {
  escenariosPresentes,
  etiquetaSolicitud,
  filtrar,
  kmCostoPorClase,
  mediana,
  metasKpi,
  normalizarDecision,
  planesR04,
  porClase,
  resumenEnsayos,
  ROTULO_NO_MEDIBLE,
  SIN_FILTROS,
  validarDecisiones,
} from '../indicadores'
import { decision, DECISIONES, INDICADORES, R04 } from './datosIndicadores'

describe('mediana y ensayos', () => {
  it('mediana: impar, par y vacío (un dato desconocido no es 0)', () => {
    expect(mediana([3, 1, 2])).toBe(2)
    expect(mediana([4, 1, 2, 3])).toBe(2.5)
    expect(mediana([])).toBeNull()
    expect(mediana([null, undefined, 5])).toBe(5)
  })

  it('mediana de segundos de decisión por modalidad', () => {
    const r = resumenEnsayos(DECISIONES)
    expect(r.total).toBe(5)
    expect(r.porOrigen).toEqual({ CASO: 4, SIMULACION: 1 })
    const asistida = r.porModalidad.find((m) => m.modalidad === 'ASISTIDA')!
    const manual = r.porModalidad.find((m) => m.modalidad === 'MANUAL')!
    expect(asistida).toMatchObject({ n: 3, medianaSeg: 10 }) // 6, 10, 20
    expect(manual).toMatchObject({ n: 2, medianaSeg: 35 }) // 30, 40
    expect(r.medianaSeg).toBe(20) // 6, 10, 20, 30, 40
  })

  it('por escenario: una modalidad sin decisiones queda en null, no en 0', () => {
    const r = resumenEnsayos(DECISIONES)
    const turno = r.porEscenario.find((e) => e.escenario === 'TURNO-ESC-02-1')!
    expect(turno.porModalidad.MANUAL).toEqual({ n: 0, medianaSeg: null })
    expect(turno.porModalidad.ASISTIDA.medianaSeg).toBe(10)
    // los escenarios de turno van al final
    expect(escenariosPresentes(DECISIONES)).toEqual(['ESC-04', 'TURNO-ESC-02-1'])
  })
})

describe('cumplimiento por clase', () => {
  it('denominador explícito: las pendientes cuentan aparte y la igualdad al objetivo cumple', () => {
    const clases = porClase(DECISIONES)
    const c01 = clases.find((c) => c.codigo === '01')!
    // d1 (llega a 8) y d2 (llega a 15 = objetivo 15): ambas cumplen
    expect(c01).toMatchObject({ n: 2, medidas: 2, cumplen: 2, pendientes: 0, pctCumple: 100 })
    expect(c01.puntos.map((p) => p.pctObjetivo)).toEqual([(8 / 15) * 100, 100])
    expect(c01.medianaLlegada).toBe(11.5)

    const c02 = clases.find((c) => c.codigo === '02')!
    // d3 incumple (25 > 20) y d4 es PENDIENTE: den = 1, no 2
    expect(c02).toMatchObject({ n: 2, medidas: 1, cumplen: 0, pendientes: 1, sinMedir: 0, pctCumple: 0 })
    expect(c02.puntos).toHaveLength(1) // la pendiente no tiene llegada
    expect(fraccion(c02.cumplen, c02.medidas)).toBe('0/1 (0,0 %)')
  })

  it('una clase sin decisiones: 0/0 y pct null; el objetivo sale del catálogo', () => {
    const c06 = porClase(DECISIONES).find((c) => c.codigo === '06')!
    expect(c06).toMatchObject({ n: 0, medidas: 0, pctCumple: null, objetivo: 180, medianaLlegada: null })
    expect(fraccion(0, 0)).toBe('0/0 (—)')
  })

  it('un punto posterior de ambulancia (orden 2, cumple vacío) no entra en puntos, mediana ni denominador', () => {
    const posterior = decision({ id_decision: 'p2', orden: 2, tipo_plan: 'SIMPLE', cumple: null, primera_llegada_min: 40 })
    const c01 = porClase([R04, posterior]).find((c) => c.codigo === '01')!
    // solo R04 (llega a 8) es medible: den = 1, un único punto y la mediana ignora los 40 min del punto posterior
    expect(c01).toMatchObject({ n: 2, medidas: 1, cumplen: 1, sinMedir: 1, medianaLlegada: 8, minLlegada: 8, maxLlegada: 8 })
    expect(c01.puntos.map((p) => p.id)).toEqual(['d1'])
    expect(ROTULO_NO_MEDIBLE).toBe('punto posterior de ambulancia (orden 2)')
  })

  it('lo que no es pendiente ni medible (cumple vacío) se cuenta como no medible', () => {
    const punto = { ...R04, id_decision: 'x', tipo_plan: 'SIMPLE', cumple: null, primera_llegada_min: null }
    const c = porClase([punto]).find((x) => x.codigo === '01')!
    expect(c).toMatchObject({ n: 1, medidas: 0, pendientes: 0, sinMedir: 1 })
  })
})

describe('R04: llegadas separadas', () => {
  it('separa la primera llegada (VMD) de la llegada de la ambulancia', () => {
    const filas = planesR04(DECISIONES)
    expect(filas).toHaveLength(1)
    expect(filas[0]).toMatchObject({
      primera: 8,
      ambulancia: 30,
      objetivo: 15,
      cumple: true,
      enCondiciones: true,
      registrada: '26/11 10:00',
    })
  })

  it('R04 en dos pasos: la ambulancia de orden 2 se empareja por sesión y solicitud', () => {
    const vmd = { ...R04, id_decision: 'v1', llegada_ambulancia_min: null, id_sesion: 's1', id_solicitud: 'ESC-04-S01' }
    const amb = decision({ id_decision: 'a1', orden: 2, tipo_plan: 'SIMPLE', cumple: null, primera_llegada_min: 34.5, id_sesion: 's1', id_solicitud: 'ESC-04-S01' })
    const otraSesion = decision({ id_decision: 'a2', orden: 2, tipo_plan: 'SIMPLE', cumple: null, primera_llegada_min: 99, id_sesion: 's2', id_solicitud: 'ESC-04-S01' })
    const otraSolicitud = decision({ id_decision: 'a3', orden: 2, tipo_plan: 'SIMPLE', cumple: null, primera_llegada_min: 88, id_sesion: 's1', id_solicitud: 'ESC-04-S02' })
    expect(planesR04([vmd, amb, otraSesion, otraSolicitud])[0]).toMatchObject({ primera: 8, ambulancia: 34.5 })
    // sin la decisión de orden 2, la ambulancia queda desconocida (null, no 0)
    expect(planesR04([vmd, otraSesion, otraSolicitud])[0].ambulancia).toBeNull()
    // si el propio plan trae la ambulancia, manda esa
    expect(planesR04([R04, amb])[0].ambulancia).toBe(30)
  })

  it('fecha corta dd/mm HH:MM sin depender de la zona horaria del navegador', () => {
    expect(fechaHoraCorta('2026-11-26T16:24:52.417-05:00')).toBe('26/11 16:24')
    expect(fechaHoraCorta('raro')).toBe('raro')
  })
})

describe('km y costo sin duplicar', () => {
  it('un R04 de 2 móviles suma km_total una sola vez', () => {
    expect(R04.moviles).toHaveLength(2)
    const { filas, total } = kmCostoPorClase([R04])
    expect(filas.find((f) => f.codigo === '01')).toMatchObject({ n: 1, kmTotal: 5, costoTotal: 60000, kmMedio: 5 })
    expect(total).toMatchObject({ n: 1, kmTotal: 5, costoTotal: 60000 })
    // Contraprueba: una fila por participación (cada una con el total de la decisión) sí duplicaría.
    const porMovil = R04.moviles.map((m, i) => ({ ...R04, id_decision: `m${i}`, moviles: [m] }))
    expect(kmCostoPorClase(porMovil).total).toMatchObject({ n: 2, kmTotal: 10, costoTotal: 120000 })
  })

  it('las pendientes (sin ruta) no entran ni bajan la media', () => {
    const { filas, total } = kmCostoPorClase(DECISIONES)
    const c02 = filas.find((f) => f.codigo === '02')!
    expect(c02).toMatchObject({ n: 1, kmMedio: 4, costoMedio: 40000 })
    expect(total).toMatchObject({ n: 4, kmTotal: 14, costoTotal: 150000 })
    expect(filas.find((f) => f.codigo === '06')).toMatchObject({ n: 0, kmMedio: null })
  })
})

describe('validación de la API y metas de los KPI', () => {
  it('descarta decisiones sin campos mínimos y normaliza lo ausente a null (nunca 0)', () => {
    const { id_decision: _id, ...sinId } = R04
    const raras = [R04, sinId, { ...R04, id_decision: 'z', modalidad: 'OTRA' }, { ...R04, id_decision: 'y', km_total: '5' }, null, 7]
    const r = validarDecisiones(raras)
    expect(r.validas.map((d) => d.id_decision)).toEqual(['d1'])
    expect(r.descartadas).toBe(5)
    const { km_total: _k, cumple: _c, ...incompleta } = R04
    expect(normalizarDecision({ ...incompleta, id_decision: 'n' })).toMatchObject({ km_total: null, cumple: null })
  })

  it('lee las metas de /api/indicadores y, si el texto no se puede interpretar, usa las del archivo 07', () => {
    expect(metasKpi(INDICADORES.kpis)).toEqual({ p90: { '01': 20, '02': 30 }, cumplimiento: { '01': 90, '02': 90 } })
    const cambiadas = INDICADORES.kpis.map((k) =>
      k.id_kpi === 'KPI-01' ? { ...k, meta_referencia: '≤ 18,5' } : k.id_kpi === 'KPI-02' ? { ...k, meta_referencia: 'depende' } : k,
    )
    expect(metasKpi(cambiadas).p90).toEqual({ '01': 18.5, '02': 30 })
    expect(metasKpi(undefined)).toEqual({ p90: { '01': 20, '02': 30 }, cumplimiento: { '01': 90, '02': 90 } })
  })
})

describe('filtros', () => {
  it('sin filtros devuelve todo; cada filtro solo reduce y combina', () => {
    expect(filtrar(DECISIONES, SIN_FILTROS)).toHaveLength(5)
    expect(filtrar(DECISIONES, { ...SIN_FILTROS, modalidad: 'MANUAL' }).map((d) => d.id_decision)).toEqual(['d2', 'd5'])
    expect(filtrar(DECISIONES, { ...SIN_FILTROS, origen: 'SIMULACION' }).map((d) => d.id_decision)).toEqual(['d3'])
    expect(filtrar(DECISIONES, { ...SIN_FILTROS, codigo: '02' })).toHaveLength(2)
    expect(filtrar(DECISIONES, { ...SIN_FILTROS, escenario: 'ESC-04', codigo: '01', modalidad: 'ASISTIDA' })).toHaveLength(1)
    expect(filtrar(DECISIONES, { ...SIN_FILTROS, escenario: 'ESC-99' })).toEqual([])
  })

  it('etiqueta corta de una llamada de simulación', () => {
    expect(etiquetaSolicitud('TURNO-ESC-02-1', 'abc-123:T001')).toBe('TURNO-ESC-02-1 · T001')
    expect(etiquetaSolicitud('ESC-04', 'ESC-04-S01')).toBe('ESC-04-S01')
  })
})

describe('formato es-CO y escala', () => {
  it('coma decimal, porcentaje, segundos y COP sin decimales', () => {
    expect(porcentaje(25.7)).toBe('25,7 %')
    expect(segundos(12.5)).toBe('12,5 s')
    expect(minutos(52.9)).toBe('52,9 min')
    expect(kilometros(5.06)).toBe('5,1 km')
    expect(cop(61890.73)).toBe('$61.891 COP')
    expect(fraccion(6, 8)).toBe('6/8 (75,0 %)')
    expect(fraccion(1500, 2000)).toBe('1.500/2.000 (75,0 %)')
    expect(segundos(null)).toBe('—')
    expect(decimal(20)).toBe('20')
    expect(decimal(2.5)).toBe('2,5')
    expect(miles(152795)).toBe('$152,8 mil')
    expect(miles(60000)).toBe('$60 mil')
  })

  it('textoEsCO: decimales con coma, «%» separado, miles con punto; no toca rangos, códigos ni lo que ya está en es-CO', () => {
    expect(textoEsCO('01: 0.0 / 02: 0.0 / 07: 6.2 / 03: 26.1 / 06: 40.6 (mediana)')).toBe(
      '01: 0,0 / 02: 0,0 / 07: 6,2 / 03: 26,1 / 06: 40,6 (mediana)',
    )
    expect(textoEsCO('127300')).toBe('127.300')
    expect(textoEsCO('TAM: 34% (rango 24–44)')).toBe('TAM: 34 % (rango 24–44)')
    expect(textoEsCO('01: 25.7% / 02: 49.2%')).toBe('01: 25,7 % / 02: 49,2 %')
    expect(textoEsCO('≤ 0,15')).toBe('≤ 0,15')
    expect(textoEsCO('≥ 90 % en 01 y 02')).toBe('≥ 90 % en 01 y 02')
    expect(textoEsCO('01/02: ≤ 2')).toBe('01/02: ≤ 2')
    expect(textoEsCO('1234567')).toBe('1.234.567')
    expect(textoEsCO('0123')).toBe('0123') // un código con ceros iniciales no se agrupa
  })

  it('valorKpi pone la unidad del KPI junto al valor solo si el texto es un número', () => {
    expect(valorKpi('≤ 20', 'min')).toBe('≤ 20 min')
    expect(valorKpi('52.9', 'min')).toBe('52,9 min')
    expect(valorKpi('127300', 'COP')).toBe('127.300 COP')
    expect(valorKpi('1.79', '%')).toBe('1,79 %')
    expect(valorKpi('≤ 30 (mediana)', 'min')).toBe('≤ 30 min (mediana)')
    expect(valorKpi('≤ 0,15', 'índice')).toBe('≤ 0,15')
    expect(valorKpi('Reducir 10 %', 'km')).toBe('Reducir 10 %')
    expect(valorKpi('TAM: 0.21 / TAB: 0.16', 'índice')).toBe('TAM: 0,21 / TAB: 0,16')
  })

  it('escala con marcas redondas; la de conteos es entera', () => {
    expect(escalaNice(52.9).ticks).toEqual([0, 20, 40, 60])
    expect(escalaNice(100).ticks).toEqual([0, 25, 50, 75, 100])
    expect(escalaNice(1, 4, true).ticks).toEqual([0, 1])
    expect(escalaNice(3, 4, true).ticks.every(Number.isInteger)).toBe(true)
    expect(escalaNice(0).ticks).toEqual([0, 1])
  })

  it('etiqueta todas las barras si son pocas y solo los extremos si son muchas', () => {
    expect(indicesEtiquetados([1, 2, null]).size).toBe(3)
    const muchas = Array.from({ length: 30 }, (_, i) => i + 1)
    expect([...indicesEtiquetados(muchas)].sort((a, b) => a - b)).toEqual([0, 29])
  })

  it('sin valores no falla: Set vacío (sin lista, o con muchas barras todas sin dato)', () => {
    expect(indicesEtiquetados([]).size).toBe(0)
    expect(indicesEtiquetados(Array.from({ length: 30 }, () => null)).size).toBe(0)
  })
})


describe('despachador simulado (modalidad AUTOMATICA)', () => {
  const auto = (id: string, seg: number) =>
    decision({ id_decision: id, origen: 'SIMULACION', modalidad: 'AUTOMATICA', segundos_decision: seg })

  it('se acepta como modalidad válida y el filtro la separa de las humanas', () => {
    expect(normalizarDecision(auto('a1', 60))).not.toBeNull()
    expect(normalizarDecision({ ...auto('a2', 60), modalidad: 'ROBOT' })).toBeNull()
    const todas = [...DECISIONES, auto('a1', 60), auto('a2', 60)]
    expect(filtrar(todas, { ...SIN_FILTROS, modalidad: 'AUTOMATICA' }).map((d) => d.id_decision)).toEqual(['a1', 'a2'])
  })

  it('no contamina la mediana de segundos de decisión ni las barras por modalidad', () => {
    const sin = resumenEnsayos(DECISIONES)
    const con = resumenEnsayos([...DECISIONES, auto('a1', 600), auto('a2', 600), auto('a3', 600)])
    expect(con.medianaSeg).toBe(sin.medianaSeg)
    expect(con.porModalidad).toEqual(sin.porModalidad)
    expect(con.porEscenario).toEqual(sin.porEscenario)
    // pero sí cuentan en el total y en el origen SIMULACION
    expect(con.total).toBe(sin.total + 3)
    expect(con.automaticas).toBe(3)
    expect(con.porOrigen.SIMULACION).toBe(sin.porOrigen.SIMULACION + 3)
  })
})
