import L from 'leaflet'
import type { MovilFlota } from './tipos'

export const CENTRO: [number, number] = [6.2518, -75.5636] // Valle de Aburrá

const OCUPADAS = ['EN_RUTA', 'EN_ATENCION', 'EN_TRASLADO']

export function claseEstado(m: MovilFlota): string {
  if (m.estado === 'FUERA_SERVICIO') return 'fuera'
  if (m.reservada) return 'reservada'
  if (OCUPADAS.includes(m.estado)) return 'ocupada'
  return 'libre'
}

// Íconos memoizados por (id, clase, resaltada). El contenido se crea con nodos del DOM y
// textContent: nunca se construye HTML con datos de la API.
const ICONOS = new Map<string, L.DivIcon>()

export function nodoTexto(texto: string): HTMLElement {
  const span = document.createElement('span')
  span.textContent = texto
  return span
}

export function iconoMovil(movil: MovilFlota, resaltada: boolean): L.DivIcon {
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
export function iconoDeSolicitud(): L.DivIcon {
  iconoSolicitud ??= L.divIcon({
    className: 'marcador-solicitud',
    html: nodoTexto('!'),
    iconSize: [34, 34],
    iconAnchor: [17, 17],
  })
  return iconoSolicitud
}


/**
 * Punto de la cola de un turno: insignia con el código; resaltado si es la llamada abierta.
 *
 * Crea un `DivIcon` (y su nodo DOM) NUEVO en cada llamada: Leaflet mueve el nodo `html` al
 * elemento de cada marcador, de modo que compartir un ícono entre dos marcadores dejaría el
 * primero vacío. Quien lo use debe memorizarlo por marcador (`useMemo` por llamada).
 */
export function iconoLlamada(codigo: string, seleccionada: boolean): L.DivIcon {
  return L.divIcon({
    className: `marcador-llamada codigo-${codigo}${seleccionada ? ' seleccionada' : ''}`,
    html: nodoTexto(codigo),
    iconSize: [26, 26],
    iconAnchor: [13, 13],
  })
}
