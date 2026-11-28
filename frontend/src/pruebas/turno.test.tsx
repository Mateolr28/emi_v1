import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { colocarLlamadas } from '../colocacion'
import { iconoLlamada, iconoMovil } from '../marcadores'
import type {
  DecisionFeed,
  Despachador,
  EstadoTurno,
  LlamadaCola,
  Modalidad,
  MovilTurno,
} from '../tipos'
import {
  aMovilFlota,
  filtrarCola,
  filtrarFlota,
  filtrosIniciales,
  textoCumplimiento,
} from '../turnoLogica'
import { crearCaso } from './datos'

// Leaflet no se ejercita aquí: el mapa del turno se sustituye por una lista con lo que recibe.
vi.mock('../componentes/Mapa', () => ({ default: () => <div data-testid="mapa" /> }))
vi.mock('../componentes/MapaTurno', () => ({
  default: ({ flota, llamadas }: { flota: MovilTurno[]; llamadas: LlamadaCola[] }) => (
    <div data-testid="mapa-turno">
      <ul aria-label="móviles en el mapa">
        {flota.map((m) => (
          <li key={m.id_movil}>{m.id_movil}</li>
        ))}
      </ul>
      <ul aria-label="llamadas en el mapa">
        {llamadas.map((l) => (
          <li key={l.id_llamada}>{l.id_llamada}</li>
        ))}
      </ul>
    </div>
  ),
}))

const ID_TURNO = 'TUR-prueba0001'

const movil = (id: string, tipo: string, estado: string, extra: Partial<MovilTurno> = {}): MovilTurno => ({
  id_movil: id,
  tipo_movil: tipo,
  estado,
  id_zona_actual: 'Z-MED-05-01',
  lat: 6.3,
  lon: -75.5,
  min_para_liberarse: estado === 'DISPONIBLE' ? 0 : null,
  servicio_actual: null,
  reservada_para: null,
  ...extra,
})

const FLOTA: MovilTurno[] = [
  movil('MOV-001', 'TAM', 'DISPONIBLE'),
  movil('MOV-002', 'TAB', 'EN_RUTA', { servicio_actual: { id_llamada: 'T009', estado: 'EN_RUTA' }, min_para_liberarse: 12 }),
  movil('MOV-003', 'VMD', 'EN_ATENCION', { servicio_actual: { id_llamada: 'T008', estado: 'EN_ATENCION' } }),
  movil('MOV-004', 'VMD', 'FUERA_SERVICIO'),
]

const llamada = (id: string, codigo: string, extra: Partial<LlamadaCola> = {}): LlamadaCola => ({
  posicion: 1,
  id_llamada: id,
  minuto_llegada: 3,
  hora_solicitud: '2026-03-19T18:03:00',
  codigo,
  objetivo_min: codigo === '01' ? 15 : 45,
  espera_min: 4,
  excede_objetivo: false,
  meta_r02_min: codigo === '01' || codigo === '02' ? 2 : null,
  excede_meta_r02: codigo === '01' || codigo === '02' ? true : null,
  id_zona: 'Z-MED-05-01',
  comuna: '05 - Castilla',
  municipio: 'Medellín',
  lat: 6.3,
  lon: -75.5,
  motivo_consulta: `Motivo ${id}`,
  discriminador: 'Intenso',
  intentos_previos: 0,
  motivo_pendiente: null,
  reasignada: false,
  observacion: null,
  ...extra,
})

const codigoMetrica = (extra = {}) => ({
  llegadas: 0,
  despachadas: 0,
  pendientes: 0,
  medidas: 0,
  pendientes_vencidas: 0,
  cumplen_objetivo: 0,
  denominador_objetivo: 0,
  pct_cumple: null,
  espera_asignacion_media_min: null,
  espera_actual_media_min: null,
  ...extra,
})

function estadoTurno(
  minuto: number,
  cola: LlamadaCola[],
  terminado = false,
  version = 0,
): EstadoTurno {
  return {
    version,
    id_turno: ID_TURNO,
    foto: 'ESC-02',
    semilla: 2026,
    n_llamadas: 200,
    id_escenario: 'TURNO-ESC-02-2026',
    aviso: 'Demo académica con datos ficticios',
    rotulos: [
      'Simulación sintética: 200 llamadas muestreadas del histórico ficticio',
      'Duración operativa: mediana histórica (supuesto)',
    ],
    reloj: {
      minuto,
      instante: `2026-03-19T18:${String(minuto).padStart(2, '0')}:00`,
      inicio: '2026-03-19T18:00:00',
      duracion_min: 240,
      limite_min: 240,
      prorroga: false,
    },
    terminado,
    cola,
    flota: FLOTA,
    metricas: {
      llamadas_llegadas: cola.length,
      resueltas_telefono: 0,
      rotulo_resueltas_telefono: 'resuelta por orientación telefónica',
      rotulo_r02: 'R02 medido con el reloj simulado (paso de 1–15 min), no con los segundos de decisión',
      despachadas: 0,
      pendientes: cola.length,
      pendientes_exceden_objetivo: 0,
      decisiones_guardadas: 0,
      km_comprometidos: 0,
      costo_comprometido: 0,
      km_efectivos: 0,
      costo_efectivo: 0,
      km_acumulados: 0,
      costo_acumulado: 0,
      por_codigo: {
        '01': codigoMetrica({
          llegadas: 1,
          pendientes: 1,
          meta_r02_min: 2,
          cumplen_r02: 0,
          denominador_r02: 0,
        }),
        '02': codigoMetrica({ meta_r02_min: 2, cumplen_r02: 0, denominador_r02: 0 }),
        '07': codigoMetrica(),
        '03': codigoMetrica(),
        '06': codigoMetrica(),
      },
      ocupacion: {
        TAM: { ocupadas: 0, activas: 1 },
        TAB: { ocupadas: 1, activas: 1 },
        VMD: { ocupadas: 1, activas: 2 },
      },
    },
  }
}

const decisionFeed = (n: number): DecisionFeed => ({
  id_decision: `AUTO-${ID_TURNO}-X${n}-1`,
  minuto: n,
  id_llamada: `X${n}`,
  codigo: n % 2 ? '07' : '01',
  moviles: [{ id_movil: `MOV-0${10 + n}`, rol: 'ATENCION_Y_TRASLADO', tipo_movil: 'TAM' }],
  pendiente: false,
  tipo_plan: 'SIMPLE',
  llegada_min: 7.5,
  llegada_ambulancia_min: null,
  espera_min: 1,
  cumple: n % 2 === 1,
  automatica: true,
  modalidad: 'AUTOMATICA',
  motivo: null,
})

