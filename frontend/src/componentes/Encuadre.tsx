import { useEffect } from 'react'
import L from 'leaflet'
import { useMap } from 'react-leaflet'

/** Centra el mapa en la solicitud y en las móviles de la alternativa elegida. */
export default function Encuadre({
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
