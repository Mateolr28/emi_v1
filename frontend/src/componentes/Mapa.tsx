import { useEffect, useMemo } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { MapContainer, Marker, TileLayer, Tooltip, useMap } from 'react-leaflet'
import { etiquetaEstado } from '../etiquetas'
import { colocarMoviles, type PuntoMovil } from '../colocacion'
import type { Caso, MovilFlota } from '../tipos'

const CENTRO: [number, number] = [6.2518, -75.5636] // Valle de Aburrá

const OCUPADAS = ['EN_RUTA', 'EN_ATENCION', 'EN_TRASLADO']

function claseEstado(m: MovilFlota): string {
  if (m.estado === 'FUERA_SERVICIO') return 'fuera'
  if (m.reservada) return 'reservada'
  if (OCUPADAS.includes(m.estado)) return 'ocupada'
  return 'libre'
}

// Íconos memoizados por (id, clase, resaltada). El contenido se crea con nodos del DOM y
// textContent: nunca se construye HTML con datos de la API.
const ICONOS = new Map<string, L.DivIcon>()

function nodoTexto(texto: string): HTMLElement {
  const span = document.createElement('span')
  span.textContent = texto
  return span
}

function iconoMovil(movil: MovilFlota, resaltada: boolean): L.DivIcon {
  const clase = `marcador-movil tipo-${movil.tipo_movil} est-${claseEstado(movil)}${
    resaltada ? ' resaltada' : ''
  }`
  const clave = `${movil.id_movil}|${clase}|${resaltada}`
  let icono = ICONOS.get(clave)
  if (!icono) {
    icono = L.divIcon({
      className: clase,
      html: nodoTexto(movil.id_movil.replace(/^MOV-/, '')),
      iconSize: [28, 28],
      iconAnchor: [14, 14],
    })
    ICONOS.set(clave, icono)
  }
  return icono
}

let iconoSolicitud: L.DivIcon | null = null
function iconoDeSolicitud(): L.DivIcon {
  iconoSolicitud ??= L.divIcon({
    className: 'marcador-solicitud',
    html: nodoTexto('!'),
    iconSize: [34, 34],
    iconAnchor: [17, 17],
  })
  return iconoSolicitud
}

/** Centra el mapa en la solicitud y en las móviles de la alternativa elegida. */
function Encuadre({
  solicitud,
  elegidas,
}: {
  solicitud: [number, number] | null
  elegidas: [number, number][]
}) {
  const map = useMap()
  const clave = JSON.stringify([solicitud, elegidas])
  useEffect(() => {
    const puntos = [...(solicitud ? [solicitud] : []), ...elegidas]
    if (puntos.length === 0) return
    if (puntos.length === 1) map.setView(puntos[0], 13)
    else map.fitBounds(L.latLngBounds(puntos), { padding: [40, 40], maxZoom: 14 })
    // `clave` resume solicitud y elegidas (los arreglos cambian de identidad en cada render)
  }, [map, clave]) // oxlint-disable-line react-hooks/exhaustive-deps
  return null
}

export function Leyenda() {
  return (
    <div className="leyenda" role="group" aria-label="Leyenda del mapa">
      <strong>Leyenda</strong>
      <ul>
        <li>
          <span className="mini marcador-solicitud-mini">!</span> Solicitud
        </li>
        <li>
          <span className="mini tipo-TAM est-libre" /> TAM
        </li>
        <li>
          <span className="mini tipo-TAB est-libre" /> TAB
        </li>
        <li>
          <span className="mini tipo-VMD est-libre" /> VMD
        </li>
        <li>
          <span className="mini tipo-TAM est-ocupada" /> Ocupada (borde discontinuo y rayas)
        </li>
        <li>
          <span className="mini tipo-TAM est-fuera" /> Fuera de servicio
        </li>
        <li>
          <span className="mini tipo-TAM est-reservada" /> Reservada
        </li>
        <li>
          <span className="mini tipo-TAM est-libre resaltada" /> Móvil elegida
        </li>
      </ul>
    </div>
  )
}

interface Props {
  caso: Caso
  resaltadas: string[]
}

export default function Mapa({ caso, resaltadas }: Props) {
  const puntos: PuntoMovil[] = useMemo(
    () => colocarMoviles(caso.flota, caso.solicitud.id_zona),
    [caso.flota, caso.solicitud.id_zona],
  )
  const sol = caso.solicitud
  const posSolicitud: [number, number] | null =
    sol.lat !== null && sol.lon !== null ? [sol.lat, sol.lon] : null
  const elegidas = puntos
    .filter((p) => resaltadas.includes(p.movil.id_movil))
    .map((p): [number, number] => [p.lat, p.lon])
  const sinPosicion = caso.flota.filter((m) => m.lat === null || m.lon === null).length
  return (
    <div className="mapa-contenedor">
      <div role="region" aria-label="Mapa táctico">
        <MapContainer center={CENTRO} zoom={12} scrollWheelZoom className="mapa">
          <TileLayer
            url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            maxZoom={19}
          />
          <Encuadre solicitud={posSolicitud} elegidas={elegidas} />
          {puntos.map(({ movil, lat, lon }) => {
            const resaltada = resaltadas.includes(movil.id_movil)
            return (
              <Marker
                key={movil.id_movil}
                position={[lat, lon]}
                icon={iconoMovil(movil, resaltada)}
                zIndexOffset={resaltada ? 800 : 0}
                keyboard={false}
              >
                <Tooltip>
                  {movil.id_movil} ({movil.tipo_movil}) · {etiquetaEstado(movil.estado)}
                  {movil.reservada ? ' · reservada' : ''}
                </Tooltip>
              </Marker>
            )
          })}
          {posSolicitud && (
            <Marker
              position={posSolicitud}
              icon={iconoDeSolicitud()}
              zIndexOffset={1000}
              keyboard={false}
            >
              <Tooltip permanent direction="top" offset={[0, -16]}>
                Solicitud {sol.id_solicitud}
              </Tooltip>
            </Marker>
          )}
        </MapContainer>
      </div>
      <Leyenda />
      {sinPosicion > 0 && (
        <p className="aviso-info">
          {sinPosicion} {sinPosicion === 1 ? 'móvil sin posición' : 'móviles sin posición'} en el
          mapa (figuran en las tablas).
        </p>
      )}
      <p className="nota-mapa">
        Posiciones aproximadas en centroides de zona; sin rutas ni tráfico en vivo. El mapa base
        requiere internet. La información de los marcadores también está en las tablas de la flota.
      </p>
    </div>
  )
}
