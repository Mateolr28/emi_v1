import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { CuerpoDecision, Modalidad } from '../tipos'
import { crearCaso } from './datos'

// El mapa (Leaflet) no se ejercita aquí; su leyenda se prueba aparte.
vi.mock('../componentes/Mapa', () => ({ default: () => <div data-testid="mapa" /> }))

type EntradaPost = Response | Error | (() => Promise<Response>)

interface Llamada {
  url: string
  init?: RequestInit
}

const SIGUIENTE = { orden: 2, tipo_punto: 'APOYO_MEDICO', minuto: 5 }

const okPost = (siguiente: typeof SIGUIENTE | null = null, estado = 201) =>
  Response.json(
    { id_decision: 'x', creado: estado === 201, registro: {}, siguiente_punto: siguiente },
    { status: estado },
  )

const revisionOk = () =>
  Response.json({
    referencia: [
      {
        orden: 1,
        id_movil: 'MOV-002',
        tipo_movil: 'TAB',
        rol: 'ATENCION_Y_TRASLADO',
        justificacion: 'Cercana',
        comentario_coordinador: 'Buena decisión de referencia',
        nota_evaluacion: 'Evaluada con el estado actual',
      },
    ],
    siguiente_punto: null,
    comparacion: {
      misma_movil: false,
      mismo_plan: false,
      llegada_elegida_min: 8,
      llegada_referencia_min: 12,
      diferencia_llegada_min: -4,
      cumple_elegida: true,
      cumple_referencia: true,
      km_elegido: 2,
      km_referencia: 2,
      costo_elegido: 20000,
      costo_referencia: 20000,
    },
  })

function simularApi(post: EntradaPost[]) {
  const llamadas: Llamada[] = []
  const cola = [...post]
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      llamadas.push({ url, init })
      if (url === '/api/catalogo') {
        return Response.json({
          aviso: 'Demo',
          zonas: [
            { id_zona: 'Z-MED-05-01', municipio: 'Medellín', comuna: '05 - Castilla', lat: 6.3, lon: -75.5, demanda: 'ALTA' },
          ],
          moviles: [],
        })
      }
      if (url === '/api/escenarios') {
        return Response.json([
          { id_escenario: 'ESC-01', nombre: 'Base', descripcion: 'Escenario base', fecha_hora_inicio: '2026-03-17T10:00:00', n_solicitudes: 1 },
        ])
      }
      if (url.startsWith('/api/escenarios/')) {
        return Response.json([
          {
            id_solicitud: 'ESC-01-S01',
            minuto_llegada: 0,
            codigo: '07',
            id_zona: 'Z-MED-05-01',
            municipio: 'Medellín',
            comuna: '05 - Castilla',
            motivo_consulta: 'Dolor abdominal',
            discriminador: 'Intenso',
          },
        ])
      }
      if (url.includes('/revision')) return revisionOk()
      if (url.startsWith('/api/casos/')) {
        const q = new URL(url, 'http://x').searchParams
        const caso = crearCaso(q.get('modalidad') as Modalidad)
        const orden = Number(q.get('orden'))
        return Response.json({ ...caso, orden, tipo_punto: orden > 1 ? 'APOYO_MEDICO' : 'PRINCIPAL' })
      }
      if (url === '/api/decisiones') {
        const e = cola.shift()
        if (e instanceof Error) throw e
        if (typeof e === 'function') return e()
        return e ?? Response.json({}, { status: 500 })
      }
      return Response.json({ detail: 'no encontrado' }, { status: 404 })
    }),
  )
  return llamadas
}

const cuerpos = (llamadas: Llamada[]): CuerpoDecision[] =>
  llamadas
    .filter((l) => l.url === '/api/decisiones')
    .map((l) => JSON.parse(String(l.init?.body)) as CuerpoDecision)

const botonCola = () => screen.findByRole('button', { name: /ESC-01-S01/ })
const modalidad = () => screen.getByLabelText('Modalidad') as HTMLSelectElement
const escenario = () => screen.getByLabelText('Escenario') as HTMLSelectElement

async function abrirYElegir(usuario: ReturnType<typeof userEvent.setup>) {
  await usuario.click(await botonCola())
  await usuario.click(await screen.findByRole('button', { name: 'Elegir alternativa 1' }))
}

