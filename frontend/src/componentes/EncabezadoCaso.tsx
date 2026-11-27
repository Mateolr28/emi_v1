import type { Ref } from 'react'
import { DESCRIPCION_CODIGO, etiquetaTipoPunto } from '../etiquetas'
import { instanteEscenario, minutos } from '../formato'
import type { Caso } from '../tipos'
import { lugarSolicitud } from '../zonas'
import { InsigniaCodigo } from './Cola'

interface Props {
  caso: Caso
  /** El título recibe el foco al abrir el caso (tabIndex -1). */
  refTitulo?: Ref<HTMLHeadingElement>
}

export default function EncabezadoCaso({ caso, refTitulo }: Props) {
  const sol = caso.solicitud
  return (
    <header className="caso-encabezado">
      <h2 ref={refTitulo} tabIndex={-1}>
        Solicitud {sol.id_solicitud} <InsigniaCodigo codigo={caso.codigo_vigente} />
      </h2>
      <p className="caso-codigo">
        {DESCRIPCION_CODIGO[caso.codigo_vigente] ?? `Código ${caso.codigo_vigente}`}
        {sol.codigo_inicial !== caso.codigo_vigente && <> (inicial: {sol.codigo_inicial})</>}
      </p>
      <dl className="datos-caso">
        <div>
          <dt>Objetivo</dt>
          <dd>{minutos(caso.objetivo_min)}</dd>
        </div>
        <div>
          <dt>Minutos transcurridos</dt>
          <dd>{minutos(caso.minuto - sol.minuto_llegada)}</dd>
        </div>
        <div>
          <dt>Tipo de punto</dt>
          <dd>
            {etiquetaTipoPunto(caso.tipo_punto)} (punto {caso.orden})
          </dd>
        </div>
        <div>
          <dt>Instante</dt>
          <dd>{instanteEscenario(caso.instante)}</dd>
        </div>
      </dl>
      <p>
        <strong>{sol.motivo_consulta}</strong> · {sol.discriminador}
        {caso.modalidad === 'ASISTIDA' && caso.posible_traslado === true && (
          <>
            {' '}
            <span className="insignia traslado" title="Motivo o discriminador que sugiere un posible traslado (D06)">
              Posible traslado
            </span>
          </>
        )}
      </p>
      <p className="detalle">{lugarSolicitud(sol)}</p>
    </header>
  )
}
