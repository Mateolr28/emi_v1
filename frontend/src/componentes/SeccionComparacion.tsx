// Sección 5b de «Indicadores»: los ensayos de ESTA sesión frente a la referencia, punto por punto.
// Plegada por defecto (revela la referencia) y solo con puntos que la sesión ya decidió: el servidor no
// devuelve ningún otro. Demo académica con datos ficticios.
import { useEffect, useMemo, useState } from 'react'
import { obtenerComparacion } from '../api'
import { etiquetaSolicitud } from '../indicadores'
import { cop, decimal, fraccion, kilometros, miles, minutos, numero, plural } from '../formato'
import { ENTIDADES } from '../paleta'
import type { ComparacionDecision } from '../tipos'
import BarrasH, { type FilaBarras } from '../graficas/BarrasH'
import { altBarras, tablaBarras } from '../graficas/derivados'
import TablaDatos from '../graficas/TablaDatos'
import Tarjeta from '../graficas/Tarjeta'
import type { EstadoCarga } from './Cola'
import { AvisoRecarga, Cifra, Estado } from './IndicadoresComunes'

const LEYENDA = [
  { nombre: ENTIDADES.SU_DECISION.nombre, color: ENTIDADES.SU_DECISION.color },
  { nombre: ENTIDADES.DESPACHADOR.nombre, color: ENTIDADES.DESPACHADOR.color },
]

const etiquetaPunto = (d: ComparacionDecision) =>
  `${etiquetaSolicitud(d.id_escenario, d.id_solicitud)}${d.orden > 1 ? ` · punto ${d.orden}` : ''}`

const fila = (
  d: ComparacionDecision,
  valor: (r: ComparacionDecision['elegido']) => number | null,
  texto: (v: number | null) => string,
): FilaBarras => ({
  id: d.id_decision,
  etiqueta: etiquetaPunto(d),
  detalle: `clase ${d.codigo}`,
  barras: [
    { serie: ENTIDADES.SU_DECISION, valor: valor(d.elegido), texto: texto(valor(d.elegido)) },
    { serie: ENTIDADES.DESPACHADOR, valor: valor(d.referencia), texto: texto(valor(d.referencia)) },
  ],
})

const siNo = (v: boolean | null) => (v === null ? '—' : v ? 'Sí' : 'No')

function Comparacion({ filas }: { filas: ComparacionDecision[] }) {
  const m = useMemo(() => {
    const cuenta = (lado: 'elegido' | 'referencia') => {
      const medibles = filas.filter((d) => d[lado].cumple !== null)
      return { n: medibles.filter((d) => d[lado].cumple === true).length, den: medibles.length }
    }
    const cumpleSu = cuenta('elegido')
    const cumpleRef = cuenta('referencia')
    const pct = (c: { n: number; den: number }) => (c.den > 0 ? (c.n / c.den) * 100 : null)
    const metricas = [
      {
        id: 'g-comp-llegada',
        titulo: 'Primera llegada: su decisión y la referencia',
        lectura: 'Minutos hasta la primera llegada en cada punto que usted decidió; menos es antes.',
        denominador: `${plural(filas.length, 'punto decidido', 'puntos decididos')} por esta sesión. Sin barra = dato no medible.`,
        filas: filas.map((d) => fila(d, (r) => r.llegada_min, minutos)),
        formatoEje: (n: number) => `${decimal(n)} min`,
        maximo: undefined as number | undefined,
      },
      {
        id: 'g-comp-km',
        titulo: 'Km de ida: su decisión y la referencia',
        lectura: 'Kilómetros de ida de cada punto; menos es más corto, no necesariamente mejor.',
        denominador: 'Suma de los km de las móviles de la decisión (un plan R04 suma sus dos móviles).',
        filas: filas.map((d) => fila(d, (r) => r.km, kilometros)),
        formatoEje: (n: number) => `${decimal(n)} km`,
        maximo: undefined,
      },
      {
        id: 'g-comp-costo',
        titulo: 'Costo de ida: su decisión y la referencia',
        lectura: 'Costo estimado (ficticio) de cada punto. Eje en miles de COP.',
        denominador: 'Suma del costo de las móviles de la decisión.',
        filas: filas.map((d) => fila(d, (r) => r.costo, cop)),
        formatoEje: miles,
        maximo: undefined,
      },
      {
        id: 'g-comp-cumple',
        titulo: 'Cumplimiento del objetivo: su decisión y la referencia',
        lectura: 'Porcentaje de puntos medibles que llegan dentro del objetivo de su clase.',
        denominador: 'n/den: den = puntos con cumplimiento medible de cada lado (excluye pendientes y puntos no medibles).',
        filas: [
          {
            id: 'cumple',
            etiqueta: 'Cumplimiento',
            detalle: plural(filas.length, 'punto', 'puntos'),
            barras: [
              { serie: ENTIDADES.SU_DECISION, valor: pct(cumpleSu), texto: fraccion(cumpleSu.n, cumpleSu.den) },
              { serie: ENTIDADES.DESPACHADOR, valor: pct(cumpleRef), texto: fraccion(cumpleRef.n, cumpleRef.den) },
            ],
          },
        ] as FilaBarras[],
        formatoEje: (n: number) => `${numero(n, 0)} %`,
        maximo: 100 as number | undefined,
      },
    ]
    return { metricas, misma: filas.filter((d) => d.misma_movil).length }
  }, [filas])

  return (
    <>
      <div className="cifras-ind" role="group" aria-label="Resumen de sus ensayos">
        <Cifra
          etiqueta="Misma móvil que la referencia"
          valor={fraccion(m.misma, filas.length)}
          nota={`de ${plural(filas.length, 'punto decidido', 'puntos decididos')} por esta sesión`}
        />
      </div>
      <div className="rejilla-graficas">
        {m.metricas.map((g) => (
          <Tarjeta
            key={g.id}
            id={g.id}
            titulo={g.titulo}
            lectura={g.lectura}
            denominador={g.denominador}
            leyenda={LEYENDA}
            tabla={tablaBarras(g.titulo, 'Punto', g.filas)}
            alt={altBarras(g.titulo, g.filas)}
          >
            <BarrasH filas={g.filas} formatoEje={g.formatoEje} maximo={g.maximo} />
          </Tarjeta>
        ))}
      </div>
      <TablaDatos
        id="tabla-comparacion"
        datos={{
          caption: 'Sus ensayos frente a la referencia, punto por punto',
          columnas: [
            'Punto',
            'Clase',
            'Modalidad',
            'Su móvil',
            'Referencia',
            'Misma móvil',
            'Llegada (usted)',
            'Llegada (ref.)',
            'Cumple (usted)',
            'Cumple (ref.)',
            'Km (usted / ref.)',
            'Costo (usted / ref.)',
          ],
          filas: filas.map((d) => [
            etiquetaPunto(d),
            d.codigo,
            d.modalidad,
            d.elegido.moviles.join(' + ') || '—',
            d.referencia.moviles.join(' + ') || '—',
            d.misma_movil ? 'Sí' : 'No',
            minutos(d.elegido.llegada_min),
            minutos(d.referencia.llegada_min),
            siNo(d.elegido.cumple),
            siNo(d.referencia.cumple),
            `${kilometros(d.elegido.km)} / ${kilometros(d.referencia.km)}`,
            `${cop(d.elegido.costo)} / ${cop(d.referencia.costo)}`,
          ]),
        }}
      />
    </>
  )
}

