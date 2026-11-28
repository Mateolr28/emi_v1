import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import BarraSuperior from '../componentes/BarraSuperior'
import IndicadoresVista from '../componentes/IndicadoresVista'
import { AVISO_BANCO, ROTULO_LINEA_BASE } from '../etiquetas'
import type { Decision } from '../tipos'
import { ENTIDADES, unica } from '../paleta'
import { BANCO, decision, DECISIONES, INDICADORES, MODELOS } from './datosIndicadores'

vi.mock('../componentes/Mapa', () => ({ default: () => <div data-testid="mapa" /> }))

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function simular(decisiones: Decision[] = DECISIONES) {
  const llamadas: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      llamadas.push(url)
      if (url === '/api/decisiones') return Response.json(decisiones)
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

/** Valor de la cifra destacada con esa etiqueta. */
const cifra = (etiqueta: string) =>
  screen.getByText(etiqueta, { selector: '.cifra-etiqueta' }).closest('.cifra')!.querySelector('.cifra-valor')!.textContent

const figuras = () => [...document.querySelectorAll<HTMLElement>('figure.grafica')]

describe('vista Indicadores', () => {
  it('muestra el rótulo permanente, la hora de la última carga y recarga solo con «Actualizar»', async () => {
    const llamadas = simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    expect(screen.getByText('Demo académica con datos ficticios')).toBeTruthy()
    await screen.findByText(/Última carga: \d{2}:\d{2}:\d{2}/)
    const cargas = () => llamadas.filter((u) => u === '/api/decisiones').length
    expect(cargas()).toBe(1)
    await userEvent.click(screen.getByRole('button', { name: 'Actualizar' }))
    await waitFor(() => expect(cargas()).toBe(2))
    await screen.findByText(/Última carga/)
  })

  it('estado vacío amable si no hay decisiones', async () => {
    simular([])
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    await screen.findByText(
      'Aún no hay decisiones registradas: haga ensayos en Caso por escenario o Simulación de turno.',
    )
    // las secciones que no dependen de los ensayos siguen disponibles
    expect(screen.getByRole('heading', { name: /6\. Línea base ficticia/ })).toBeTruthy()
    expect(document.querySelector('[data-grafica="g-cumplimiento"]')).toBeNull()
  })

  it('los filtros reducen las secciones de ensayos y avisan si nada coincide', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const u = userEvent.setup()
    await screen.findByText('Decisiones registradas')
    expect(cifra('Decisiones registradas')).toBe('5')
    expect(cifra('Decisiones ASISTIDA')).toBe('3')
    await u.selectOptions(screen.getByLabelText('Modalidad'), 'MANUAL')
    expect(cifra('Decisiones registradas')).toBe('2')
    expect(cifra('Decisiones MANUAL')).toBe('2')
    expect(cifra('Decisiones ASISTIDA')).toBe('0')
    await u.selectOptions(screen.getByLabelText('Origen'), 'SIMULACION')
    await screen.findByText('Ningún ensayo coincide con los filtros')
    await u.click(screen.getByRole('button', { name: 'Quitar filtros' }))
    expect(cifra('Decisiones registradas')).toBe('5')
  })

  it('«Ver tabla» muestra los mismos números que la gráfica', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const u = userEvent.setup()
    await screen.findByText('Decisiones registradas')
    const ensayos = figuras().filter((f) => f.dataset.grafica !== undefined)
    expect(ensayos).toHaveLength(12) // 2 + 3 + 1 + 2 (ensayos) + 2 (línea base) + 2 (modelos); el banco está plegado
    for (const f of ensayos) {
      await u.click(within(f).getByRole('button', { name: 'Ver tabla' }))
      const tabla = within(f).getByRole('table')
      expect(tabla.querySelector('caption')?.textContent).toBeTruthy()
      const celdas = [...tabla.querySelectorAll('td, th[scope="row"]')].map((c) => c.textContent)
      // cada valor impreso en una barra está en la tabla
      for (const v of f.querySelectorAll('.barra-valor')) {
        expect(celdas, `${f.dataset.grafica}: ${v.textContent}`).toContain(v.textContent)
      }
      // y cada punto/fila etiquetada aparece también en el texto accesible de la gráfica
      for (const fila of f.querySelectorAll('.barras-fila, .puntos-fila')) {
        expect(fila.getAttribute('aria-label')).toBeTruthy()
      }
    }
    // cifras concretas: cumplimiento con denominador explícito, pendientes aparte
    const cumpl = document.querySelector<HTMLElement>('[data-grafica="g-cumplimiento"]')!
    const filas = [...within(cumpl).getByRole('table').querySelectorAll('tbody tr')].map((tr) =>
      [...tr.children].map((c) => c.textContent),
    )
    expect(filas[0]).toEqual(['01', '15', '2/2 (100,0 %)', '0', '0'])
    expect(filas[1]).toEqual(['02', '20', '0/1 (0,0 %)', '1', '0'])
    expect(filas[4]).toEqual(['06', '180', '0/0 (—)', '0', '0'])
  })

  it('la tabla del R04 trae las dos llegadas y r04_en_condiciones', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const u = userEvent.setup()
    await screen.findByText('Decisiones registradas')
    const r04 = document.querySelector<HTMLElement>('[data-grafica="g-r04"]')!
    await u.click(within(r04).getByRole('button', { name: 'Ver tabla' }))
    const t = within(r04).getByRole('table')
    expect([...t.querySelectorAll('thead th')].map((c) => c.textContent)).toContain('r04_en_condiciones')
    const fila = [...t.querySelectorAll('tbody tr')[0].children].map((c) => c.textContent)
    expect(fila).toEqual(['ESC-04-S01', '26/11 10:00', '01', 'ASISTIDA', '15,0 min', '8,0 min', '30,0 min', 'Sí', 'Sí'])
    // y la gráfica las dibuja como dos puntos de series distintas, con el estado en texto
    expect(r04.querySelectorAll('.punto').length).toBe(2)
    expect(within(r04).getByText('R04 en condiciones')).toBeTruthy()
  })

  it('ninguna gráfica tiene doble eje: un solo eje por figura, y todas tienen tabla y texto alternativo', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const u = userEvent.setup()
    await screen.findByText('Decisiones registradas')
    await u.click(screen.getByText(/Ver la comparación despachador/))
    await screen.findAllByRole('figure')
    const todas = figuras()
    expect(todas).toHaveLength(16) // 2 + 3 + 1 + 2 (ensayos) + 4 (banco) + 2 (línea base) + 2 (modelos)
    for (const f of todas) {
      expect(f.querySelectorAll('[data-eje]').length, f.dataset.grafica).toBe(1)
      expect(within(f).getByRole('button', { name: 'Ver tabla' })).toBeTruthy()
      const descr = f.getAttribute('aria-describedby')!.split(' ')
      for (const id of descr) expect(document.getElementById(id)?.textContent, id).toBeTruthy()
      // una sola parada de tabulador por gráfica (tabindex itinerante): una fila con 0 y las demás con -1
      const filas = [...f.querySelectorAll('.barras-fila, .puntos-fila')]
      expect(filas.filter((x) => x.getAttribute('tabindex') === '0'), f.dataset.grafica).toHaveLength(1)
      expect(filas.filter((x) => x.getAttribute('tabindex') === '-1')).toHaveLength(filas.length - 1)
      // el texto alternativo va una sola vez, oculto, referenciado por aria-describedby
      const alt = document.getElementById(`${f.dataset.grafica}-alt`)!
      expect(alt.hasAttribute('hidden')).toBe(true)
    }
  })

  it('el tooltip aparece al pasar el ratón y al enfocar con el teclado', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const u = userEvent.setup()
    await screen.findByText('Decisiones registradas')
    const fig = document.querySelector<HTMLElement>('[data-grafica="g-modalidad-seg"]')!
    const fila = fig.querySelector<HTMLElement>('.barras-fila')!
    await u.hover(fila)
    expect(within(fig).getByTestId('tooltip').textContent).toContain('10,0 s')
    await u.unhover(fila)
    expect(within(fig).queryByTestId('tooltip')).toBeNull()
    fila.focus()
    await waitFor(() => expect(within(fig).getByTestId('tooltip').textContent).toContain('10,0 s'))
    await u.keyboard('{Escape}')
    expect(within(fig).queryByTestId('tooltip')).toBeNull()
  })

  it('km y costo: el R04 de 2 móviles cuenta una vez en la gráfica y en las cifras', async () => {
    simular([DECISIONES[0]])
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    await screen.findByText('Decisiones registradas')
    expect(screen.getByText('5,0 km', { selector: '.cifra-valor' })).toBeTruthy()
    expect(screen.getByText('$60.000 COP', { selector: '.cifra-valor' })).toBeTruthy()
  })

  it('la línea base va separada, rotulada y con los valores originales', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const u = userEvent.setup()
    await screen.findByText('Decisiones registradas')
    const sec = (await screen.findByRole('heading', { name: /6\. Línea base ficticia/ })).closest('section')!
    expect(within(sec).getByText(`${ROTULO_LINEA_BASE}.`)).toBeTruthy()
    expect(within(sec).getByText(/No afirma ningún ahorro operativo real/)).toBeTruthy()
    const p90 = sec.querySelector<HTMLElement>('[data-grafica="g-base-p90"]')!
    await u.click(within(p90).getByRole('button', { name: 'Ver tabla' }))
    const filas = [...within(p90).getByRole('table').querySelectorAll('tbody tr')].map((tr) =>
      [...tr.children].map((c) => c.textContent),
    )
    expect(filas[0]).toEqual(['01', '635', '≤ 20 min', '15,0 min', '52,9 min'])
    expect(filas[1]).toEqual(['02', '1.501', '≤ 30 min', '20,0 min', '55,1 min'])
    expect(filas[2]).toEqual(['07', '2.806', 'sin meta', '45,0 min', '60,3 min'])
    const cumple = sec.querySelector<HTMLElement>('[data-grafica="g-base-cumple"]')!
    await u.click(within(cumple).getByRole('button', { name: 'Ver tabla' }))
    const c = [...within(cumple).getByRole('table').querySelectorAll('tbody tr')].map((tr) =>
      [...tr.children].map((x) => x.textContent),
    )
    expect(c[0]).toEqual(['01', '635', '≥ 90 %', '25,7 %'])
    expect(c[1]).toEqual(['02', '1.501', '≥ 90 %', '49,2 %'])
    expect(c[2][2]).toBe('sin meta')
  })

  it('modelos IA: MAE por código, segmentos con IA y el rótulo de datos ficticios', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    await screen.findByText('Decisiones registradas')
    const sec = (await screen.findByRole('heading', { name: /7\. Modelos IA/ })).closest('section')!
    await within(sec).findByText(/El viaje usa IA en los códigos 01, 02 y la fórmula en 07, 03, 06/)
    expect(within(sec).getByText(/Entrenado con datos ficticios/)).toBeTruthy()
    expect(within(sec).getByText(/modelo inactivo: no mejora la referencia/)).toBeTruthy()
    expect(sec.querySelectorAll('figure.grafica')).toHaveLength(2)
  })
})

