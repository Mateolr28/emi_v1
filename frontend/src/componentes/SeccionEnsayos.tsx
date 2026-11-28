// Sección 1 de «Indicadores»: ensayos (decisiones registradas y tiempo de decisión por modalidad).
// Recibe las decisiones YA filtradas. Demo académica con datos ficticios.
import { useMemo } from 'react'
import { decimal, fraccion, numero, plural, porcentaje, segundos } from '../formato'
import { MODALIDADES, resumenEnsayos, resumenR02 } from '../indicadores'
import { ENTIDADES } from '../paleta'
import type { Decision } from '../tipos'
import BarrasH, { type FilaBarras } from '../graficas/BarrasH'
import { altBarras, tablaBarras } from '../graficas/derivados'
import Tarjeta from '../graficas/Tarjeta'
import { Cifra } from './IndicadoresComunes'

const LEYENDA_MODALIDAD = MODALIDADES.map((m) => ({ nombre: m, color: ENTIDADES[m].color }))
const ejeSegundos = (n: number) => `${decimal(n)} s`

interface Props {
  decisiones: Decision[]
  /** El filtro de modalidad deja fuera las decisiones del despachador simulado. */
  soloHumanas?: boolean
}

export default function SeccionEnsayos({ decisiones, soloHumanas = false }: Props) {
  const r = useMemo(() => resumenEnsayos(decisiones), [decisiones])
  const r02 = useMemo(() => resumenR02(decisiones), [decisiones])
  const mediana: FilaBarras[] = r.porModalidad.map((m) => ({
    id: m.modalidad,
    etiqueta: m.modalidad,
    detalle: `n = ${numero(m.n, 0)}`,
    barras: [
      {
        serie: ENTIDADES[m.modalidad],
        valor: m.medianaSeg,
        texto: m.n === 0 ? 'sin decisiones' : segundos(m.medianaSeg),
      },
    ],
  }))
  const porEscenario: FilaBarras[] = r.porEscenario.map((e) => ({
    id: e.escenario,
    etiqueta: e.escenario,
    detalle: `n = ${numero(e.porModalidad.ASISTIDA.n, 0)} + ${numero(e.porModalidad.MANUAL.n, 0)}`,
    barras: MODALIDADES.map((m) => ({
      serie: ENTIDADES[m],
      valor: e.porModalidad[m].medianaSeg,
      texto: e.porModalidad[m].n === 0 ? 'sin decisiones' : segundos(e.porModalidad[m].medianaSeg),
    })),
  }))
  return (
    <section className="seccion-ind" aria-labelledby="sec-ensayos">
      <h2 id="sec-ensayos">1. Ensayos</h2>
      <p className="seccion-intro">
        Cuántas decisiones se registraron y cuánto tardó la persona en decidir, según la modalidad.
      </p>
      <p className="detalle" role="note">
        Las decisiones AUTOMATICA son del despachador simulado del turno (elige la recomendación n.º 1;
        no es una decisión humana): cuentan en el total, pero se excluyen de la mediana de segundos de
        decisión, de las barras por modalidad y de la comparación con la referencia.
      </p>
      <div className="cifras-ind">
        <Cifra
          etiqueta="Decisiones registradas"
          valor={numero(r.total, 0)}
          nota={`${numero(r.porOrigen.CASO, 0)} por escenario · ${numero(r.porOrigen.SIMULACION, 0)} en simulación`}
        />
        <Cifra
          etiqueta="Mediana de segundos de decisión"
          valor={segundos(r.medianaSeg)}
          nota={`Mediana de ${plural(r.total - r.automaticas, 'decisión humana', 'decisiones humanas')}`}
        />
      </div>
      <div className="cifras-ind" role="group" aria-label="R02 en códigos 01 y 02">
        <Cifra
          etiqueta="R02 (≤2 min) en 01/02"
          valor={fraccion(r02.cumplen, r02.den)}
          nota="Solo decisiones por escenario (CASO) con móvil asignada: se mide con los segundos reales de la persona. Las del turno se excluyen: su R02 usa el reloj simulado."
        />
      </div>
      <div className="cifras-ind" role="group" aria-label="Decisiones por modalidad">
        <Cifra
          etiqueta="Decisiones AUTOMATICA"
          valor={numero(r.automaticas, 0)}
          nota={
            r.automaticas > 0
              ? 'Despachador simulado: no es una decisión humana'
              : soloHumanas
                ? 'fuera por el filtro de modalidad (solo humanas)'
                : 'sin decisiones del despachador simulado'
          }
        />
        {r.porModalidad.map((m) => (
          <Cifra
            key={m.modalidad}
            etiqueta={`Decisiones ${m.modalidad}`}
            valor={numero(m.n, 0)}
            nota={r.total > 0 ? `${porcentaje((m.n / r.total) * 100)} del total` : 'sin decisiones'}
            color={ENTIDADES[m.modalidad].color}
          />
        ))}
      </div>
      <div className="rejilla-graficas">
        <Tarjeta
          id="g-modalidad-seg"
          titulo="Mediana de segundos de decisión por modalidad"
          lectura="Una barra más corta es una decisión más rápida; no dice si fue mejor."
          denominador="n = decisiones de cada modalidad. La mediana usa los segundos desde que se abre el caso."
          leyenda={LEYENDA_MODALIDAD}
          tabla={tablaBarras('Mediana de segundos de decisión por modalidad', 'Modalidad', mediana)}
          alt={altBarras('Mediana de segundos de decisión por modalidad', mediana)}
        >
          <BarrasH filas={mediana} formatoEje={ejeSegundos} />
        </Tarjeta>
        <Tarjeta
          id="g-escenario-seg"
          titulo="Mediana de segundos por escenario y modalidad"
          lectura="Compara la rapidez de cada modalidad dentro del mismo escenario."
          denominador="n = decisiones ASISTIDA + decisiones MANUAL del escenario; sin decisiones no hay barra."
          leyenda={LEYENDA_MODALIDAD}
          tabla={tablaBarras('Mediana de segundos por escenario y modalidad', 'Escenario', porEscenario)}
          alt={altBarras('Mediana de segundos por escenario y modalidad', porEscenario)}
        >
          <BarrasH filas={porEscenario} formatoEje={ejeSegundos} />
        </Tarjeta>
      </div>
    </section>
  )
}
