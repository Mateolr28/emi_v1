// Sección 2 de «Indicadores»: primera llegada y cumplimiento por clase.
// Solo entran decisiones medibles (cumple verdadero o falso): puntos, mediana, tabla y denominador cuentan
// lo mismo. Las pendientes y los no medibles (p. ej. el punto posterior de ambulancia) van aparte.
import { useMemo } from 'react'
import { entero, fraccion, minutos, numero, plural, porcentaje } from '../formato'
import { decisionesConViajeIA, etiquetaSolicitud, porClase, ROTULO_NO_MEDIBLE } from '../indicadores'
import { ENTIDADES, unica } from '../paleta'
import type { Decision } from '../tipos'
import BarrasH, { type FilaBarras } from '../graficas/BarrasH'
import { altBarras, tablaBarras } from '../graficas/derivados'
import Puntos, { type FilaPuntos } from '../graficas/Puntos'
import Tarjeta from '../graficas/Tarjeta'

const ejePct = (n: number) => `${numero(n, 0)} %`

export default function SeccionClase({ decisiones }: { decisiones: Decision[] }) {
  const clases = useMemo(() => porClase(decisiones), [decisiones])
  const cumplimiento: FilaBarras[] = clases.map((c) => ({
    id: c.codigo,
    etiqueta: `Clase ${c.codigo}`,
    detalle: `${numero(c.medidas, 0)} medidas · ${plural(c.pendientes, 'pendiente', 'pendientes')}${
      c.sinMedir > 0 ? ` · ${numero(c.sinMedir, 0)} no medibles` : ''
    }`,
    barras: [
      {
        serie: unica('Cumplimiento del objetivo'),
        valor: c.pctCumple,
        texto: fraccion(c.cumplen, c.medidas),
      },
    ],
  }))
  const tablaCumplimiento = {
    caption: 'Cumplimiento del objetivo por clase',
    columnas: ['Clase', 'Objetivo (min)', 'Cumplen n/den (pct)', 'Pendientes', 'No medibles'],
    filas: clases.map((c) => [
      c.codigo,
      numero(c.objetivo, 0),
      fraccion(c.cumplen, c.medidas),
      numero(c.pendientes, 0),
      numero(c.sinMedir, 0),
    ]),
  }
  const pendientes: FilaBarras[] = clases.map((c) => ({
    id: c.codigo,
    etiqueta: `Clase ${c.codigo}`,
    detalle: `de ${plural(c.n, 'decisión', 'decisiones')}`,
    barras: [{ serie: unica('Pendientes'), valor: c.pendientes, texto: numero(c.pendientes, 0) }],
  }))
  const pct = (llegada: number, objetivo: number) => porcentaje((llegada / objetivo) * 100, 0)
  const conPct = (llegada: number | null, objetivo: number) =>
    llegada === null ? '—' : `${minutos(llegada)} (${pct(llegada, objetivo)} del objetivo)`
  const llegadas: FilaPuntos[] = clases.map((c) => ({
    id: c.codigo,
    etiqueta: `Clase ${c.codigo}`,
    detalle: `objetivo ${numero(c.objetivo, 0)} min`,
    puntos: c.puntos.map((p) => ({
      id: p.id,
      serie: ENTIDADES.PRIMERA,
      valor: p.pctObjetivo,
      texto: conPct(p.llegada, c.objetivo),
    })),
    // El detalle de cada decisión está en la tabla; la fila dice el resumen de la clase.
    resumen: [
      { nombre: 'Decisiones con llegada', valor: numero(c.puntos.length, 0) },
      { nombre: 'Cumplen / medidas', valor: fraccion(c.cumplen, c.medidas) },
      ...(c.puntos.length === 0
        ? []
        : [
            { nombre: 'Mediana', valor: conPct(c.medianaLlegada, c.objetivo) },
            { nombre: 'Mínima', valor: conPct(c.minLlegada, c.objetivo) },
            { nombre: 'Máxima', valor: conPct(c.maxLlegada, c.objetivo) },
          ]),
    ],
    marcas: [
      { tipo: 'objetivo', valor: 100, nombre: 'Objetivo', texto: `${numero(c.objetivo, 0)} min (100 %)` },
      ...(c.medianaLlegada === null
        ? []
        : [
            {
              tipo: 'mediana' as const,
              valor: (c.medianaLlegada / c.objetivo) * 100,
              nombre: 'Mediana',
              texto: conPct(c.medianaLlegada, c.objetivo),
            },
          ]),
    ],
  }))
  const etiquetas = useMemo(
    () => new Map(decisiones.map((d) => [d.id_decision, etiquetaSolicitud(d.id_escenario, d.id_solicitud)])),
    [decisiones],
  )
  const tablaLlegadas = {
    caption: 'Primera llegada de cada decisión medible, por clase',
    columnas: ['Clase', 'Decisión', 'Primera llegada', '% del objetivo', 'Objetivo (min)'],
    filas: clases.flatMap((c) => [
      ...(c.medianaLlegada === null
        ? []
        : [[c.codigo, 'Mediana de la clase', minutos(c.medianaLlegada), pct(c.medianaLlegada, c.objetivo), numero(c.objetivo, 0)]]),
      ...c.puntos.map((p) => [
        c.codigo,
        etiquetas.get(p.id) ?? p.id,
        minutos(p.llegada),
        porcentaje(p.pctObjetivo, 0),
        numero(c.objetivo, 0),
      ]),
    ]),
  }
  const totalMedidas = clases.reduce((a, c) => a + c.medidas, 0)
  const conIA = decisionesConViajeIA(decisiones)
  return (
    <section className="seccion-ind" aria-labelledby="sec-clase">
      <h2 id="sec-clase">2. Primera llegada y cumplimiento por clase</h2>
      <p className="seccion-intro">
        La primera llegada se compara con el objetivo de cada clase (llegar justo en el objetivo cumple). Las
        decisiones pendientes se cuentan aparte: no tienen llegada.
      </p>
      <p className="detalle" role="note">
        {plural(conIA, 'decisión', 'decisiones')} con viaje estimado por IA (de {numero(decisiones.length, 0)}).
        {conIA > 0 && ' Su llegada depende del modelo y no es comparable con la de la fórmula.'}
      </p>
      <div className="rejilla-graficas">
        <Tarjeta
          id="g-cumplimiento"
          titulo="Cumplimiento del objetivo por clase"
          lectura="La barra es el porcentaje de decisiones medibles que llegan dentro del objetivo."
          denominador={`n/den: den = decisiones con cumplimiento medible (${numero(totalMedidas, 0)} en total). Las pendientes y las no medibles («${ROTULO_NO_MEDIBLE}») no entran en den.`}
          tabla={tablaCumplimiento}
          alt={altBarras('Cumplimiento del objetivo por clase', cumplimiento)}
        >
          <BarrasH filas={cumplimiento} formatoEje={ejePct} maximo={100} />
        </Tarjeta>
        <Tarjeta
          id="g-pendientes"
          titulo="Decisiones pendientes por clase"
          lectura="Solicitudes que la persona dejó sin asignar (tipo de plan PENDIENTE)."
          denominador="Cada barra cuenta pendientes; el total de decisiones de la clase está junto al nombre."
          tabla={tablaBarras('Decisiones pendientes por clase', 'Clase', pendientes)}
          alt={altBarras('Decisiones pendientes por clase', pendientes)}
        >
          <BarrasH filas={pendientes} formatoEje={entero} entero />
        </Tarjeta>
        <Tarjeta
          id="g-llegada-clase"
          titulo="Primera llegada por clase (% del objetivo)"
          lectura="Cada punto es una decisión medible: a la izquierda de la línea llega antes del objetivo. El rombo es la mediana."
          denominador="El eje es la llegada dividida por el objetivo de su clase (100 % = el objetivo), para comparar clases con objetivos de 15 a 180 min. La fila dice n, mediana, mínimo, máximo y cumplen/medidas; el detalle de cada decisión está en la tabla."
          leyenda={[
            { nombre: 'Primera llegada de una decisión', color: ENTIDADES.PRIMERA.color, forma: 'punto' },
            { nombre: 'Mediana de la clase', forma: 'rombo' },
            { nombre: 'Objetivo (100 %)', forma: 'linea' },
          ]}
          tabla={tablaLlegadas}
          alt={`Primera llegada por clase como porcentaje del objetivo. ${clases
            .map((c) => `Clase ${c.codigo}: ${plural(c.puntos.length, 'llegada', 'llegadas')}, mediana ${minutos(c.medianaLlegada)}, objetivo ${numero(c.objetivo, 0)} min`)
            .join('; ')}.`}
        >
          <Puntos filas={llegadas} formatoEje={ejePct} />
        </Tarjeta>
      </div>
    </section>
  )
}