describe('comparación con la referencia (banco)', () => {
  it('arranca plegada, con su aviso visible, y no dibuja nada hasta abrirla', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    await screen.findByText('Decisiones registradas')
    const sec = (await screen.findByRole('heading', { name: /5\. Comparación con la referencia/ })).closest('section')!
    expect((sec.querySelector('details') as HTMLDetailsElement).open).toBe(false)
    expect(within(sec).getByText(AVISO_BANCO)).toBeTruthy()
    expect(sec.querySelectorAll('figure')).toHaveLength(0)

    await userEvent.click(within(sec).getByText(/Ver la comparación despachador/))
    await waitFor(() => expect(sec.querySelectorAll('figure.grafica')).toHaveLength(4))
    expect(within(sec).getByText(/Viaje: fórmula valle × factor/)).toBeTruthy()
    // una gráfica por métrica, cada una con las dos políticas en su leyenda
    for (const f of sec.querySelectorAll('figure.grafica')) {
      expect(within(f as HTMLElement).getByRole('list', { name: 'Leyenda' }).textContent).toContain('Motor')
    }
  })

  it('cumplimiento con denominador explícito en la tabla', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const u = userEvent.setup()
    await screen.findByText('Decisiones registradas')
    await u.click(screen.getByText(/Ver la comparación despachador/))
    const fig = await waitFor(() => {
      const f = document.querySelector<HTMLElement>('[data-grafica="g-banco-cumple"]')
      expect(f).toBeTruthy()
      return f!
    })
    await u.click(within(fig).getByRole('button', { name: 'Ver tabla' }))
    const filas = [...within(fig).getByRole('table').querySelectorAll('tbody tr')].map((tr) =>
      [...tr.children].map((c) => c.textContent),
    )
    expect(filas[1]).toEqual(['ESC-02 (10 solicitudes)', '8/10 (80,0 %)', '8/10 (80,0 %)'])
    expect(filas[2][0]).toBe('Total (16 solicitudes)')
  })
})

