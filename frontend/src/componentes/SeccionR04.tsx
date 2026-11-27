// Sección 3 de «Indicadores»: planes R04 (primera llegada de la VMD y llegada de la ambulancia, por separado).
import { useMemo } from 'react'
import { decimal, minutos, numero, plural } from '../formato'
import { etiquetaSolicitud, MAX_R04, planesR04 } from '../indicadores'
import { ENTIDADES } from '../paleta'
import type { Decision } from '../tipos'
import { altPuntos } from '../graficas/derivados'
import Puntos, { type FilaPuntos } from '../graficas/Puntos'
import Tarjeta from '../graficas/Tarjeta'

const si = (v: boolean | null) => (v === null ? '—' : v ? 'Sí' : 'No')

export default function SeccionR04({ decisiones }: { decisiones: Decision[] }) {
  const filas = useMemo(() => planesR04(decisiones), [decisiones])
  const dibujadas = useMemo(
    () => filas.filter((f) => f.primera !== null || f.ambulancia !== null).slice(-MAX_R04),
    [filas],
  )
  const puntos: FilaPuntos[] = dibujadas.map((f) => ({
    id: f.id,
    etiqueta: etiquetaSolicitud(f.escenario, f.solicitud),
    detalle: `Clase ${f.codigo} · ${f.modalidad} · ${f.registrada}`,
    estado:
      f.enCondiciones === true
        ? { texto: 'R04 en condiciones', tipo: 'bueno' }
        : f.enCondiciones === false
          ? { texto: 'R04 fuera de condiciones', tipo: 'aviso' }
          : { texto: 'Sin dato de condiciones', tipo: 'neutro' },
    conectar: true,
    puntos: [
      ...(f.primera === null
        ? []
        : [{ id: 'p', serie: ENTIDADES.PRIMERA, valor: f.primera, texto: minutos(f.primera) }]),
      ...(f.ambulancia === null
        ? []
        : [{ id: 'a', serie: ENTIDADES.AMBULANCIA, valor: f.ambulancia, texto: minutos(f.ambulancia) }]),
    ],
    marcas:
      f.objetivo === null
        ? []
        : [{ tipo: 'objetivo', valor: f.objetivo, nombre: 'Objetivo', texto: minutos(f.objetivo) }],
  }))
  const tabla = {
    caption: 'Planes R04: primera llegada y llegada de la ambulancia',
    columnas: [
      'Decisión',
      'Registrada',
      'Clase',
      'Modalidad',
      'Objetivo',
      'Primera llegada (VMD)',
      'Llegada ambulancia',
      'Cumple',
      'r04_en_condiciones',
    ],
    filas: filas.map((f) => [
      etiquetaSolicitud(f.escenario, f.solicitud),
      f.registrada,
      f.codigo,
      f.modalidad,
      minutos(f.objetivo),
      minutos(f.primera),
      minutos(f.ambulancia),
      si(f.cumple),
      si(f.enCondiciones),
    ]),
  }
  return (
    <section className="seccion-ind" aria-labelledby="sec-r04">
      <h2 id="sec-r04">3. Planes R04</h2>
      <p className="seccion-intro">
        En un plan R04 llega primero la VMD y después la ambulancia. El objetivo se mide con la primera llegada; la
        ambulancia se muestra aparte. Si el plan se registró en dos pasos (la VMD sola y luego la ambulancia en el
        punto siguiente), se emparejan por sesión y solicitud.
      </p>
      {filas.length === 0 ? (
        <p className="ind-vacio-seccion">No hay planes R04 en los ensayos seleccionados.</p>
      ) : (
        <Tarjeta
          id="g-r04"
          titulo="Primera llegada y ambulancia en cada plan R04"
          lectura="Cada fila une la primera llegada (VMD) con la de la ambulancia; la raya vertical es el objetivo de esa decisión."
          denominador={`${plural(filas.length, 'plan R04', 'planes R04')}.${
            filas.length > dibujadas.length
              ? ` Se grafican los ${numero(dibujadas.length, 0)} más recientes; la tabla trae todos.`
              : ''
          } «R04 en condiciones» indica si ninguna ambulancia viable cumplía y la VMD llegaba al menos 12 min antes.`}
          leyenda={[
            { nombre: ENTIDADES.PRIMERA.nombre, color: ENTIDADES.PRIMERA.color, forma: 'punto' },
            { nombre: ENTIDADES.AMBULANCIA.nombre, color: ENTIDADES.AMBULANCIA.color, forma: 'punto' },
            { nombre: 'Objetivo de la decisión', forma: 'linea' },
          ]}
          tabla={tabla}
          alt={altPuntos('Primera llegada y llegada de la ambulancia en planes R04', puntos)}
        >
          <Puntos filas={puntos} formatoEje={(n) => `${decimal(n)} min`} />
        </Tarjeta>
      )}
    </section>
  )
}
