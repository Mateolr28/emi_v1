import { instanteEscenario } from '../formato'
import type { EstadoTurno } from '../tipos'

interface Props {
  estado: EstadoTurno
  reproduciendo: boolean
  llamadaAbierta: boolean
  avanzando: boolean
  /** Envío de una decisión en curso o sin confirmar: no se puede terminar el turno. */
  ocupado: boolean
  onAvanzar: (minutos: number) => void
  onReproducir: () => void
  onTerminar: () => void
}

const PASOS = [1, 5, 15]

export default function BarraTurno({
  estado,
  reproduciendo,
  llamadaAbierta,
  avanzando,
  ocupado,
  onAvanzar,
  onReproducir,
  onTerminar,
}: Props) {
  const { reloj } = estado
  const sinAvance = estado.terminado || llamadaAbierta || avanzando
  return (
    <section className="barra-turno" aria-label="Reloj y controles del turno">
      <div className="barra-turno-reloj">
        <span className="etiqueta-pequena">Reloj del turno</span>
        <span className="barra-turno-valor mono" aria-live="off">
          {instanteEscenario(reloj.instante)}
        </span>
        <span className="detalle mono" aria-live="off">
          minuto {Math.floor(reloj.minuto)} de {reloj.limite_min}
        </span>
      </div>
      <div className="barra-turno-controles" role="group" aria-label="Avance del reloj">
        {PASOS.map((p) => (
          <button
            key={p}
            type="button"
            className="boton-secundario"
            disabled={sinAvance}
            onClick={() => onAvanzar(p)}
          >
            +{p} min
          </button>
        ))}
        <button
          type="button"
          className="boton-secundario"
          disabled={estado.terminado || llamadaAbierta}
          onClick={onReproducir}
        >
          {reproduciendo ? 'Pausar' : 'Reproducir'}
        </button>
        <button type="button" className="boton-primario" disabled={ocupado} onClick={onTerminar}>
          {estado.terminado ? 'Nuevo turno' : 'Terminar turno'}
        </button>
      </div>
      <div className="barra-turno-avisos">
        {llamadaAbierta && <p className="aviso-info">El reloj está detenido mientras decide.</p>}
        {reloj.prorroga && !estado.terminado && (
          <p className="aviso-info">
            Prórroga: se cumplieron los {reloj.duracion_min} min con llamadas pendientes; el turno
            puede seguir hasta el minuto {reloj.limite_min}.
          </p>
        )}
        {estado.terminado && (
          <p className="aviso-info">
            El turno terminó en el minuto {Math.floor(reloj.minuto)}. Las métricas son las finales.
          </p>
        )}
        <ul className="rotulos-turno">
          <li>{estado.aviso}</li>
          {estado.rotulos.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      </div>
    </section>
  )
}