describe('bloqueo de la vista', () => {
  const barra = (bloqueada: boolean, ayudaVista?: string) => (
    <BarraSuperior
      vista="indicadores"
      onVista={() => {}}
      vistaBloqueada={bloqueada}
      ayudaVista={ayudaVista}
      instante={null}
      modalidad="ASISTIDA"
      modalidadBloqueada={false}
      ayudaModalidad=""
      onModalidad={() => {}}
      onModelos={() => {}}
      inicio={null}
      congelado={null}
    />
  )

  it('con una decisión en curso no se puede cambiar de vista; sin ella, sí', () => {
    const { rerender } = render(barra(true))
    expect(screen.getByRole('button', { name: 'Caso por escenario' }).hasAttribute('disabled')).toBe(true)
    expect(screen.getByRole('button', { name: 'Simulación de turno' }).hasAttribute('disabled')).toBe(true)
    expect(screen.getByRole('button', { name: 'Indicadores' }).getAttribute('aria-current')).toBe('page')
    // el title explica el motivo que da la app (caso o llamada abiertos)
    rerender(barra(true, 'Hay un caso abierto: vuelva a la cola (Caso nuevo) para cambiar de vista.'))
    expect(screen.getByRole('button', { name: 'Caso por escenario' }).title).toMatch(/caso abierto/)
    expect(screen.getByRole('button', { name: 'Indicadores' }).title).toBe('') // la activa no lleva title
    rerender(barra(false))
    expect(screen.getByRole('button', { name: 'Caso por escenario' }).hasAttribute('disabled')).toBe(false)
  })

  it('la app abre «Indicadores» como tercera pestaña y se puede volver al caso', async () => {
    simular()
    const base = globalThis.fetch as unknown as (url: string, init?: RequestInit) => Promise<Response>
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === '/api/escenarios')
          return Response.json([{ id_escenario: 'ESC-01', nombre: 'B', descripcion: 'd', fecha_hora_inicio: '2026-03-17T10:00:00', n_solicitudes: 0 }])
        return base(url, init)
      }),
    )
    render(<App />)
    const u = userEvent.setup()
    const pestanas = within(screen.getByRole('navigation', { name: 'Vistas' })).getAllByRole('button')
    expect(pestanas.map((b) => b.textContent)).toEqual(['Caso por escenario', 'Simulación de turno', 'Indicadores'])
    await u.click(pestanas[2])
    await screen.findByText('Decisiones registradas')
    expect(screen.getAllByText('Demo académica con datos ficticios').length).toBeGreaterThanOrEqual(2)
    // en esta vista no hay modalidad ni cronómetro, pero sí «Modelos IA»
    expect(screen.queryByLabelText('Modalidad', { selector: '#modalidad' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Modelos IA' })).toBeTruthy()
    // volver al caso
    await u.click(screen.getByRole('button', { name: 'Caso por escenario' }))
    await waitFor(() => expect(screen.queryByText('Decisiones registradas')).toBeNull())
  })
})

