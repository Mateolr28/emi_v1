import { numero } from '../formato'
import type { LlamadaCola } from '../tipos'
import { lugarSolicitud } from '../zonas'
import { InsigniaCodigo } from './Cola'

/** Por qué no se puede abrir otra llamada (null = se puede). */
export type BloqueoCola = 'abierta' | 'decision' | 'avanzando' | 'terminado' | null

const MENSAJES_BLOQUEO: Record<Exclude<BloqueoCola, null | 'avanzando'>, string> = {
  abierta: 'Una llamada a la vez: cierre o decida la llamada abierta para abrir otra.',
  decision: 'Hay una decisión en curso: la cola se habilita al terminar.',
  terminado: 'El turno terminó: no se abren más llamadas.',
}

interface Props {
  cola: LlamadaCola[]
  abierta: string | null
  /** Una llamada abierta, un envío sin confirmar, un avance en vuelo o el turno terminado. */
  bloqueo: BloqueoCola
  onAbrir: (l: LlamadaCola) => void
}

export default function ColaTurno({ cola, abierta, bloqueo, onAbrir }: Props) {
  // Durante un avance (tick de la reproducción) el botón NO se deshabilita: así el foco no salta al
  // body en cada tick. Se marca con aria-disabled y el clic lo gestiona la vista (intención diferida).
  const avanzando = bloqueo === 'avanzando'
  const deshabilitada = bloqueo !== null && !avanzando
  return (
    <aside className="cola" aria-label="Cola de llamadas del turno">
      <h2>Cola de llamadas ({cola.length})</h2>
      <p className="subtitulo">
        Ordenadas por gravedad (R01): código 01, 02, 07, 03, 06 y luego minuto de llegada.
      </p>
      {/* Durante un avance (cada tick de la reproducción) los botones solo se marcan aria-disabled:
          un mensaje intermitente movería la lista. */}
      {bloqueo !== null && bloqueo !== 'avanzando' && (
        <p className="aviso-info">{MENSAJES_BLOQUEO[bloqueo]}</p>
      )}
      {cola.length === 0 && <p className="estado-carga">No hay llamadas pendientes en la cola.</p>}
      <ul className="lista-cola">
        {cola.map((l) => (
          <li key={l.id_llamada}>
            <button
              type="button"
              className={`item-cola${abierta === l.id_llamada ? ' activo' : ''}`}
              onClick={() => onAbrir(l)}
              disabled={deshabilitada}
              aria-disabled={avanzando ? true : undefined}
              aria-current={abierta === l.id_llamada ? 'true' : undefined}
            >
              <span className="item-cola-cabecera">
                <InsigniaCodigo codigo={l.codigo} />
                <span className="item-cola-id">{l.id_llamada}</span>
                <span
                  className={`item-cola-minuto${l.excede_objetivo ? ' excede' : ''}`}
                  title={`Objetivo: ${numero(l.objetivo_min, 0)} min`}
                >
                  espera {numero(l.espera_min, 1)} min
                </span>
              </span>
              <span className="item-cola-motivo">{l.motivo_consulta}</span>
              <span className="item-cola-detalle">{l.discriminador}</span>
              <span className="item-cola-detalle">{lugarSolicitud(l)}</span>
              <span className="marcas-cola">
                {l.excede_objetivo && (
                  <span className="marca-excede">
                    Excede el objetivo de {numero(l.objetivo_min, 0)} min
                  </span>
                )}
                {l.excede_meta_r02 === true && (
                  <span className="marca-r02">
                    R02: más de {numero(l.meta_r02_min ?? 2, 0)} min sin asignar
                  </span>
                )}
                {l.reasignada && <span className="marca-r06">Reasignada (R06)</span>}
                {l.motivo_pendiente && (
                  <span className="marca-pendiente">Pendiente: {l.motivo_pendiente}</span>
                )}
                {l.observacion && <span className="marca-pendiente">{l.observacion}</span>}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </aside>
  )
}