beforeEach(() => {
  sessionStorage.clear()
  window.name = ''
  vi.spyOn(performance, 'now').mockReturnValue(1000)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('modalidad y cola', () => {
  it('la modalidad solo se cambia sin caso abierto y explica por qué está bloqueada', async () => {
    simularApi([okPost()])
    render(<App />)
    const usuario = userEvent.setup()
    await botonCola()
    expect(modalidad().disabled).toBe(false)

    await usuario.click(await botonCola())
    await screen.findByText('Alternativas del motor')
    expect(modalidad().disabled).toBe(true)
    expect(modalidad().title).toMatch(/caso abierto/)
    const ayuda = document.getElementById(modalidad().getAttribute('aria-describedby')!)
    expect(ayuda?.textContent).toMatch(/caso abierto/)

    await usuario.click(screen.getByRole('button', { name: 'Caso nuevo' }))
    expect(modalidad().disabled).toBe(false)
  })

  it('durante el envío bloquea modalidad, escenario y cola', async () => {
    let liberar: (r: Response) => void = () => {}
    const pendiente = () => new Promise<Response>((r) => (liberar = r))
    simularApi([pendiente])
    render(<App />)
    const usuario = userEvent.setup()
    await abrirYElegir(usuario)
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByRole('button', { name: 'Guardando…' })

    expect(modalidad().disabled).toBe(true)
    expect(escenario().disabled).toBe(true)
    expect((await botonCola()).hasAttribute('disabled')).toBe(true)
    expect(screen.getByRole('button', { name: 'Caso nuevo' }).hasAttribute('disabled')).toBe(true)
    // F8: la pestaña «Indicadores» también queda bloqueada con el envío en curso
    expect(screen.getByRole('button', { name: 'Indicadores' }).hasAttribute('disabled')).toBe(true)

    liberar(okPost())
    await screen.findByText(/Decisión guardada · ID/)
    await waitFor(() => expect(escenario().disabled).toBe(false))
    expect((await botonCola()).hasAttribute('disabled')).toBe(false)
    // con el caso todavía abierto la vista sigue bloqueada, y se libera al volver a la cola
    expect(screen.getByRole('button', { name: 'Indicadores' }).hasAttribute('disabled')).toBe(true)
    await usuario.click(screen.getByRole('button', { name: 'Caso nuevo' }))
    expect(screen.getByRole('button', { name: 'Indicadores' }).hasAttribute('disabled')).toBe(false)
  })

  it('con un caso abierto no se puede cambiar de vista (con title que lo explica); sin él, sí', async () => {
    simularApi([okPost()])
    render(<App />)
    const usuario = userEvent.setup()
    const pestana = (n: string) => screen.getByRole('button', { name: n })
    await botonCola()
    expect(pestana('Indicadores').hasAttribute('disabled')).toBe(false)

    await usuario.click(await botonCola())
    await screen.findByText('Alternativas del motor')
    for (const n of ['Indicadores', 'Simulación de turno']) {
      expect(pestana(n).hasAttribute('disabled'), n).toBe(true)
      expect(pestana(n).title, n).toMatch(/caso abierto/)
    }
    expect(pestana('Caso por escenario').getAttribute('aria-current')).toBe('page')

    await usuario.click(screen.getByRole('button', { name: 'Caso nuevo' }))
    expect(pestana('Indicadores').hasAttribute('disabled')).toBe(false)
    expect(pestana('Indicadores').title).toBe('')
  })

  it('«Continuar» envía tras_decision en el GET y en el POST y mantiene la modalidad', async () => {
    const llamadas = simularApi([okPost(SIGUIENTE), okPost()])
    render(<App />)
    const usuario = userEvent.setup()
    await botonCola()
    await usuario.selectOptions(modalidad(), 'MANUAL')
    await usuario.click(await botonCola())
    await usuario.click(await screen.findByLabelText('Elegir MOV-001'))
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/Decisión guardada · ID/)
    const [primero] = cuerpos(llamadas)
    expect(primero.modalidad).toBe('MANUAL')
    expect(primero.tras_decision).toBeUndefined()

    await usuario.click(screen.getByRole('button', { name: /Continuar al punto 2/ }))
    await screen.findByText(/punto 2\)/)
    const get2 = llamadas.find((l) => l.url.includes('orden=2'))!
    expect(get2.url).toContain(`tras_decision=${primero.id_decision}`)
    expect(get2.url).toContain('modalidad=MANUAL')
    expect(modalidad().value).toBe('MANUAL')
    expect(modalidad().disabled).toBe(true)

    await usuario.click(await screen.findByLabelText('Elegir MOV-001'))
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await waitFor(() => expect(cuerpos(llamadas)).toHaveLength(2))
    const segundo = cuerpos(llamadas)[1]
    expect(segundo.orden).toBe(2)
    expect(segundo.tras_decision).toBe(primero.id_decision)
    expect(segundo.modalidad).toBe('MANUAL')
  })
})

