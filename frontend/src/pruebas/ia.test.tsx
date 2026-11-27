import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import PanelModelos from '../componentes/PanelModelos'
import RevisionVista from '../componentes/RevisionVista'
import TablasFlota from '../componentes/TablasFlota'
import TarjetaAlternativa from '../componentes/TarjetaAlternativa'
import type { Alternativa, EstadoModelos, ModeloIA, Revision } from '../tipos'
import { asig, crearCaso, elegible, zonas } from './datos'

vi.mock('../componentes/Mapa', () => ({ default: () => <div data-testid="mapa" /> }))

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const alternativa = (modelo: boolean): Alternativa => ({
  posicion: 1,
  moviles: [
    {
      ...asig('MOV-001', 'TAB', 'ATENCION_Y_TRASLADO', 13.9),
      estimador_viaje: modelo ? 'modelo' : 'formula',
      viaje_formula_min: 24.5,
    },
  ],
  llegada_primera_min: 13.9,
  cumple: true,
  margen_min: 6.1,
  costo_total: 20000,
  reglas: [],
  advertencias: [],
  explicacion: 'MOV-001 sale desde Z-MED-05-01',
  apoyo_sugerido: null,
  ambulancia_pendiente: false,
  ventaja_r04_min: null,
  llegada_ambulancia_min: null,
})

const dibujar = (alt: Alternativa) =>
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

describe('insignia IA del viaje', () => {
  it('la tarjeta muestra «IA» con la fórmula cuando el viaje lo estimó el modelo', () => {
    dibujar(alternativa(true))
    const insignia = document.querySelector('.insignia.ia')!
    expect(insignia.textContent).toContain('IA')
    expect(insignia.getAttribute('title')).toBe('Viaje estimado por modelo IA; fórmula: 24,5 min')
    expect(screen.getByText(/Viaje estimado por modelo IA; fórmula: 24,5 min/)).toBeTruthy()
  })

  it('sin modelo (fórmula, o campo ausente de la API anterior) no hay insignia', () => {
    dibujar(alternativa(false))
    expect(document.querySelector('.insignia.ia')).toBeNull()
    cleanup()
    const { estimador_viaje: _e, viaje_formula_min: _f, ...sin } = alternativa(true).moviles[0]
    void _e
    void _f
    dibujar({ ...alternativa(true), moviles: [sin] })
    expect(document.querySelector('.insignia.ia')).toBeNull()
  })

  it('la tabla de elegibles muestra la insignia solo en las que usan el modelo', async () => {
    const caso = {
      ...crearCaso('ASISTIDA'),
      elegibles: [
        { ...elegible('MOV-001', 'TAM', ['ATENCION_Y_TRASLADO'], 8), estimador_viaje: 'modelo' as const, viaje_formula_min: 12 },
        elegible('MOV-002', 'TAB', ['ATENCION_Y_TRASLADO'], 12),
      ],
    }
    render(<TablasFlota caso={caso} zonas={zonas} />)
    await userEvent.setup().click(screen.getByRole('tab', { name: /Elegibles/ }))
    const filas = screen.getAllByRole('row')
    expect(filas.find((f) => f.textContent?.includes('MOV-001'))?.querySelector('.insignia.ia')).not.toBeNull()
    expect(filas.find((f) => f.textContent?.includes('MOV-002'))?.querySelector('.insignia.ia')).toBeNull()
    expect(screen.getAllByText(/Viaje estimado por modelo IA; fórmula: 12,0 min/).length).toBeGreaterThan(0)
  })
})

const modelo = (cambios: Partial<ModeloIA> = {}): ModeloIA => ({
  nombre: 'viaje',
  activo: true,
  motivo: null,
  corte: '2026-04-23',
  n_entrenamiento: 8016,
  n_validacion: 1806,
  mae_modelo: 2.37,
  mae_referencia: 3.71,
  mejora: 1.34,
  mejora_pct: 36.1,
  referencia: 'fórmula valle × factor de tráfico',
  objetivo: 'cociente',
  variables: [],
  por_tipo_movil: {},
  por_codigo: {},
  mae_mediana_linea_tiempo_actual: null,
  entrenado_en: null,
  semilla: 2026,
  version_sklearn: '1.9.1',
  ...cambios,
})

