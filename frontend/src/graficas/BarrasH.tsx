// Barras horizontales, simples o agrupadas por serie, con UN solo eje (por construcción: el
// componente tiene un único `formatoEje` y una sola escala; no existe un segundo eje).
// Marcas finas (14 px), extremo redondeado de 4 px y base recta, 2 px de separación entre series.
import { useMemo } from 'react'
import type { Entidad } from '../paleta'
import { escalaNice, indicesEtiquetados, posicion } from './escala'
import { useItinerante } from './itinerante'
import { textoTip, useMarca, type ContenidoTip } from './tooltip'

export interface BarraH {
  serie: Entidad
  /** null = sin dato: no se dibuja la barra. */
  valor: number | null
  /** Texto del valor (mismo formato que la tabla). */
  texto: string
}

export interface FilaBarras {
  id: string
  etiqueta: string
  detalle?: string
  barras: BarraH[]
  /** Marca de referencia en esta fila (p. ej. la meta). */
  referencia?: { valor: number; nombre: string; texto: string }
  /** Fila aparte (p. ej. «Total»): se separa de las demás con un divisor. */
  separador?: boolean
}

interface Props {
  filas: FilaBarras[]
  formatoEje: (n: number) => string
  /** Máximo fijo del eje (p. ej. 100 para porcentajes). */
  maximo?: number
  /** Marcas del eje enteras (conteos). */
  entero?: boolean
}

function Fila({
  fila,
  escala,
  etiquetadas,
  base,
  tabIndex,
  alActivar,
}: {
  fila: FilaBarras
  escala: ReturnType<typeof escalaNice>
  etiquetadas: Set<number>
  base: number
  tabIndex: number
  alActivar: () => void
}) {
  const contenido: ContenidoTip = useMemo(
    () => ({
      titulo: fila.detalle ? `${fila.etiqueta} · ${fila.detalle}` : fila.etiqueta,
      lineas: [
        ...fila.barras.map((b) => ({ color: b.serie.color, nombre: b.serie.nombre, valor: b.texto })),
        ...(fila.referencia
          ? [{ nombre: fila.referencia.nombre, valor: fila.referencia.texto }]
          : []),
      ],
    }),
    [fila],
  )
  const props = useMarca(contenido)
  return (
    <div
      className={`barras-fila${fila.separador ? ' barras-fila-total' : ''}`}
      role="img"
      data-fila=""
      tabIndex={tabIndex}
      aria-label={textoTip(contenido)}
      {...props}
      onFocus={(e) => {
        props.onFocus(e)
        alActivar()
      }}
    >
      <div className="barras-etiqueta">
        <span className="barras-nombre">{fila.etiqueta}</span>
        {fila.detalle && <span className="detalle">{fila.detalle}</span>}
      </div>
      <div className="barras-pista">
        {fila.barras.map((b, i) => {
          const p = b.valor === null ? 0 : posicion(b.valor, escala)
          return (
            <div className="barra-celda" key={b.serie.id}>
              {b.valor !== null && b.valor > 0 && (
                <span className="marca-barra" style={{ width: `${p}%`, background: b.serie.color }} />
              )}
              {etiquetadas.has(base + i) && (
                <span className="barra-valor" style={{ left: `calc(${p}% + 6px)` }}>
                  {b.texto}
                </span>
              )}
            </div>
          )
        })}
        {fila.referencia && (
          <span
            className="barras-referencia"
            style={{ left: `${posicion(fila.referencia.valor, escala)}%` }}
            title={`${fila.referencia.nombre}: ${fila.referencia.texto}`}
          />
        )}
      </div>
    </div>
  )
}

export default function BarrasH({ filas, formatoEje, maximo, entero = false }: Props) {
  const escala = useMemo(() => {
    if (maximo !== undefined) {
      const e = escalaNice(maximo)
      return e.max === maximo ? e : { max: maximo, ticks: [0, maximo / 4, maximo / 2, (maximo * 3) / 4, maximo] }
    }
    const vals = filas.flatMap((f) => [
      ...f.barras.map((b) => b.valor ?? 0),
      ...(f.referencia ? [f.referencia.valor] : []),
    ])
    return escalaNice(Math.max(0, ...vals), 4, entero)
  }, [filas, maximo, entero])
  const etiquetadas = useMemo(
    () => indicesEtiquetados(filas.flatMap((f) => f.barras.map((b) => b.valor))),
    [filas],
  )
  const bases = filas.map((_, i) => filas.slice(0, i).reduce((a, f) => a + f.barras.length, 0))
  const it = useItinerante(filas.length)
  return (
    <div className="barras" style={{ ['--n' as string]: escala.ticks.length - 1 }} onKeyDown={it.alTeclear}>
      {filas.map((f, i) => (
        <Fila
          key={f.id}
          fila={f}
          escala={escala}
          etiquetadas={etiquetadas}
          base={bases[i]}
          tabIndex={it.tabIndexDe(i)}
          alActivar={() => it.activar(i)}
        />
      ))}
      <div className="barras-eje" data-eje="x" aria-hidden="true">
        <span />
        <div className="barras-ticks">
          {escala.ticks.map((t) => (
            <span key={t} style={{ left: `${posicion(t, escala)}%` }}>
              {formatoEje(t)}
            </span>
          ))}
        </div>
      </div>
    </div>
  )
}
