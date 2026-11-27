// Sección 5 de «Indicadores»: comparación con la referencia (banco de reproducción). No depende de los filtros
// de los ensayos. Plegada por defecto. Demo académica con datos ficticios.
import { useMemo, useState } from 'react'
import { AVISO_BANCO } from '../etiquetas'
import { cop, decimal, fraccion, kilometros, miles, minutos, numero, plural } from '../formato'
import { ENTIDADES } from '../paleta'
import type { FilaBanco, ResumenBanco } from '../tipos'
import BarrasH, { type FilaBarras } from '../graficas/BarrasH'
import { altBarras, tablaBarras } from '../graficas/derivados'
import TablaDatos from '../graficas/TablaDatos'
import Tarjeta from '../graficas/Tarjeta'
import type { EstadoCarga } from './Cola'
import { AvisoRecarga, Cifra, Estado } from './IndicadoresComunes'

const filaBanco = (
  f: FilaBanco,
  valor: (f: FilaBanco, lado: 'ref' | 'motor') => { v: number | null; texto: string },
  separador = false,
): FilaBarras => ({
  id: f.id_escenario,
  etiqueta: f.id_escenario,
  detalle: plural(f.n_solicitudes, 'solicitud', 'solicitudes'),
  separador,
  barras: [
    { serie: ENTIDADES.DESPACHADOR, valor: valor(f, 'ref').v, texto: valor(f, 'ref').texto },
    { serie: ENTIDADES.MOTOR, valor: valor(f, 'motor').v, texto: valor(f, 'motor').texto },
  ],
})

const LEYENDA_BANCO = [
  { nombre: ENTIDADES.DESPACHADOR.nombre, color: ENTIDADES.DESPACHADOR.color },
  { nombre: ENTIDADES.MOTOR.nombre, color: ENTIDADES.MOTOR.color },
]

const num = (v: number | null | undefined) => (typeof v === 'number' ? v : null)
const SIN_TOTAL = 'Total excluido: escala distinta (su cifra está en la frase de lectura).'

function Traslado({ fila }: { fila: FilaBanco }) {
  const lados = [
    { nombre: ENTIDADES.DESPACHADOR.nombre, cumple: fila.cumple_ref, no: fila.no_atendidas_ref, llegada: fila.llegada_media_ref_min },
    { nombre: ENTIDADES.MOTOR.nombre, cumple: fila.cumple_motor, no: fila.no_atendidas_motor, llegada: fila.llegada_media_motor_min },
  ]
  return (
    <div className="banco-traslado">
      <h3>Traslado</h3>
      <p className="detalle">
        {plural(fila.n_solicitudes, 'solicitud', 'solicitudes')} de traslado. Va aparte: su escala es distinta y no
        entra en el total del banco.
      </p>
      <TablaDatos
        id="banco-traslado"
        datos={{
          caption: 'Traslado: despachador y motor',
          columnas: ['Política', 'Cumplen n/den (pct)', 'No atendidas', 'Llegada media'],
          filas: lados.map((l) => [
            l.nombre,
            fraccion(l.cumple, fila.n_solicitudes),
            numero(l.no, 0),
            minutos(l.llegada),
          ]),
        }}
      />
    </div>
  )
}