describe('puntos ya decididos', () => {
  it('la cola marca «Decidida» y el punto se reabre en solo lectura con «Ver revisión»', async () => {
    const llamadas = simularApi([okPost(SIGUIENTE)])
    render(<App />)
    const usuario = userEvent.setup()
    await abrirYElegir(usuario)
    expect(screen.queryByText('Decidida')).toBeNull()
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/Decisión guardada · ID/)
    await usuario.click(screen.getByRole('button', { name: 'Caso nuevo' }))
    expect(await screen.findByText('Decidida')).toBeTruthy()

    await usuario.click(await botonCola())
    expect(await screen.findByText(/ya estaba decidido en esta sesión/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Confirmar decisión' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Elegida' }).hasAttribute('disabled')).toBe(true)
    expect(screen.getByRole('button', { name: /Continuar al punto 2/ })).toBeTruthy()
    expect(screen.getByText(/detenido/)).toBeTruthy() // sin cronómetro nuevo
    expect(cuerpos(llamadas)).toHaveLength(1) // sin nuevo POST

    await usuario.click(screen.getByRole('button', { name: 'Ver revisión' }))
    await screen.findByText(/Buena decisión de referencia/)
    expect(screen.getByText(/Evaluada con el estado actual/)).toBeTruthy()
    expect(screen.getByText(/Su decisión llega 4,0 min antes/)).toBeTruthy()
    const rev = llamadas.find((l) => l.url.includes('/revision'))!
    expect(rev.url).toContain(`id_decision=${cuerpos(llamadas)[0].id_decision}`)
  })

  it('un cuerpo guardado sin respuesta (recarga con envío incierto) permite reintentar el mismo', async () => {
    const llamadas = simularApi([new TypeError('Failed to fetch')])
    const primera = render(<App />)
    const usuario = userEvent.setup()
    await abrirYElegir(usuario)
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByRole('button', { name: 'Reintentar' })
    const original = cuerpos(llamadas)[0]
    primera.unmount() // simula recargar la pestaña (sessionStorage se conserva)

    const segunda = simularApi([okPost()])
    render(<App />)
    await usuario.click(await botonCola())
    const reintentar = await screen.findByRole('button', { name: 'Reintentar' })
    await usuario.click(reintentar)
    await screen.findByText(/Decisión guardada · ID/)
    expect(cuerpos(segunda)).toEqual([original])
  })
})

