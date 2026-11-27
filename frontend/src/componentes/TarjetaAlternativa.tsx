import { etiquetaEstado, etiquetaPreferencia, etiquetaRol } from '../etiquetas'
import { cop, kilometros, minutos, numero, pesos, textoMargen } from '../formato'
import type { Alternativa, Asignacion, Caso } from '../tipos'
import { nombreZona, sustituirZonas, type MapaZonas } from '../zonas'
import InsigniaIA, { FormulaVisible } from './InsigniaIA'

interface Props {
  alt: Alternativa
  caso: Caso
  zonas: MapaZonas
  seleccionada: boolean
  deshabilitada: boolean
  onSeleccionar: () => void
}

function esAmbulancia(a: Asignacion) {
  return a.tipo_movil === 'TAM' || a.tipo_movil === 'TAB'
}

/** Compatibilidad del tipo de móvil con el código (solo ASISTIDA: la tarjeta no existe en MANUAL). */
function EtiquetaPreferencia({ a }: { a: Asignacion }) {
  const texto = etiquetaPreferencia(a.preferencia)
  if (!texto) return null
  return (
    <span className={`insignia preferencia pref-${(a.preferencia ?? '').toLowerCase()}`} title="Compatibilidad del tipo de móvil con el código">
      {texto}
    </span>
  )
}

/** Tarifas con las que se calculó el costo: «tarifa $1.800/km · $32.000/h». */
function Tarifa({ a }: { a: Asignacion }) {
  if (a.costo_km === null || a.costo_km === undefined || a.costo_hora === null || a.costo_hora === undefined) {
    return null
  }
  return (
    <span className="detalle tarifa">
      tarifa {pesos(a.costo_km)}/km · {pesos(a.costo_hora)}/h
    </span>
  )
}

