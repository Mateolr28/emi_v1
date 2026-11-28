// Vista «Indicadores» (F8): las gráficas de la app, en lugar de un tablero externo.
// Filtros en una fila arriba (aplican a las secciones de ensayos 1 a 4); carga manual con «Actualizar».
import { useMemo, useState } from 'react'
import { ROTULO_DEMO } from '../etiquetas'
import { horaLocal, numero, plural } from '../formato'
import {
  CODIGOS,
  descripcionModalidad,
  escenariosPresentes,
  filtrar,
  FILTROS_INICIALES,
  MODALIDAD_HUMANAS,
  MODALIDADES_FILTRO,
  ORIGENES,
  SIN_FILTROS,
  type Filtros,
} from '../indicadores'
import { useIndicadores } from '../useIndicadores'
import { AvisoRecarga } from './IndicadoresComunes'
import { SeccionBanco } from './SeccionBanco'
import SeccionClase from './SeccionClase'
import { SeccionComparacion } from './SeccionComparacion'
import SeccionEnsayos from './SeccionEnsayos'
import SeccionKmCosto from './SeccionKmCosto'
import { SeccionLineaBase } from './SeccionLineaBase'
import { SeccionModelos } from './SeccionModelos'
import SeccionR04 from './SeccionR04'

interface PropsFiltro {
  id: string
  etiqueta: string
  valor: string
  opciones: { valor: string; texto: string }[]
  onCambio: (v: string) => void
}

function Filtro({ id, etiqueta, valor, opciones, onCambio }: PropsFiltro) {
  return (
    <div className="filtro-ind">
      <label htmlFor={id}>{etiqueta}</label>
      <select id={id} value={valor} onChange={(e) => onCambio(e.target.value)}>
        <option value="">Todos</option>
        {opciones.map((o) => (
          <option key={o.valor} value={o.valor}>
            {o.texto}
          </option>
        ))}
      </select>
    </div>
  )
}

export default function IndicadoresVista({ idSesion }: { idSesion: string }) {
  const datos = useIndicadores()
  const [filtros, setFiltros] = useState<Filtros>(FILTROS_INICIALES)
  const todas = datos.decisiones.datos
  const visibles = useMemo(() => (todas ? filtrar(todas, filtros) : []), [todas, filtros])
  const escenarios = useMemo(() => escenariosPresentes(todas ?? []), [todas])
  const hayFiltros = Object.values(filtros).some(Boolean)
  const cambiar = (k: keyof Filtros) => (v: string) => setFiltros((f) => ({ ...f, [k]: v }))

  return (
    <main className={`indicadores${datos.cargando ? ' recargando' : ''}`} aria-busy={datos.cargando}>
      <header className="ind-cabecera">
        <h2>Indicadores</h2>
        <span className="rotulo-demo">{ROTULO_DEMO}</span>
        <div className="ind-actualizar">
          <button type="button" className="boton-primario" onClick={datos.actualizar} disabled={datos.cargando}>
            {datos.cargando ? 'Actualizando…' : 'Actualizar'}
          </button>
          <span className="detalle" role="status">
            {datos.ultimaCarga
              ? `Última carga: ${horaLocal(datos.ultimaCarga)}${datos.ultimaConErrores ? ' (con errores)' : ''}`
              : 'Cargando por primera vez…'}
          </span>
        </div>
      </header>

      <div className="ind-filtros" role="group" aria-label="Filtros de los ensayos">
        <Filtro
          id="f-escenario"
          etiqueta="Escenario"
          valor={filtros.escenario}
          opciones={escenarios.map((e) => ({ valor: e, texto: e }))}
          onCambio={cambiar('escenario')}
        />
        <Filtro
          id="f-codigo"
          etiqueta="Código de clasificación"
          valor={filtros.codigo}
          opciones={CODIGOS.map((c) => ({ valor: c, texto: c }))}
          onCambio={cambiar('codigo')}
        />
        <Filtro
          id="f-modalidad"
          etiqueta="Modalidad"
          valor={filtros.modalidad}
          opciones={[
            { valor: MODALIDAD_HUMANAS, texto: 'Humanas (ASISTIDA y MANUAL)' },
            ...MODALIDADES_FILTRO.map((m) => ({
              valor: m,
              texto: m === 'AUTOMATICA' ? 'AUTOMATICA (despachador simulado)' : m,
            })),
          ]}
          onCambio={cambiar('modalidad')}
        />
        <Filtro
          id="f-origen"
          etiqueta="Origen"
          valor={filtros.origen}
          opciones={ORIGENES.map((o) => ({ valor: o, texto: o === 'CASO' ? 'CASO (escenario)' : 'SIMULACION (turno)' }))}
          onCambio={cambiar('origen')}
        />
        <button
          type="button"
          className="boton-secundario"
          onClick={() => setFiltros(SIN_FILTROS)}
          disabled={!hayFiltros}
        >
          Quitar filtros
        </button>
        <p className="detalle ind-filtros-nota" role="status">
          Los filtros afectan solo a las secciones 1 a 4 (ensayos). {descripcionModalidad(filtros.modalidad)}
        </p>
      </div>

      {/* Sin decisiones anteriores: el error ocupa el lugar de las secciones 1 a 4. Con ellas: aviso y se conservan. */}
      {datos.decisiones.error && !todas ? (
        <p className="aviso-error" role="alert">
          No se pudieron cargar las decisiones: {datos.decisiones.error}
        </p>
      ) : !todas ? (
        <p className="estado-carga">Cargando decisiones…</p>
      ) : (
        <>
          <AvisoRecarga estado={datos.decisiones} nombre="las decisiones" />
          {datos.descartadas > 0 && (
            <p className="detalle" role="status">
              {datos.descartadas === 1 ? 'Se descartó' : 'Se descartaron'}{' '}
              {plural(datos.descartadas, 'decisión', 'decisiones')} por no tener los campos mínimos.
            </p>
          )}
          {todas.length === 0 ? (
            <div className="ind-vacio" role="status">
              <h3>Sin ensayos todavía</h3>
              <p>Aún no hay decisiones registradas: haga ensayos en Caso por escenario o Simulación de turno.</p>
            </div>
          ) : visibles.length === 0 ? (
            <div className="ind-vacio" role="status">
              <h3>Ningún ensayo coincide con los filtros</h3>
              <p>Hay {numero(todas.length, 0)} decisiones registradas; quite algún filtro para verlas.</p>
            </div>
          ) : (
            <>
              <SeccionEnsayos decisiones={visibles} soloHumanas={filtros.modalidad === MODALIDAD_HUMANAS} />
              <SeccionClase decisiones={visibles} />
              <SeccionR04 decisiones={visibles} />
              <SeccionKmCosto decisiones={visibles} />
            </>
          )}
        </>
      )}

      <SeccionBanco banco={datos.banco} />
      <SeccionComparacion idSesion={idSesion} recarga={datos.ultimaCarga} />
      <SeccionLineaBase indicadores={datos.indicadores} />
      <SeccionModelos modelos={datos.modelos} />
    </main>
  )
}
