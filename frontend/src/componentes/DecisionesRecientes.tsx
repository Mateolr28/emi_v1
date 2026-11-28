import { numero } from '../formato'
import type { DecisionFeed } from '../tipos'
import { ROTULO_DESPACHADOR_SIMULADO } from '../turnoLogica'
import { InsigniaCodigo } from './Cola'

interface Props {
  decisiones: DecisionFeed[]
  /** El despachador simulado está activo: se muestra el rótulo y el estado vacío de ese modo. */
  automatico: boolean
  /** Minuto del reloj en que el despachador simulado queda libre (null con la persona). */
  libreEn: number | null
  minutoActual: number
}

function textoMoviles(d: DecisionFeed): string {
  if (d.pendiente) return `Pendiente: ${d.motivo ?? 'sin móvil'}`
  return d.moviles.map((m) => `${m.id_movil} (${m.tipo_movil})`).join(' + ')
}

function cumplimiento(d: DecisionFeed): { texto: string; clase: string } {
  if (d.pendiente) return { texto: 'Pendiente', clase: 'neutro' }
  if (d.cumple === true) return { texto: 'Cumple', clase: 'cumple' }
  if (d.cumple === false) return { texto: 'Excede', clase: 'excede' }
  return { texto: 'No medible', clase: 'neutro' }
}

/**
 * «Últimas decisiones» de la simulación (la más reciente arriba), como una torre de control. Cada
 * entrada nueva se monta con una animación suave (clave = id_decision). Las decisiones del
 * despachador simulado se marcan como tales: no son decisiones humanas.
 */
export default function DecisionesRecientes({ decisiones, automatico, libreEn, minutoActual }: Props) {
  return (
    <aside className="derecha decisiones-recientes" aria-label="Últimas decisiones">
      <h2>Últimas decisiones</h2>
      {automatico && <p className="aviso-info rotulo-despachador">{ROTULO_DESPACHADOR_SIMULADO}</p>}
      {automatico && libreEn !== null && (
        <p className="detalle">
          {libreEn > minutoActual + 1e-9
            ? `Despachador simulado ocupado hasta el minuto ${numero(libreEn, 1)}.`
            : 'Despachador simulado libre.'}
        </p>
      )}
      {automatico && (
        <p className="detalle">
          Para decidir usted una llamada, pause y ábrala en la cola: el despachador simulado no la
          toca mientras esté abierta.
        </p>
      )}
      {decisiones.length === 0 ? (
        <p className="estado-carga">
          {automatico
            ? 'Aún no hay decisiones: pulse «Reproducir» y el despachador simulado empezará a decidir.'
            : 'Aún no hay decisiones en este turno.'}
        </p>
      ) : (
        <ol className="lista-decisiones" aria-label="Decisiones, de la más reciente a la más antigua">
          {decisiones.map((d) => {
            const c = cumplimiento(d)
            return (
              <li key={d.id_decision} className="decision-reciente">
                <span className="decision-cabecera">
                  <span className="mono">min {numero(d.minuto, 1)}</span>
                  <span className="item-cola-id">{d.id_llamada}</span>
                  <InsigniaCodigo codigo={d.codigo} />
                  <span className={`marca-origen${d.automatica ? ' simulado' : ''}`}>
                    {d.automatica ? 'Simulado' : 'Persona'}
                  </span>
                </span>
                <span className="decision-moviles">{textoMoviles(d)}</span>
                <span className="decision-detalle">
                  {!d.pendiente && d.llegada_min !== null && (
                    <span>llega en {numero(d.llegada_min, 1)} min</span>
                  )}
                  {d.tipo_plan === 'R04' && <span>plan R04</span>}
                  <span className={`marca-cumple ${c.clase}`}>{c.texto}</span>
                </span>
              </li>
            )
          })}
        </ol>
      )}
    </aside>
  )
}
