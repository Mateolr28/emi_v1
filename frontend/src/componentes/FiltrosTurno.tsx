import {
  CODIGOS_COLA,
  GRUPOS_ESTADO,
  TIPOS_MOVIL,
  alternar,
  type Filtros,
} from '../turnoLogica'

interface Props {
  filtros: Filtros
  onCambiar: (f: Filtros) => void
  /** Cuántas móviles y llamadas se ven con los filtros actuales (sin aria-live: la vista anuncia
   *  el resultado solo cuando la persona cambia un filtro). */
  visibles: { moviles: number; flota: number; llamadas: number; cola: number }
}

export default function FiltrosTurno({ filtros, onCambiar, visibles }: Props) {
  return (
    <section className="filtros-turno" aria-label="Filtros del mapa y de la flota">
      <fieldset>
        <legend>Tipo de móvil</legend>
        {TIPOS_MOVIL.map((t) => (
          <label key={t} className="filtro">
            <input
              type="checkbox"
              checked={filtros.tipos.has(t)}
              onChange={() => onCambiar({ ...filtros, tipos: alternar(filtros.tipos, t) })}
            />
            {t}
          </label>
        ))}
      </fieldset>
      <fieldset>
        <legend>Estado de la móvil</legend>
        {GRUPOS_ESTADO.map((g) => (
          <label key={g.id} className="filtro">
            <input
              type="checkbox"
              checked={filtros.grupos.has(g.id)}
              onChange={() => onCambiar({ ...filtros, grupos: alternar(filtros.grupos, g.id) })}
            />
            {g.etiqueta}
          </label>
        ))}
      </fieldset>
      <fieldset>
        <legend>Código de la cola (puntos del mapa)</legend>
        {CODIGOS_COLA.map((c) => (
          <label key={c} className="filtro">
            <input
              type="checkbox"
              checked={filtros.codigos.has(c)}
              onChange={() => onCambiar({ ...filtros, codigos: alternar(filtros.codigos, c) })}
            />
            {c}
          </label>
        ))}
      </fieldset>
      <p className="detalle">
        Se muestran {visibles.moviles} de {visibles.flota} móviles y {visibles.llamadas} de{' '}
        {visibles.cola} llamadas en el mapa.
      </p>
    </section>
  )
}
