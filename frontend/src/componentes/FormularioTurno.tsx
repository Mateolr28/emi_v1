import { useState, type FormEvent } from 'react'
import type { Despachador, FotoTurno } from '../tipos'
import { ROTULO_DESPACHADOR_SIMULADO, SEGUNDOS_DECISION } from '../turnoLogica'

const FOTOS: { id: FotoTurno; etiqueta: string }[] = [
  { id: 'ESC-02', etiqueta: 'Jueves 18:00 · hora pico' },
  { id: 'ESC-04', etiqueta: 'Sábado 21:00 · sin ambulancia inmediata' },
]

export interface DatosTurno {
  foto: FotoTurno
  nLlamadas: number
  semilla: number
  despachador: Despachador
  /** Tiempo simulado que tarda el despachador simulado en cada decisión. */
  segundosPorDecision: number
}

interface Props {
  /** Mensaje del servidor al volver al formulario (turno inexistente, error al crear). */
  mensaje: string | null
  creando: boolean
  onIniciar: (d: DatosTurno) => void
}

const SEMILLA_MAX = 2 ** 31 - 1

/** Semilla aleatoria por defecto: cada turno nuevo es distinto, pero se muestra para repetirlo. */
function semillaAleatoria(): string {
  const v = new Uint32Array(1)
  crypto.getRandomValues(v)
  return String(v[0] % (SEMILLA_MAX + 1))
}

export default function FormularioTurno({ mensaje, creando, onIniciar }: Props) {
  const [foto, setFoto] = useState<FotoTurno>('ESC-02')
  const [n, setN] = useState('200')
  const [semilla, setSemilla] = useState(semillaAleatoria)
  const [despachador, setDespachador] = useState<Despachador>('automatico')
  const [segundos, setSegundos] = useState(String(SEGUNDOS_DECISION.defecto))
  const [error, setError] = useState<string | null>(null)

  const enviar = (e: FormEvent) => {
    e.preventDefault()
    const nLlamadas = Number(n)
    const sem = Number(semilla)
    if (!Number.isInteger(nLlamadas) || nLlamadas < 1 || nLlamadas > 400) {
      setError('El número de llamadas debe ser un entero entre 1 y 400.')
      return
    }
    if (!Number.isInteger(sem) || sem < 0 || sem > SEMILLA_MAX) {
      setError(`La semilla debe ser un entero entre 0 y ${SEMILLA_MAX}.`)
      return
    }
    const seg = Number(segundos)
    if (
      despachador === 'automatico' &&
      (!Number.isFinite(seg) || seg < SEGUNDOS_DECISION.min || seg > SEGUNDOS_DECISION.max)
    ) {
      setError(
        `Los segundos por decisión deben estar entre ${SEGUNDOS_DECISION.min} y ${SEGUNDOS_DECISION.max}.`,
      )
      return
    }
    setError(null)
    onIniciar({
      foto,
      nLlamadas,
      semilla: sem,
      despachador,
      segundosPorDecision: despachador === 'automatico' ? seg : SEGUNDOS_DECISION.defecto,
    })
  }

  return (
    <main className="formulario-turno">
      <form className="tarjeta-turno" noValidate onSubmit={enviar} aria-labelledby="titulo-turno">
        <h2 id="titulo-turno">Simulación de turno de 4 horas</h2>
        <p className="detalle">
          Turno sintético: las llamadas se muestrean del histórico ficticio. Elija el punto de
          partida de la flota y cuántas llamadas llegarán.
        </p>
        {mensaje && (
          <p className="aviso-error" role="alert">
            {mensaje}
          </p>
        )}
        <label htmlFor="foto-turno" className="etiqueta-campo">
          Foto de partida
        </label>
        <select id="foto-turno" value={foto} onChange={(e) => setFoto(e.target.value as FotoTurno)}>
          {FOTOS.map((f) => (
            <option key={f.id} value={f.id}>
              {f.etiqueta}
            </option>
          ))}
        </select>

        <label htmlFor="n-llamadas" className="etiqueta-campo">
          Número de llamadas
        </label>
        <input
          id="n-llamadas"
          type="number"
          min={1}
          max={400}
          step={1}
          value={n}
          aria-describedby="nota-llamadas"
          onChange={(e) => setN(e.target.value)}
        />
        <p id="nota-llamadas" className="aviso-info">
          200 llamadas en 4 h es ≈4 veces el volumen histórico de la franja: escenario de estrés.
        </p>

        <label htmlFor="semilla-turno" className="etiqueta-campo">
          Semilla
        </label>
        <input
          id="semilla-turno"
          type="number"
          min={0}
          max={SEMILLA_MAX}
          step={1}
          value={semilla}
          onChange={(e) => setSemilla(e.target.value)}
        />
        <p className="detalle">
          Por defecto es aleatoria (cada turno es distinto); anótela o escriba otra: la misma semilla
          y los mismos valores reproducen el mismo turno.
        </p>

        <label htmlFor="despachador-turno" className="etiqueta-campo">
          Despachador
        </label>
        <select
          id="despachador-turno"
          value={despachador}
          aria-describedby="nota-despachador"
          onChange={(e) => setDespachador(e.target.value as Despachador)}
        >
          <option value="automatico">Automático (simulado)</option>
          <option value="persona">Persona</option>
        </select>
        <p id="nota-despachador" className="aviso-info">
          {despachador === 'automatico'
            ? `${ROTULO_DESPACHADOR_SIMULADO}. Al reproducir el turno se van tomando decisiones solas; usted puede pausar y abrir una llamada para decidirla.`
            : 'Usted decide cada llamada con el motor como apoyo; el reloj solo avanza cuando lo indique.'}
        </p>
        {despachador === 'automatico' && (
          <>
            <label htmlFor="segundos-decision" className="etiqueta-campo">
              Segundos por decisión
            </label>
            <input
              id="segundos-decision"
              type="number"
              min={SEGUNDOS_DECISION.min}
              max={SEGUNDOS_DECISION.max}
              step={1}
              value={segundos}
              aria-describedby="nota-segundos"
              onChange={(e) => setSegundos(e.target.value)}
            />
            <p id="nota-segundos" className="detalle">
              Tiempo simulado que tarda el despachador simulado en cada decisión (entre{' '}
              {SEGUNDOS_DECISION.min} y {SEGUNDOS_DECISION.max} s): decide una llamada por intervalo.
            </p>
          </>
        )}

        {error && (
          <p className="aviso-error" role="alert">
            {error}
          </p>
        )}
        <div className="acciones">
          <button type="submit" className="boton-primario" disabled={creando}>
            {creando ? 'Creando turno…' : 'Iniciar turno'}
          </button>
        </div>
      </form>
    </main>
  )
}
