import { minutos } from '../formato'

interface Props {
  /** Asignación o elegible: solo se muestra si el viaje lo estimó el modelo IA. */
  a: { estimador_viaje?: string; viaje_formula_min?: number | null }
}

/** Fórmula visible y pequeña junto al viaje estimado por el modelo (M8); nada si lo dio la fórmula. */
export function FormulaVisible({ a }: Props) {
  if (a.estimador_viaje !== 'modelo' || a.viaje_formula_min === null || a.viaje_formula_min === undefined) {
    return null
  }
  return <small className="formula-chica"> (fórmula {minutos(a.viaje_formula_min)})</small>
}

/** Insignia «IA» junto al viaje cuando lo estimó el modelo (la fórmula queda en el tooltip). */
export default function InsigniaIA({ a }: Props) {
  if (a.estimador_viaje !== 'modelo') return null
  const formula = a.viaje_formula_min
  const texto = `Viaje estimado por modelo IA; fórmula: ${
    formula === null || formula === undefined ? 'no disponible' : minutos(formula)
  }`
  return (
    <span className="insignia ia" title={texto}>
      IA<span className="solo-lectores"> {texto}</span>
    </span>
  )
}
