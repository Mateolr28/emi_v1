import { useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { etiquetaEstado } from '../etiquetas'
import { cop, kilometros, minutos } from '../formato'
import type { Caso } from '../tipos'
import { nombreZona, sustituirZonas, type MapaZonas } from '../zonas'
import InsigniaIA from './InsigniaIA'

type Pestana = 'flota' | 'elegibles' | 'descartadas'

interface Props {
  caso: Caso
  zonas: MapaZonas
}

/** Los tres paneles existen siempre (aria-controls válido); solo el activo tiene contenido. */
function Panel({ id, activa, children }: { id: Pestana; activa: Pestana; children: ReactNode }) {
  return (
    <div
      role="tabpanel"
      id={`panel-${id}`}
      aria-labelledby={`pestana-${id}`}
      className="tabla-scroll"
      hidden={activa !== id}
    >
      {children}
    </div>
  )
}

export default function TablasFlota({ caso, zonas }: Props) {
  const [activa, setActiva] = useState<Pestana>('flota')
  const refs = useRef<Partial<Record<Pestana, HTMLButtonElement | null>>>({})
  const descartadas = caso.recomendacion?.descartadas ?? caso.descartes
  const pestanas: [Pestana, string][] = [
    ['flota', `Flota (${caso.flota.length})`],
    ['elegibles', `Elegibles (${caso.elegibles.length})`],
    ['descartadas', `Descartadas (${descartadas.length})`],
  ]
  // Patrón WAI-ARIA de pestañas: flechas, Inicio y Fin; solo la pestaña activa entra en el Tab.
  const alTeclear = (e: KeyboardEvent, i: number) => {
    const n = pestanas.length
    const destino =
      e.key === 'ArrowRight' ? (i + 1) % n
      : e.key === 'ArrowLeft' ? (i - 1 + n) % n
      : e.key === 'Home' ? 0
      : e.key === 'End' ? n - 1
      : null
    if (destino === null) return
    e.preventDefault()
    const id = pestanas[destino][0]
    setActiva(id)
    refs.current[id]?.focus()
  }
  return (
    <section className="pestanas" aria-label="Detalle de la flota">
      <div role="tablist" className="pestanas-lista">
        {pestanas.map(([id, texto], i) => (
          <button
            key={id}
            role="tab"
            ref={(el) => {
              refs.current[id] = el
            }}
            tabIndex={activa === id ? 0 : -1}
            type="button"
            id={`pestana-${id}`}
            aria-selected={activa === id}
            aria-controls={`panel-${id}`}
            className={activa === id ? 'activa' : ''}
            onClick={() => setActiva(id)}
            onKeyDown={(e) => alTeclear(e, i)}
          >
            {texto}
          </button>
        ))}
      </div>
      <Panel id="flota" activa={activa}>
        {activa === 'flota' && (
          <table>
            <thead>
              <tr>
                <th>Móvil</th>
                <th>Tipo</th>
                <th>Estado</th>
                <th>Zona</th>
                <th className="num">Min. para liberarse</th>
              </tr>
            </thead>
            <tbody>
              {caso.flota.map((m) => (
                <tr key={m.id_movil}>
                  <td className="mono">{m.id_movil}</td>
                  <td>{m.tipo_movil}</td>
                  <td>
                    {etiquetaEstado(m.estado)}
                    {m.reservada && <span className="etiqueta-pequena"> · reservada</span>}
                  </td>
                  <td>{nombreZona(m.id_zona_actual, zonas)}</td>
                  <td className="num">
                    {m.min_para_liberarse === null ? 'desconocido' : minutos(m.min_para_liberarse)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
      <Panel id="elegibles" activa={activa}>
        {activa === 'elegibles' && (
          <table>
            <thead>
              <tr>
                <th>Móvil</th>
                <th>Tipo</th>
                <th>Estado</th>
                <th>Zona de origen</th>
                <th className="num">Viaje</th>
                <th className="num">Llegada</th>
                <th className="num">Distancia</th>
                <th className="num">Costo</th>
              </tr>
            </thead>
            <tbody>
              {caso.elegibles.map((e) => (
                <tr key={e.id_movil}>
                  <td className="mono">{e.id_movil}</td>
                  <td>{e.tipo_movil}</td>
                  <td>{etiquetaEstado(e.estado)}</td>
                  <td>{nombreZona(e.zona_origen, zonas)}</td>
                  <td className="num">
                    {minutos(e.viaje_min)} <InsigniaIA a={e} />
                  </td>
                  <td className="num">{minutos(e.llegada_min)}</td>
                  <td className="num">{kilometros(e.distancia_km)}</td>
                  <td className="num">{cop(e.costo)}</td>
                </tr>
              ))}
              {caso.elegibles.length === 0 && (
                <tr>
                  <td colSpan={8}>No hay móviles elegibles en este punto.</td>
                </tr>
              )}
            </tbody>
          </table>
        )}
      </Panel>
      <Panel id="descartadas" activa={activa}>
        {activa === 'descartadas' && (
          <table>
            <thead>
              <tr>
                <th>Móvil</th>
                <th>Tipo</th>
                <th>Motivo del descarte</th>
              </tr>
            </thead>
            <tbody>
              {descartadas.map((d, i) => (
                <tr key={`${d.id_movil}-${i}`}>
                  <td className="mono">{d.id_movil}</td>
                  <td>{d.tipo_movil}</td>
                  <td>{sustituirZonas(d.motivo, zonas)}</td>
                </tr>
              ))}
              {descartadas.length === 0 && (
                <tr>
                  <td colSpan={3}>No hay móviles descartadas.</td>
                </tr>
              )}
            </tbody>
          </table>
        )}
      </Panel>
    </section>
  )
}
