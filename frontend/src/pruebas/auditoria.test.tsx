// Auditoría final: compatibilidad, tarifas, resultado con fórmula, R02, comparación de ensayos,
// sin marcas, mapa en español, carga diferida y el caso sin alternativas.
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MapContainer, TileLayer } from 'react-leaflet'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { obtenerComparacion } from '../api'
import BarraSuperior from '../componentes/BarraSuperior'
import CasoVista from '../componentes/CasoVista'
import ControlesMapa, { ATRIBUCION_OSM } from '../componentes/ControlesMapa'
import EncabezadoCaso from '../componentes/EncabezadoCaso'
import IndicadoresVista from '../componentes/IndicadoresVista'
import PanelModelos from '../componentes/PanelModelos'
import TarjetaAlternativa from '../componentes/TarjetaAlternativa'
import { pesos } from '../formato'
import { decisionesConViajeIA, resumenR02 } from '../indicadores'
import type { Alternativa, Asignacion, Caso, ComparacionDecision, Modalidad } from '../tipos'
import { asig, crearCaso, zonas } from './datos'
import { BANCO, decision, DECISIONES, INDICADORES, MODELOS } from './datosIndicadores'

vi.mock('../componentes/Mapa', () => ({ default: () => <div data-testid="mapa" /> }))

