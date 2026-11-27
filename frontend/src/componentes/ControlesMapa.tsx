// Controles de Leaflet en español: zoom con «Acercar»/«Alejar» y atribución sin el prefijo «Leaflet».
// Se usan con `zoomControl={false}` y `attributionControl={false}` en el MapContainer.
import { AttributionControl, ZoomControl } from 'react-leaflet'

/** Atribución exigida por OpenStreetMap, en español y con enlace a su aviso de derechos. */
export const ATRIBUCION_OSM =
  '&copy; colaboradores de <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'

export default function ControlesMapa() {
  return (
    <>
      <ZoomControl position="topleft" zoomInTitle="Acercar" zoomOutTitle="Alejar" />
      <AttributionControl position="bottomright" prefix={false} />
    </>
  )
}