describe('vista Indicadores: robustez y accesibilidad', () => {
  it('más de 40 planes R04: se grafican los 40 más recientes, con su aviso, y la tabla trae todos', async () => {
    const muchos = Array.from({ length: 45 }, (_, i) =>
      decision({
        id_decision: `r${i}`,
        id_solicitud: `ESC-04-S${String(i).padStart(2, '0')}`,
        tipo_plan: 'R04',
        r04_en_condiciones: true,
        llegada_ambulancia_min: 30,
        fecha_hora_registro: `2026-11-26T10:${String(i).padStart(2, '0')}:00.000-05:00`,
      }),
    )
    simular(muchos)
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const u = userEvent.setup()
    await screen.findByText('Decisiones registradas')
    const fig = document.querySelector<HTMLElement>('[data-grafica="g-r04"]')!
    expect(fig.querySelectorAll('.puntos-fila')).toHaveLength(40)
    expect(within(fig).getByText(/45 planes R04\. Se grafican los 40 más recientes; la tabla trae todos\./)).toBeTruthy()
    // los más recientes: salen las 5 primeras (S00..S04) y entra la última (S44)
    expect(fig.querySelector('.puntos-fila')!.textContent).not.toContain('ESC-04-S00')
    expect(fig.textContent).toContain('ESC-04-S44')
    await u.click(within(fig).getByRole('button', { name: 'Ver tabla' }))
    expect(within(fig).getByRole('table').querySelectorAll('tbody tr')).toHaveLength(45)
  })

  it('con un solo plan R04 no hay aviso de recorte', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    await screen.findByText('Decisiones registradas')
    expect(screen.queryByText(/Se grafican los/)).toBeNull()
  })

  it('fallo parcial: si el banco falla, el resto sigue y la hora de carga dice «(con errores)»', async () => {
    simular()
    const base = globalThis.fetch as unknown as (url: string) => Promise<Response>
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) =>
        url.startsWith('/api/banco/resumen') ? Response.json({ detail: 'caído' }, { status: 500 }) : base(url),
      ),
    )
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const u = userEvent.setup()
    await screen.findByText(/Última carga: \d{2}:\d{2}:\d{2} \(con errores\)/)
    expect(cifra('Decisiones registradas')).toBe('5')
    expect(document.querySelector('[data-grafica="g-base-p90"]')).toBeTruthy()
    expect(document.querySelector('[data-grafica="g-modelo-viaje"]')).toBeTruthy()
    await u.click(screen.getByText(/Ver la comparación despachador/))
    expect((await screen.findByRole('alert')).textContent).toMatch(/No se pudo cargar la comparación con la referencia/)
  })

  it('si falla la recarga de decisiones se conservan las secciones 1 a 4 con un aviso', async () => {
    let fallar = false
    simular()
    const base = globalThis.fetch as unknown as (url: string) => Promise<Response>
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) =>
        fallar && url === '/api/decisiones' ? Response.json({ detail: 'sin conexión' }, { status: 500 }) : base(url),
      ),
    )
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const u = userEvent.setup()
    await screen.findByText(/Última carga: \d{2}:\d{2}:\d{2}$/)
    fallar = true
    await u.click(screen.getByRole('button', { name: 'Actualizar' }))
    await screen.findByText(/\(con errores\)/)
    expect((await screen.findAllByRole('alert'))[0].textContent).toMatch(/No se pudo actualizar las decisiones/)
    expect(cifra('Decisiones registradas')).toBe('5') // los datos anteriores siguen
    expect(document.querySelector('[data-grafica="g-cumplimiento"]')).toBeTruthy()
  })

  it('descarta con un aviso discreto las decisiones sin los campos mínimos', async () => {
    const mala = { ...DECISIONES[1], id_decision: undefined } as unknown as Decision
    simular([...DECISIONES, mala])
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    await screen.findByText('Decisiones registradas')
    expect(screen.getByText(/Se descartó 1 decisión por no tener los campos mínimos/)).toBeTruthy()
    expect(cifra('Decisiones registradas')).toBe('5')
  })

  it('cada sección tiene un solo h2 (el estado vacío usa h3)', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    await screen.findByText('Decisiones registradas')
    for (const sec of document.querySelectorAll('section.seccion-ind')) {
      expect(sec.querySelectorAll('h2'), sec.id).toHaveLength(1)
    }
    cleanup()
    simular([])
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    await screen.findByText('Sin ensayos todavía')
    expect(screen.getByRole('heading', { name: 'Sin ensayos todavía' }).tagName).toBe('H3')
  })

  it('tabindex itinerante: una parada por gráfica y flechas, Inicio y Fin entre filas', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const u = userEvent.setup()
    await screen.findByText('Decisiones registradas')
    const fig = document.querySelector<HTMLElement>('[data-grafica="g-cumplimiento"]')!
    const filas = [...fig.querySelectorAll<HTMLElement>('.barras-fila')]
    expect(filas).toHaveLength(5)
    filas[0].focus()
    await u.keyboard('{ArrowDown}')
    expect(document.activeElement).toBe(filas[1])
    expect(filas[1].getAttribute('tabindex')).toBe('0')
    expect(filas[0].getAttribute('tabindex')).toBe('-1')
    await u.keyboard('{End}')
    expect(document.activeElement).toBe(filas[4])
    await u.keyboard('{ArrowDown}') // no pasa del final
    expect(document.activeElement).toBe(filas[4])
    await u.keyboard('{Home}')
    expect(document.activeElement).toBe(filas[0])
    await u.keyboard('{ArrowUp}')
    expect(document.activeElement).toBe(filas[0])
  })

  it('la fila de «Primera llegada por clase» es un resumen (n, cumplen, mediana, mín, máx); el detalle queda en la tabla', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const u = userEvent.setup()
    await screen.findByText('Decisiones registradas')
    const fig = document.querySelector<HTMLElement>('[data-grafica="g-llegada-clase"]')!
    const c01 = fig.querySelectorAll<HTMLElement>('.puntos-fila')[0]
    const etiqueta = c01.getAttribute('aria-label')!
    expect(etiqueta).toContain('Decisiones con llegada 2')
    expect(etiqueta).toContain('Cumplen / medidas 2/2 (100,0 %)')
    expect(etiqueta).toContain('Mediana 11,5 min (77 % del objetivo)')
    expect(etiqueta).toContain('Mínima 8,0 min (53 % del objetivo)')
    expect(etiqueta).toContain('Máxima 15,0 min (100 % del objetivo)')
    await u.click(within(fig).getByRole('button', { name: 'Ver tabla' }))
    const filas = [...within(fig).getByRole('table').querySelectorAll('tbody tr')].map((tr) =>
      [...tr.children].map((c) => c.textContent),
    )
    expect(filas[0]).toEqual(['01', 'Mediana de la clase', '11,5 min', '77 %', '15'])
    expect(filas[1]).toEqual(['01', 'ESC-04-S01', '8,0 min', '53 %', '15'])
  })

  it('el tooltip de un punto no lo pisa el de la fila al mover el ratón', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const u = userEvent.setup()
    await screen.findByText('Decisiones registradas')
    const fig = document.querySelector<HTMLElement>('[data-grafica="g-r04"]')!
    const punto = fig.querySelector<HTMLElement>('.punto-toque')!
    await u.hover(punto)
    const tip = () => within(fig).getByTestId('tooltip').textContent
    expect(tip()).toContain('8,0 min')
    expect(tip()).toContain('Primera llegada (VMD)')
    expect(tip()).not.toContain('30,0 min') // la fila trae los dos; el punto, solo el suyo
    await u.pointer({ target: punto }) // movimiento sobre el mismo punto
    expect(tip()).not.toContain('30,0 min')
    expect(tip()).toContain('8,0 min')
    // fuera del punto, vuelve el tooltip de la fila
    await u.hover(fig.querySelector<HTMLElement>('.puntos-fila')!)
    expect(tip()).toContain('30,0 min')
  })

  it('línea base: KPI con es-CO, unidad junto al valor y texto original en title; «Los N KPI» sale de la lista', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    await screen.findByText('Decisiones registradas')
    const sec = (await screen.findByRole('heading', { name: /6\. Línea base ficticia/ })).closest('section')!
    expect(within(sec).getByText('Los 8 KPI y su línea base ficticia')).toBeTruthy()
    const fila = (id: string) => [...sec.querySelectorAll('tbody tr')].find((tr) => tr.textContent?.startsWith(id))!
    const celdas = (id: string) => [...fila(id).querySelectorAll('td')]
    expect(celdas('KPI-01').map((c) => c.textContent)).toEqual(['min', '≤ 20 min', '52,9 min'])
    expect(celdas('KPI-01')[2].getAttribute('title')).toBe('Texto original: 52.9')
    expect(celdas('KPI-04')[2].textContent).toBe('01: 0,0 / 02: 0,0 / 07: 6,2 / 03: 26,1 / 06: 40,6 (mediana)')
    expect(celdas('KPI-05')[2].textContent).toBe('TAM: 34 % (rango 24–44) / TAB: 42 % (rango 32–53) / VMD: 40 % (rango 34–48)')
    expect(celdas('KPI-06')[1].textContent).toBe('≤ 0,15')
    expect(celdas('KPI-08')[2].textContent).toBe('127.300 COP')
    expect(celdas('KPI-11')[1].textContent).toBe('≤ 30 min (mediana)')
  })

  it('P90: la marca principal es la meta del KPI (llave en la leyenda y columna «Meta P90») y el objetivo de la clase es secundario', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    await screen.findByText('Decisiones registradas')
    const fig = document.querySelector<HTMLElement>('[data-grafica="g-base-p90"]')!
    const leyenda = within(fig).getByRole('list', { name: 'Leyenda' }).textContent
    expect(leyenda).toContain('Meta P90 del KPI')
    expect(leyenda).toContain('Objetivo de la clase')
    expect(fig.querySelector('.llave-linea')).toBeTruthy()
    expect(fig.querySelector('.llave-linea-discontinua')).toBeTruthy()
    const filas = fig.querySelectorAll('.puntos-fila')
    expect(filas[0].querySelectorAll('.marca-meta')).toHaveLength(1) // clase 01 tiene meta
    expect(filas[0].querySelectorAll('.marca-secundaria')).toHaveLength(1)
    expect(filas[2].querySelectorAll('.marca-meta')).toHaveLength(0) // clase 07: sin meta
    expect(filas[2].getAttribute('aria-label')).toContain('Objetivo de la clase 45,0 min')
  })
})