const estadoModelos = (): EstadoModelos => ({
  modo_viaje: 'auto',
  viaje_en_uso: 'modelo',
  duracion_en_uso: 'mediana',
  viaje: modelo({
    mae_hibrido: 2.37,
    mae_modelo_puro: 2.45,
    mae_formula: 3.71,
    mae_referencia_fuerte: 2.9,
    segmentos_activos: ['01', '02'],
    id_modelo: '2026-05-02T10:00:00+abcd1234',
    por_codigo: {
      '01': { n: 120, mae_modelo: 2.0, mae_referencia: 7.5, mae_formula: 7.5, usa_ia: true },
      '07': { n: 470, mae_modelo: 2.6, mae_referencia: 2.5, mae_formula: 2.5, usa_ia: false },
    },
    seleccion_segmentos: {
      corte_interno: '2026-04-15',
      n_entrenamiento_interno: 6000,
      n_validacion_interno: 2000,
      grupos: {
        urgente: { codigos: ['01', '02'], n: 300, mae_modelo: 1.7, mae_formula: 8.2, activo: true },
        no_urgente: { codigos: ['07', '03', '06'], n: 1700, mae_modelo: 2.9, mae_formula: 2.8, activo: false },
      },
    },
  }),
  duracion: modelo({
    nombre: 'duracion',
    activo: false,
    motivo: 'no mejora la referencia en la validación temporal',
    n_entrenamiento: 8016,
    n_validacion: 1806,
    mae_modelo: 13.52,
    mae_referencia: 13.31,
    mejora: -0.21,
    mejora_pct: -1.6,
    referencia: 'mediana histórica por (tipo de móvil, código)',
  }),
  viaje_forzado: false,
  viaje_segmentos_ia: ['01', '02'],
  viaje_segmentos_formula: ['07', '03', '06'],
  efectos:
    'El estimador puede cambiar qué regla aplica (R04, D02, cumplimiento) y el costo; nunca sus umbrales, la elegibilidad ni los roles.',
  rotulo:
    'Entrenado con datos ficticios; métricas de validación temporal; no son resultados productivos',
  aviso: 'Demo académica con datos ficticios',
  alcance: 'La IA solo estima el tiempo de viaje y la duración operativa; no clasifica ni decide.',
})

describe('panel Modelos IA', () => {
  it('muestra estado, motivo, corte, tamaños, MAE y el rótulo de datos ficticios', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Response.json(estadoModelos())))
    render(<PanelModelos onCerrar={() => {}} />)
    await screen.findByRole('region', { name: 'Tiempo de viaje' })
    const viaje = screen.getByRole('region', { name: 'Tiempo de viaje' })
    expect(viaje.textContent).toContain('Activo')
    expect(viaje.textContent).toContain('23/04/2026')
    expect(viaje.textContent).toContain('8016 participaciones')
    expect(viaje.textContent).toContain('1806 participaciones')
    expect(viaje.textContent).not.toContain('servicios')
    expect(viaje.textContent).toContain('2,4 min')
    expect(viaje.textContent).toContain('3,7 min')
    expect(viaje.textContent).toContain('36,1 %')
    expect(viaje.textContent).toContain('En uso: modelo IA')
    expect(viaje.textContent).toContain('Segmentos con IA: 01, 02')
    expect(viaje.textContent).toContain('con la fórmula: 07, 03, 06')
    expect(viaje.textContent).toContain('MAE del híbrido')
    expect(viaje.textContent).toContain('MAE del modelo puro')
    expect(viaje.textContent).toContain('MAE de la mediana del cociente por código')
    expect(viaje.textContent).toContain('2026-05-02T10:00:00+abcd1234')
    const tabla = within(viaje).getByRole('table', { name: /por código/ })
    const filas = within(tabla).getAllByRole('row')
    expect(filas.find((f) => f.textContent?.startsWith('01'))?.textContent).toContain('IA')
    expect(filas.find((f) => f.textContent?.startsWith('07'))?.textContent).toContain('Fórmula')
    expect(screen.getByRole('dialog').textContent).toContain(
      'nunca sus umbrales, la elegibilidad ni los roles',
    )
    const dur = screen.getByRole('region', { name: 'Duración operativa' })
    expect(dur.textContent).toContain('Inactivo')
    expect(dur.textContent).toContain('Motivo: no mejora la referencia')
    expect(dur.textContent).toContain('mediana histórica')
    expect(screen.getByRole('dialog').textContent).toContain(
      'Entrenado con datos ficticios; métricas de validación temporal; no son resultados productivos',
    )
  })

  it('un modelo sin entrenar se muestra inactivo con su motivo, sin romper', async () => {
    const sin = { ...estadoModelos(), viaje_en_uso: 'formula' as const }
    sin.viaje = modelo({ activo: false, motivo: 'sin entrenar (falta metricas.json)', corte: null, mae_modelo: null })
    vi.stubGlobal('fetch', vi.fn(async () => Response.json(sin)))
    render(<PanelModelos onCerrar={() => {}} />)
    await screen.findByText(/sin entrenar/)
    expect(screen.getAllByText(/Sin métricas/).length).toBe(1)
  })

  it('un error de la API se avisa y se puede cerrar', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ detail: 'Falla' }, { status: 500 })))
    const cerrar = vi.fn()
    render(<PanelModelos onCerrar={cerrar} />)
    expect((await screen.findByRole('alert')).textContent).toBeTruthy()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Cerrar' }))
    expect(cerrar).toHaveBeenCalled()
  })

  it('el botón de la barra abre el panel y Escape lo cierra', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        if (url === '/api/modelos') return Response.json(estadoModelos())
        if (url === '/api/catalogo') return Response.json({ aviso: 'Demo', zonas: [], moviles: [] })
        if (url === '/api/escenarios') return Response.json([])
        return Response.json([])
      }),
    )
    const usuario = userEvent.setup()
    render(<App />)
    await usuario.click(screen.getByRole('button', { name: 'Modelos IA' }))
    await screen.findByRole('dialog', { name: 'Modelos IA' })
    await screen.findByRole('region', { name: 'Tiempo de viaje' })
    await usuario.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })
})