/** Decisiones de los minutos 1..m, la más reciente primero (máximo 20). */
const feedHasta = (m: number): DecisionFeed[] =>
  Array.from({ length: Math.min(Math.floor(m), 20) }, (_, i) => decisionFeed(Math.floor(m) - i))

interface Llamada {
  url: string
  init?: RequestInit
}

interface Opciones {
  /** Respuestas sucesivas del POST de la decisión. */
  post?: (Response | Error)[]
  /** El GET del turno responde 404. */
  turnoInexistente?: boolean
  /** Todos los estados del turno vienen con `terminado: true`. */
  terminado?: boolean
  /** Versión del turno simulado (la prueba puede cambiarla para simular otra pestaña). */
  sim?: { version: number }
  /** Quién decide en el turno simulado (sin indicar: como un servidor antiguo, la persona). */
  despachador?: Despachador
  /** Se evalúa antes que la simulación; una respuesta la reemplaza (si devuelve undefined, sigue). */
  intercepta?: (url: string, init?: RequestInit) => Response | Promise<Response | undefined> | undefined
}

function simularApi({
  post = [],
  turnoInexistente = false,
  terminado = false,
  sim = { version: 0 },
  despachador: despachadorInicial,
  intercepta,
}: Opciones = {}) {
  let despachador = despachadorInicial
  const llamadas: Llamada[] = []
  const respuestasPost = [...post]
  let minuto = 0
  const cola = [llamada('T001', '01'), llamada('T002', '03', { motivo_pendiente: 'Sin móvil disponible' })]
  const base = () =>
    estadoTurno(minuto, minuto >= 5 ? [...cola, llamada('T003', '07')] : cola, terminado, sim.version)
  // con el despachador simulado el estado trae una decisión por minuto avanzado (la más nueva primero)
  const actual = (): EstadoTurno =>
    despachador === undefined
      ? base()
      : {
          ...base(),
          despachador,
          segundos_por_decision: 60,
          despachador_libre_en: despachador === 'automatico' ? minuto : null,
          ultimas_decisiones: despachador === 'automatico' ? feedHasta(minuto) : [],
        }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      llamadas.push({ url, init })
      const metodo = init?.method ?? 'GET'
      const forzada = await intercepta?.(url, init)
      if (forzada) return forzada
      if (url === '/api/catalogo') {
        return Response.json({
          aviso: 'Demo',
          zonas: [
            { id_zona: 'Z-MED-05-01', municipio: 'Medellín', comuna: '05 - Castilla', lat: 6.3, lon: -75.5, demanda: 'ALTA' },
          ],
          moviles: [],
        })
      }
      if (url === '/api/escenarios') return Response.json([])
      if (url.startsWith('/api/escenarios/')) return Response.json([])
      if (url === '/api/turnos' && metodo === 'POST') {
        return Response.json({ id_turno: ID_TURNO, estado: actual() }, { status: 201 })
      }
      if (url === `/api/turnos/${ID_TURNO}` && metodo === 'GET') {
        if (turnoInexistente) {
          return Response.json({ detail: 'El turno no existe o se perdió al reiniciar el servidor.' }, { status: 404 })
        }
        return Response.json(actual())
      }
      if (url === `/api/turnos/${ID_TURNO}/avanzar`) {
        const cuerpo = JSON.parse(String(init?.body))
        if (cuerpo.desde_version !== sim.version) {
          return Response.json(
            { detail: 'El turno cambió desde la última lectura (otro avance o decisión); se vuelve a leer el estado.', codigo: 'TURNO_CAMBIO' },
            { status: 409 },
          )
        }
        minuto += cuerpo.minutos
        sim.version += 1
        return Response.json(actual())
      }
      if (url === `/api/turnos/${ID_TURNO}/despachador`) {
        const cuerpo = JSON.parse(String(init?.body))
        despachador = cuerpo.despachador
        sim.version += 1
        return Response.json(actual())
      }
      if (url.startsWith(`/api/turnos/${ID_TURNO}/llamadas/`)) {
        const id = url.split('/llamadas/')[1].split('?')[0]
        const modalidad = new URL(url, 'http://x').searchParams.get('modalidad') as Modalidad
        const caso = crearCaso(modalidad)
        return Response.json({
          ...caso,
          solicitud: { ...caso.solicitud, id_solicitud: id },
          id_turno: ID_TURNO,
          version: sim.version,
          espera_min: 4,
          duracion_operativa: 'mediana histórica (supuesto; el modelo IA llegará en F7)',
        })
      }
      if (url === `/api/turnos/${ID_TURNO}/decisiones`) {
        const e = respuestasPost.shift()
        if (e instanceof Error) throw e
        return (
          e ??
          Response.json(
            {
              id_decision: 'x',
              creado: true,
              registro: {},
              estado: estadoTurno(7, [], false, sim.version + 1),
            },
            { status: 201 },
          )
        )
      }
      return Response.json({ detail: 'no encontrado' }, { status: 404 })
    }),
  )
  return llamadas
}

const respuestaError = (estado: number, codigo: string | null, detail: string) =>
  Response.json(codigo ? { detail, codigo } : { detail }, { status: estado })

const cuerpos = (ll: Llamada[]) =>
  ll
    .filter((l) => l.url === `/api/turnos/${ID_TURNO}/decisiones`)
    .map((l) => JSON.parse(String(l.init?.body)) as Record<string, unknown>)

const avances = (ll: Llamada[]) => ll.filter((l) => l.url.endsWith('/avanzar'))
const modalidad = () => screen.getByLabelText('Modalidad') as HTMLSelectElement
const irAlTurno = async (u: ReturnType<typeof userEvent.setup>) =>
  u.click(await screen.findByRole('button', { name: 'Simulación de turno' }))

async function iniciarTurno(u: ReturnType<typeof userEvent.setup>) {
  await irAlTurno(u)
  await u.selectOptions(await screen.findByLabelText('Despachador'), 'persona')
  await u.click(await screen.findByRole('button', { name: 'Iniciar turno' }))
  await screen.findByText(/minuto 0 de 240/)
}

const botonLlamada = (id: string) => screen.findByRole('button', { name: new RegExp(id) })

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