interface Props {
  idSesion: string
  /** Cambia con cada «Actualizar» de la vista: si la sección está abierta, vuelve a pedir los datos. */
  recarga?: Date | null
}

export function SeccionComparacion({ idSesion, recarga = null }: Props) {
  const [abierta, setAbierta] = useState(false)
  const [estado, setEstado] = useState<EstadoCarga<ComparacionDecision[]>>({ cargando: true, error: null, datos: null })
  const marca = recarga?.getTime() ?? 0

  useEffect(() => {
    if (!abierta) return
    let vigente = true
    obtenerComparacion(idSesion)
      .then((r) => vigente && setEstado({
            cargando: false,
            error: null,
            // defensa: una decisión del despachador simulado nunca se compara con la referencia
            datos: r.comparaciones.filter((c) => c.modalidad !== 'AUTOMATICA'),
          }))
      .catch((e: unknown) => {
        if (!vigente) return
        const mensaje = e instanceof Error ? e.message : 'Ocurrió un error inesperado.'
        setEstado((previo) => ({ cargando: false, error: mensaje, datos: previo.datos }))
      })
    return () => {
      vigente = false
    }
  }, [abierta, idSesion, marca])

  return (
    <section className="seccion-ind seccion-banco" aria-labelledby="sec-comparacion">
      <h2 id="sec-comparacion">5b. Sus ensayos frente a la referencia</h2>
      <p className="aviso-banco" role="note">
        <span className="aviso-icono" aria-hidden="true">
          !
        </span>
        Muestra la referencia de los puntos que usted ya decidió en esta sesión (caso por escenario); no incluye
        puntos sin decidir ni ensayos de otras sesiones. Consúltela después de ensayar.
      </p>
      <details
        className="plegable"
        open={abierta}
        onToggle={(e) => setAbierta((e.currentTarget as HTMLDetailsElement).open)}
      >
        <summary>Ver mis decisiones frente a la referencia, en el mismo estado y con el mismo estimador</summary>
        {abierta && (
          <div className="plegable-cuerpo">
            <Estado estado={estado} nombre="la comparación de sus ensayos" />
            <AvisoRecarga estado={estado} nombre="la comparación de sus ensayos" />
            {estado.datos &&
              (estado.datos.length === 0 ? (
                <p className="ind-vacio" role="status">
                  Aún no ha decidido ningún punto del caso por escenario en esta sesión.
                </p>
              ) : (
                <Comparacion filas={estado.datos} />
              ))}
          </div>
        )}
      </details>
    </section>
  )
}
