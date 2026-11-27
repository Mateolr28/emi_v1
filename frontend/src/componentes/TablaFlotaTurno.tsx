import { etiquetaEstado } from '../etiquetas'
import { minutos } from '../formato'
import type { MovilTurno } from '../tipos'
import { nombreZona, type MapaZonas } from '../zonas'

interface Props {
  flota: MovilTurno[]
  total: number
  zonas: MapaZonas
}

const ETIQUETA_SERVICIO: Record<string, string> = {
  EN_RUTA: 'en ruta',
  EN_ATENCION: 'en atención',
  EN_TRASLADO: 'en traslado',
}

export default function TablaFlotaTurno({ flota, total, zonas }: Props) {
  return (
    <section className="pestanas" aria-label="Flota del turno">
      <h3 className="titulo-tabla">
        Flota ({flota.length} de {total})
      </h3>
      <div className="tabla-scroll">
        <table>
          <thead>
            <tr>
              <th>Móvil</th>
              <th>Tipo</th>
              <th>Estado</th>
              <th>Zona</th>
              <th>Servicio actual</th>
              <th className="num">Min. para liberarse</th>
            </tr>
          </thead>
          <tbody>
            {flota.map((m) => (
              <tr key={m.id_movil}>
                <td className="mono">{m.id_movil}</td>
                <td>{m.tipo_movil}</td>
                <td>
                  {etiquetaEstado(m.estado)}
                  {m.reservada_para && (
                    <span className="etiqueta-pequena"> · reservada para {m.reservada_para}</span>
                  )}
                </td>
                <td>{nombreZona(m.id_zona_actual, zonas)}</td>
                <td>
                  {m.servicio_actual
                    ? `${m.servicio_actual.id_llamada} (${
                        ETIQUETA_SERVICIO[m.servicio_actual.estado] ??
                        etiquetaEstado(m.servicio_actual.estado).toLowerCase()
                      })`
                    : '—'}
                </td>
                <td className="num">
                  {m.min_para_liberarse === null ? 'desconocido' : minutos(m.min_para_liberarse)}
                </td>
              </tr>
            ))}
            {flota.length === 0 && (
              <tr>
                <td colSpan={6}>Ninguna móvil coincide con los filtros.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  )
}