beforeEach(() => {
  sessionStorage.clear()
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const conPref = (a: Asignacion, extra: Partial<Asignacion> = {}): Asignacion => ({
  ...a,
  preferencia: 'PREFERIDA',
  costo_km: 1800,
  costo_hora: 32000,
  ...extra,
})

const alternativa = (cambios: Partial<Alternativa> = {}): Alternativa => ({
  posicion: 1,
  moviles: [conPref(asig('MOV-001', 'TAM', 'ATENCION_Y_TRASLADO', 8))],
  llegada_primera_min: 8,
  cumple: true,
  margen_min: 37,
  costo_total: 20000,
  reglas: ['D02'],
  advertencias: [],
  explicacion: 'MOV-001 llega en 8,0 min',
  apoyo_sugerido: null,
  ambulancia_pendiente: false,
  ventaja_r04_min: null,
  llegada_ambulancia_min: null,
  ...cambios,
})

const tarjeta = (alt: Alternativa) =>
  render(
    <TarjetaAlternativa
      alt={alt}
      caso={crearCaso('ASISTIDA')}
      zonas={zonas}
      seleccionada={false}
      deshabilitada={false}
      onSeleccionar={() => {}}
    />,
  )

describe('compatibilidad y tarifas en la tarjeta (ASISTIDA)', () => {
  it('rotula cada móvil: Preferida, Permitida, No recomendada, Solo estabilización', () => {
    const casos: [Asignacion['preferencia'], string][] = [
      ['PREFERIDA', 'Preferida'],
      ['PERMITIDA', 'Permitida'],
      ['NO_RECOMENDADA', 'No recomendada'],
      ['SOLO_ESTABILIZACION', 'Solo estabilización'],
    ]
    for (const [pref, texto] of casos) {
      tarjeta(alternativa({ moviles: [conPref(asig('MOV-001', 'TAM', 'ATENCION', 8), { preferencia: pref })] }))
      expect(document.querySelector('.insignia.preferencia')?.textContent).toBe(texto)
      cleanup()
    }
  })

  it('en un plan R04 rotula la VMD y la ambulancia', () => {
    tarjeta(
      alternativa({
        reglas: ['R04'],
        moviles: [
          conPref(asig('MOV-010', 'VMD', 'PRIMER_RESPONDIENTE_ESTABILIZACION', 6), { preferencia: 'SOLO_ESTABILIZACION' }),
          conPref(asig('MOV-020', 'TAM', 'ATENCION_Y_TRASLADO', 14), { preferencia: 'PREFERIDA' }),
        ],
        ventaja_r04_min: 8,
        llegada_ambulancia_min: 14,
      }),
    )
    const etiquetas = [...document.querySelectorAll('.insignia.preferencia')].map((e) => e.textContent)
    expect(etiquetas).toEqual(['Solo estabilización', 'Preferida'])
  })

  it('muestra la tarifa en pesos es-CO por km y por hora', () => {
    tarjeta(alternativa())
    expect(screen.getByText('tarifa $1.800/km · $32.000/h')).toBeTruthy()
    expect(pesos(1234567)).toBe('$1.234.567')
  })

  it('sin tarifa ni preferencia (respuesta antigua) no inventa nada', () => {
    tarjeta(alternativa({ moviles: [asig('MOV-001', 'TAM', 'ATENCION_Y_TRASLADO', 8)] }))
    expect(document.querySelector('.insignia.preferencia')).toBeNull()
    expect(document.body.textContent).not.toContain('tarifa')
  })
})

describe('resultado con la fórmula cuando decide el modelo', () => {
  const modelo = (cambios: Partial<Asignacion> = {}) =>
    conPref(asig('MOV-025', 'TAB', 'ATENCION_Y_TRASLADO', 15.1), {
      estimador_viaje: 'modelo',
      viaje_formula_min: 24.48,
      ...cambios,
    })

  it('si el modelo cumple pero la fórmula excedía, lo dice con el exceso', () => {
    tarjeta(
      alternativa({
        moviles: [modelo()],
        llegada_primera_min: 15.1,
        cumple: true,
        margen_min: 4.9,
        llegada_formula_min: 25.48,
        cumple_formula: false,
      }),
    )
    // objetivo = 15,1 + 4,9 = 20: la fórmula llegaba 5,5 min tarde
    expect(screen.getByText('Con la fórmula: llegada 25,5 min (excede en 5,5 min)')).toBeTruthy()
  })

  it('si la fórmula también cumplía, dice «cumple»', () => {
    tarjeta(
      alternativa({
        moviles: [modelo()],
        llegada_primera_min: 9,
        margen_min: 11,
        llegada_formula_min: 12,
        cumple_formula: true,
      }),
    )
    expect(screen.getByText('Con la fórmula: llegada 12,0 min (cumple)')).toBeTruthy()
  })

  it('no aparece cuando decide la fórmula', () => {
    tarjeta(alternativa({ llegada_formula_min: 8, cumple_formula: true }))
    expect(document.body.textContent).not.toContain('Con la fórmula')
  })
})

describe('encabezado del caso: posible traslado', () => {
  const caso = (modalidad: Modalidad): Caso => ({ ...crearCaso(modalidad), posible_traslado: true })

  it('en ASISTIDA muestra «Posible traslado»', () => {
    render(<EncabezadoCaso caso={caso('ASISTIDA')} />)
    expect(screen.getByText('Posible traslado')).toBeTruthy()
  })

  it('no lo muestra si no hay posible traslado', () => {
    render(<EncabezadoCaso caso={{ ...caso('ASISTIDA'), posible_traslado: false }} />)
    expect(screen.queryByText('Posible traslado')).toBeNull()
  })

  it('en MANUAL no muestra preferencias ni posible traslado (no revela ranking)', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => Response.json(caso('MANUAL'))),
    )
    render(
      <CasoVista
        idSolicitud="ESC-01-S01"
        orden={1}
        modalidad="MANUAL"
        idSesion="s"
        zonas={zonas}
        onEstado={() => {}}
        onNuevo={() => {}}
        onContinuar={() => {}}
      />,
    )
    await screen.findByText(/Móviles elegibles/)
    expect(screen.queryByText('Posible traslado')).toBeNull()
    expect(document.querySelector('.insignia.preferencia')).toBeNull()
    expect(document.body.textContent).not.toMatch(/Preferida|Permitida|No recomendada|Solo estabilización/)
  })
})

// ------------------------------------------------------------------------------ R02