describe('banco: total aparte, no atendidas y traslado', () => {
  it('separa la fila Total, aclara dónde se excluye y muestra no atendidas y el bloque de traslado', async () => {
    simular()
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    const u = userEvent.setup()
    await screen.findByText('Decisiones registradas')
    await u.click(screen.getByText(/Ver la comparación despachador/))
    const sec = (await screen.findByRole('heading', { name: /5\. Comparación con la referencia/ })).closest('section')!
    await waitFor(() => expect(sec.querySelectorAll('figure.grafica')).toHaveLength(4))
    // Total: con divisor en las gráficas donde entra, y excluido (con aviso) donde la escala es distinta
    const cumple = sec.querySelector<HTMLElement>('[data-grafica="g-banco-cumple"]')!
    expect(cumple.querySelectorAll('.barras-fila-total')).toHaveLength(1)
    expect(cumple.querySelector('.barras-fila-total')!.textContent).toContain('Total')
    for (const id of ['g-banco-km', 'g-banco-costo']) {
      const f = sec.querySelector<HTMLElement>(`[data-grafica="${id}"]`)!
      expect(f.querySelectorAll('.barras-fila-total'), id).toHaveLength(0)
      expect(within(f).getByText(/Total excluido: escala distinta/)).toBeTruthy()
    }
    expect(sec.querySelector('[data-grafica="g-banco-llegada"]')!.querySelectorAll('.barras-fila-total')).toHaveLength(1)
    // no atendidas
    expect(cifra('No atendidas: despachador')).toBe('1')
    expect(cifra('No atendidas: motor')).toBe('2')
    // traslado
    const tr = within(sec).getByRole('table', { name: 'Traslado: despachador y motor' })
    const filas = [...tr.querySelectorAll('tbody tr')].map((r) => [...r.children].map((c) => c.textContent))
    expect(filas[0]).toEqual(['Despachador (referencia)', '1/1 (100,0 %)', '0', '14,0 min'])
    expect(filas[1]).toEqual(['Motor', '1/1 (100,0 %)', '0', '13,6 min'])
  })
})

