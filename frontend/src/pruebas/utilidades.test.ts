import { beforeEach, describe, expect, it } from 'vitest'
import { ErrorApi } from '../api'
import { colocarMoviles } from '../colocacion'
import {
  motivoObligatorio,
  obtenerIdSesion,
  posicionSugerida,
  validarEleccion,
  type Eleccion,
} from '../decision'
import { clasificarError } from '../envio'
import { ordenarCola } from '../etiquetas'
import { cop, kilometros, minutos, numero, reloj } from '../formato'
import type { Alternativa, Elegible, MovilFlota, SolicitudCola, Zona } from '../tipos'
import { mapaDeZonas, sustituirZonas } from '../zonas'

describe('formato es-CO', () => {
  it('usa coma decimal y un decimal en minutos', () => {
    expect(minutos(7.82)).toBe('7,8 min')
    expect(minutos(15)).toBe('15,0 min')
    expect(kilometros(1.4)).toBe('1,4 km')
    expect(numero(1234.56, 1)).toBe('1.234,6')
  })
  it('formatea COP sin decimales y con separador de miles', () => {
    expect(cop(61890.73)).toBe('$61.891 COP')
    expect(cop(1234567.2)).toBe('$1.234.567 COP')
    expect(cop(10217.33)).toBe('$10.217 COP')
  })
  it('un dato desconocido no se muestra como 0', () => {
    expect(minutos(null)).toBe('—')
    expect(cop(null)).toBe('—')
  })
  it('formatea el cronómetro', () => {
    expect(reloj(65.9)).toBe('01:05')
  })
})

describe('sustitución de zonas', () => {
  const zonas: Zona[] = [
    { id_zona: 'Z-MED-05-01', municipio: 'Medellín', comuna: '05 - Castilla', lat: 0, lon: 0, demanda: 'ALTA' },
    { id_zona: 'Z-CAL-01', municipio: 'Caldas', comuna: 'Centro', lat: 0, lon: 0, demanda: 'BAJA' },
  ]
  const mapa = mapaDeZonas(zonas)
  it('reemplaza los IDs por comuna (municipio)', () => {
    expect(sustituirZonas('MOV-013 puede salir desde Z-MED-05-01 tras liberarse', mapa)).toBe(
      'MOV-013 puede salir desde 05 - Castilla (Medellín) tras liberarse',
    )
    expect(sustituirZonas('desde Z-CAL-01.', mapa)).toBe('desde Centro (Caldas).')
  })
  it('deja intacto un ID desconocido y los textos sin zonas', () => {
    expect(sustituirZonas('desde Z-XXX-99-01', mapa)).toBe('desde Z-XXX-99-01')
    expect(sustituirZonas('llega en 7,8 min', mapa)).toBe('llega en 7,8 min')
  })
})

describe('orden R01 de la cola', () => {
  const s = (id: string, codigo: string, minuto: number) =>
    ({ id_solicitud: id, codigo, minuto_llegada: minuto }) as SolicitudCola
  it('ordena 01>02>07>03>06 y luego por minuto, sin mutar la entrada', () => {
    const entrada = [
      s('a', '06', 1),
      s('b', '03', 2),
      s('c', '07', 3),
      s('d', '02', 9),
      s('e', '01', 8),
      s('f', '01', 4),
    ]
    const copia = [...entrada]
    expect(ordenarCola(entrada).map((x) => x.id_solicitud)).toEqual(['f', 'e', 'd', 'c', 'b', 'a'])
    expect(entrada).toEqual(copia)
  })
})

describe('colocación en abanico', () => {
  const m = (id: string, zona: string): MovilFlota => ({
    id_movil: id,
    tipo_movil: 'TAM',
    estado: 'DISPONIBLE',
    id_zona_actual: zona,
    lat: 6.25,
    lon: -75.56,
    min_para_liberarse: null,
    reservada: null,
  })
  it('separa las móviles que comparten zona y no mueve las solitarias', () => {
    const puntos = colocarMoviles([m('A', 'Z1'), m('B', 'Z1'), m('C', 'Z2')], 'ZX')
    const pos = new Set(puntos.map((p) => `${p.lat.toFixed(5)},${p.lon.toFixed(5)}`))
    expect(pos.size).toBe(3)
    const c = puntos.find((p) => p.movil.id_movil === 'C')!
    expect(c.lat).toBe(6.25)
  })
})