const barra = (props: { inicio: number | null; congelado: number | null; r02?: boolean }) => (
  <BarraSuperior
    vista="caso"
    onVista={() => {}}
    vistaBloqueada={false}
    instante={null}
    modalidad="ASISTIDA"
    modalidadBloqueada={false}
    ayudaModalidad=""
    onModalidad={() => {}}
    onModelos={() => {}}
    {...props}
  />
)

describe('R02 en el cronómetro del caso por escenario', () => {
  it('avisa con texto al superar 120 s en 01/02', () => {
    vi.spyOn(performance, 'now').mockReturnValue(121_000)
    render(barra({ inicio: 0, congelado: null, r02: true }))
    expect(screen.getByRole('status').textContent).toContain('R02: más de 2 min')
    expect(document.querySelector('.r02-excedido')).not.toBeNull()
  })

  it('no avisa hasta 120 s ni si R02 no aplica al caso', () => {
    vi.spyOn(performance, 'now').mockReturnValue(120_000)
    render(barra({ inicio: 0, congelado: null, r02: true }))
    expect(screen.queryByText(/R02: más de 2 min/)).toBeNull()
    cleanup()
    vi.spyOn(performance, 'now').mockReturnValue(500_000)
    render(barra({ inicio: 0, congelado: null, r02: false }))
    expect(screen.queryByText(/R02: más de 2 min/)).toBeNull()
  })

  it('el tiempo congelado también conserva el aviso', () => {
    render(barra({ inicio: 0, congelado: 130.5, r02: true }))
    expect(screen.getByText(/R02: más de 2 min/)).toBeTruthy()
  })

  it('el caso informa r02 solo para 01/02', async () => {
    for (const [codigo, esperado] of [
      ['02', true],
      ['07', false],
    ] as const) {
      const estados: (boolean | undefined)[] = []
      vi.stubGlobal(
        'fetch',
        vi.fn(async () => Response.json({ ...crearCaso('ASISTIDA'), codigo_vigente: codigo })),
      )
      render(
        <CasoVista
          idSolicitud="ESC-01-S01"
          orden={1}
          modalidad="ASISTIDA"
          idSesion="s"
          zonas={zonas}
          onEstado={(e) => estados.push(e.r02)}
          onNuevo={() => {}}
          onContinuar={() => {}}
        />,
      )
      await screen.findByText('Alternativa 1')
      await waitFor(() => expect(estados.at(-1)).toBe(esperado))
      cleanup()
    }
  })
})

describe('R02 en Indicadores (resumen)', () => {
  const conR02 = (id: string, cumple: boolean | undefined, p: Parameters<typeof decision>[0] extends infer T ? Partial<T> : never = {}) =>
    decision({
      id_decision: id,
      detalle: cumple === undefined ? [] : [{ id_movil: 'MOV-001', cumple_r02: cumple }],
      ...p,
    })

  it('cuenta solo CASO 01/02 con móvil; excluye turno, otros códigos y pendientes', () => {
    const r = resumenR02([
      conR02('a', true),
      conR02('b', false, { codigo_emi: '02' }),
      conR02('c', true, { origen: 'SIMULACION' }),
      conR02('d', true, { codigo_emi: '07' }),
      conR02('e', undefined, { moviles: [], roles: [], tipo_plan: 'PENDIENTE' }),
    ])
    expect(r).toEqual({ den: 2, cumplen: 1 })
  })

  it('sin el dato guardado usa la misma regla (≤ 120 s) sobre los segundos', () => {
    expect(resumenR02([conR02('a', undefined, { segundos_decision: 120 }), conR02('b', undefined, { segundos_decision: 121 })])).toEqual({
      den: 2,
      cumplen: 1,
    })
  })

  it('la sección 1 muestra la cifra con denominador y explica qué se excluye', async () => {
    simular([conR02('a', true), conR02('b', false, { codigo_emi: '02' }), conR02('c', true, { origen: 'SIMULACION' })])
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const etiqueta = await screen.findByText('R02 (≤2 min) en 01/02')
    const cifra = etiqueta.closest('.cifra')!
    expect(cifra.querySelector('.cifra-valor')?.textContent).toBe('1/2 (50,0 %)')
    expect(cifra.textContent).toMatch(/reloj simulado/)
  })
})

