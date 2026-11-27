import { useState } from 'react'
import type { Eleccion } from '../decision'
import { etiquetaEstado, etiquetaRol } from '../etiquetas'
import { cop, kilometros, minutos } from '../formato'
import type { Elegible, MovilElegida } from '../tipos'
import { nombreZona, type MapaZonas } from '../zonas'
import InsigniaIA from './InsigniaIA'

interface Props {
  elegibles: Elegible[]
  eleccion: Eleccion
  zonas: MapaZonas
  /** En códigos 01/02 se puede armar un plan VMD + ambulancia (hasta 2 móviles). */
  permitirPlan: boolean
  deshabilitado: boolean
  onCambiar: (moviles: MovilElegida[]) => void
}

/** Tabla de elegibles ordenada por id (sin ranking). La persona marca móvil(es) y rol. */
export default function SelectorMoviles({
  elegibles,
  eleccion,
  zonas,
  permitirPlan,
  deshabilitado,
  onCambiar,
}: Props) {
  const [roles, setRoles] = useState<Record<string, string>>({})
  const filas = [...elegibles].sort((a, b) => a.id_movil.localeCompare(b.id_movil))
  const seleccion = eleccion.fuente === 'propia' ? eleccion.moviles : []
  const rolDe = (e: Elegible) => roles[e.id_movil] ?? e.roles_permitidos[0]

  const alternar = (e: Elegible) => {
    const ya = seleccion.some((m) => m.id_movil === e.id_movil)
    if (ya) {
      onCambiar(seleccion.filter((m) => m.id_movil !== e.id_movil))
    } else if (permitirPlan) {
      onCambiar([...seleccion, { id_movil: e.id_movil, rol: rolDe(e) }])
    } else {
      onCambiar([{ id_movil: e.id_movil, rol: rolDe(e) }])
    }
  }

  const cambiarRol = (e: Elegible, rol: string) => {
    setRoles((r) => ({ ...r, [e.id_movil]: rol }))
    if (seleccion.some((m) => m.id_movil === e.id_movil)) {
      onCambiar(seleccion.map((m) => (m.id_movil === e.id_movil ? { ...m, rol } : m)))
    }
  }

  return (
    <div className="tabla-scroll selector">
      {permitirPlan && (
        <p className="ayuda">
          Puede elegir una móvil, o armar un plan de dos móviles: una VMD como primer respondiente
          más una ambulancia (máximo 2).
        </p>
      )}
      <table>
        <thead>
          <tr>
            <th>Elegir</th>
            <th>Móvil</th>
            <th>Estado y zona</th>
            <th>Rol</th>
            <th className="num">Viaje</th>
            <th className="num">Llegada</th>
            <th className="num">Distancia</th>
            <th className="num">Costo</th>
          </tr>
        </thead>
        <tbody>
          {filas.map((e) => {
            const marcada = seleccion.some((m) => m.id_movil === e.id_movil)
            const sinRol = e.roles_permitidos.length === 0
            const lleno = permitirPlan && seleccion.length >= 2 && !marcada
            return (
              <tr key={e.id_movil} className={marcada ? 'fila-marcada' : ''}>
                <td>
                  <input
                    type="checkbox"
                    aria-label={`Elegir ${e.id_movil}`}
                    checked={marcada}
                    disabled={deshabilitado || sinRol || lleno}
                    onChange={() => alternar(e)}
                  />
                </td>
                <td>
                  <span className="mono">{e.id_movil}</span> ({e.tipo_movil})
                </td>
                <td>
                  {etiquetaEstado(e.estado)}
                  <br />
                  <span className="detalle">{nombreZona(e.zona_origen, zonas)}</span>
                </td>
                <td>
                  {sinRol ? (
                    <span className="detalle">Sin rol permitido</span>
                  ) : e.roles_permitidos.length === 1 ? (
                    etiquetaRol(e.roles_permitidos[0])
                  ) : (
                    <select
                      aria-label={`Rol de ${e.id_movil}`}
                      value={rolDe(e)}
                      disabled={deshabilitado}
                      onChange={(ev) => cambiarRol(e, ev.target.value)}
                    >
                      {e.roles_permitidos.map((r) => (
                        <option key={r} value={r}>
                          {etiquetaRol(r)}
                        </option>
                      ))}
                    </select>
                  )}
                </td>
                <td className="num">
                  {minutos(e.viaje_min)} <InsigniaIA a={e} />
                </td>
                <td className="num">{minutos(e.llegada_min)}</td>
                <td className="num">{kilometros(e.distancia_km)}</td>
                <td className="num">{cop(e.costo)}</td>
              </tr>
            )
          })}
          {filas.length === 0 && (
            <tr>
              <td colSpan={8}>No hay móviles elegibles en este punto.</td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  )
}
