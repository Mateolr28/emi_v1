import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import CasoVista from '../componentes/CasoVista'
import type { CuerpoDecision, Modalidad } from '../tipos'
import { crearCaso, zonas } from './datos'

vi.mock('../componentes/Mapa', () => ({ default: () => <div data-testid="mapa" /> }))

interface Llamada {
  url: string
  init?: RequestInit
}

function simularFetch(modalidad: Modalidad, respuestasPost: Response[]) {
  const llamadas: Llamada[] = []
  const post = [...respuestasPost]
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    llamadas.push({ url, init })
    if (url.includes('/revision')) {
      return Response.json({
        referencia: [
          {
            orden: 1,
            id_movil: 'MOV-002',
            tipo_movil: 'TAB',
            rol: 'ATENCION_Y_TRASLADO',
            justificacion: 'Cercana a la zona',
            comentario_coordinador: 'Buena decisión de referencia',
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
    }
    if (url.startsWith('/api/casos/')) return Response.json(crearCaso(modalidad))
    if (url === '/api/decisiones') return post.shift() ?? Response.json({}, { status: 500 })
    return Response.json({ detail: 'no encontrado' }, { status: 404 })
  })
  vi.stubGlobal('fetch', fetchMock)
  return llamadas
}

const respuestaOk = (estado = 201) =>
  Response.json(
    { id_decision: 'x', creado: true, registro: {}, siguiente_punto: null },
    { status: estado },
  )

function dibujar(modalidad: Modalidad) {
  return render(
    <CasoVista
      idSolicitud="ESC-01-S01"
      orden={1}
      modalidad={modalidad}
      idSesion="sesion-prueba"
      zonas={zonas}
      onEstado={() => {}}
      onNuevo={() => {}}
      onContinuar={() => {}}
    />,
  )
}

const cuerpos = (llamadas: Llamada[]): CuerpoDecision[] =>
  llamadas
    .filter((l) => l.url === '/api/decisiones')
    .map((l) => JSON.parse(String(l.init?.body)) as CuerpoDecision)

beforeEach(() => {
  sessionStorage.clear()
  vi.spyOn(performance, 'now').mockReturnValue(1000)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('vista del caso', () => {
  it('no pide /revision ni muestra el comentario antes de guardar', async () => {
    const llamadas = simularFetch('ASISTIDA', [respuestaOk(201)])
    dibujar('ASISTIDA')
    await screen.findByText('Alternativa 1')
    expect(llamadas.some((l) => l.url.includes('/revision'))).toBe(false)
    expect(document.body.textContent?.toLowerCase()).not.toContain('comentario')
    expect(screen.queryByRole('button', { name: 'Ver revisión' })).toBeNull()

    const usuario = userEvent.setup()
    await usuario.click(screen.getByRole('button', { name: 'Elegir alternativa 1' }))
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/Decisión guardada · ID/)
    expect(llamadas.some((l) => l.url.includes('/revision'))).toBe(false)

    await usuario.click(screen.getByRole('button', { name: 'Ver revisión' }))
    await screen.findByText(/Buena decisión de referencia/)
    const rev = llamadas.find((l) => l.url.includes('/revision'))!
    expect(rev.url).toContain('id_sesion=sesion-prueba')
    expect(rev.url).toContain(`id_decision=${cuerpos(llamadas)[0].id_decision}`)
  })

  it('también acepta 200 (ya existía) como guardado', async () => {
    simularFetch('ASISTIDA', [respuestaOk(200)])
    dibujar('ASISTIDA')
    const usuario = userEvent.setup()
    await usuario.click(await screen.findByRole('button', { name: 'Elegir alternativa 1' }))
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    expect(await screen.findByText(/Decisión guardada · ID/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Elegida' }).hasAttribute('disabled')).toBe(true)
  })

  it('el reintento tras un 503 conserva id_decision, id_sesion y segundos', async () => {
    const llamadas = simularFetch('ASISTIDA', [
      Response.json({ detail: 'El registro está ocupado' }, { status: 503 }),
      respuestaOk(201),
    ])
    const ahora = vi.spyOn(performance, 'now')
    ahora.mockReturnValue(1000)
    dibujar('ASISTIDA')
    const usuario = userEvent.setup()
    await usuario.click(await screen.findByRole('button', { name: 'Elegir alternativa 1' }))
    ahora.mockReturnValue(13_500) // 12,5 s después de cargar el caso
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/El registro está ocupado/)

    ahora.mockReturnValue(60_000) // el cronómetro no debe volver a medirse
    await usuario.click(screen.getByRole('button', { name: 'Reintentar' }))
    await screen.findByText(/Decisión guardada · ID/)

    const [primero, segundo] = cuerpos(llamadas)
    expect(cuerpos(llamadas)).toHaveLength(2)
    expect(segundo).toEqual(primero)
    expect(primero.segundos_decision).toBeCloseTo(12.5, 1)
    expect(primero.id_sesion).toBe('sesion-prueba')
  })

  it('protege contra el doble clic en Confirmar', async () => {
    const llamadas = simularFetch('ASISTIDA', [respuestaOk(201)])
    dibujar('ASISTIDA')
    const usuario = userEvent.setup()
    await usuario.click(await screen.findByRole('button', { name: 'Elegir alternativa 1' }))
    await usuario.dblClick(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/Decisión guardada · ID/)
    expect(cuerpos(llamadas)).toHaveLength(1)
  })

  it('muestra el mensaje del servidor en un 422', async () => {
    simularFetch('ASISTIDA', [Response.json({ detail: 'Solicitud inválida (motivo: demasiado largo).' }, { status: 422 })])
    dibujar('ASISTIDA')
    const usuario = userEvent.setup()
    await usuario.click(await screen.findByRole('button', { name: 'Elegir alternativa 1' }))
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    expect(await screen.findByText(/Solicitud inválida \(motivo/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Reintentar' })).toBeNull()
  })

  it('el motivo es obligatorio para una móvil no sugerida y para pendiente', async () => {
    const llamadas = simularFetch('ASISTIDA', [respuestaOk(201)])
    dibujar('ASISTIDA')
    const usuario = userEvent.setup()
    await screen.findByText('Alternativa 1')

    // Móvil distinta de las sugeridas
    await usuario.click(screen.getByText('Elegir otra móvil elegible'))
    await usuario.click(screen.getByLabelText('Elegir MOV-003'))
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    expect((await screen.findByRole('alert')).textContent).toMatch(/motivo es obligatorio/i)
    expect(cuerpos(llamadas)).toHaveLength(0)

    // Pendiente
    await usuario.click(screen.getByLabelText('Dejar pendiente / sin asignar'))
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    expect((await screen.findByRole('alert')).textContent).toMatch(/pendiente/i)
    expect(cuerpos(llamadas)).toHaveLength(0)

    // Con motivo se envía
    await usuario.type(screen.getByLabelText(/Motivo/), 'No hay ninguna móvil adecuada')
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/Decisión guardada · ID/)
    const [c] = cuerpos(llamadas)
    expect(c.moviles).toEqual([])
    expect(c.motivo).toBe('No hay ninguna móvil adecuada')
  })

  it('elegir la alternativa sugerida no exige motivo', async () => {
    const llamadas = simularFetch('ASISTIDA', [respuestaOk(201)])
    dibujar('ASISTIDA')
    const usuario = userEvent.setup()
    await usuario.click(await screen.findByRole('button', { name: 'Elegir alternativa 1' }))
    await usuario.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/Decisión guardada · ID/)
    expect(cuerpos(llamadas)[0].motivo).toBeNull()
  })

  it('en MANUAL no hay explicaciones ni «sugerida» y se ordena por id', async () => {
    simularFetch('MANUAL', [respuestaOk(201)])
    dibujar('MANUAL')
    await screen.findByText('Móviles elegibles (ordenadas por id)')
    const texto = document.body.textContent?.toLowerCase() ?? ''
    expect(texto).not.toContain('sugerid')
    expect(texto).not.toContain('explicaci')
    expect(texto).not.toContain('alternativa')
    expect(screen.queryByText(/Explicación del motor/)).toBeNull()

    const casillas = screen.getAllByRole('checkbox', { name: /^Elegir MOV-/ })
    expect(casillas.map((c) => c.getAttribute('aria-label'))).toEqual([
      'Elegir MOV-001',
      'Elegir MOV-002',
      'Elegir MOV-003',
    ])
    const usuario = userEvent.setup()
    await usuario.click(casillas[1])
    await waitFor(() => expect(screen.getByText(/Primera llegada 12,0 min/)).toBeTruthy())
    expect(document.body.textContent?.toLowerCase()).not.toContain('sugerid')
  })
})
