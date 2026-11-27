import { useEffect, useState } from 'react'
import { instanteEscenario, reloj } from '../formato'
import { META_R02_SEG } from '../indicadores'
import type { Modalidad } from '../tipos'

interface PropsCrono {
  /** performance.now() al cargar el caso; null si no hay caso. */
  inicio: number | null
  /** Segundos congelados en el primer intento de confirmar. */
  congelado: number | null
  /** R02 aplica (01/02 en el caso por escenario): aviso visual y textual al pasar de 120 s. */
  r02?: boolean
}

function Cronometro({ inicio, congelado, r02 = false }: PropsCrono) {
  const [ahora, setAhora] = useState(() => performance.now())
  useEffect(() => {
    if (inicio === null || congelado !== null) return
    const id = setInterval(() => setAhora(performance.now()), 500)
    return () => clearInterval(id)
  }, [inicio, congelado])
  const segundos = congelado !== null ? congelado : inicio === null ? 0 : (ahora - inicio) / 1000
  const excede = r02 && segundos > META_R02_SEG
  return (
    <div
      className={`indicador${excede ? ' r02-excedido' : ''}`}
      title={
        r02
          ? 'Tiempo desde que se abrió el caso. R02: en los códigos 01 y 02 la decisión debe tomarse en 2 min o menos.'
          : 'Tiempo desde que se abrió el caso'
      }
    >
      <span className="indicador-etiqueta">Cronómetro del caso</span>
      <span className="indicador-valor mono" aria-live="off">
        {reloj(segundos)}
        {congelado !== null && <span className="congelado"> · detenido</span>}
      </span>
      {excede && (
        <span className="r02-aviso" role="status">
          <span aria-hidden="true">⚠ </span>R02: más de 2 min
        </span>
      )}
    </div>
  )
}

export type Vista = 'caso' | 'turno' | 'indicadores'

interface Props {
  vista: Vista
  onVista: (v: Vista) => void
  /** No se puede cambiar de vista con un envío en curso o sin confirmar. */
  vistaBloqueada: boolean
  /** Por qué no se puede cambiar de vista (title de las pestañas bloqueadas). */
  ayudaVista?: string
  instante: string | null
  modalidad: Modalidad
  modalidadBloqueada: boolean
  /** Explica por qué la modalidad puede o no cambiarse (title y aria-describedby). */
  ayudaModalidad: string
  onModalidad: (m: Modalidad) => void
  /** Abre el panel «Modelos IA». */
  onModelos: () => void
  inicio: number | null
  congelado: number | null
  /** R02 aplica al caso abierto (01/02): el cronómetro avisa al superar 120 s. */
  r02?: boolean
}

export default function BarraSuperior({
  vista,
  onVista,
  vistaBloqueada,
  ayudaVista = 'Hay una decisión en curso o sin confirmar.',
  instante,
  modalidad,
  modalidadBloqueada,
  ayudaModalidad,
  onModalidad,
  onModelos,
  inicio,
  congelado,
  r02 = false,
}: Props) {
  return (
    <header className="barra">
      <h1 className="barra-titulo">Torre de despacho</h1>
      <span className="rotulo-demo">Demo académica con datos ficticios</span>
      <nav className="barra-vistas" aria-label="Vistas">
        {(
          [
            ['caso', 'Caso por escenario'],
            ['turno', 'Simulación de turno'],
            ['indicadores', 'Indicadores'],
          ] as const
        ).map(([id, texto]) => (
          <button
            key={id}
            type="button"
            className={vista === id ? 'activa' : ''}
            aria-current={vista === id ? 'page' : undefined}
            disabled={vistaBloqueada && vista !== id}
            title={vistaBloqueada && vista !== id ? ayudaVista : undefined}
            onClick={() => vista !== id && onVista(id)}
          >
            {texto}
          </button>
        ))}
      </nav>
      <div className="barra-derecha">
        {vista === 'caso' && (
          <div className="indicador">
            <span className="indicador-etiqueta">Reloj del escenario</span>
            <span className="indicador-valor mono">{instante ? instanteEscenario(instante) : '—'}</span>
          </div>
        )}
        {vista !== 'indicadores' && (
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
        )}
        <button
          type="button"
          className="boton-modelos"
          title="Estado y métricas de los modelos de IA (tiempo de viaje y duración operativa)"
          onClick={onModelos}
        >
          Modelos IA
        </button>
        {vista !== 'indicadores' && <Cronometro inicio={inicio} congelado={congelado} r02={r02} />}
      </div>
    </header>
  )
}