describe('motivo y sugeridas', () => {
  const alt = (posicion: number, ids: string[]) =>
    ({ posicion, moviles: ids.map((id_movil) => ({ id_movil })) }) as unknown as Alternativa
  const alternativas = [alt(1, ['M1', 'M2']), alt(2, ['M3'])]
  const el = (ids: string[], pendiente = false): Eleccion => ({
    moviles: ids.map((id_movil) => ({ id_movil, rol: 'ATENCION' })),
    pendiente,
    fuente: 'propia',
    posicion: null,
  })
  it('reconoce una alternativa por conjunto de móviles', () => {
    expect(posicionSugerida(el(['M2', 'M1']).moviles, alternativas)).toBe(1)
    expect(posicionSugerida(el(['M9']).moviles, alternativas)).toBeNull()
  })
  it('exige motivo en pendiente y en ASISTIDA con móvil distinta', () => {
    expect(motivoObligatorio(el([], true), 'MANUAL', [])).toBe(true)
    expect(motivoObligatorio(el(['M9']), 'ASISTIDA', alternativas)).toBe(true)
    expect(motivoObligatorio(el(['M3']), 'ASISTIDA', alternativas)).toBe(false)
    expect(motivoObligatorio(el(['M9']), 'MANUAL', [])).toBe(false)
  })
})

describe('validarEleccion: plan de dos móviles', () => {
  const el = (id: string, tipo: string) => ({ id_movil: id, tipo_movil: tipo }) as unknown as Elegible
  const elegibles = [el('V1', 'VMD'), el('V2', 'VMD'), el('A1', 'TAM'), el('A2', 'TAB')]
  const e = (...ids: string[]): Eleccion => ({
    moviles: ids.map((id_movil) => ({ id_movil, rol: 'ATENCION' })),
    pendiente: false,
    fuente: 'propia',
    posicion: null,
  })
  it('dos VMD o dos ambulancias son inválidos', () => {
    expect(validarEleccion(e('V1', 'V2'), 'x', 'MANUAL', [], elegibles)).toMatch(/VMD.*ambulancia/)
    expect(validarEleccion(e('A1', 'A2'), 'x', 'MANUAL', [], elegibles)).toMatch(/VMD.*ambulancia/)
  })
  it('una VMD más una ambulancia es válido', () => {
    expect(validarEleccion(e('V1', 'A2'), '', 'MANUAL', [], elegibles)).toBeNull()
  })
})

describe('clasificación de errores de envío', () => {
  const err = (estado: number, mensaje = 'm') => new ErrorApi(estado, mensaje)
  it('inciertos: red, tiempo, 5xx y 2xx ilegible', () => {
    for (const estado of [0, 500, 502, 503, 504, 201]) {
      expect(clasificarError(err(estado), false).tipo).toBe('incierto')
    }
  })
  it('definitivos editables: 400, 403, 422 y 409 normal', () => {
    for (const estado of [400, 403, 422]) {
      expect(clasificarError(err(estado), false).tipo).toBe('rechazado')
    }
    expect(clasificarError(err(409, 'Otro conflicto'), false).tipo).toBe('rechazado')
    // «contenido distinto» en el primer envío no implica guardado previo
    expect(clasificarError(err(409, 'Ya existe ... y contenido distinto.'), false).tipo).toBe('rechazado')
  })
  it('terminales: sesión ya registrada, cancelada y contenido distinto en un reintento', () => {
    const sesion = 'Ya registró una decisión para este punto en esta sesión.'
    expect(clasificarError(err(409, sesion), false).tipo).toBe('terminal')
    expect(clasificarError(err(409, 'La solicitud X fue cancelada antes de este punto.'), false).tipo).toBe('terminal')
    expect(clasificarError(err(409, 'Ya existe ... y contenido distinto.'), true).tipo).toBe('terminal')
  })
})

describe('id de sesión', () => {
  beforeEach(() => {
    sessionStorage.clear()
    window.name = ''
  })
  it('se conserva al recargar (marca en window.name)', () => {
    const a = obtenerIdSesion()
    expect(obtenerIdSesion()).toBe(a)
  })
  it('una pestaña duplicada (sessionStorage copiado, sin marca) recibe un id nuevo', () => {
    const a = obtenerIdSesion()
    window.name = ''
    const b = obtenerIdSesion()
    expect(b).not.toBe(a)
    expect(obtenerIdSesion()).toBe(b)
  })
})
