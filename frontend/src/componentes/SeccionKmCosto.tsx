// Sección 4 de «Indicadores»: km y costo de ida por decisión. Cada decisión cuenta una vez con el total de
// todas sus móviles (km_total y costo_total son de la decisión completa; nunca se suman por móvil).
import { useMemo } from 'react'
import { cop, decimal, kilometros, miles, numero, plural } from '../formato'
import { kmCostoPorClase } from '../indicadores'
import { unica } from '../paleta'
import type { Decision } from '../tipos'
import BarrasH, { type FilaBarras } from '../graficas/BarrasH'
import { altBarras } from '../graficas/derivados'
import Tarjeta from '../graficas/Tarjeta'
import { Cifra } from './IndicadoresComunes'

export default function SeccionKmCosto({ decisiones }: { decisiones: Decision[] }) {
  const { filas, total } = useMemo(() => kmCostoPorClase(decisiones), [decisiones])
  const km: FilaBarras[] = filas.map((f) => ({
    id: f.codigo,
    etiqueta: `Clase ${f.codigo}`,
    detalle: `n = ${numero(f.n, 0)} con móvil`,
    barras: [
      {
        serie: unica('Km de ida por decisión (media)'),
        valor: f.kmMedio,
        texto: f.n === 0 ? 'sin decisiones con móvil' : kilometros(f.kmMedio),
      },
    ],
  }))
  const costo: FilaBarras[] = filas.map((f) => ({
    id: f.codigo,
    etiqueta: `Clase ${f.codigo}`,
    detalle: `n = ${numero(f.n, 0)} con móvil`,
    barras: [
      {
        serie: unica('Costo de ida por decisión (media)'),
        valor: f.costoMedio,
        texto: f.n === 0 ? 'sin decisiones con móvil' : cop(f.costoMedio),
      },
    ],
  }))
  const tablaKm = {
    caption: 'Km de ida por decisión, por clase',
    columnas: ['Clase', 'Decisiones con móvil', 'Km de ida por decisión (media)', 'Km de la clase (suma)'],
    filas: filas.map((f) => [
      f.codigo,
      numero(f.n, 0),
      f.n === 0 ? 'sin decisiones con móvil' : kilometros(f.kmMedio),
      kilometros(f.kmTotal),
    ]),
  }
  const tablaCosto = {
    caption: 'Costo de ida por decisión, por clase',
    columnas: ['Clase', 'Decisiones con móvil', 'Costo de ida por decisión (media)', 'Costo de la clase (suma)'],
    filas: filas.map((f) => [
      f.codigo,
      numero(f.n, 0),
      f.n === 0 ? 'sin decisiones con móvil' : cop(f.costoMedio),
      cop(f.costoTotal),
    ]),
  }
  return (
    <section className="seccion-ind" aria-labelledby="sec-kmcosto">
      <h2 id="sec-kmcosto">4. Km y costo de ida por decisión</h2>
      <p className="seccion-intro">
        Cada decisión cuenta una vez, con el total de todas sus móviles (un plan R04 de dos móviles suma las dos rutas
        en esa única decisión). Las pendientes no tienen ruta y no entran.
      </p>
      <div className="cifras-ind">
        <Cifra
          etiqueta="Km de ida de todas las decisiones"
          valor={kilometros(total.kmTotal)}
          nota={`Suma de ${plural(total.n, 'decisión', 'decisiones')} con móvil`}
        />
        <Cifra
          etiqueta="Costo de ida de todas las decisiones"
          valor={cop(total.costoTotal)}
          nota={`Suma de ${plural(total.n, 'decisión', 'decisiones')} con móvil`}
        />
      </div>
      <div className="rejilla-graficas">
        <Tarjeta
          id="g-km"
          titulo="Km de ida por decisión, por clase"
          lectura="Distancia media que recorren las móviles elegidas hasta el punto de la solicitud."
          denominador="Media = suma de km_total de las decisiones de la clase ÷ n decisiones con móvil."
          tabla={tablaKm}
          alt={altBarras('Km de ida por decisión, por clase', km)}
        >
          <BarrasH filas={km} formatoEje={(n) => `${decimal(n)} km`} />
        </Tarjeta>
        <Tarjeta
          id="g-costo"
          titulo="Costo de ida por decisión, por clase"
          lectura="Costo medio estimado (ficticio) de las móviles elegidas, en pesos colombianos."
          denominador="Media = suma de costo_total de las decisiones de la clase ÷ n decisiones con móvil. Eje en miles de COP."
          tabla={tablaCosto}
          alt={altBarras('Costo de ida por decisión, por clase', costo)}
        >
          <BarrasH filas={costo} formatoEje={miles} />
        </Tarjeta>
      </div>
    </section>
  )
}
