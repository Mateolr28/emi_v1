import type { MovilFlota } from './tipos'

export interface PuntoMovil {
  movil: MovilFlota
  lat: number
  lon: number
}

/** Reparte en abanico (anillo) las móviles que comparten zona; la solicitud ocupa el centro. */
export function colocarMoviles(flota: MovilFlota[], zonaSolicitud: string): PuntoMovil[] {
  const porZona = new Map<string, MovilFlota[]>()
  for (const m of flota) {
    if (m.lat === null || m.lon === null) continue
    const g = porZona.get(m.id_zona_actual) ?? []
    g.push(m)
    porZona.set(m.id_zona_actual, g)
  }
  const salida: PuntoMovil[] = []
  for (const [zona, grupo] of porZona) {
    const compartida = grupo.length > 1 || zona === zonaSolicitud
    grupo.forEach((movil, i) => {
      const lat = movil.lat as number
      const lon = movil.lon as number
      if (!compartida) {
        salida.push({ movil, lat, lon })
        return
      }
      const radio = grupo.length > 6 ? 0.009 : 0.006
      const ang = (2 * Math.PI * i) / grupo.length - Math.PI / 2
      salida.push({
        movil,
        lat: lat + radio * Math.sin(ang),
        lon: lon + (radio * Math.cos(ang)) / Math.cos((lat * Math.PI) / 180),
      })
    })
  }
  return salida
}
