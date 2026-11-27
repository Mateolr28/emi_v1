// Contenedor de una gráfica: título, frase de lectura, denominadores, leyenda, tooltip y «Ver tabla».
// Es un <figure>; `alt` es el texto alternativo (resumen para lectores de pantalla).
import { useCallback, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { KeyboardEvent, ReactNode } from 'react'
import TablaDatos, { type DatosTabla } from './TablaDatos'
import { ContextoTip, type ContenidoTip, type ControlTip } from './tooltip'

export interface ItemLeyenda {
  nombre: string
  color?: string
  /** rect: barra · punto: marca redonda · rombo: mediana · linea: objetivo/meta · linea-discontinua: marca secundaria. */
  forma?: 'rect' | 'punto' | 'rombo' | 'linea' | 'linea-discontinua'
}

interface Props {
  id: string
  titulo: string
  lectura: ReactNode
  /** Qué cuenta cada número: denominadores explícitos. */
  denominador?: ReactNode
  leyenda?: ItemLeyenda[]
  tabla: DatosTabla
  alt: string
  children: ReactNode
}

interface TipVisible {
  x: number
  /** Borde superior del elemento, relativo al cuerpo de la gráfica. */
  y: number
  /** Borde inferior del elemento (para colocar el tooltip debajo si arriba no cabe). */
  yAbajo: number
  contenido: ContenidoTip
}

function Llave({ item }: { item: ItemLeyenda }) {
  const forma = item.forma ?? 'rect'
  return (
    <span
      className={`llave llave-${forma}`}
      style={item.color ? { background: item.color } : undefined}
      aria-hidden="true"
    />
  )
}

export default function Tarjeta({ id, titulo, lectura, denominador, leyenda, tabla, alt, children }: Props) {
  const [verTabla, setVerTabla] = useState(false)
  const [tip, setTip] = useState<TipVisible | null>(null)
  const cuerpo = useRef<HTMLDivElement>(null)
  const burbuja = useRef<HTMLDivElement>(null)

  const mostrar = useCallback((el: Element, clientX: number | null, contenido: ContenidoTip) => {
    const base = cuerpo.current?.getBoundingClientRect()
    if (!base) return
    const r = el.getBoundingClientRect()
    const x = (clientX ?? r.left + r.width / 2) - base.left
    setTip({ x: Math.max(0, Math.min(x, base.width)), y: r.top - base.top, yAbajo: r.bottom - base.top, contenido })
  }, [])
  const ocultar = useCallback(() => setTip(null), [])
  const control: ControlTip = useMemo(() => ({ mostrar, ocultar }), [mostrar, ocultar])

  // El tooltip nunca sale de la tarjeta: se centra en el punto pero se acota a su ancho, y va debajo si arriba no cabe.
  useLayoutEffect(() => {
    const el = burbuja.current
    const base = cuerpo.current
    if (!tip || !el || !base) return
    const ancho = base.clientWidth
    el.style.left = `${Math.max(0, Math.min(tip.x - el.offsetWidth / 2, ancho - el.offsetWidth))}px`
    const arriba = tip.y - el.offsetHeight - 6
    el.style.top = `${arriba >= 0 ? arriba : tip.yAbajo + 6}px`
  }, [tip])

  // Escape descarta el tooltip sin mover el foco.
  const alTeclear = (e: KeyboardEvent) => {
    if (e.key === 'Escape') setTip(null)
  }

  return (
    <figure
      className="grafica"
      aria-labelledby={`${id}-titulo`}
      aria-describedby={`${id}-lectura ${id}-alt`}
      data-grafica={id}
    >
      <div className="grafica-cabecera">
        <h3 id={`${id}-titulo`}>{titulo}</h3>
        <button
          type="button"
          className="boton-tabla"
          aria-expanded={verTabla}
          aria-controls={`${id}-tabla`}
          onClick={() => setVerTabla((v) => !v)}
        >
          {verTabla ? 'Ocultar tabla' : 'Ver tabla'}
        </button>
      </div>
      <p id={`${id}-lectura`} className="grafica-lectura">
        {lectura}
      </p>
      {denominador && <p className="grafica-denominador">{denominador}</p>}
      {/* Texto alternativo una sola vez: oculto, solo lo leen los lectores de pantalla por aria-describedby. */}
      <span id={`${id}-alt`} hidden>
        {alt}
      </span>
      {leyenda && leyenda.length >= 2 && (
        <ul className="leyenda-graf" aria-label="Leyenda">
          {leyenda.map((item) => (
            <li key={item.nombre}>
              <Llave item={item} />
              {item.nombre}
            </li>
          ))}
        </ul>
      )}
      <ContextoTip.Provider value={control}>
        <div className="grafica-cuerpo" ref={cuerpo} onKeyDown={alTeclear}>
          {children}
          {tip && (
            <div
              className="grafica-tip"
              ref={burbuja}
              aria-hidden="true"
              data-testid="tooltip"
            >
              <strong className="tip-titulo">{tip.contenido.titulo}</strong>
              {tip.contenido.lineas.map((l, i) => (
                <div key={i} className="tip-linea">
                  {l.color && <span className="tip-llave" style={{ background: l.color }} />}
                  <span className="tip-valor">{l.valor}</span>
                  <span className="tip-nombre">{l.nombre}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </ContextoTip.Provider>
      {verTabla && <TablaDatos id={`${id}-tabla`} datos={tabla} />}
    </figure>
  )
}
