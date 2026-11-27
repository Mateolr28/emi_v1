// Sección 7 de «Indicadores»: modelos IA (MAE por código, modelo frente a fórmula o mediana).
// La IA solo estima tiempo de viaje y duración operativa; nunca clasifica ni decide.
import { decimal, minutos, numero } from '../formato'
import { CODIGOS } from '../indicadores'
import { ENTIDADES } from '../paleta'
import type { EstadoModelos, ModeloIA } from '../tipos'
import BarrasH, { type FilaBarras } from '../graficas/BarrasH'
import { altBarras, tablaBarras } from '../graficas/derivados'
import Tarjeta from '../graficas/Tarjeta'
import type { EstadoCarga } from './Cola'
import { AvisoRecarga, Estado } from './IndicadoresComunes'

const baseDe = (nombre: string) => ({ ...ENTIDADES.FORMULA, nombre })

function GraficaModelo({
  id,
  titulo,
  modelo,
  baseNombre,
  usa,
}: {
  id: string
  titulo: string
  modelo: ModeloIA
  baseNombre: string
  usa: (codigo: string) => string
}) {
  const filas: FilaBarras[] = CODIGOS.filter((c) => modelo.por_codigo[c]).map((c) => {
    const g = modelo.por_codigo[c]
    const base = g.mae_formula ?? g.mae_referencia ?? null
    return {
      id: c,
      etiqueta: `Código ${c}`,
      detalle: `${usa(c)} · n = ${numero(g.n, 0)}`,
      barras: [
        { serie: baseDe(baseNombre), valor: base, texto: minutos(base) },
        { serie: ENTIDADES.MODELO, valor: g.mae_modelo ?? null, texto: minutos(g.mae_modelo ?? null) },
      ],
    }
  })
  return (
    <Tarjeta
      id={id}
      titulo={titulo}
      lectura="MAE = error medio absoluto, en minutos, en la validación temporal; una barra más corta es un error menor."
      denominador="n = participaciones de validación del código. «Modelo IA» es el modelo puro; el sistema solo lo usa donde mejora a la referencia."
      leyenda={[
        { nombre: baseNombre, color: ENTIDADES.FORMULA.color },
        { nombre: ENTIDADES.MODELO.nombre, color: ENTIDADES.MODELO.color },
      ]}
      tabla={tablaBarras(titulo, 'Código', filas)}
      alt={altBarras(titulo, filas)}
    >
      <BarrasH filas={filas} formatoEje={(n) => `${decimal(n)} min`} />
    </Tarjeta>
  )
}

export function SeccionModelos({ modelos }: { modelos: EstadoCarga<EstadoModelos> }) {
  const m = modelos.datos
  const ia = new Set(m?.viaje_segmentos_ia ?? [])
  return (
    <section className="seccion-ind" aria-labelledby="sec-modelos">
      <h2 id="sec-modelos">7. Modelos IA</h2>
      <p className="rotulo-demo-claro" role="note">
        {m?.rotulo ?? 'Entrenado con datos ficticios; métricas de validación temporal; no son resultados productivos'}
        . Demo académica con datos ficticios.
      </p>
      <Estado estado={modelos} nombre="los modelos" />
      <AvisoRecarga estado={modelos} nombre="los modelos" />
      {m && (
        <>
          <p className="seccion-intro">
            La IA solo estima dos cantidades (tiempo de viaje y duración operativa); nunca clasifica ni decide.{' '}
            {m.viaje.activo
              ? `El viaje usa IA en los códigos ${[...ia].join(', ') || '—'} y la fórmula en ${(m.viaje_segmentos_formula ?? []).join(', ') || '—'}.`
              : `El viaje usa la fórmula (modelo inactivo${m.viaje.motivo ? `: ${m.viaje.motivo}` : ''}).`}{' '}
            {m.duracion.activo
              ? 'La duración operativa usa el modelo.'
              : `La duración operativa usa la mediana histórica${m.duracion.motivo ? ` (modelo inactivo: ${m.duracion.motivo})` : ''}.`}
          </p>
          <div className="rejilla-graficas">
            <GraficaModelo
              id="g-modelo-viaje"
              titulo="MAE del tiempo de viaje por código: modelo frente a fórmula"
              modelo={m.viaje}
              baseNombre="Fórmula valle × factor"
              usa={(c) => (ia.has(c) ? 'usa IA' : 'usa fórmula')}
            />
            <GraficaModelo
              id="g-modelo-duracion"
              titulo="MAE de la duración operativa por código: modelo frente a mediana"
              modelo={m.duracion}
              baseNombre="Mediana histórica"
              usa={() => (m.duracion.activo ? 'usa IA' : 'usa mediana')}
            />
          </div>
        </>
      )}
    </section>
  )
}
