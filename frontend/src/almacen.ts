import type { CuerpoDecision, RespuestaDecision } from './tipos'

// Decisiones de ESTA sesión (pestaña), guardadas en sessionStorage. Sirven para:
//  - reabrir en solo lectura un punto ya decidido (sin nueva deliberación ni cronómetro),
//  - marcar «Decidida» en la cola,
//  - reintentar con el cuerpo idéntico si la pestaña se recargó con un envío incierto
//    (cuerpo guardado ANTES de enviar, sin respuesta todavía).
// El almacén lleva el id de sesión: si la sesión cambia (p. ej. pestaña duplicada), se ignora.

const CLAVE = 'torre.decisiones'

export interface RegistroDecision {
  id_decision: string
  cuerpo: CuerpoDecision
  /** null mientras no se haya recibido un 200/201. */
  respuesta: RespuestaDecision | null
}

interface Contenido {
  id_sesion: string
  mapa: Record<string, RegistroDecision>
}

export const claveDecision = (idSolicitud: string, orden: number) => `${idSolicitud}|${orden}`

function leer(idSesion: string): Contenido {
  try {
    const crudo = sessionStorage.getItem(CLAVE)
    if (crudo) {
      const c = JSON.parse(crudo) as Partial<Contenido> | null
      if (c && c.id_sesion === idSesion && c.mapa && typeof c.mapa === 'object') {
        return { id_sesion: idSesion, mapa: c.mapa }
      }
    }
  } catch {
    // almacenamiento no disponible o corrupto: se parte de cero
  }
  return { id_sesion: idSesion, mapa: {} }
}

function escribir(c: Contenido) {
  try {
    sessionStorage.setItem(CLAVE, JSON.stringify(c))
  } catch {
    // sin almacenamiento: la app sigue funcionando, solo sin reapertura tras recargar
  }
}

export function leerRegistro(
  idSesion: string,
  idSolicitud: string,
  orden: number,
): RegistroDecision | null {
  const r = leer(idSesion).mapa[claveDecision(idSolicitud, orden)]
  return r && r.cuerpo && typeof r.id_decision === 'string' ? r : null
}

/** Guarda el cuerpo ANTES de enviar. */
export function guardarCuerpo(cuerpo: CuerpoDecision) {
  const c = leer(cuerpo.id_sesion)
  c.mapa[claveDecision(cuerpo.id_solicitud, cuerpo.orden)] = {
    id_decision: cuerpo.id_decision,
    cuerpo,
    respuesta: null,
  }
  escribir(c)
}

export function guardarRespuesta(cuerpo: CuerpoDecision, respuesta: RespuestaDecision) {
  const c = leer(cuerpo.id_sesion)
  c.mapa[claveDecision(cuerpo.id_solicitud, cuerpo.orden)] = {
    id_decision: cuerpo.id_decision,
    cuerpo,
    respuesta,
  }
  escribir(c)
}

/** Descarta un cuerpo sin respuesta (el servidor lo rechazó de forma definitiva). */
export function olvidarCuerpo(cuerpo: CuerpoDecision) {
  const c = leer(cuerpo.id_sesion)
  const k = claveDecision(cuerpo.id_solicitud, cuerpo.orden)
  if (c.mapa[k] && c.mapa[k].respuesta === null && c.mapa[k].id_decision === cuerpo.id_decision) {
    delete c.mapa[k]
    escribir(c)
  }
}

/** Ids de solicitud con al menos un punto decidido (con respuesta) en esta sesión. */
export function solicitudesDecididas(idSesion: string): Set<string> {
  const ids = new Set<string>()
  for (const [k, r] of Object.entries(leer(idSesion).mapa)) {
    if (r && r.respuesta) ids.add(k.slice(0, k.lastIndexOf('|')))
  }
  return ids
}
