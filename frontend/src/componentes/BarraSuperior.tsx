import { useEffect, useState } from 'react'
import { instanteEscenario, reloj } from '../formato'
import type { Modalidad } from '../tipos'

interface PropsCrono {
  /** performance.now() al cargar el caso; null si no hay caso. */
  inicio: number | null
  /** Segundos congelados en el primer intento de confirmar. */
  congelado: number | null
}

function Cronometro({ inicio, congelado }: PropsCrono) {
  const [ahora, setAhora] = useState(() => performance.now())
  useEffect(() => {
    if (inicio === null || congelado !== null) return
    const id = setInterval(() => setAhora(performance.now()), 500)
    return () => clearInterval(id)
  }, [inicio, congelado])
  const segundos = congelado !== null ? congelado : inicio === null ? 0 : (ahora - inicio) / 1000
  return (
    <div className="indicador" title="Tiempo desde que se abrió el caso">
      <span className="indicador-etiqueta">Cronómetro del caso</span>
      <span className="indicador-valor mono" aria-live="off">
        {reloj(segundos)}
        {congelado !== null && <span className="congelado"> · detenido</span>}
      </span>
    </div>
  )
}

interface Props {
  instante: string | null
  modalidad: Modalidad
  modalidadBloqueada: boolean
  /** Explica por qué la modalidad puede o no cambiarse (title y aria-describedby). */
  ayudaModalidad: string
  onModalidad: (m: Modalidad) => void
  inicio: number | null
  congelado: number | null
}

export default function BarraSuperior({
  instante,
  modalidad,
  modalidadBloqueada,
  ayudaModalidad,
  onModalidad,
  inicio,
  congelado,
}: Props) {
  return (
    <header className="barra">
      <h1 className="barra-titulo">Torre de despacho</h1>
      <span className="rotulo-demo">Demo académica con datos ficticios</span>
      <div className="barra-derecha">
        <div className="indicador">
          <span className="indicador-etiqueta">Reloj del escenario</span>
          <span className="indicador-valor mono">{instante ? instanteEscenario(instante) : '—'}</span>
        </div>
        <div className="indicador">
          <label className="indicador-etiqueta" htmlFor="modalidad">
            Modalidad
          </label>
          <select
            id="modalidad"
            value={modalidad}
            disabled={modalidadBloqueada}
            title={ayudaModalidad}
            aria-describedby="modalidad-ayuda"
            onChange={(e) => onModalidad(e.target.value as Modalidad)}
          >
            <option value="ASISTIDA">ASISTIDA</option>
            <option value="MANUAL">MANUAL</option>
          </select>
          <span id="modalidad-ayuda" className="solo-lectores">
            {ayudaModalidad}
          </span>
        </div>
        <Cronometro inicio={inicio} congelado={congelado} />
      </div>
    </header>
  )
}
