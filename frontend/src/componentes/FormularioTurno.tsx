import { useState, type FormEvent } from 'react'
import type { FotoTurno } from '../tipos'

const FOTOS: { id: FotoTurno; etiqueta: string }[] = [
  { id: 'ESC-02', etiqueta: 'Jueves 18:00 · hora pico' },
  { id: 'ESC-04', etiqueta: 'Sábado 21:00 · sin ambulancia inmediata' },
]

export interface DatosTurno {
  foto: FotoTurno
  nLlamadas: number
  semilla: number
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
    setError(null)
    onIniciar({ foto, nLlamadas, semilla: sem })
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
