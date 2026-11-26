import type { Zona } from './tipos'

const PATRON_ZONA = /Z-[A-Z]{3}-\d{2}(?:-\d{2})?/g

export type MapaZonas = Map<string, Zona>

export function mapaDeZonas(zonas: Zona[]): MapaZonas {
  return new Map(zonas.map((z) => [z.id_zona, z]))
}

/** «03 - Manrique (Medellín)»; si la zona no se conoce, devuelve el id. */
export function nombreZona(id: string, zonas: MapaZonas): string {
  const z = zonas.get(id)
  return z ? `${z.comuna} (${z.municipio})` : id
}

/** Sustituye los IDs de zona de un texto por «comuna (municipio)». */
export function sustituirZonas(texto: string, zonas: MapaZonas): string {
  return texto.replace(PATRON_ZONA, (id) => nombreZona(id, zonas))
}

/** «comuna (municipio)» a partir de los datos de la solicitud; sin comuna usa el id de zona. */
export function lugarSolicitud(s: {
  comuna: string | null
  municipio: string | null
  id_zona: string
}): string {
  return `${s.comuna ?? s.id_zona}${s.municipio ? ` (${s.municipio})` : ''}`
}
