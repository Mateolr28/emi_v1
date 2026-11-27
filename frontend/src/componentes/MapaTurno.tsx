import { useMemo } from 'react'
import 'leaflet/dist/leaflet.css'
import { MapContainer, Marker, TileLayer, Tooltip } from 'react-leaflet'
import ControlesMapa, { ATRIBUCION_OSM } from './ControlesMapa'
import { colocarLlamadas, colocarMoviles } from '../colocacion'
import { etiquetaEstado } from '../etiquetas'
import { CENTRO, iconoDeSolicitud, iconoLlamada, iconoMovil } from '../marcadores'
import type { LlamadaCola, MovilTurno } from '../tipos'
import { aMovilFlota } from '../turnoLogica'
import Encuadre from './Encuadre'

interface Props {
  /** Móviles ya filtradas por tipo y estado. */
  flota: MovilTurno[]
  /** Llamadas de la cola ya filtradas por código. */
  llamadas: LlamadaCola[]
  /** Llamada abierta (siempre se dibuja, aunque su código esté filtrado). */
  seleccionada: LlamadaCola | null
  resaltadas: string[]
}

/** Un marcador por llamada con SU ícono (un nodo DOM por marcador: no se comparte entre llamadas). */
function MarcadorLlamada({ llamada, lat, lon }: { llamada: LlamadaCola; lat: number; lon: number }) {
  const icono = useMemo(() => iconoLlamada(llamada.codigo, false), [llamada.codigo])
  return (
    <Marker position={[lat, lon]} icon={icono} zIndexOffset={500} keyboard={false}>
      <Tooltip>
        Llamada {llamada.id_llamada} · código {llamada.codigo} · {llamada.motivo_consulta}
      </Tooltip>
    </Marker>
  )
}

export default function MapaTurno({ flota, llamadas, seleccionada, resaltadas }: Props) {
  const moviles = useMemo(
    () => colocarMoviles(flota.map(aMovilFlota), seleccionada?.id_zona ?? ''),
    [flota, seleccionada?.id_zona],
  )
  const pendientes = useMemo(() => {
    const otras = llamadas.filter((l) => l.id_llamada !== seleccionada?.id_llamada)
    return colocarLlamadas(otras)
  }, [llamadas, seleccionada])
  const posSeleccionada: [number, number] | null =
    seleccionada && seleccionada.lat !== null && seleccionada.lon !== null
      ? [seleccionada.lat, seleccionada.lon]
      : null
  const elegidas = moviles
    .filter((p) => resaltadas.includes(p.movil.id_movil))
    .map((p): [number, number] => [p.lat, p.lon])

  return (
    <div className="mapa-contenedor">
      <div role="region" aria-label="Mapa táctico del turno">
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
          <Encuadre solicitud={posSeleccionada} elegidas={elegidas} />
          {moviles.map(({ movil, lat, lon }) => {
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
                  {movil.reservada ? ` · reservada para ${movil.reservada}` : ''}
                </Tooltip>
              </Marker>
            )
          })}
          {pendientes.map(({ llamada, lat, lon }) => (
            <MarcadorLlamada key={llamada.id_llamada} llamada={llamada} lat={lat} lon={lon} />
          ))}
          {posSeleccionada && seleccionada && (
            <Marker
              position={posSeleccionada}
              icon={iconoDeSolicitud()}
              zIndexOffset={1000}
              keyboard={false}
            >
              <Tooltip permanent direction="top" offset={[0, -16]}>
                Llamada {seleccionada.id_llamada}
              </Tooltip>
            </Marker>
          )}
        </MapContainer>
      </div>
      <div className="leyenda" role="group" aria-label="Leyenda del mapa">
        <strong>Leyenda</strong>
        <ul>
          <li>
            <span className="mini marcador-solicitud-mini">!</span> Llamada abierta
          </li>
          <li>
            <span className="mini marcador-llamada-mini codigo-01">01</span> Llamada en la cola
            (color por código)
          </li>
          <li>
            <span className="mini tipo-TAM est-libre" /> Móvil libre (TAM, TAB, VMD por color)
          </li>
          <li>
            <span className="mini tipo-TAM est-ocupada" /> Ocupada (borde discontinuo)
          </li>
          <li>
            <span className="mini tipo-TAM est-fuera" /> Fuera de servicio
          </li>
        </ul>
      </div>
      <p className="nota-mapa">
        Posiciones aproximadas en centroides de zona; sin rutas ni tráfico en vivo (el tráfico es un
        factor horario ficticio). El mapa base requiere internet. La información de los marcadores también está en las tablas.
      </p>
    </div>
  )
}