describe('nota de viaje estimado por IA', () => {
  it('cuenta las decisiones con detalle[].estimador_viaje = modelo', async () => {
    const ia = decision({ id_decision: 'ia', detalle: [{ id_movil: 'MOV-001', estimador_viaje: 'modelo' }] })
    const formula = decision({ id_decision: 'f', detalle: [{ id_movil: 'MOV-001', estimador_viaje: 'formula' }] })
    expect(decisionesConViajeIA([ia, formula, decision({ id_decision: 'x' })])).toBe(1)
    simular([ia, formula])
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    await screen.findByText(/1 decisión con viaje estimado por IA \(de 2\)/)
  })

  it('con cero decisiones por IA lo dice igual', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    await screen.findByText(/0 decisiones con viaje estimado por IA \(de 5\)/)
  })
})

// ------------------------------------------------------------------- comparación

const comp = (id: string, p: Partial<ComparacionDecision> = {}): ComparacionDecision => ({
  id_decision: id,
  id_escenario: 'ESC-02',
  id_solicitud: `ESC-02-${id}`,
  orden: 1,
  codigo: '02',
  modalidad: 'ASISTIDA',
  tipo_plan: 'SIMPLE',
  estimador_viaje: 'formula',
  elegido: { moviles: ['MOV-025'], llegada_min: 25.5, cumple: false, km: 12, costo: 90000 },
  referencia: { moviles: ['MOV-014'], llegada_min: 18, cumple: true, km: 9, costo: 70000 },
  misma_movil: false,
  ...p,
})

describe('sus ensayos frente a la referencia', () => {
  it('queda plegada y no pide nada hasta abrirla; usa el id de sesión de la pestaña', async () => {
    const llamadas = simular(DECISIONES, [comp('S01'), comp('S02', { misma_movil: true })])
    render(<IndicadoresVista idSesion="sesion-xyz" />)
    await screen.findByText('Decisiones registradas')
    expect(llamadas.some((u) => u.includes('/comparacion'))).toBe(false)
    await userEvent.click(screen.getByText(/Ver mis decisiones frente a la referencia/))
    await screen.findByText('Misma móvil que la referencia')
    expect(llamadas.filter((u) => u.includes('/comparacion'))).toEqual(['/api/decisiones/comparacion?id_sesion=sesion-xyz'])
  })

  it('muestra una gráfica por métrica con denominadores y una tabla', async () => {
    simular(DECISIONES, [comp('S01'), comp('S02', { misma_movil: true, referencia: { moviles: ['MOV-025'], llegada_min: null, cumple: null, km: 12, costo: 90000 } })])
    render(<IndicadoresVista idSesion="sesion-xyz" />)
    await userEvent.click(await screen.findByText(/Ver mis decisiones frente a la referencia/))
    await screen.findByText('Misma móvil que la referencia')
    for (const id of ['g-comp-llegada', 'g-comp-km', 'g-comp-costo', 'g-comp-cumple']) {
      expect(document.querySelector(`[data-grafica="${id}"]`), id).not.toBeNull()
    }
    const cifra = screen.getByText('Misma móvil que la referencia').closest('.cifra')!
    expect(cifra.querySelector('.cifra-valor')?.textContent).toBe('1/2 (50,0 %)')
    expect(cifra.textContent).toContain('de 2 puntos decididos por esta sesión')
    // cumplimiento con denominadores propios: usted 0/2, referencia 1/1 (la otra no es medible)
    const grafica = document.querySelector<HTMLElement>('[data-grafica="g-comp-cumple"]')!
    expect(grafica.textContent).toContain('0/2 (0,0 %)')
    expect(grafica.textContent).toContain('1/1 (100,0 %)')
    const tabla = screen.getByRole('region', { name: 'Sus ensayos frente a la referencia, punto por punto' })
    const filas = tabla.querySelectorAll('tbody tr')
    expect(filas).toHaveLength(2)
    expect(within(filas[0] as HTMLElement).getByText('MOV-014')).toBeTruthy()
    expect(filas[0].textContent).toContain('25,5 min')
  })

  it('sin decisiones de la sesión lo dice; un error no tapa el resto', async () => {
    simular(DECISIONES, [])
    render(<IndicadoresVista idSesion="otra" />)
    await userEvent.click(await screen.findByText(/Ver mis decisiones frente a la referencia/))
    await screen.findByText('Aún no ha decidido ningún punto del caso por escenario en esta sesión.')
  })

  it('el servicio de la API arma la URL con el id de sesión codificado', async () => {
    const fetchMock = vi.fn(async (_url: string) => Response.json({ id_sesion: 'a b', aviso: '', comparaciones: [] }))
    vi.stubGlobal('fetch', fetchMock)
    await obtenerComparacion('a b')
    expect(fetchMock.mock.calls[0][0]).toBe('/api/decisiones/comparacion?id_sesion=a+b')
  })
})

