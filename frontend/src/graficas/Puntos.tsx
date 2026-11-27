// Puntos sobre un eje común: tira de puntos (distribución) o pesas (dumbbell: dos puntos unidos).
// Un solo eje horizontal. Marcas de ≥ 10 px con anillo de 2 px del color de la superficie y área
// de toque de 24 px. Cada fila es enfocable (una sola parada por gráfica, flechas entre filas); cada
// punto tiene además su propio tooltip. Los puntos son algo transparentes y, en las tiras, se
// desplazan un poco en vertical (de forma determinista) para no taparse.
import { useContext, useMemo } from 'react'
import type { Entidad } from '../paleta'
import { escalaNice, posicion } from './escala'
import { useItinerante } from './itinerante'
import { ContextoTip, textoTip, useMarca, type ContenidoTip } from './tooltip'

export interface PuntoP {
  id: string
  serie: Entidad
  valor: number
  texto: string
}

export interface MarcaP {
  /** objetivo y meta: línea vertical continua · secundaria: línea discontinua · mediana: rombo. */
  tipo: 'objetivo' | 'meta' | 'secundaria' | 'mediana'
  valor: number
  nombre: string
  texto: string
}

export interface FilaPuntos {
  id: string
  etiqueta: string
  detalle?: string
  /** Texto de estado con icono (p. ej. «En condiciones»); el color nunca es el único canal. */
  estado?: { texto: string; tipo: 'bueno' | 'aviso' | 'critico' | 'neutro' }
  puntos: PuntoP[]
  marcas?: MarcaP[]
  conectar?: boolean
  /**
   * Fila resumen: si se da, el tooltip y el aria-label de la fila dicen estas líneas (n, mediana, mín, máx…)
   * en lugar de listar cada punto; el detalle de cada punto queda en el tooltip del punto y en la tabla.
   */
  resumen?: { nombre: string; valor: string }[]
}

interface Props {
  filas: FilaPuntos[]
  formatoEje: (n: number) => string
  maximo?: number
}

const ICONO = { bueno: '✓', aviso: '!', critico: '✕', neutro: '•' } as const

/** Desplazamiento vertical determinista (px): -6, -3, 0, 3, 6 según la posición del punto en la fila. */
const desplazamiento = (indice: number) => ((indice % 5) - 2) * 3

function Punto({
  p,
  fila,
  contenidoFila,
  dy,
}: {
  p: PuntoP
  fila: FilaPuntos
  contenidoFila: ContenidoTip
  dy: number
}) {
  const { mostrar } = useContext(ContextoTip)
  const contenido: ContenidoTip = {
    titulo: fila.detalle ? `${fila.etiqueta} · ${fila.detalle}` : fila.etiqueta,
    lineas: [{ color: p.serie.color, nombre: p.serie.nombre, valor: p.texto }],
  }
  return (
    <span
      className="punto-toque"
      aria-hidden="true"
      style={dy ? { top: `calc(-12px + ${dy}px)` } : undefined}
      onPointerEnter={(e) => {
        e.stopPropagation()
        mostrar(e.currentTarget, e.clientX, contenido)
      }}
      // El movimiento sobre el punto no sube a la fila: si subiera, el tooltip de la fila taparía el del punto.
      onPointerMove={(e) => e.stopPropagation()}
      onPointerLeave={(e) => mostrar(e.currentTarget.parentElement ?? e.currentTarget, e.clientX, contenidoFila)}
    >
      <span className="punto" style={{ background: p.serie.color }} />
    </span>
  )
}

function FilaP({
  fila,
  escala,
  tabIndex,
  alActivar,
}: {
  fila: FilaPuntos
  escala: ReturnType<typeof escalaNice>
  tabIndex: number
  alActivar: () => void
}) {
  const contenido: ContenidoTip = useMemo(
    () => ({
      titulo: fila.detalle ? `${fila.etiqueta} · ${fila.detalle}` : fila.etiqueta,
      lineas: [
        ...(fila.resumen
          ? fila.resumen.map((x) => ({ nombre: x.nombre, valor: x.valor }))
          : fila.puntos.map((p) => ({ color: p.serie.color, nombre: p.serie.nombre, valor: p.texto }))),
        ...(fila.marcas ?? []).map((m) => ({ nombre: m.nombre, valor: m.texto })),
        ...(fila.estado ? [{ nombre: 'Estado', valor: fila.estado.texto }] : []),
      ],
    }),
    [fila],
  )
  const props = useMarca(contenido)
  const posiciones = fila.puntos.map((p) => posicion(p.valor, escala))
  const [ini, fin] = [Math.min(...posiciones), Math.max(...posiciones)]
  return (
    <div
      className="puntos-fila"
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
        {fila.estado && (
          <span className={`estado-texto estado-${fila.estado.tipo}`}>
            <span className="estado-icono" aria-hidden="true">
              {ICONO[fila.estado.tipo]}
            </span>
            {fila.estado.texto}
          </span>
        )}
      </div>
      <div className="puntos-pista">
        {fila.conectar && fila.puntos.length > 1 && (
          <span className="puntos-conector" style={{ left: `${ini}%`, width: `${fin - ini}%` }} />
        )}
        {(fila.marcas ?? []).map((m) => (
          <span
            key={m.tipo + m.nombre}
            className={`marca-${m.tipo}`}
            style={{ left: `${posicion(m.valor, escala)}%` }}
            aria-hidden="true"
          />
        ))}
        {fila.puntos.map((p, i) => (
          <span key={p.id} className="punto-posicion" style={{ left: `${posicion(p.valor, escala)}%` }}>
            <Punto p={p} fila={fila} contenidoFila={contenido} dy={fila.conectar ? 0 : desplazamiento(i)} />
          </span>
        ))}
      </div>
    </div>
  )
}

export default function Puntos({ filas, formatoEje, maximo }: Props) {
  const escala = useMemo(() => {
    const vals = filas.flatMap((f) => [
      ...f.puntos.map((p) => p.valor),
      ...(f.marcas ?? []).map((m) => m.valor),
    ])
    return escalaNice(maximo ?? Math.max(0, ...vals) * 1.05)
  }, [filas, maximo])
  const it = useItinerante(filas.length)
  return (
    <div className="puntos barras" style={{ ['--n' as string]: escala.ticks.length - 1 }} onKeyDown={it.alTeclear}>
      {filas.map((f, i) => (
        <FilaP key={f.id} fila={f} escala={escala} tabIndex={it.tabIndexDe(i)} alActivar={() => it.activar(i)} />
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