function GraficasBanco({ banco }: { banco: ResumenBanco }) {
  const metricas = useMemo(() => {
    const conTotal = [
      ...banco.escenarios.map((f) => ({ f, total: false })),
      { f: { ...banco.total, id_escenario: 'Total' }, total: true },
    ]
    const sinTotal = banco.escenarios
    return [
      {
        id: 'g-banco-cumple',
        titulo: 'Cumplimiento del objetivo: despachador y motor',
        lectura: 'Porcentaje de solicitudes que llegan dentro del objetivo con cada política.',
        denominador: 'n/den: den = solicitudes del escenario en el banco (incluye las no atendidas).',
        filas: conTotal.map(({ f, total }) =>
          filaBanco(
            f,
            (x, lado) => {
              const n = lado === 'ref' ? x.cumple_ref : x.cumple_motor
              return {
                v: x.n_solicitudes > 0 ? (n / x.n_solicitudes) * 100 : null,
                texto: fraccion(n, x.n_solicitudes),
              }
            },
            total,
          ),
        ),
        formatoEje: (n: number) => `${numero(n, 0)} %`,
        maximo: 100,
      },
      {
        id: 'g-banco-km',
        titulo: 'Km de ida: despachador y motor',
        lectura: `Kilómetros totales de cada escenario; menos es más corto, no necesariamente mejor. Total del banco: ${kilometros(banco.total.km_ref)} (despachador) y ${kilometros(banco.total.km_motor)} (motor).`,
        denominador: `Suma de los km de las decisiones del escenario con cada política. ${SIN_TOTAL}`,
        filas: sinTotal.map((f) =>
          filaBanco(f, (x, lado) => {
            const v = num(lado === 'ref' ? x.km_ref : x.km_motor)
            return { v, texto: kilometros(v) }
          }),
        ),
        formatoEje: (n: number) => `${decimal(n)} km`,
        maximo: undefined,
      },
      {
        id: 'g-banco-costo',
        titulo: 'Costo de ida: despachador y motor',
        lectura: `Costo total estimado (ficticio) de cada escenario. Total del banco: ${cop(banco.total.costo_ref)} (despachador) y ${cop(banco.total.costo_motor)} (motor).`,
        denominador: `Suma del costo de las decisiones del escenario. Eje en miles de COP. ${SIN_TOTAL}`,
        filas: sinTotal.map((f) =>
          filaBanco(f, (x, lado) => {
            const v = num(lado === 'ref' ? x.costo_ref : x.costo_motor)
            return { v, texto: cop(v) }
          }),
        ),
        formatoEje: miles,
        maximo: undefined,
      },
      {
        id: 'g-banco-llegada',
        titulo: 'Llegada media: despachador y motor',
        lectura: 'Minutos medios hasta la primera llegada en cada escenario.',
        denominador: 'Media de la primera llegada de las solicitudes atendidas del escenario.',
        filas: conTotal.map(({ f, total }) =>
          filaBanco(
            f,
            (x, lado) => {
              const v = num(lado === 'ref' ? x.llegada_media_ref_min : x.llegada_media_motor_min)
              return { v, texto: minutos(v) }
            },
            total,
          ),
        ),
        formatoEje: (n: number) => `${decimal(n)} min`,
        maximo: undefined,
      },
    ]
  }, [banco])
  const t = banco.total
  return (
    <>
      <p className="detalle">
        {banco.rotulo_ref}. {banco.rotulo_viaje}
      </p>
      <div className="cifras-ind" role="group" aria-label="Solicitudes no atendidas del banco">
        <Cifra
          etiqueta="No atendidas: despachador"
          valor={numero(t.no_atendidas_ref, 0)}
          nota={`de ${plural(t.n_solicitudes, 'solicitud', 'solicitudes')} del banco`}
          color={ENTIDADES.DESPACHADOR.color}
        />
        <Cifra
          etiqueta="No atendidas: motor"
          valor={numero(t.no_atendidas_motor, 0)}
          nota={`de ${plural(t.n_solicitudes, 'solicitud', 'solicitudes')} del banco`}
          color={ENTIDADES.MOTOR.color}
        />
      </div>
      <div className="rejilla-graficas">
        {metricas.map((m) => (
          <Tarjeta
            key={m.id}
            id={m.id}
            titulo={m.titulo}
            lectura={m.lectura}
            denominador={m.denominador}
            leyenda={LEYENDA_BANCO}
            tabla={tablaBarras(m.titulo, 'Escenario', m.filas)}
            alt={altBarras(m.titulo, m.filas)}
          >
            <BarrasH filas={m.filas} formatoEje={m.formatoEje} maximo={m.maximo} />
          </Tarjeta>
        ))}
      </div>
      {banco.traslado && <Traslado fila={banco.traslado} />}
    </>
  )
}

export function SeccionBanco({ banco }: { banco: EstadoCarga<ResumenBanco> }) {
  // Plegada por defecto: no se dibuja nada hasta abrirla, para no influir en la lectura de los ensayos.
  const [abierta, setAbierta] = useState(false)
  return (
    <section className="seccion-ind seccion-banco" aria-labelledby="sec-banco">
      <h2 id="sec-banco">5. Comparación con la referencia</h2>
      <p className="aviso-banco" role="note">
        <span className="aviso-icono" aria-hidden="true">
          !
        </span>
        {banco.datos?.aviso ?? AVISO_BANCO}
      </p>
      <details
        className="plegable"
        open={abierta}
        onToggle={(e) => setAbierta((e.currentTarget as HTMLDetailsElement).open)}
      >
        <summary>Ver la comparación despachador / motor por escenario (banco de reproducción)</summary>
        {abierta && (
          <div className="plegable-cuerpo">
            <Estado estado={banco} nombre="la comparación con la referencia" />
            <AvisoRecarga estado={banco} nombre="la comparación con la referencia" />
            {banco.datos && <GraficasBanco banco={banco.datos} />}
          </div>
        )}
      </details>
    </section>
  )
}
