import { cop, kilometros, minutos, numero } from '../formato'
import { CODIGOS_COLA, textoCumplimiento } from '../turnoLogica'
import type { MetricasTurno as Metricas } from '../tipos'
import { InsigniaCodigo } from './Cola'

const entero = (n: number) => numero(n, 0)
const pct = (x: number) => numero(x, 1)

function Dato({ etiqueta, valor, alerta }: { etiqueta: string; valor: string; alerta?: boolean }) {
  return (
    <div className={`metrica${alerta ? ' alerta' : ''}`}>
      <dt>{etiqueta}</dt>
      <dd className="mono">{valor}</dd>
    </div>
  )
}

export default function MetricasTurno({ metricas }: { metricas: Metricas }) {
  const hayDesvios = metricas.km_comprometidos - metricas.km_efectivos > 0.0005
  return (
    <section className="metricas-turno" aria-label="Métricas del turno">
      <dl className="metricas-resumen">
        <Dato etiqueta="Llegadas" valor={entero(metricas.llamadas_llegadas)} />
        <Dato
          etiqueta={`Resueltas (${metricas.rotulo_resueltas_telefono})`}
          valor={entero(metricas.resueltas_telefono)}
        />
        <Dato etiqueta="Despachadas" valor={entero(metricas.despachadas)} />
        <Dato etiqueta="Pendientes" valor={entero(metricas.pendientes)} />
        <Dato
          etiqueta="Pendientes que exceden objetivo"
          valor={entero(metricas.pendientes_exceden_objetivo)}
          alerta={metricas.pendientes_exceden_objetivo > 0}
        />
        <Dato etiqueta="Km efectivos" valor={kilometros(metricas.km_efectivos)} />
        <Dato etiqueta="Costo efectivo" valor={cop(metricas.costo_efectivo)} />
        {hayDesvios && (
          <Dato
            etiqueta="Km comprometidos (sin descontar desvíos R06)"
            valor={kilometros(metricas.km_comprometidos)}
          />
        )}
      </dl>

      <div className="metricas-ocupacion">
        <h3>Ocupación (ocupadas de activas)</h3>
        <ul>
          {Object.entries(metricas.ocupacion).map(([tipo, o]) => (
            <li key={tipo}>
              <span className="mono">{tipo}</span>
              <progress
                max={Math.max(o.activas, 1)}
                value={o.ocupadas}
                aria-label={`Ocupación ${tipo}: ${o.ocupadas} de ${o.activas}`}
              />
              <span className="mono">
                {o.ocupadas}/{o.activas}
              </span>
            </li>
          ))}
        </ul>
      </div>

      <div className="metricas-tabla">
        <div className="tabla-scroll metricas-codigos">
          <table>
            <caption className="solo-lectores">Cumplimiento y espera por código</caption>
            <thead>
              <tr>
                <th scope="col">Código</th>
                <th scope="col" className="num">Llegadas</th>
                <th scope="col" className="num">Desp.</th>
                <th scope="col" className="num">Pend.</th>
                <th scope="col" className="num">Cumplen objetivo (n/den)</th>
                <th scope="col" className="num">Espera media a asignación (desp.)</th>
                <th scope="col" className="num">Espera actual media (pend.)</th>
                <th scope="col" className="num">R02 ≤2 min (n/den)</th>
              </tr>
            </thead>
            <tbody>
              {CODIGOS_COLA.map((c) => {
                const m = metricas.por_codigo[c]
                if (!m) return null
                return (
                  <tr key={c}>
                    <th scope="row">
                      <InsigniaCodigo codigo={c} />
                    </th>
                    <td className="num">{m.llegadas}</td>
                    <td className="num">{m.despachadas}</td>
                    <td className="num">{m.pendientes}</td>
                    <td className="num">
                      {textoCumplimiento(m.cumplen_objetivo, m.denominador_objetivo, m.pct_cumple, pct)}
                    </td>
                    <td className="num">{minutos(m.espera_asignacion_media_min)}</td>
                    <td className="num">{minutos(m.espera_actual_media_min)}</td>
                    <td className="num">
                      {m.denominador_r02 !== undefined
                        ? `${m.cumplen_r02 ?? 0}/${m.denominador_r02}`
                        : '—'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <ul className="notas-metricas">
          <li>
            Cumplimiento: el denominador son las despachadas medidas más las pendientes que ya
            exceden el objetivo (cuentan como incumplidas).
          </li>
          <li>
            Espera media a asignación: solo despachadas, hasta que se asignó la móvil. Espera
            actual media: solo pendientes, hasta ahora.
          </li>
          <li>{metricas.rotulo_r02}.</li>
        </ul>
      </div>
    </section>
  )
}