describe('paleta', () => {
  it('Modelo IA tiene otra ranura que Motor, y la serie única no es ASISTIDA ni MANUAL', () => {
    expect(ENTIDADES.MODELO.color).not.toBe(ENTIDADES.MOTOR.color)
    expect(ENTIDADES.MODELO.color).not.toBe(ENTIDADES.FORMULA.color)
    expect(ENTIDADES.UNICA.color).not.toBe(ENTIDADES.ASISTIDA.color)
    expect(ENTIDADES.UNICA.color).not.toBe(ENTIDADES.MANUAL.color)
    expect(unica('X')).toEqual({ ...ENTIDADES.UNICA, nombre: 'X' })
    // las parejas que se dibujan juntas tienen colores distintos
    const parejas = [
      [ENTIDADES.ASISTIDA, ENTIDADES.MANUAL],
      [ENTIDADES.DESPACHADOR, ENTIDADES.MOTOR],
      [ENTIDADES.PRIMERA, ENTIDADES.AMBULANCIA],
      [ENTIDADES.FORMULA, ENTIDADES.MODELO],
    ]
    for (const [a, b] of parejas) expect(a.color).not.toBe(b.color)
  })
})


describe('despachador simulado en Indicadores', () => {
  it('el filtro de modalidad incluye AUTOMATICA y la sección 1 aclara que no es humana', async () => {
    const auto = decision({
      id_decision: 'auto-1',
      origen: 'SIMULACION',
      id_escenario: 'TURNO-ESC-02-1',
      modalidad: 'AUTOMATICA',
      segundos_decision: 600,
    })
    simular([...DECISIONES, auto])
    render(<IndicadoresVista idSesion="sesion-prueba" />)
    await screen.findByText('Decisiones registradas')
    const opciones = within(screen.getByLabelText('Modalidad')).getAllByRole('option').map((o) => o.textContent)
    expect(opciones).toContain('AUTOMATICA (despachador simulado)')
    expect(opciones).toContain('Humanas (ASISTIDA y MANUAL)')
    expect(screen.getByText(/Las decisiones AUTOMATICA son del despachador simulado/)).toBeTruthy()
    // por defecto los ensayos son solo de personas, y la frase de lectura lo dice
    expect((screen.getByLabelText('Modalidad') as HTMLSelectElement).value).toBe('HUMANAS')
    expect(screen.getByText(/Se muestran solo las decisiones humanas \(ASISTIDA y MANUAL\)/)).toBeTruthy()
    expect(cifra('Decisiones registradas')).toBe('5')
    // la mediana de segundos sigue siendo la de las personas (20 s); los 600 s del simulado no entran
    expect(cifra('Mediana de segundos de decisión')).toBe('20,0 s')
    expect(cifra('Decisiones AUTOMATICA')).toBe('0')
    await userEvent.selectOptions(screen.getByLabelText('Modalidad'), '')
    expect(screen.getByText(/Se muestran todas las decisiones, incluidas las del despachador simulado/)).toBeTruthy()
    expect(cifra('Decisiones registradas')).toBe('6')
    expect(cifra('Decisiones AUTOMATICA')).toBe('1')
    expect(cifra('Mediana de segundos de decisión')).toBe('20,0 s')
    await userEvent.selectOptions(screen.getByLabelText('Modalidad'), 'AUTOMATICA')
    expect(screen.getByText(/Se muestran solo las decisiones del despachador simulado/)).toBeTruthy()
    expect(cifra('Decisiones registradas')).toBe('1')
  })
})