// ---------------------------------------------------------------- sin marcas

describe('sin marcas en la interfaz', () => {
  const MARCAS = /\bEMI\b|Falck/i

  it('el render de las vistas principales no contiene «EMI» ni «Falck»', async () => {
    simular(DECISIONES, [comp('S01')])
    const u = userEvent.setup()
    const { unmount } = render(<IndicadoresVista idSesion="sesion-prueba" />)
    await screen.findByText('Decisiones registradas')
    await u.click(screen.getByText(/Ver mis decisiones frente a la referencia/))
    await screen.findByText('Misma móvil que la referencia')
    expect(screen.getByLabelText('Código de clasificación')).toBeTruthy()
    expect(document.body.textContent).not.toMatch(MARCAS)
    expect(document.body.textContent).toContain('por clase')
    unmount()

    vi.stubGlobal('fetch', vi.fn(async () => Response.json(MODELOS)))
    render(<PanelModelos onCerrar={() => {}} />)
    await screen.findByRole('dialog')
    expect(document.body.textContent).not.toMatch(MARCAS)
    cleanup()

    // caso (ASISTIDA y MANUAL) y su encabezado
    for (const m of ['ASISTIDA', 'MANUAL'] as const) {
      vi.stubGlobal('fetch', vi.fn(async () => Response.json(crearCaso(m))))
      render(
        <CasoVista
          idSolicitud="ESC-01-S01"
          orden={1}
          modalidad={m}
          idSesion="s"
          zonas={zonas}
          onEstado={() => {}}
          onNuevo={() => {}}
          onContinuar={() => {}}
        />,
      )
      await screen.findByText(/Solicitud ESC-01-S01/)
      expect(document.body.textContent).not.toMatch(MARCAS)
      cleanup()
    }
  })

  it('la aplicación completa (cola y barra) tampoco', async () => {
    simular()
    render(<App />)
    await screen.findByText('Torre de despacho')
    expect(document.body.textContent).not.toMatch(MARCAS)
  })
})

// -------------------------------------------------------------- mapa en español

describe('controles del mapa en español', () => {
  it('zoom con «Acercar»/«Alejar», sin prefijo «Leaflet» y atribución OSM en español', () => {
    render(
      <MapContainer center={[6.2, -75.5]} zoom={12} zoomControl={false} attributionControl={false}>
        <ControlesMapa />
        <TileLayer url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" attribution={ATRIBUCION_OSM} />
      </MapContainer>,
    )
    expect(screen.getByTitle('Acercar')).toBeTruthy()
    expect(screen.getByTitle('Alejar')).toBeTruthy()
    const atrib = document.querySelector('.leaflet-control-attribution')!
    expect(atrib.textContent).not.toContain('Leaflet')
    expect(atrib.textContent).toContain('© colaboradores de OpenStreetMap')
    expect(atrib.querySelector('a')?.getAttribute('href')).toBe('https://www.openstreetmap.org/copyright')
  })
})