export default function TarjetaAlternativa({
  alt,
  caso,
  zonas,
  seleccionada,
  deshabilitada,
  onSeleccionar,
}: Props) {
  const esR04 = alt.reglas.includes('R04') && alt.moviles.length === 2
  const vmd = alt.moviles.find((m) => m.tipo_movil === 'VMD')
  const amb = alt.moviles.find(esAmbulancia)
  const km = alt.moviles.reduce((s, m) => s + m.distancia_km, 0)
  const advertencias = Array.from(
    new Set([...alt.advertencias, ...alt.moviles.flatMap((m) => m.advertencias)]),
  )
  const desde = caso.medido_desde === 'la reclasificación' ? 'la reclasificación' : 'la solicitud'
  // Si el modelo IA estimó el viaje de la primera móvil, se muestra qué habría dado la fórmula.
  const decideModelo = alt.moviles[0]?.estimador_viaje === 'modelo'
  const conFormula =
    decideModelo && alt.llegada_formula_min !== undefined && alt.cumple_formula !== undefined
      ? {
          llegada: alt.llegada_formula_min,
          cumple: alt.cumple_formula,
          exceso: alt.llegada_formula_min - (alt.llegada_primera_min + alt.margen_min),
        }
      : null
  return (
    <article className={`tarjeta${seleccionada ? ' seleccionada' : ''}`}>
      <header className="tarjeta-cabecera">
        <h3>Alternativa {alt.posicion}</h3>
        <span className="insignias">
          {alt.reglas.map((r) => (
            <span key={r} className="insignia regla" title={`Regla ${r}`}>
              {r}
            </span>
          ))}
        </span>
      </header>

      {esR04 && vmd && amb ? (
        <div className="r04">
          <p className="r04-linea">
            <strong>1.º {vmd.id_movil}</strong> ({vmd.tipo_movil}, {etiquetaRol(vmd.rol)}) llega en{' '}
            <strong>{minutos(vmd.llegada_min)}</strong> <EtiquetaPreferencia a={vmd} />{' '}
            <Tarifa a={vmd} />
            {vmd.estimador_viaje === 'modelo' && (
              <>
                {' '}· viaje {minutos(vmd.viaje_min)}
                <FormulaVisible a={vmd} /> <InsigniaIA a={vmd} />
              </>
            )}
          </p>
          <p className="r04-linea">
            <strong>2.º {amb.id_movil}</strong> ({amb.tipo_movil}, {etiquetaRol(amb.rol)}) llega en{' '}
            <strong>{minutos(alt.llegada_ambulancia_min ?? amb.llegada_min)}</strong>{' '}
            <EtiquetaPreferencia a={amb} /> <Tarifa a={amb} />
            {amb.espera_min > 0 && <> · espera de {minutos(amb.espera_min)} hasta liberarse</>}
            {amb.estimador_viaje === 'modelo' && (
              <>
                {' '}· viaje {minutos(amb.viaje_min)}
                <FormulaVisible a={amb} /> <InsigniaIA a={amb} />
              </>
            )}
          </p>
          {alt.ventaja_r04_min !== null && (
            <p className="r04-linea">
              La VMD llega {minutos(alt.ventaja_r04_min)} antes que la ambulancia.
            </p>
          )}
        </div>
      ) : (
        <ul className="moviles-tarjeta">
          {alt.moviles.map((m) => (
            <li key={m.id_movil}>
              <strong>{m.id_movil}</strong> ({m.tipo_movil}) · {etiquetaRol(m.rol)}{' '}
              <EtiquetaPreferencia a={m} />
              <br />
              <span className="detalle">
                {etiquetaEstado(m.estado)} en {nombreZona(m.zona_origen, zonas)}
                {m.espera_min > 0 && <> · espera de {minutos(m.espera_min)} hasta liberarse</>}
                {' · '}viaje {minutos(m.viaje_min)}
                <FormulaVisible a={m} /> <InsigniaIA a={m} />
              </span>
              <br />
              <Tarifa a={m} />
            </li>
          ))}
        </ul>
      )}

      <dl className="cifras">
        <div>
          <dt>Llegada desde {desde}</dt>
          <dd>{minutos(alt.llegada_primera_min)}</dd>
        </div>
        <div>
          <dt>Objetivo</dt>
          <dd>{minutos(caso.objetivo_min)}</dd>
        </div>
        <div>
          <dt>Distancia</dt>
          <dd>{kilometros(km)}</dd>
        </div>
        <div>
          <dt>Costo</dt>
          <dd>{cop(alt.costo_total)}</dd>
        </div>
      </dl>
      <p className={`margen ${alt.cumple ? 'cumple' : 'excede'}`}>{textoMargen(alt)}</p>
      {conFormula && (
        <p className={`con-formula ${conFormula.cumple ? 'cumple' : 'excede'}`}>
          Con la fórmula: llegada {minutos(conFormula.llegada)} (
          {conFormula.cumple ? 'cumple' : `excede en ${numero(Math.max(conFormula.exceso, 0), 1)} min`})
        </p>
      )}

      {alt.ambulancia_pendiente && (
        <p className="nota-advertencia">Ambulancia pendiente de asignar.</p>
      )}
      {advertencias.length > 0 && (
        <ul className="advertencias" aria-label="Advertencias">
          {advertencias.map((a, i) => (
            <li key={`${i}-${a}`}>{sustituirZonas(a, zonas)}</li>
          ))}
        </ul>
      )}
      {alt.apoyo_sugerido && (
        <p className="nota-apoyo">
          Apoyo médico (D07): {alt.apoyo_sugerido.id_movil} ({alt.apoyo_sugerido.tipo_movil}) llega
          en {minutos(alt.apoyo_sugerido.llegada_min)}.
        </p>
      )}
      <p className="explicacion">
        <span className="explicacion-titulo">Explicación del motor: </span>
        {sustituirZonas(alt.explicacion, zonas)}
      </p>
      <button
        type="button"
        className={seleccionada ? 'boton-secundario activo' : 'boton-secundario'}
        aria-pressed={seleccionada}
        disabled={deshabilitada}
        onClick={onSeleccionar}
      >
        {seleccionada ? 'Elegida' : `Elegir alternativa ${alt.posicion}`}
      </button>
    </article>
  )
}
