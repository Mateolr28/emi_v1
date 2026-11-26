import { useMemo } from 'react'
import { ordenarCola } from '../etiquetas'
import { numero } from '../formato'
import type { Escenario, SolicitudCola } from '../tipos'
import { lugarSolicitud } from '../zonas'

export interface EstadoCarga<T> {
  cargando: boolean
  error: string | null
  datos: T | null
}

interface Props {
  escenarios: EstadoCarga<Escenario[]>
  idEscenario: string
  onEscenario: (id: string) => void
  solicitudes: EstadoCarga<SolicitudCola[]>
  abierta: string | null
  /** Ids de solicitud ya decididas en esta sesión. */
  decididas: Set<string>
  /** Envío en curso o incierto: no se puede cambiar de escenario ni de solicitud. */
  ocupado: boolean
  onAbrir: (s: SolicitudCola) => void
  onReintentar: () => void
}

export function InsigniaCodigo({ codigo }: { codigo: string }) {
  return (
    <span className={`insignia codigo-${codigo}`} title={`Código ${codigo}`}>
      {codigo}
    </span>
  )
}

export default function Cola({
  escenarios,
  idEscenario,
  onEscenario,
  solicitudes,
  abierta,
  decididas,
  ocupado,
  onAbrir,
  onReintentar,
}: Props) {
  const ordenadas = useMemo(() => ordenarCola(solicitudes.datos ?? []), [solicitudes.datos])
  const actual = escenarios.datos?.find((e) => e.id_escenario === idEscenario)
  return (
    <aside className="cola" aria-label="Cola de solicitudes">
      <h2>Cola de solicitudes</h2>
      <label htmlFor="escenario" className="etiqueta-campo">
        Escenario
      </label>
      <select
        id="escenario"
        value={idEscenario}
        onChange={(e) => onEscenario(e.target.value)}
        disabled={!escenarios.datos || ocupado}
      >
        {(escenarios.datos ?? [{ id_escenario: idEscenario, nombre: '…' } as Escenario]).map((e) => (
          <option key={e.id_escenario} value={e.id_escenario}>
            {e.id_escenario} · {e.nombre}
          </option>
        ))}
      </select>
      {escenarios.error && (
        <p className="aviso-error" role="alert">
          {escenarios.error}{' '}
          <button type="button" className="enlace" onClick={onReintentar}>
            Reintentar
          </button>
        </p>
      )}
      {actual && <p className="descripcion-escenario">{actual.descripcion}</p>}

      <p className="subtitulo">
        Ordenadas por gravedad (R01): código 01, 02, 07, 03, 06 y luego minuto de llegada.
      </p>
      {solicitudes.cargando && <p className="estado-carga">Cargando solicitudes…</p>}
      {solicitudes.error && (
        <p className="aviso-error" role="alert">
          {solicitudes.error}{' '}
          <button type="button" className="enlace" onClick={onReintentar}>
            Reintentar
          </button>
        </p>
      )}
      {ocupado && (
        <p className="aviso-info">Hay una decisión en curso: la cola se habilita al terminar.</p>
      )}
      <ul className="lista-cola">
        {ordenadas.map((s) => (
          <li key={s.id_solicitud}>
            <button
              type="button"
              className={`item-cola${abierta === s.id_solicitud ? ' activo' : ''}`}
              onClick={() => onAbrir(s)}
              disabled={ocupado}
              aria-current={abierta === s.id_solicitud ? 'true' : undefined}
            >
              <span className="item-cola-cabecera">
                <InsigniaCodigo codigo={s.codigo} />
                <span className="item-cola-id">{s.id_solicitud}</span>
                {decididas.has(s.id_solicitud) && (
                  <span className="insignia decidida" title="Ya hay una decisión guardada en esta sesión">
                    Decidida
                  </span>
                )}
                <span className="item-cola-minuto">min {numero(s.minuto_llegada, 1)}</span>
              </span>
              <span className="item-cola-motivo">{s.motivo_consulta}</span>
              <span className="item-cola-detalle">{s.discriminador}</span>
              <span className="item-cola-detalle">{lugarSolicitud(s)}</span>
            </button>
          </li>
        ))}
      </ul>
      {!solicitudes.cargando && !solicitudes.error && ordenadas.length === 0 && (
        <p className="estado-carga">Este escenario no tiene solicitudes.</p>
      )}
    </aside>
  )
}