describe('inicio del turno', () => {
  it('muestra la nota de estrés y envía foto, llamadas y semilla a POST /api/turnos', async () => {
    const llamadas = simularApi()
    render(<App />)
    const u = userEvent.setup()
    await irAlTurno(u)
    expect(screen.getByText(/≈4 veces el volumen histórico de la franja: escenario de estrés/)).toBeTruthy()
    expect((screen.getByLabelText('Número de llamadas') as HTMLInputElement).value).toBe('200')
    // la semilla es aleatoria por defecto, se muestra y se puede editar
    expect((screen.getByLabelText('Semilla') as HTMLInputElement).value).toMatch(/^\d{1,10}$/)

    await u.selectOptions(screen.getByLabelText('Foto de partida'), 'ESC-04')
    await u.clear(screen.getByLabelText('Número de llamadas'))
    await u.type(screen.getByLabelText('Número de llamadas'), '50')
    await u.clear(screen.getByLabelText('Semilla'))
    await u.type(screen.getByLabelText('Semilla'), '7')
    await u.click(screen.getByRole('button', { name: 'Iniciar turno' }))
    await screen.findByText(/minuto 0 de 240/)

    const post = llamadas.find((l) => l.url === '/api/turnos' && l.init?.method === 'POST')!
    expect(JSON.parse(String(post.init?.body))).toEqual({
      foto: 'ESC-04',
      n_llamadas: 50,
      semilla: 7,
      despachador: 'automatico',
      segundos_por_decision: 60,
    })
    expect(sessionStorage.getItem('torre.turno')).toBe(ID_TURNO)
    expect(screen.getByText(/Simulación sintética/)).toBeTruthy()
    expect(screen.getByText(/Duración operativa: mediana histórica/)).toBeTruthy()
  })

  it('con valores por defecto envía 200 llamadas y la semilla aleatoria que muestra el formulario', async () => {
    const llamadas = simularApi()
    render(<App />)
    const u = userEvent.setup()
    await irAlTurno(u)
    const mostrada = Number((screen.getByLabelText('Semilla') as HTMLInputElement).value)
    expect(Number.isInteger(mostrada) && mostrada >= 0 && mostrada <= 2 ** 31 - 1).toBe(true)
    await u.click(screen.getByRole('button', { name: 'Iniciar turno' }))
    await screen.findByText(/minuto 0 de 240/)
    const post = llamadas.find((l) => l.url === '/api/turnos')!
    expect(JSON.parse(String(post.init?.body))).toEqual({
      foto: 'ESC-02',
      n_llamadas: 200,
      semilla: mostrada,
      despachador: 'automatico',
      segundos_por_decision: 60,
    })
  })

  it('rechaza un número de llamadas fuera de rango sin llamar a la API', async () => {
    const llamadas = simularApi()
    render(<App />)
    const u = userEvent.setup()
    await irAlTurno(u)
    await u.clear(screen.getByLabelText('Número de llamadas'))
    await u.type(screen.getByLabelText('Número de llamadas'), '500')
    await u.click(screen.getByRole('button', { name: 'Iniciar turno' }))
    expect((await screen.findByRole('alert')).textContent).toMatch(/entre 1 y 400/)
    expect(llamadas.some((l) => l.url === '/api/turnos')).toBe(false)
  })

  it('si el turno guardado ya no existe (404), vuelve al formulario con el mensaje del servidor', async () => {
    sessionStorage.setItem('torre.turno', ID_TURNO)
    simularApi({ turnoInexistente: true })
    render(<App />)
    const u = userEvent.setup()
    await irAlTurno(u)
    expect((await screen.findByRole('alert')).textContent).toMatch(/se perdió al reiniciar el servidor/)
    expect(screen.getByRole('button', { name: 'Iniciar turno' })).toBeTruthy()
    expect(sessionStorage.getItem('torre.turno')).toBeNull()
  })

  it('al recargar con un turno vivo lo recupera por su id', async () => {
    sessionStorage.setItem('torre.turno', ID_TURNO)
    simularApi()
    render(<App />)
    await irAlTurno(userEvent.setup())
    expect(await screen.findByText(/minuto 0 de 240/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Iniciar turno' })).toBeNull()
  })
})

describe('pantalla del turno', () => {
  it('muestra la cola con marcas y las métricas con denominador explícito', async () => {
    simularApi()
    render(<App />)
    const u = userEvent.setup()
    await iniciarTurno(u)
    const cola = within(screen.getByRole('complementary', { name: 'Cola de llamadas del turno' }))
    expect(cola.getByText('Cola de llamadas (2)')).toBeTruthy()
    expect(cola.getByText('Pendiente: Sin móvil disponible')).toBeTruthy()
    expect(cola.getByText(/R02: más de 2 min sin asignar/)).toBeTruthy()
    expect(cola.getAllByText(/Castilla/).length).toBeGreaterThan(0)
    const tabla = within(screen.getByRole('table', { name: 'Cumplimiento y espera por código' }))
    expect(tabla.getAllByText('0/0 (—)').length).toBe(5)
    expect(tabla.getByRole('columnheader', { name: 'R02 ≤2 min (n/den)' })).toBeTruthy()
    expect(tabla.getAllByText('0/0').length).toBe(2) // R02 solo en 01 y 02: n/den
    expect(tabla.getByRole('columnheader', { name: /Espera media a asignación \(desp\.\)/ })).toBeTruthy()
    expect(tabla.getByRole('columnheader', { name: /Espera actual media \(pend\.\)/ })).toBeTruthy()
    expect(screen.getByText(/R02 medido con el reloj simulado \(paso de 1–15 min\)/)).toBeTruthy()
    expect(screen.getByText(/solo despachadas, hasta que se asignó la móvil/i)).toBeTruthy()
    expect(screen.getByText('Resueltas (resuelta por orientación telefónica)')).toBeTruthy()
  })

  it('avanzar actualiza el reloj y la cola', async () => {
    const llamadas = simularApi()
    render(<App />)
    const u = userEvent.setup()
    await iniciarTurno(u)
    expect(screen.queryByRole('button', { name: /T003/ })).toBeNull()

    await u.click(screen.getByRole('button', { name: '+5 min' }))
    await screen.findByText(/minuto 5 de 240/)
    expect(await botonLlamada('T003')).toBeTruthy()
    expect(screen.getByText('18/03/2026 18:05'.replace('18/03', '19/03'))).toBeTruthy()
    const [a] = avances(llamadas)
    expect(JSON.parse(String(a.init?.body))).toEqual({ minutos: 5, desde_version: 0 })
  })

  it('reproducir avanza 1 min cada 2 s, se pausa al abrir una llamada y no avanza con una abierta', async () => {
    const llamadas = simularApi()
    render(<App />)
    const u = userEvent.setup()
    await iniciarTurno(u)

    await u.click(screen.getByRole('button', { name: 'Reproducir' }))
    expect(screen.getByRole('button', { name: 'Pausar' })).toBeTruthy()
    await waitFor(() => expect(avances(llamadas).length).toBe(1), { timeout: 4000 })
    expect(JSON.parse(String(avances(llamadas)[0].init?.body))).toEqual({ minutos: 1, desde_version: 0 })

    await u.click(await botonLlamada('T001'))
    await screen.findByText('Alternativas del motor')
    expect(screen.getByRole('button', { name: 'Reproducir' })).toBeTruthy() // se pausó solo
    expect((screen.getByRole('button', { name: 'Reproducir' }) as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getByRole('button', { name: '+1 min' }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByText('El reloj está detenido mientras decide.')).toBeTruthy()

    const antes = avances(llamadas).length
    await new Promise((r) => setTimeout(r, 2600))
    expect(avances(llamadas).length).toBe(antes)
  }, 15000)

  it('los filtros por tipo y estado cambian la tabla de flota y lo que recibe el mapa', async () => {
    simularApi()
    render(<App />)
    const u = userEvent.setup()
    await iniciarTurno(u)
    const flota = within(screen.getByRole('region', { name: 'Flota del turno' }))
    const mapa = within(screen.getByTestId('mapa-turno'))
    expect(flota.getByText('Flota (4 de 4)')).toBeTruthy()
    expect(mapa.getAllByRole('listitem').length).toBe(4 + 2)

    await u.click(screen.getByRole('checkbox', { name: 'VMD' }))
    expect(flota.getByText('Flota (2 de 4)')).toBeTruthy()
    expect(flota.queryByText('MOV-003')).toBeNull()
    expect(within(screen.getByRole('list', { name: 'móviles en el mapa' })).queryByText('MOV-003')).toBeNull()

    await u.click(screen.getByRole('checkbox', { name: 'En ruta' }))
    expect(flota.getByText('Flota (1 de 4)')).toBeTruthy()
    expect(flota.getByText('MOV-001')).toBeTruthy()
    expect(flota.queryByText('MOV-002')).toBeNull()

    // la tabla muestra el servicio actual y «desconocido» cuando no se sabe cuándo se libera
    await u.click(screen.getByRole('checkbox', { name: 'En ruta' }))
    expect(flota.getByText('T009 (en ruta)')).toBeTruthy()
    await u.click(screen.getByRole('checkbox', { name: 'Fuera de servicio' }))
    await u.click(screen.getByRole('checkbox', { name: 'VMD' }))
    await u.click(screen.getByRole('checkbox', { name: 'Fuera de servicio' }))
    expect(flota.getAllByText('desconocido').length).toBeGreaterThan(0)

    // el código filtra los puntos de la cola en el mapa
    await u.click(screen.getByRole('checkbox', { name: '01' }))
    expect(within(screen.getByRole('list', { name: 'llamadas en el mapa' })).queryByText('T001')).toBeNull()
    expect(within(screen.getByRole('list', { name: 'llamadas en el mapa' })).getByText('T002')).toBeTruthy()
  })
})

describe('decisión en el turno', () => {
  async function abrirYElegir(u: ReturnType<typeof userEvent.setup>) {
    await iniciarTurno(u)
    await u.click(await botonLlamada('T001'))
    await u.click(await screen.findByRole('button', { name: 'Elegir alternativa 1' }))
  }

  it('envía id_llamada (sin id_solicitud ni orden), no pide revisión y cierra la llamada con el estado devuelto', async () => {
    const llamadas = simularApi()
    render(<App />)
    const u = userEvent.setup()
    await abrirYElegir(u)
    await u.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/Decisión guardada · ID/)
    expect(document.querySelector('.guardado .id-decision')?.textContent).toBe('x')

    const [c] = cuerpos(llamadas)
    expect(c.id_llamada).toBe('T001')
    expect(c.version_vista).toBe(0)
    expect(c.modalidad).toBe('ASISTIDA')
    expect(c.moviles).toEqual([{ id_movil: 'MOV-001', rol: 'ATENCION_Y_TRASLADO' }])
    expect(c).not.toHaveProperty('id_solicitud')
    expect(c).not.toHaveProperty('orden')
    expect(c).not.toHaveProperty('tras_decision')
    expect(llamadas.some((l) => l.url.includes('/revision'))).toBe(false)
    expect(screen.queryByRole('button', { name: 'Ver revisión' })).toBeNull()
    // el estado devuelto (cola vacía) reemplaza al anterior y el panel se cierra
    expect(await screen.findByText('Seleccione una llamada de la cola')).toBeTruthy()
    expect(screen.getByText('Cola de llamadas (0)')).toBeTruthy()
    expect(screen.getByText(/minuto 7 de 240/)).toBeTruthy()
    expect(llamadas.some((l) => l.url === '/api/decisiones')).toBe(false)
  })

  it('«Dejar pendiente» exige motivo y se envía con moviles vacío', async () => {
    const llamadas = simularApi()
    render(<App />)
    const u = userEvent.setup()
    await iniciarTurno(u)
    await u.click(await botonLlamada('T001'))
    await u.click(await screen.findByLabelText(/Dejar pendiente/))
    await u.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    expect((await screen.findByRole('alert')).textContent).toMatch(/motivo es obligatorio/)
    expect(cuerpos(llamadas)).toHaveLength(0)
    await u.type(screen.getByLabelText(/Motivo/), 'Sin ambulancia cercana')
    await u.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/Decisión guardada/)
    expect(cuerpos(llamadas)[0]).toMatchObject({ id_llamada: 'T001', moviles: [], motivo: 'Sin ambulancia cercana' })
  })

  it('un 503 deja el resultado incierto y «Reintentar» reenvía exactamente el mismo cuerpo', async () => {
    const llamadas = simularApi({
      post: [Response.json({ detail: 'No disponible' }, { status: 503 })],
    })
    render(<App />)
    const u = userEvent.setup()
    await abrirYElegir(u)
    await u.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    expect((await screen.findByRole('alert')).textContent).toMatch(/No se sabe si la decisión quedó guardada/)
    // bloqueado: no se puede cambiar la modalidad ni abrir otra llamada ni terminar el turno
    expect(modalidad().disabled).toBe(true)
    expect(screen.getByRole('button', { name: /T002/ }).hasAttribute('disabled')).toBe(true)
    expect(screen.getByRole('button', { name: 'Terminar turno' }).hasAttribute('disabled')).toBe(true)

    await u.click(screen.getByRole('button', { name: 'Reintentar' }))
    await screen.findByText(/Decisión guardada/)
    const [primero, segundo] = cuerpos(llamadas)
    expect(segundo).toEqual(primero)
    expect(typeof primero.id_decision).toBe('string')
  })
})

describe('modalidad y navegación', () => {
  it('la modalidad queda fija mientras hay una llamada abierta y se libera al cerrarla', async () => {
    simularApi()
    render(<App />)
    const u = userEvent.setup()
    await iniciarTurno(u)
    expect(modalidad().disabled).toBe(false)
    await u.selectOptions(modalidad(), 'MANUAL')

    await u.click(await botonLlamada('T001'))
    await screen.findByText(/Móviles elegibles/)
    expect(modalidad().disabled).toBe(true)
    expect(modalidad().title).toMatch(/llamada abierta/)
    // una llamada a la vez
    expect(screen.getByRole('button', { name: /T002/ }).hasAttribute('disabled')).toBe(true)

    await u.click(screen.getByRole('button', { name: 'Cerrar llamada' }))
    expect(modalidad().disabled).toBe(false)
    expect(modalidad().value).toBe('MANUAL')
  })

  it('con una llamada abierta no se puede cambiar de vista (title que lo explica) y se libera al cerrarla', async () => {
    simularApi()
    render(<App />)
    const u = userEvent.setup()
    await iniciarTurno(u)
    await u.click(await botonLlamada('T001'))
    await screen.findByRole('button', { name: 'Cerrar llamada' })
    for (const n of ['Caso por escenario', 'Indicadores']) {
      const b = screen.getByRole('button', { name: n })
      expect(b.hasAttribute('disabled'), n).toBe(true)
      expect(b.title, n).toMatch(/llamada abierta/)
    }
    await u.click(screen.getByRole('button', { name: 'Cerrar llamada' }))
    expect(screen.getByRole('button', { name: 'Indicadores' }).hasAttribute('disabled')).toBe(false)
  })

  it('la vista de caso por escenario sigue disponible y se puede volver a ella', async () => {
    simularApi()
    render(<App />)
    const u = userEvent.setup()
    await iniciarTurno(u)
    await u.click(screen.getByRole('button', { name: 'Caso por escenario' }))
    expect(await screen.findByRole('complementary', { name: 'Cola de solicitudes' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Caso por escenario' }).getAttribute('aria-current')).toBe('page')
    await u.click(screen.getByRole('button', { name: 'Simulación de turno' }))
    expect(await screen.findByText(/minuto 0 de 240/)).toBeTruthy() // el turno se recupera por su id
  })

  it('«Terminar turno» vuelve al formulario tras confirmar', async () => {
    simularApi()
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    render(<App />)
    const u = userEvent.setup()
    await iniciarTurno(u)
    await u.click(screen.getByRole('button', { name: 'Terminar turno' }))
    expect(await screen.findByRole('button', { name: 'Iniciar turno' })).toBeTruthy()
    expect(sessionStorage.getItem('torre.turno')).toBeNull()
  })
})

describe('concurrencia y errores de la decisión del turno', () => {
  async function abrirYConfirmar(u: ReturnType<typeof userEvent.setup>) {
    await iniciarTurno(u)
    await u.click(await botonLlamada('T001'))
    await u.click(await screen.findByRole('button', { name: 'Elegir alternativa 1' }))
    await u.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
  }

  it.each([
    [409, 'LLAMADA_YA_DESPACHADA', 'La llamada T001 ya tiene una decisión de despacho.'],
    [404, 'LLAMADA_NO_EN_COLA', 'La llamada T001 no está en la cola de este turno.'],
    [409, 'TURNO_TERMINADO', 'El turno terminó: no se admiten decisiones.'],
  ])('un %i %s en la decisión es terminal: sin reintento ni edición', async (estado, codigo, detalle) => {
    const llamadas = simularApi({ post: [respuestaError(estado, codigo, detalle)] })
    render(<App />)
    const u = userEvent.setup()
    await abrirYConfirmar(u)
    expect((await screen.findByRole('alert')).textContent).toBe(detalle)
    expect(screen.queryByRole('button', { name: 'Reintentar' })).toBeNull()
    expect((screen.getByRole('button', { name: 'Confirmar decisión' }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.queryByRole('button', { name: 'Reabrir llamada' })).toBeNull()
    const lecturas = () => llamadas.filter((l) => l.url === `/api/turnos/${ID_TURNO}` && !l.init?.method).length
    const antes = lecturas()
    await u.click(screen.getByRole('button', { name: 'Volver a la cola' }))
    // al volver se relee el turno
    await waitFor(() => expect(lecturas()).toBe(antes + 1))
    expect(cuerpos(llamadas)).toHaveLength(1)
  })

  it('un 409 sin código (servidor antiguo) sigue clasificándose por el texto del caso', async () => {
    simularApi({ post: [respuestaError(409, null, 'La solicitud fue cancelada antes de este punto.')] })
    render(<App />)
    const u = userEvent.setup()
    await abrirYConfirmar(u)
    await screen.findByRole('alert')
    expect(screen.getByRole('button', { name: 'Volver a la cola' })).toBeTruthy()
    expect((screen.getByRole('button', { name: 'Confirmar decisión' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('TURNO_CAMBIO es terminal con «Reabrir llamada»: relee el turno y reabre con otro id_decision', async () => {
    const sim = { version: 0 }
    const llamadas = simularApi({
      sim,
      post: [
        respuestaError(409, 'TURNO_CAMBIO', 'El turno cambió desde que abrió la llamada; vuelva a abrirla.'),
      ],
    })
    render(<App />)
    const u = userEvent.setup()
    await abrirYConfirmar(u)
    expect((await screen.findByRole('alert')).textContent).toMatch(/El turno cambió desde que abrió la llamada/)
    expect((screen.getByRole('button', { name: 'Confirmar decisión' }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.queryByRole('button', { name: 'Reintentar' })).toBeNull()

    sim.version = 3 // el turno avanzó mientras tanto
    await u.click(screen.getByRole('button', { name: 'Reabrir llamada' }))
    await u.click(await screen.findByRole('button', { name: 'Elegir alternativa 1' }))
    await u.click(screen.getByRole('button', { name: 'Confirmar decisión' }))
    await screen.findByText(/Decisión guardada · ID/)
    const [primero, segundo] = cuerpos(llamadas)
    expect(segundo.id_decision).not.toBe(primero.id_decision) // intento nuevo
    expect(primero.version_vista).toBe(0)
    expect(segundo.version_vista).toBe(3) // la versión de la llamada reabierta
    expect(llamadas.filter((l) => l.url.includes('/llamadas/T001')).length).toBe(2)
  })

  it('un 404 TURNO_NO_EXISTE en la decisión vuelve al formulario con el mensaje del servidor', async () => {
    simularApi({
      post: [
        respuestaError(
          404,
          'TURNO_NO_EXISTE',
          'El turno se descartó (límite de 20 turnos en memoria) o el servidor se reinició.',
        ),
      ],
    })
    render(<App />)
    const u = userEvent.setup()
    await abrirYConfirmar(u)
    expect((await screen.findByRole('alert')).textContent).toMatch(/El turno se descartó/)
    expect(screen.getByRole('button', { name: 'Iniciar turno' })).toBeTruthy()
    expect(sessionStorage.getItem('torre.turno')).toBeNull()
  })

  it('TURNO_CAMBIO al avanzar relee el turno y el siguiente avance usa la versión nueva', async () => {
    const sim = { version: 0 }
    const llamadas = simularApi({ sim })
    render(<App />)
    const u = userEvent.setup()
    await iniciarTurno(u)
    sim.version = 4 // otra pestaña avanzó el turno
    const lecturas = () => llamadas.filter((l) => l.url === `/api/turnos/${ID_TURNO}` && !l.init?.method).length
    const antes = lecturas()
    await u.click(screen.getByRole('button', { name: '+5 min' }))
    expect((await screen.findByRole('alert')).textContent).toMatch(/El turno cambió desde la última lectura/)
    await waitFor(() => expect(lecturas()).toBe(antes + 1))
    await waitFor(() =>
      expect((screen.getByRole('button', { name: '+5 min' }) as HTMLButtonElement).disabled).toBe(false),
    )
    await u.click(screen.getByRole('button', { name: '+5 min' }))
    await screen.findByText(/minuto 5 de 240/)
    const cuerpo = (i: number) => JSON.parse(String(avances(llamadas)[i].init?.body))
    expect(cuerpo(0).desde_version).toBe(0)
    expect(cuerpo(1)).toEqual({ minutos: 5, desde_version: 4 })
  })
})

describe('turno terminado y cola bloqueada', () => {
  it('con el turno terminado la cola queda bloqueada y el panel muestra el mensaje final', async () => {
    simularApi({ terminado: true })
    render(<App />)
    const u = userEvent.setup()
    await irAlTurno(u)
    await u.click(await screen.findByRole('button', { name: 'Iniciar turno' }))
    await screen.findByText(/minuto 0 de 240/)
    expect(screen.getByRole('button', { name: /T001/ }).hasAttribute('disabled')).toBe(true)
    expect(screen.getByRole('button', { name: /T002/ }).hasAttribute('disabled')).toBe(true)
    expect(screen.getByText('Turno terminado: estas son las métricas finales')).toBeTruthy()
    expect(screen.queryByText('Seleccione una llamada de la cola')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Cerrar llamada' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Nuevo turno' })).toBeTruthy()
    // las métricas finales siguen a la vista
    expect(screen.getByRole('table', { name: 'Cumplimiento y espera por código' })).toBeTruthy()
  })

  it('la cola se marca aria-disabled (sin perder el foco) durante un avance y se libera al terminar', async () => {
    let liberar: () => void = () => {}
    const espera = new Promise<void>((r) => {
      liberar = r
    })
    simularApi({
      intercepta: async (url) => {
        if (url.endsWith('/avanzar')) await espera
        return undefined
      },
    })
    render(<App />)
    const u = userEvent.setup()
    await iniciarTurno(u)
    const boton = await botonLlamada('T002')
    expect(boton.getAttribute('aria-disabled')).toBeNull()
    await u.click(screen.getByRole('button', { name: '+1 min' }))
    await waitFor(() => expect(screen.getByRole('button', { name: /T002/ }).getAttribute('aria-disabled')).toBe('true'))
    expect(screen.getByRole('button', { name: /T002/ }).hasAttribute('disabled')).toBe(false)
    // un botón realmente deshabilitado no admite el foco: con aria-disabled el foco se conserva (ticks)
    screen.getByRole('button', { name: /T002/ }).focus()
    expect(document.activeElement).toBe(screen.getByRole('button', { name: /T002/ }))
    await act(async () => {
      liberar()
    })
    await waitFor(() => expect(screen.getByRole('button', { name: /T002/ }).getAttribute('aria-disabled')).toBeNull())
  })

  describe('clic en la cola durante un avance', () => {
    const regionAnuncio = () => document.querySelector('[role="status"][aria-live="polite"]')!.textContent

    it('guarda la intención y abre la llamada al terminar el avance si sigue en la cola', async () => {
      let liberar: () => void = () => {}
      const espera = new Promise<void>((r) => {
        liberar = r
      })
      simularApi({
        intercepta: async (url) => {
          if (url.endsWith('/avanzar')) await espera
          return undefined
        },
      })
      render(<App />)
      const u = userEvent.setup()
      await iniciarTurno(u)
      await u.click(screen.getByRole('button', { name: '+1 min' }))
      await waitFor(() => expect(screen.getByRole('button', { name: /T001/ }).getAttribute('aria-disabled')).toBe('true'))
      await u.click(screen.getByRole('button', { name: /T001/ }))
      expect(screen.queryByText('Alternativas del motor')).toBeNull() // todavía no: el avance sigue
      await act(async () => {
        liberar()
      })
      expect(await screen.findByText('Alternativas del motor')).toBeTruthy()
    })

    it('si la tomó el despachador simulado durante el avance, lo anuncia y no abre nada', async () => {
      let liberar: () => void = () => {}
      const espera = new Promise<void>((r) => {
        liberar = r
      })
      simularApi({
        despachador: 'automatico',
        intercepta: async (url) => {
          if (!url.endsWith('/avanzar')) return undefined
          await espera
          return Response.json({
            ...estadoTurno(1, [llamada('T002', '03')], false, 1),
            despachador: 'automatico',
            segundos_por_decision: 60,
            despachador_libre_en: 2,
            ultimas_decisiones: [],
          })
        },
      })
      render(<App />)
      const u = userEvent.setup()
      await irAlTurno(u)
      await u.click(await screen.findByRole('button', { name: 'Iniciar turno' }))
      await screen.findByText(/minuto 0 de 240/)
      await u.click(screen.getByRole('button', { name: '+1 min' }))
      await waitFor(() => expect(screen.getByRole('button', { name: /T001/ }).getAttribute('aria-disabled')).toBe('true'))
      await u.click(screen.getByRole('button', { name: /T001/ }))
      await act(async () => {
        liberar()
      })
      await waitFor(() => expect(regionAnuncio()).toBe('La T001 ya la tomó el despachador simulado'))
      expect(screen.queryByText('Alternativas del motor')).toBeNull()
      expect(screen.queryByRole('button', { name: /T001/ })).toBeNull()
    })
  })

  it('el anuncio del avance incluye cuántas decisiones tomó el despachador simulado (M9)', async () => {
    simularApi({ despachador: 'automatico' })
    render(<App />)
    const u = userEvent.setup()
    await irAlTurno(u)
    await u.click(await screen.findByRole('button', { name: 'Iniciar turno' }))
    await screen.findByText(/minuto 0 de 240/)
    await u.click(screen.getByRole('button', { name: '+1 min' }))
    await screen.findByText(/minuto 1 de 240/)
    expect(document.querySelector('[role="status"][aria-live="polite"]')!.textContent).toMatch(
      /\d+ decisiones? del despachador simulado/,
    )
  })

  it('avisa si se pidió el despachador automático y el servidor devuelve otro modo (M8)', async () => {
    simularApi() // servidor antiguo: el estado no trae `despachador`
    render(<App />)
    const u = userEvent.setup()
    await irAlTurno(u)
    await u.click(await screen.findByRole('button', { name: 'Iniciar turno' }))
    await screen.findByText(/minuto 0 de 240/)
    expect((await screen.findByRole('alert')).textContent).toMatch(/no confirmó el modo automático/)
  })
})

describe('reproducción con temporizadores simulados', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'], shouldAdvanceTime: true })
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  const avanzarReloj = async (ms: number) => {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms)
    })
  }
  const region = () => document.querySelector('[role="status"][aria-live="polite"]')!.textContent

  it('un 404 durante la reproducción vuelve al formulario con el mensaje del servidor', async () => {
    simularApi({
      intercepta: (url) =>
        url.endsWith('/avanzar')
          ? respuestaError(
              404,
              'TURNO_NO_EXISTE',
              'El turno se descartó (límite de 20 turnos en memoria) o el servidor se reinició.',
            )
          : undefined,
    })
    render(<App />)
    const u = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    await iniciarTurno(u)
    await u.click(screen.getByRole('button', { name: 'Reproducir' }))
    await avanzarReloj(2100)
    expect((await screen.findByRole('alert')).textContent).toMatch(/El turno se descartó/)
    expect(screen.getByRole('button', { name: 'Iniciar turno' })).toBeTruthy()
    expect(sessionStorage.getItem('torre.turno')).toBeNull()
  })

  it('al desmontar con la reproducción activa no quedan temporizadores vivos', async () => {
    simularApi()
    const { unmount } = render(<App />)
    const u = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    await iniciarTurno(u)
    await u.click(screen.getByRole('button', { name: 'Reproducir' }))
    expect(screen.getByRole('button', { name: 'Pausar' })).toBeTruthy()
    expect(vi.getTimerCount()).toBeGreaterThan(0) // el siguiente avance está programado
    unmount()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('no anuncia en cada tick, conserva «Turno iniciado…» y anuncia al cambiar un filtro', async () => {
    simularApi()
    render(<App />)
    const u = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    await iniciarTurno(u)
    const inicial = region()
    expect(inicial).toMatch(/^Turno iniciado\. Minuto 0 de 240/)

    await u.click(screen.getByRole('button', { name: 'Reproducir' }))
    for (let i = 0; i < 3; i++) await avanzarReloj(2100)
    await screen.findByText(/minuto 3 de 240/)
    expect(region()).toBe(inicial) // tres ticks y ningún anuncio nuevo

    await u.click(screen.getByRole('button', { name: 'Pausar' }))
    await u.click(screen.getByRole('checkbox', { name: 'VMD' }))
    expect(region()).toBe('Se muestran 2 de 4 móviles y 2 de 2 llamadas en el mapa.')
    // el contador visible de filtros ya no es una región viva
    expect(screen.getByText(/Se muestran 2 de 4 móviles/, { selector: 'p.detalle' }).closest('[aria-live]')).toBeNull()
  })

  it('cada 15 minutos simulados sí se anuncia el avance', async () => {
    simularApi()
    render(<App />)
    const u = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    await iniciarTurno(u)
    await u.click(screen.getByRole('button', { name: '+15 min' }))
    await screen.findByText(/minuto 15 de 240/)
    expect(region()).toMatch(/^Minuto 15 de 240\./)
  })
})

describe('íconos del mapa del turno', () => {
  it('dos marcadores del mismo código conservan su texto (un nodo DOM por marcador)', () => {
    const a = iconoLlamada('01', false)
    const b = iconoLlamada('01', false)
    expect(a).not.toBe(b)
    const da = a.createIcon() as HTMLElement
    const db = b.createIcon() as HTMLElement
    expect(da.textContent).toBe('01')
    expect(db.textContent).toBe('01') // el segundo no le quita el nodo al primero
    expect(da.className).toContain('codigo-01')
    expect(iconoLlamada('03', true).createIcon().textContent).toBe('03')
  })

  it('móviles distintas del mismo tipo y estado tampoco comparten nodo', () => {
    const base = aMovilFlota(movil('MOV-001', 'TAM', 'DISPONIBLE'))
    const a = iconoMovil({ ...base, id_movil: 'MOV-001' }, false).createIcon()
    const b = iconoMovil({ ...base, id_movil: 'MOV-002' }, false).createIcon()
    expect(a.textContent).toBe('001')
    expect(b.textContent).toBe('002')
  })
})

describe('lógica de filtros', () => {
  it('filtra la flota por tipo y por grupo de estado', () => {
    const f = filtrosIniciales()
    expect(filtrarFlota(FLOTA, f)).toHaveLength(4)
    f.tipos.delete('TAM')
    expect(filtrarFlota(FLOTA, f).map((m) => m.id_movil)).toEqual(['MOV-002', 'MOV-003', 'MOV-004'])
    f.grupos.delete('ATENDIENDO')
    f.grupos.delete('FUERA')
    expect(filtrarFlota(FLOTA, f).map((m) => m.id_movil)).toEqual(['MOV-002'])
  })

  it('disponible y retornando comparten grupo; atención y traslado también', () => {
    const f = filtrosIniciales()
    f.grupos.delete('LIBRE')
    const flota = [movil('A', 'TAM', 'RETORNANDO'), movil('B', 'TAM', 'DISPONIBLE'), movil('C', 'TAM', 'EN_TRASLADO')]
    expect(filtrarFlota(flota, f).map((m) => m.id_movil)).toEqual(['C'])
  })

  it('filtra la cola por código', () => {
    const f = filtrosIniciales()
    f.codigos.delete('01')
    expect(filtrarCola([llamada('T1', '01'), llamada('T2', '07')], f).map((l) => l.id_llamada)).toEqual(['T2'])
  })

  it('el cumplimiento con denominador cero o porcentaje desconocido muestra «—»', () => {
    const fmt = (x: number) => String(x)
    expect(textoCumplimiento(0, 0, null, fmt)).toBe('0/0 (—)')
    expect(textoCumplimiento(3, 4, 75, fmt)).toBe('3/4 (75 %)')
  })

  it('separa las llamadas que comparten zona y deja intacta la que está sola', () => {
    const sola = colocarLlamadas([llamada('A', '01')])
    expect([sola[0].lat, sola[0].lon]).toEqual([6.3, -75.5])
    const dos = colocarLlamadas([llamada('A', '01'), llamada('B', '02')])
    expect(dos[0].lat !== dos[1].lat || dos[0].lon !== dos[1].lon).toBe(true)
    expect(colocarLlamadas([llamada('C', '01', { lat: null, lon: null })])).toEqual([])
  })
})


describe('despachador simulado', () => {
  const iniciarAutomatico = async (u: ReturnType<typeof userEvent.setup>) => {
    await irAlTurno(u)
    await u.click(await screen.findByRole('button', { name: 'Iniciar turno' }))
    await screen.findByText(/minuto 0 de 240/)
  }
  const cuerpoPost = (ll: Llamada[]) =>
    JSON.parse(String(ll.find((l) => l.url === '/api/turnos')!.init?.body))
  const ROTULO = /Despachador simulado: elige la recomendación n\.º 1 del motor; no es una decisión humana/

  it('el formulario ofrece Automático por defecto con su explicación y envía los segundos por decisión', async () => {
    const llamadas = simularApi({ despachador: 'automatico' })
    render(<App />)
    const u = userEvent.setup()
    await irAlTurno(u)
    expect((screen.getByLabelText('Despachador') as HTMLSelectElement).value).toBe('automatico')
    expect(screen.getByText(ROTULO)).toBeTruthy()
    expect((screen.getByLabelText('Segundos por decisión') as HTMLInputElement).value).toBe('60')
    await u.clear(screen.getByLabelText('Segundos por decisión'))
    await u.type(screen.getByLabelText('Segundos por decisión'), '30')
    await u.click(screen.getByRole('button', { name: 'Iniciar turno' }))
    await screen.findByText(/minuto 0 de 240/)
    expect(cuerpoPost(llamadas)).toMatchObject({ despachador: 'automatico', segundos_por_decision: 30 })
  })

  it('con Persona envía despachador persona y oculta los segundos; fuera de rango no llama a la API', async () => {
    const llamadas = simularApi()
    render(<App />)
    const u = userEvent.setup()
    await irAlTurno(u)
    await u.clear(screen.getByLabelText('Segundos por decisión'))
    await u.type(screen.getByLabelText('Segundos por decisión'), '5')
    await u.click(screen.getByRole('button', { name: 'Iniciar turno' }))
    expect((await screen.findByRole('alert')).textContent).toMatch(/entre 10 y 600/)
    expect(llamadas.some((l) => l.url === '/api/turnos')).toBe(false)
    await u.selectOptions(screen.getByLabelText('Despachador'), 'persona')
    expect(screen.queryByLabelText('Segundos por decisión')).toBeNull()
    await u.click(screen.getByRole('button', { name: 'Iniciar turno' }))
    await screen.findByText(/minuto 0 de 240/)
    expect(cuerpoPost(llamadas)).toMatchObject({ despachador: 'persona', segundos_por_decision: 60 })
    // en modo persona se mantiene el panel de siempre
    expect(screen.getByText('Seleccione una llamada de la cola')).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Últimas decisiones' })).toBeNull()
  })

  it('en automático muestra el rótulo y las últimas decisiones del estado; reproducir las va sumando', async () => {
    const llamadas = simularApi({ despachador: 'automatico' })
    render(<App />)
    const u = userEvent.setup()
    await iniciarAutomatico(u)
    expect(screen.getByRole('heading', { name: 'Últimas decisiones' })).toBeTruthy()
    expect(screen.getAllByText(ROTULO).length).toBeGreaterThan(0)
    expect(screen.getByText(/Aún no hay decisiones: pulse «Reproducir»/)).toBeTruthy()

    await u.click(screen.getByRole('button', { name: '5 minutos simulados cada 2 segundos' }))
    await u.click(screen.getByRole('button', { name: 'Reproducir' }))
    await waitFor(() => expect(avances(llamadas).length).toBe(1), { timeout: 4000 })
    expect(JSON.parse(String(avances(llamadas)[0].init?.body))).toEqual({ minutos: 5, desde_version: 0 })
    await screen.findByText(/minuto 5 de 240/)
    const lista = await screen.findByRole('list', { name: /de la más reciente a la más antigua/ })
    const items = within(lista).getAllByRole('listitem')
    expect(items).toHaveLength(5)
    expect(items[0].textContent).toMatch(/min 5,0.*X5.*MOV-015 \(TAM\).*llega en 7,5 min.*Cumple/)
    expect(items[1].textContent).toMatch(/min 4,0.*X4.*Excede/)
    expect(items[0].textContent).toMatch(/Simulado/)
  })

  it('abrir una llamada pausa la reproducción y el avance no continúa', async () => {
    const llamadas = simularApi({ despachador: 'automatico' })
    render(<App />)
    const u = userEvent.setup()
    await iniciarAutomatico(u)
    await u.click(screen.getByRole('button', { name: 'Reproducir' }))
    expect(screen.getByRole('button', { name: 'Pausar' })).toBeTruthy()
    await u.click(await botonLlamada('T001'))
    await screen.findByText('Alternativas del motor')
    expect(screen.getByRole('button', { name: 'Reproducir' })).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Últimas decisiones' })).toBeNull()
    const antes = avances(llamadas).length
    await new Promise((r) => setTimeout(r, 2600))
    expect(avances(llamadas).length).toBe(antes)
  })

  it('cambia de modo en caliente con los botones Automático / Persona', async () => {
    const llamadas = simularApi({ despachador: 'automatico' })
    render(<App />)
    const u = userEvent.setup()
    await iniciarAutomatico(u)
    expect(
      screen.getByRole('button', { name: 'Despachador automático (simulado)' }).getAttribute('aria-pressed'),
    ).toBe('true')
    expect(screen.queryByRole('button', { name: 'Manual' })).toBeNull()
    await u.click(screen.getByRole('button', { name: 'Despachador: persona' }))
    await waitFor(() =>
      expect(
        screen.getByRole('button', { name: 'Despachador: persona' }).getAttribute('aria-pressed'),
      ).toBe('true'),
    )
    expect(screen.getByText('Persona')).toBeTruthy()
    const post = llamadas.find((l) => l.url === `/api/turnos/${ID_TURNO}/despachador`)!
    expect(JSON.parse(String(post.init?.body))).toEqual({ despachador: 'persona', desde_version: 0 })
    expect(await screen.findByText('Seleccione una llamada de la cola')).toBeTruthy()
  })
})
