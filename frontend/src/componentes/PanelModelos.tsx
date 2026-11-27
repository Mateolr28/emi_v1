import { useEffect, useRef, useState, type KeyboardEvent as TeclaReact } from 'react'
import { createPortal } from 'react-dom'
import { obtenerModelos } from '../api'
import { minutos, numero } from '../formato'
import type { EstadoModelos, MetricasGrupo, ModeloIA } from '../tipos'

interface Props {
  onCerrar: () => void
}

const ROTULO_DATOS = 'Entrenado con datos ficticios; métricas de validación temporal; no son resultados productivos'
const EFECTOS =
  'El estimador puede cambiar qué regla aplica (R04, D02, cumplimiento) y el costo; nunca sus umbrales, la elegibilidad ni los roles.'
const FOCALIZABLES =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

function fechaCorte(iso: string | null) {
  const m = iso ? /^(\d{4})-(\d{2})-(\d{2})/.exec(iso) : null
  return m ? `${m[3]}/${m[2]}/${m[1]}` : '—'
}

/** Tabla compacta por código de clasificación: modelo puro, fórmula, híbrido y si el código usa IA. */
function TablaPorCodigo({ grupos }: { grupos: Record<string, MetricasGrupo> }) {
  const codigos = Object.keys(grupos)
  if (codigos.length === 0) return null
  return (
    <table className="tabla-compacta">
      <caption>MAE en la validación final por código (min)</caption>
      <thead>
        <tr>
          <th scope="col">Código</th>
          <th scope="col" className="num">
            Participaciones
          </th>
          <th scope="col" className="num">
            Modelo
          </th>
          <th scope="col" className="num">
            Fórmula
          </th>
          <th scope="col">Se usa</th>
        </tr>
      </thead>
      <tbody>
        {codigos.map((c) => {
          const g = grupos[c]
          const formula = g.mae_formula ?? g.mae_referencia
          return (
            <tr key={c}>
              <th scope="row">{c}</th>
              <td className="num">{g.n}</td>
              <td className="num">{minutos(g.mae_modelo)}</td>
              <td className="num">{minutos(formula)}</td>
              <td>{g.usa_ia ? 'IA' : 'Fórmula'}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function Segmentos({ estado }: { estado: EstadoModelos }) {
  const ia = estado.viaje_segmentos_ia ?? estado.viaje.segmentos_activos ?? []
  const formula = estado.viaje_segmentos_formula ?? []
  const sel = estado.viaje.seleccion_segmentos
  return (
    <div className="segmentos-ia">
      <p className="detalle">
        <strong>Segmentos con IA:</strong> {ia.length ? ia.join(', ') : 'ninguno'}
        {formula.length > 0 && <> · con la fórmula: {formula.join(', ')}</>}
        {estado.viaje_forzado && <> · modelo forzado (no supera a la fórmula)</>}
      </p>
      {sel && (
        <p className="detalle">
          Elegidos con una validación temporal interna del entrenamiento (desde el {fechaCorte(sel.corte_interno)}):{' '}
          {Object.entries(sel.grupos)
            .map(
              ([g, x]) =>
                `${g === 'urgente' ? 'urgentes' : 'no urgentes'} (${x.codigos.join(', ')}): modelo ${minutos(x.mae_modelo)} frente a fórmula ${minutos(x.mae_formula)}`,
            )
            .join('; ')}
          .
        </p>
      )}
    </div>
  )
}

function Modelo({
  titulo,
  m,
  enUso,
  children,
}: {
  titulo: string
  m: ModeloIA
  enUso: string
  children?: React.ReactNode
}) {
  const mejora = m.mejora
  const hibrido = m.mae_hibrido !== undefined && m.mae_hibrido !== null
  return (
    <section className="modelo-ia" aria-label={titulo}>
      <h3>
        {titulo}{' '}
        <span className={`insignia ${m.activo ? 'decidida' : 'inactivo'}`}>
          {m.activo ? 'Activo' : 'Inactivo'}
        </span>
      </h3>
      <p className="detalle">{enUso}</p>
      {!m.activo && m.motivo && <p className="nota-advertencia">Motivo: {m.motivo}</p>}
      {m.corte ? (
        <dl className="cifras">
          <div>
            <dt>Fecha de corte</dt>
            <dd>{fechaCorte(m.corte)}</dd>
          </div>
          <div>
            <dt>Entrenamiento</dt>
            <dd>{m.n_entrenamiento ?? '—'} participaciones</dd>
          </div>
          <div>
            <dt>Validación</dt>
            <dd>{m.n_validacion ?? '—'} participaciones</dd>
          </div>
          <div>
            <dt>{hibrido ? 'MAE del híbrido (el que se usa)' : 'MAE del modelo'}</dt>
            <dd>{minutos(m.mae_modelo)}</dd>
          </div>
          {hibrido && (
            <div>
              <dt>MAE del modelo puro</dt>
              <dd>{minutos(m.mae_modelo_puro)}</dd>
            </div>
          )}
          <div>
            <dt>MAE de la referencia</dt>
            <dd>{minutos(m.mae_referencia)}</dd>
          </div>
          {hibrido && m.mae_referencia_fuerte !== null && m.mae_referencia_fuerte !== undefined && (
            <div>
              <dt>MAE de la mediana del cociente por código</dt>
              <dd>{minutos(m.mae_referencia_fuerte)}</dd>
            </div>
          )}
          <div>
            <dt>Mejora</dt>
            <dd>
              {mejora === null ? '—' : minutos(mejora)}
              {m.mejora_pct !== null && m.mejora_pct !== undefined && <> ({numero(m.mejora_pct, 1)} %)</>}
            </dd>
          </div>
        </dl>
      ) : (
        <p className="detalle">Sin métricas: el modelo no se ha entrenado.</p>
      )}
      {m.referencia && <p className="detalle">Referencia: {m.referencia}.</p>}
      {m.id_modelo && <p className="detalle">Modelo {m.id_modelo}</p>}
      {children}
    </section>
  )
}

/** Mientras el panel está abierto, el resto de la página queda `inert` (sin foco ni clics). */
function useFondoInerte(contenedor: HTMLElement) {
  useEffect(() => {
    const afectados = Array.from(document.body.children).filter(
      (el): el is HTMLElement => el !== contenedor && el instanceof HTMLElement && !el.inert,
    )
    afectados.forEach((el) => (el.inert = true))
    return () => afectados.forEach((el) => (el.inert = false))
  }, [contenedor])
}

/** Panel «Modelos IA»: estado y métricas de validación (sin gráficas; eso llega en F8). Diálogo
 * modal: el foco queda atrapado, el fondo es inert y al cerrar el foco vuelve al botón que lo abrió. */
export default function PanelModelos({ onCerrar }: Props) {
  const [estado, setEstado] = useState<EstadoModelos | null>(null)
  const [error, setError] = useState<string | null>(null)
  const cerrar = useRef<HTMLButtonElement>(null)
  const dialogo = useRef<HTMLDivElement>(null)
  const alCerrar = useRef(onCerrar)
  useEffect(() => {
    alCerrar.current = onCerrar   // el efecto de Escape no se vuelve a armar si cambia la función
  })
  // Botón que abrió el panel (se captura en el primer render, antes de mover el foco).
  const [origen] = useState<Element | null>(() => document.activeElement)
  // Contenedor del portal: se crea suelto y se une al <body> en un efecto (sin restos con StrictMode).
  const [contenedor] = useState<HTMLElement>(() => {
    const el = document.createElement('div')
    el.dataset.panel = 'modelos'
    return el
  })
  useEffect(() => {
    document.body.appendChild(contenedor)
    return () => contenedor.remove()
  }, [contenedor])
  useFondoInerte(contenedor)

  useEffect(() => {
    let vivo = true
    obtenerModelos()
      .then((d) => vivo && setEstado(d))
      .catch((e: unknown) => vivo && setError(e instanceof Error ? e.message : 'Ocurrió un error inesperado.'))
    return () => {
      vivo = false
    }
  }, [])

  useEffect(() => {
    cerrar.current?.focus()
    const alTeclear = (e: KeyboardEvent) => e.key === 'Escape' && alCerrar.current()
    window.addEventListener('keydown', alTeclear)
    return () => {
      window.removeEventListener('keydown', alTeclear)
      if (origen instanceof HTMLElement && origen.isConnected) origen.focus() // devuelve el foco
    }
  }, [origen])

  const atrapar = (e: TeclaReact<HTMLDivElement>) => {
    if (e.key !== 'Tab' || !dialogo.current) return
    const items = Array.from(dialogo.current.querySelectorAll<HTMLElement>(FOCALIZABLES))
    if (items.length === 0) return
    const primero = items[0]
    const ultimo = items[items.length - 1]
    const activo = document.activeElement
    if (e.shiftKey && (activo === primero || !dialogo.current.contains(activo))) {
      e.preventDefault()
      ultimo.focus()
    } else if (!e.shiftKey && (activo === ultimo || !dialogo.current.contains(activo))) {
      e.preventDefault()
      primero.focus()
    }
  }

  return createPortal(
    <div className="superposicion" onClick={() => alCerrar.current()}>
      <div
        ref={dialogo}
        className="dialogo"
        role="dialog"
        aria-modal="true"
        aria-labelledby="titulo-modelos"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={atrapar}
      >
        <header className="dialogo-cabecera">
          <h2 id="titulo-modelos">Modelos IA</h2>
          <button type="button" ref={cerrar} className="boton-secundario" onClick={onCerrar}>
            Cerrar
          </button>
        </header>
        <p className="rotulo-demo-panel">Demo académica con datos ficticios</p>
        <p className="aviso-datos">{estado?.rotulo ?? ROTULO_DATOS}</p>
        {error ? (
          <p className="aviso-error" role="alert">
            {error}
          </p>
        ) : !estado ? (
          <p className="estado-carga">Cargando modelos…</p>
        ) : (
          <>
            <p className="detalle">{estado.alcance}</p>
            <p className="detalle">{estado.efectos ?? EFECTOS}</p>
            {estado.modo_viaje_valor_invalido != null && (
              <p className="nota-advertencia">
                La variable de modo tiene un valor desconocido («{estado.modo_viaje_valor_invalido}»): se usa la
                fórmula.
              </p>
            )}
            <Modelo
              titulo="Tiempo de viaje"
              m={estado.viaje}
              enUso={
                estado.viaje_en_uso === 'modelo'
                  ? 'En uso: modelo IA' +
                    (estado.viaje_forzado ? ' (forzado)' : ' en los segmentos activos y fórmula en el resto') +
                    ' (modo «' + estado.modo_viaje + '»)'
                  : 'En uso: fórmula valle × factor (modo «' + estado.modo_viaje + '»)'
              }
            >
              <Segmentos estado={estado} />
              <TablaPorCodigo grupos={estado.viaje.por_codigo} />
            </Modelo>
            <Modelo
              titulo="Duración operativa"
              m={estado.duracion}
              enUso={
                estado.duracion_en_uso === 'modelo'
                  ? 'En uso en la simulación de turno: modelo IA'
                  : 'En uso en la simulación de turno: mediana histórica'
              }
            />
          </>
        )}
      </div>
    </div>,
    contenedor,
  )
}
