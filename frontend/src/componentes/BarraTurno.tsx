import { instanteEscenario } from '../formato'
import type { EstadoTurno } from '../tipos'
import { ROTULO_DESPACHADOR_SIMULADO, VELOCIDADES, esAutomatico } from '../turnoLogica'

interface Props {
  estado: EstadoTurno
  reproduciendo: boolean
  llamadaAbierta: boolean
  avanzando: boolean
  /** Envío de una decisión en curso o sin confirmar: no se puede terminar el turno. */
  ocupado: boolean
  onAvanzar: (minutos: number) => void
  onReproducir: () => void
  /** Minutos simulados por tick de la reproducción. */
  velocidad: number
  onVelocidad: (minutos: number) => void
  /** Cambia en caliente quién decide (despachador simulado o persona). */
  onCambiarDespachador: (automatico: boolean) => void
  onTerminar: () => void
}

const PASOS = [1, 5, 15]

/** Qué significa cada velocidad: minutos simulados por cada tick de 2 segundos reales. */
const textoVelocidad = (v: number) =>
  `${v} ${v === 1 ? 'minuto simulado' : 'minutos simulados'} cada 2 segundos`

export default function BarraTurno({
  estado,
  reproduciendo,
  llamadaAbierta,
  avanzando,
  ocupado,
  onAvanzar,
  onReproducir,
  velocidad,
  onVelocidad,
  onCambiarDespachador,
  onTerminar,
}: Props) {
  const { reloj } = estado
  const sinAvance = estado.terminado || llamadaAbierta || avanzando
  const automatico = esAutomatico(estado)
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
        <div className="grupo-botones" role="group" aria-label="Velocidad de reproducción">
          <span className="etiqueta-pequena">Velocidad</span>
          {VELOCIDADES.map((v) => (
            <button
              key={v}
              type="button"
              className="boton-secundario"
              aria-pressed={velocidad === v}
              title={textoVelocidad(v)}
              aria-label={textoVelocidad(v)}
              onClick={() => onVelocidad(v)}
            >
              {v}×
            </button>
          ))}
        </div>
        <div className="grupo-botones" role="group" aria-label="Quién decide">
          <span className="etiqueta-pequena">Despachador</span>
          <button
            type="button"
            className="boton-secundario"
            aria-pressed={automatico}
            aria-label="Despachador automático (simulado)"
            disabled={estado.terminado || llamadaAbierta || avanzando}
            onClick={() => onCambiarDespachador(true)}
          >
            Automático
          </button>
          <button
            type="button"
            className="boton-secundario"
            aria-pressed={!automatico}
            aria-label="Despachador: persona"
            disabled={estado.terminado || llamadaAbierta || avanzando}
            onClick={() => onCambiarDespachador(false)}
          >
            Persona
          </button>
        </div>
        <button type="button" className="boton-primario" disabled={ocupado} onClick={onTerminar}>
          {estado.terminado ? 'Nuevo turno' : 'Terminar turno'}
        </button>
      </div>
      <div className="barra-turno-avisos">
        {automatico && (
          <p className="aviso-info rotulo-despachador">{ROTULO_DESPACHADOR_SIMULADO}</p>
        )}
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
          {estado.rotulos
            .filter((r) => r !== ROTULO_DESPACHADOR_SIMULADO)
            .map((r) => (
              <li key={r}>{r}</li>
            ))}
        </ul>
      </div>
    </section>
  )
}