// ------------------------------------------------------------- carga diferida

describe('carga diferida de Indicadores', () => {
  it('la vista aparece al abrir la pestaña (React.lazy con indicador de carga)', async () => {
    simular()
    render(<App />)
    await userEvent.click(await screen.findByRole('button', { name: 'Indicadores' }))
    await screen.findByRole('heading', { name: 'Indicadores' })
    await screen.findByText('Decisiones registradas')
  })
})

// ------------------------------------------------------------ cero alternativas

describe('caso sin alternativas del motor', () => {
  it('avisa y permite dejar el punto pendiente con motivo', async () => {
    const caso = crearCaso('ASISTIDA')
    caso.recomendacion = { alternativas: [], descartadas: [], mensajes: [] }
    const cuerpos: Record<string, unknown>[] = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === '/api/decisiones') {
          cuerpos.push(JSON.parse(String(init?.body)))
          return Response.json({ id_decision: 'x', creado: true, registro: {}, siguiente_punto: null }, { status: 201 })
        }
        return Response.json(caso)
      }),
    )
    render(
      <CasoVista
        idSolicitud="ESC-01-S01"
        orden={1}
        modalidad="ASISTIDA"
        idSesion="s"
        zonas={zonas}
        onEstado={() => {}}
        onNuevo={() => {}}
        onContinuar={() => {}}
      />,
    )
    await screen.findByText(/El motor no tiene alternativas para este punto/)
    expect(screen.queryByText(/Alternativa 1/)).toBeNull()
    const u = userEvent.setup()
    // sin elegir nada ni marcar pendiente no se puede confirmar
    await u.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    expect(cuerpos).toHaveLength(0)
    await u.click(screen.getByLabelText('Dejar pendiente / sin asignar'))
    // el pendiente exige motivo
    await u.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    expect(cuerpos).toHaveLength(0)
    await u.type(screen.getByLabelText(/Motivo/), 'Sin móviles viables')
    await u.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/Decisión guardada · ID/)
    expect(cuerpos).toHaveLength(1)
    expect(cuerpos[0]).toMatchObject({ moviles: [], motivo: 'Sin móviles viables', modalidad: 'ASISTIDA' })
  })
})

function simular(decisiones = DECISIONES, comparaciones: ComparacionDecision[] = []) {
  const llamadas: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      llamadas.push(url)
      if (url === '/api/decisiones') return Response.json(decisiones)
      if (url.startsWith('/api/decisiones/comparacion')) {
        return Response.json({ id_sesion: 's', aviso: 'Demo', comparaciones })
      }
      if (url.startsWith('/api/banco/resumen')) return Response.json(BANCO)
      if (url === '/api/indicadores') return Response.json(INDICADORES)
      if (url === '/api/modelos') return Response.json(MODELOS)
      if (url === '/api/catalogo') return Response.json({ aviso: 'Demo', zonas: [], moviles: [] })
      if (url === '/api/escenarios') return Response.json([])
      if (url.startsWith('/api/escenarios/')) return Response.json([])
      return Response.json({ detail: 'no encontrado' }, { status: 404 })
    }),
  )
  return llamadas
}


describe('despachador simulado y la comparación con la referencia', () => {
  it('una decisión AUTOMATICA nunca figura entre los puntos comparados', async () => {
    simular(DECISIONES, [comp('S01'), comp('A01', { modalidad: 'AUTOMATICA' })])
    render(<IndicadoresVista idSesion="sesion-xyz" />)
    await screen.findByText('Decisiones registradas')
    await userEvent.click(screen.getByText(/Ver mis decisiones frente a la referencia/))
    await screen.findByText('Misma móvil que la referencia')
    expect(screen.getAllByText(/1 punto decidido por esta sesión/).length).toBeGreaterThan(0)
    expect(screen.queryByText(/2 puntos decididos/)).toBeNull()
  })
})
