import { useMemo } from 'react'
import 'leaflet/dist/leaflet.css'
import { MapContainer, Marker, TileLayer, Tooltip } from 'react-leaflet'
import ControlesMapa, { ATRIBUCION_OSM } from './ControlesMapa'
import { etiquetaEstado } from '../etiquetas'
import { CENTRO, iconoDeSolicitud, iconoMovil } from '../marcadores'
import Encuadre from './Encuadre'
import { colocarMoviles, type PuntoMovil } from '../colocacion'
import type { Caso } from '../tipos'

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
        <MapContainer
          center={CENTRO}
          zoom={12}
          scrollWheelZoom
          className="mapa"
          zoomControl={false}
          attributionControl={false}
        >
          <ControlesMapa />
          <TileLayer
            url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
            attribution={ATRIBUCION_OSM}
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
        Posiciones aproximadas en centroides de zona; sin rutas ni tráfico en vivo (el tráfico es un
        factor horario ficticio). El mapa base requiere internet. La información de los marcadores también está en las tablas de la flota.
      </p>
    </div>
  )
}