describe('envío incierto, rechazado y terminal', () => {
  it('502 deja el resultado incierto: solo «Reintentar» con el cuerpo idéntico y edición bloqueada', async () => {
    const llamadas = simularApi([
      Response.json({ detail: 'Bad gateway' }, { status: 502 }),
      okPost(),
    ])
    render(<App />)
    const usuario = userEvent.setup()
    await abrirYElegir(usuario)
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByRole('button', { name: 'Reintentar' })

    expect(screen.getByRole('alert').textContent).toMatch(/No se sabe si la decisión quedó guardada/)
    expect(screen.queryByRole('button', { name: 'Confirmar decisión' })).toBeNull()
    expect((screen.getByLabelText('Dejar pendiente / sin asignar') as HTMLInputElement).disabled).toBe(true)
    expect(screen.getByRole('button', { name: 'Elegida' }).hasAttribute('disabled')).toBe(true)
    expect(modalidad().disabled).toBe(true)
    expect((await botonCola()).hasAttribute('disabled')).toBe(true)
    expect(escenario().disabled).toBe(true)

    await usuario.click(screen.getByRole('button', { name: 'Reintentar' }))
    await screen.findByText(/Decisión guardada · ID/)
    const [a, b] = cuerpos(llamadas)
    expect(b).toEqual(a)
  })

  it('un error de red también es incierto, y «Caso nuevo» pide confirmación', async () => {
    simularApi([new TypeError('Failed to fetch')])
    const confirmar = vi.spyOn(window, 'confirm').mockReturnValue(false)
    render(<App />)
    const usuario = userEvent.setup()
    await abrirYElegir(usuario)
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByRole('button', { name: 'Reintentar' })
    expect(screen.getByRole('alert').textContent).toMatch(/No se pudo conectar/)

    await usuario.click(screen.getByRole('button', { name: 'Caso nuevo' }))
    expect(confirmar).toHaveBeenCalledOnce()
    expect(screen.getByRole('button', { name: 'Reintentar' })).toBeTruthy() // sigue abierto

    confirmar.mockReturnValue(true)
    await usuario.click(screen.getByRole('button', { name: 'Caso nuevo' }))
    await screen.findByText('Seleccione una solicitud de la cola')
  })

  it('409 «Ya registró una decisión…» es terminal: Confirmar deshabilitado, solo «Volver a la cola»', async () => {
    simularApi([
      Response.json(
        { detail: 'Ya registró una decisión para este punto en esta sesión.' },
        { status: 409 },
      ),
    ])
    render(<App />)
    const usuario = userEvent.setup()
    await abrirYElegir(usuario)
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/Ya registró una decisión/)
    expect(screen.getByRole('button', { name: 'Confirmar decisión' }).hasAttribute('disabled')).toBe(true)
    expect(screen.queryByRole('button', { name: 'Reintentar' })).toBeNull()
    await usuario.click(screen.getByRole('button', { name: 'Volver a la cola' }))
    await screen.findByText('Seleccione una solicitud de la cola')
  })

  it('409 de solicitud cancelada es terminal', async () => {
    simularApi([
      Response.json({ detail: 'La solicitud ESC-01-S01 fue cancelada antes de este punto.' }, { status: 409 }),
    ])
    render(<App />)
    const usuario = userEvent.setup()
    await abrirYElegir(usuario)
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/fue cancelada/)
    expect(screen.getByRole('button', { name: 'Confirmar decisión' }).hasAttribute('disabled')).toBe(true)
    expect(screen.getByRole('button', { name: 'Volver a la cola' })).toBeTruthy()
  })

  it('409 «contenido distinto» en un reintento: ya quedó guardada con otro contenido (terminal)', async () => {
    simularApi([
      Response.json({ detail: 'Servicio no disponible' }, { status: 503 }),
      Response.json(
        {
          detail:
            'Ya existe una decisión con el identificador abc y contenido distinto. Use un identificador nuevo para una decisión distinta.',
        },
        { status: 409 },
      ),
    ])
    render(<App />)
    const usuario = userEvent.setup()
    await abrirYElegir(usuario)
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await usuario.click(await screen.findByRole('button', { name: 'Reintentar' }))
    await screen.findByText(/ya quedó guardada con otro contenido en un intento anterior/)
    expect(screen.queryByRole('button', { name: 'Reintentar' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Confirmar decisión' }).hasAttribute('disabled')).toBe(true)
    expect(screen.getByRole('button', { name: 'Volver a la cola' })).toBeTruthy()
  })

  it('un 422 es definitivo y editable: se puede corregir y reenviar con el mismo id', async () => {
    const llamadas = simularApi([
      Response.json({ detail: 'Solicitud inválida (motivo: texto demasiado largo).' }, { status: 422 }),
      okPost(),
    ])
    render(<App />)
    const usuario = userEvent.setup()
    await abrirYElegir(usuario)
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/Solicitud inválida/)
    expect((screen.getByLabelText('Dejar pendiente / sin asignar') as HTMLInputElement).disabled).toBe(false)
    expect(modalidad().disabled).toBe(true) // sigue habiendo un caso abierto
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/Decisión guardada · ID/)
    const [a, b] = cuerpos(llamadas)
    expect(b.id_decision).toBe(a.id_decision)
  })

  it('el foco pasa al bloque de estado tras confirmar', async () => {
    simularApi([okPost()])
    render(<App />)
    const usuario = userEvent.setup()
    await abrirYElegir(usuario)
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    const estado = await screen.findByRole('status')
    await waitFor(() => expect(document.activeElement).toBe(estado))
    expect(within(estado).getByText(/Decisión guardada/)).toBeTruthy()
  })
})