describe('panel Modelos IA: accesibilidad', () => {
  const api = () => vi.stubGlobal('fetch', vi.fn(async () => Response.json(estadoModelos())))

  it('atrapa el foco con Tab y Mayús+Tab dentro del diálogo', async () => {
    api()
    const usuario = userEvent.setup()
    render(<PanelModelos onCerrar={() => {}} />)
    await screen.findByRole('region', { name: 'Tiempo de viaje' })
    const cerrar = screen.getByRole('button', { name: 'Cerrar' })
    await waitFor(() => expect(document.activeElement).toBe(cerrar))
    // el diálogo solo tiene un elemento enfocable: Tab y Mayús+Tab no salen de él
    await usuario.tab()
    expect(document.activeElement).toBe(cerrar)
    await usuario.tab({ shift: true })
    expect(document.activeElement).toBe(cerrar)
  })

  it('devuelve el foco al botón que lo abrió y deja el fondo inert mientras está abierto', async () => {
    api()
    function Prueba() {
      const [abierto, setAbierto] = useState(false)
      return (
        <>
          <button type="button" onClick={() => setAbierto(true)}>
            Abrir modelos
          </button>
          {abierto && <PanelModelos onCerrar={() => setAbierto(false)} />}
        </>
      )
    }
    const usuario = userEvent.setup()
    const { container } = render(<Prueba />)
    const boton = screen.getByRole('button', { name: 'Abrir modelos' })
    await usuario.click(boton)
    await screen.findByRole('dialog', { name: 'Modelos IA' })
    expect(container.inert).toBe(true) // el fondo no recibe foco ni clics
    expect(screen.getByRole('dialog').closest('[inert]')).toBeNull()
    await usuario.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(container.inert).toBe(false)
    expect(document.activeElement).toBe(boton)
    expect(document.querySelector('[data-panel="modelos"]')).toBeNull()
  })
})

describe('tarjeta: fórmula visible', () => {
  it('muestra «(fórmula X min)» pequeño además del tooltip cuando el viaje es del modelo', () => {
    dibujar(alternativa(true))
    expect(document.querySelector('.formula-chica')?.textContent).toContain('(fórmula 24,5 min)')
    cleanup()
    dibujar(alternativa(false))
    expect(document.querySelector('.formula-chica')).toBeNull()
  })
})

const revision = (estimador: 'modelo' | 'formula'): Revision => ({
  referencia: [
    {
      orden: 1,
      id_movil: 'MOV-002',
      tipo_movil: 'TAB',
      rol: 'ATENCION_Y_TRASLADO',
      tiempo_hoja_min: 12,
      justificacion: 'Cercana',
      comentario_coordinador: '',
      evaluacion: {
        ...asig('MOV-002', 'TAB', 'ATENCION_Y_TRASLADO', 9),
        viaje_min: 9,
        estimador_viaje: estimador,
        viaje_formula_min: 14.5,
      },
    },
  ],
  siguiente_punto: null,
  comparacion: {
    misma_movil: false,
    mismo_plan: false,
    llegada_elegida_min: 8,
    llegada_referencia_min: 9,
    diferencia_llegada_min: -1,
    cumple_elegida: true,
    cumple_referencia: true,
    km_elegido: 2,
    km_referencia: 2,
    costo_elegido: 1,
    costo_referencia: 1,
  },
})

describe('revisión: evaluación honesta', () => {
  it('con el modelo dice «viaje por modelo IA X min (fórmula Y min)» y muestra la insignia IA', () => {
    render(<RevisionVista revision={revision('modelo')} />)
    expect(screen.getByText(/viaje por modelo IA 9,0 min \(fórmula\s+14,5 min\)/)).toBeTruthy()
    expect(document.querySelector('.insignia.ia')).not.toBeNull()
    expect(screen.queryByText(/Evaluada con la fórmula del motor/)).toBeNull()
  })

  it('con la fórmula lo dice y no hay insignia', () => {
    render(<RevisionVista revision={revision('formula')} />)
    expect(screen.getByText(/Evaluada con el motor: viaje con la fórmula 9,0 min/)).toBeTruthy()
    expect(document.querySelector('.insignia.ia')).toBeNull()
  })

  it('siempre aclara que la hoja histórica se calculó con la fórmula valle × factor', () => {
    for (const e of ['modelo', 'formula'] as const) {
      render(<RevisionVista revision={revision(e)} />)
      expect(screen.getByText('La hoja histórica se calculó con la fórmula valle × factor.')).toBeTruthy()
      cleanup()
    }
  })
})
