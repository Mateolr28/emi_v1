// Sección 6 de «Indicadores»: línea base ficticia del archivo 07 (bloque separado y rotulado).
// No afirma ningún ahorro operativo real. No depende de los filtros de los ensayos.
import { useMemo } from 'react'
import { ROTULO_LINEA_BASE } from '../etiquetas'
import { decimal, minutos, numero, porcentaje, valorKpi } from '../formato'
import { CODIGOS, metasKpi } from '../indicadores'
import { ENTIDADES, unica } from '../paleta'
import type { Indicadores } from '../tipos'
import BarrasH, { type FilaBarras } from '../graficas/BarrasH'
import { altBarras, altPuntos } from '../graficas/derivados'
import Puntos, { type FilaPuntos } from '../graficas/Puntos'
import Tarjeta from '../graficas/Tarjeta'
import type { EstadoCarga } from './Cola'
import { AvisoRecarga, Estado } from './IndicadoresComunes'

const SIN_META = 'sin meta'

export function SeccionLineaBase({ indicadores }: { indicadores: EstadoCarga<Indicadores> }) {
  const datos = indicadores.datos
  const clases = useMemo(
    () =>
      [...(datos?.linea_base_por_clasificacion ?? [])].sort(
        (a, b) =>
          CODIGOS.indexOf(a.clasificacion as (typeof CODIGOS)[number]) -
          CODIGOS.indexOf(b.clasificacion as (typeof CODIGOS)[number]),
      ),
    [datos],
  )
  // Metas de los KPI: de /api/indicadores si el texto se interpreta sin ambigüedad; si no, constantes del archivo 07.
  const metas = useMemo(() => metasKpi(datos?.kpis), [datos])
  const metaP90 = (c: string) => (metas.p90[c] === undefined ? SIN_META : `≤ ${decimal(metas.p90[c])} min`)
  const metaCumple = (c: string) =>
    metas.cumplimiento[c] === undefined ? SIN_META : `≥ ${numero(metas.cumplimiento[c], 0)} %`

  const p90: FilaPuntos[] = clases.map((c) => ({
    id: c.clasificacion,
    etiqueta: `Clase ${c.clasificacion}`,
    detalle: `${numero(c.servicios, 0)} servicios`,
    puntos:
      c.tr_p90_min === null
        ? []
        : [{ id: 'p90', serie: unica('P90 histórico'), valor: c.tr_p90_min, texto: minutos(c.tr_p90_min) }],
    marcas: [
      // Marca principal: la meta del KPI (solo en las clases que la tienen). Secundaria: el objetivo de la clase.
      ...(metas.p90[c.clasificacion] === undefined
        ? []
        : [{ tipo: 'meta' as const, valor: metas.p90[c.clasificacion], nombre: 'Meta P90', texto: metaP90(c.clasificacion) }]),
      ...(c.tiempo_objetivo_min === null
        ? []
        : [{ tipo: 'secundaria' as const, valor: c.tiempo_objetivo_min, nombre: 'Objetivo de la clase', texto: minutos(c.tiempo_objetivo_min) }]),
    ],
  }))
  const cumple: FilaBarras[] = clases.map((c) => ({
    id: c.clasificacion,
    etiqueta: `Clase ${c.clasificacion}`,
    detalle: `${numero(c.servicios, 0)} servicios`,
    barras: [
      {
        serie: unica('Cumplimiento histórico'),
        valor: c.pct_cumple_objetivo,
        texto: porcentaje(c.pct_cumple_objetivo),
      },
    ],
    referencia:
      metas.cumplimiento[c.clasificacion] === undefined
        ? undefined
        : { valor: metas.cumplimiento[c.clasificacion], nombre: 'Meta', texto: metaCumple(c.clasificacion) },
  }))
  const tablaP90 = {
    caption: 'Línea base ficticia: P90 de respuesta por clase frente a la meta del KPI y al objetivo',
    columnas: ['Clase', 'Servicios', 'Meta P90', 'Objetivo de la clase', 'P90 histórico'],
    filas: clases.map((c) => [
      c.clasificacion,
      numero(c.servicios, 0),
      metaP90(c.clasificacion),
      minutos(c.tiempo_objetivo_min),
      minutos(c.tr_p90_min),
    ]),
  }
  const tablaCumple = {
    caption: 'Línea base ficticia: cumplimiento del objetivo por clase frente a la meta',
    columnas: ['Clase', 'Servicios', 'Meta', 'Cumplimiento histórico'],
    filas: clases.map((c) => [
      c.clasificacion,
      numero(c.servicios, 0),
      metaCumple(c.clasificacion),
      porcentaje(c.pct_cumple_objetivo),
    ]),
  }
  const kpis = datos?.kpis ?? []
  const titulo = `Los ${numero(kpis.length, 0)} KPI y su línea base ficticia`
  return (
    <section className="seccion-ind seccion-linea-base" aria-labelledby="sec-base">
      <h2 id="sec-base">6. Línea base ficticia (archivo 07)</h2>
      <p className="rotulo-linea-base" role="note">
        {ROTULO_LINEA_BASE}.
      </p>
      <p className="seccion-intro">
        Es el punto de partida con el que se podrían comparar futuros resultados. No afirma ningún ahorro operativo
        real: las metas de reducción de km y costo son metas de referencia, no resultados.
      </p>
      <Estado estado={indicadores} nombre="la línea base" />
      <AvisoRecarga estado={indicadores} nombre="la línea base" />
      {datos && (
        <>
          <div className="rejilla-graficas">
            <Tarjeta
              id="g-base-p90"
              titulo="P90 del tiempo de respuesta por clase (histórico ficticio)"
              lectura="El 90 % de los servicios históricos llegó en ese tiempo o menos. La raya continua es la meta del KPI (solo clases 01 y 02); la discontinua, el objetivo de la clase."
              denominador="P90 calculado sobre los servicios de cada clase del histórico ficticio (n junto al nombre). Meta: KPI-01 para la clase 01 y KPI-02 para la 02; el resto, sin meta."
              leyenda={[
                { nombre: 'P90 histórico', color: ENTIDADES.UNICA.color, forma: 'punto' },
                { nombre: 'Meta P90 del KPI', forma: 'linea' },
                { nombre: 'Objetivo de la clase', forma: 'linea-discontinua' },
              ]}
              tabla={tablaP90}
              alt={altPuntos('P90 del tiempo de respuesta histórico frente a la meta del KPI y al objetivo', p90)}
            >
              <Puntos filas={p90} formatoEje={(n) => `${decimal(n)} min`} />
            </Tarjeta>
            <Tarjeta
              id="g-base-cumple"
              titulo="Cumplimiento del objetivo por clase (histórico ficticio)"
              lectura="Porcentaje de servicios históricos cuya primera móvil llegó dentro del objetivo; la raya es la meta."
              denominador={`Meta de referencia: ${metaCumple('01')} en las clases 01 y 02 (KPI-03); las demás clases no tienen meta.`}
              leyenda={[
                { nombre: 'Cumplimiento histórico', color: ENTIDADES.UNICA.color },
                { nombre: 'Meta de referencia', forma: 'linea' },
              ]}
              tabla={tablaCumple}
              alt={altBarras('Cumplimiento histórico del objetivo por clase frente a la meta', cumple)}
            >
              <BarrasH filas={cumple} formatoEje={(n) => `${numero(n, 0)} %`} maximo={100} />
            </Tarjeta>
          </div>
          <details className="plegable">
            <summary>{titulo}</summary>
            <div className="tabla-datos-caja" role="region" aria-label={titulo} tabIndex={0}>
              <table className="tabla-datos">
                <caption>Los {numero(kpis.length, 0)} KPI: meta de referencia y línea base ficticia</caption>
                <thead>
                  <tr>
                    <th scope="col">KPI</th>
                    <th scope="col">Unidad</th>
                    <th scope="col">Meta de referencia</th>
                    <th scope="col">Línea base ficticia</th>
                  </tr>
                </thead>
                <tbody>
                  {kpis.map((k) => (
                    <tr key={k.id_kpi}>
                      <th scope="row">
                        {k.id_kpi} · {k.nombre}
                      </th>
                      <td>{k.unidad}</td>
                      <td title={`Texto original: ${k.meta_referencia}`}>{valorKpi(k.meta_referencia, k.unidad)}</td>
                      <td title={`Texto original: ${k.linea_base_ficticia}`}>
                        {valorKpi(k.linea_base_ficticia, k.unidad)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </section>
  )
}
