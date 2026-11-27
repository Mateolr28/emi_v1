import { etiquetaRol } from '../etiquetas'
import { cop, kilometros, minutos, textoDiferencia } from '../formato'
import type { EvaluacionReferencia, Revision } from '../tipos'
import InsigniaIA from './InsigniaIA'

/** Cómo se evaluó la referencia: con el viaje del modelo IA o con la fórmula (según el servidor). */
function TextoEvaluacion({ e, hoja }: { e: EvaluacionReferencia; hoja?: number }) {
  const porModelo = e.estimador_viaje === 'modelo'
  return (
    <p className="detalle">
      {porModelo ? (
        <>
          Evaluada con el motor: viaje por modelo IA {minutos(e.viaje_min)} (fórmula{' '}
          {minutos(e.viaje_formula_min)}) <InsigniaIA a={e} />
        </>
      ) : (
        <>Evaluada con el motor: viaje con la fórmula {minutos(e.viaje_min)}</>
      )}
      {' · '}llegada {minutos(e.llegada_min)}
      {hoja !== undefined && <> (hoja histórica: {minutos(hoja)})</>}
    </p>
  )
}

const si = (v: boolean | null | undefined) => (v === null || v === undefined ? '—' : v ? 'Sí' : 'No')

export default function RevisionVista({ revision }: { revision: Revision }) {
  const c = revision.comparacion
  const ref = revision.evaluacion_referencia
  return (
    <section className="revision" aria-label="Revisión de la decisión">
      <h3>Revisión: decisión de referencia</h3>
      <ul className="referencia">
        {revision.referencia.map((r) => (
          <li key={`${r.orden}-${r.id_movil}`}>
            <strong>{r.id_movil}</strong> ({r.tipo_movil}) · {etiquetaRol(r.rol)}
            {r.evaluacion && <TextoEvaluacion e={r.evaluacion} hoja={r.tiempo_hoja_min} />}
            {r.nota_evaluacion && (
              <p className="nota-advertencia">Nota sobre la evaluación: {r.nota_evaluacion}</p>
            )}
            <p>
              <span className="explicacion-titulo">Justificación: </span>
              {r.justificacion || '—'}
            </p>
            <p>
              <span className="explicacion-titulo">Comentario del coordinador: </span>
              {r.comentario_coordinador || '—'}
            </p>
          </li>
        ))}
        {revision.referencia.length === 0 && <li>No hay decisión de referencia para este punto.</li>}
      </ul>
      <table>
        <caption>Comparación con su decisión</caption>
        <thead>
          <tr>
            <th />
            <th className="num">Su decisión</th>
            <th className="num">Referencia</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Llegada</th>
            <td className="num">{minutos(c.llegada_elegida_min)}</td>
            <td className="num">{minutos(c.llegada_referencia_min ?? ref?.llegada_min)}</td>
          </tr>
          <tr>
            <th scope="row">Diferencia de llegada</th>
            <td className="num" colSpan={2}>
              {textoDiferencia(c.diferencia_llegada_min)}
            </td>
          </tr>
          <tr>
            <th scope="row">Cumple el objetivo</th>
            <td className="num">{si(c.cumple_elegida)}</td>
            <td className="num">{si(c.cumple_referencia)}</td>
          </tr>
          <tr>
            <th scope="row">Distancia</th>
            <td className="num">{kilometros(c.km_elegido)}</td>
            <td className="num">{kilometros(c.km_referencia)}</td>
          </tr>
          <tr>
            <th scope="row">Costo</th>
            <td className="num">{cop(c.costo_elegido)}</td>
            <td className="num">{cop(c.costo_referencia)}</td>
          </tr>
          <tr>
            <th scope="row">¿Misma móvil?</th>
            <td className="num" colSpan={2}>
              {c.misma_movil ? 'Sí' : 'No'}
              {!c.misma_movil && c.mismo_plan ? ' (mismo plan)' : ''}
            </td>
          </tr>
        </tbody>
      </table>
      <p className="detalle">
        La referencia se evalúa con el mismo motor sobre el estado de este punto (el estado del
        escenario se reconstruye siempre con la fórmula).
      </p>
      <p className="detalle">La hoja histórica se calculó con la fórmula valle × factor.</p>
    </section>
  )
}
