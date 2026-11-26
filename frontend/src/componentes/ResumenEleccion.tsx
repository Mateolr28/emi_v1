import { esPlanDosMoviles, type Eleccion } from '../decision'
import { etiquetaRol } from '../etiquetas'
import { cop, kilometros, minutos } from '../formato'
import type { Caso, Modalidad } from '../tipos'

interface Props {
  caso: Caso
  eleccion: Eleccion
  modalidad: Modalidad
  /** Posición de la alternativa del motor que coincide con lo elegido, o null. */
  posSugerida: number | null
}

/** Suma de un dato por móvil; null (desconocido) si falta en alguna: nunca se cuenta como 0. */
function sumaOnull(valores: (number | undefined)[]): number | null {
  return valores.every((v) => typeof v === 'number') ? (valores as number[]).reduce((a, b) => a + b, 0) : null
}

export default function ResumenEleccion({ caso, eleccion, modalidad, posSugerida }: Props) {
  const detalle = eleccion.moviles.map((m) => ({
    ...m,
    datos: caso.elegibles.find((e) => e.id_movil === m.id_movil),
  }))
  const llegadas = detalle.map((m) => m.datos?.llegada_min)
  const primeraLlegada = sumaOnull(llegadas) === null ? null : Math.min(...(llegadas as number[]))
  const totalKm = sumaOnull(detalle.map((m) => m.datos?.distancia_km))
  const totalCosto = sumaOnull(detalle.map((m) => m.datos?.costo))

  return (
    <div className="resumen" aria-label="Resumen de lo elegido">
      <h3>Resumen de lo elegido</h3>
      {eleccion.pendiente ? (
        <p>El caso quedará pendiente, sin móvil asignada.</p>
      ) : detalle.length === 0 ? (
        <p className="detalle">Aún no ha elegido ninguna móvil.</p>
      ) : (
        <>
          <ul>
            {detalle.map((m) => (
              <li key={m.id_movil}>
                <strong>{m.id_movil}</strong> ({m.datos?.tipo_movil ?? '—'}) · {etiquetaRol(m.rol)} ·
                llegada {minutos(m.datos?.llegada_min)}
              </li>
            ))}
          </ul>
          <p>
            Primera llegada {minutos(primeraLlegada)} · {kilometros(totalKm)} · {cop(totalCosto)}
          </p>
          {modalidad === 'ASISTIDA' && (
            <p className="detalle">
              {posSugerida !== null
                ? `Corresponde a la alternativa ${posSugerida} del motor.`
                : 'Es una móvil distinta de las sugeridas: explique el motivo.'}
            </p>
          )}
          {detalle.length === 1 && esPlanDosMoviles(caso) && detalle[0].datos?.tipo_movil === 'VMD' && (
            <p className="nota-advertencia">
              VMD sola: la ambulancia quedaría sin asignar por la persona.
            </p>
          )}
        </>
      )}
    </div>
  )
}
