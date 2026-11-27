import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { EstadoTurno, LlamadaCola, Modalidad, RespuestaDecisionTurno } from '../tipos'
import {
  MINUTOS_ANUNCIO,
  filtrarCola,
  filtrarFlota,
  filtrosIniciales,
  type Filtros,
} from '../turnoLogica'
import { useReproduccion } from '../useReproduccion'
import { useTurno } from '../useTurno'
import type { MapaZonas } from '../zonas'
import BarraTurno from './BarraTurno'
import ColaTurno, { type BloqueoCola } from './ColaTurno'
import FiltrosTurno from './FiltrosTurno'
import FormularioTurno from './FormularioTurno'
import LlamadaTurno from './LlamadaTurno'
import MapaTurno from './MapaTurno'
import MetricasTurno from './MetricasTurno'
import type { EstadoCasoParaBarra } from './PanelDecision'
import TablaFlotaTurno from './TablaFlotaTurno'

export { CLAVE_TURNO } from '../useTurno'
export { INTERVALO_REPRODUCCION_MS } from '../useReproduccion'

export const MENSAJE_TURNO_TERMINADO = 'Turno terminado: estas son las métricas finales'

const BARRA_VACIA: EstadoCasoParaBarra = {
  instante: null,
  guardado: false,
  inicio: null,
  congelado: null,
  ocupado: false,
}

interface Props {
  modalidad: Modalidad
  idSesion: string
  zonas: MapaZonas
  /** Estado del panel de decisión (cronómetro, ocupado) para la barra superior de la app. */
  onEstado: (e: EstadoCasoParaBarra) => void
  /** Hay una llamada abierta: la app bloquea la modalidad. */
  onAbierta: (abierta: boolean) => void
}

function textoAnuncio(e: EstadoTurno): string {
  return (
    `Minuto ${Math.floor(e.reloj.minuto)} de ${e.reloj.limite_min}. ` +
    `Pendientes: ${e.metricas.pendientes}, ${e.metricas.pendientes_exceden_objetivo} exceden el objetivo. ` +
    `Despachadas: ${e.metricas.despachadas}.` +
    (e.terminado ? ' El turno terminó.' : '')
  )
}

function textoFiltros(e: EstadoTurno, f: Filtros): string {
  return (
    `Se muestran ${filtrarFlota(e.flota, f).length} de ${e.flota.length} móviles y ` +
    `${filtrarCola(e.cola, f).length} de ${e.cola.length} llamadas en el mapa.`
  )
}

export default function TurnoVista({ modalidad, idSesion, zonas, onEstado, onAbierta }: Props) {
  const limpiarRef = useRef<() => void>(() => {})
  const turno = useTurno(useCallback(() => limpiarRef.current(), []))
  const { estado, idTurno, avanzar, refrescar, setEstado, reiniciar, iniciar: crear } = turno

  const [apertura, setApertura] = useState<{ idLlamada: string; n: number } | null>(null)
  const [filtros, setFiltros] = useState<Filtros>(filtrosIniciales)
  const [resaltadas, setResaltadas] = useState<string[]>([])
  const [ocupado, setOcupado] = useState(false)
  const [idGuardado, setIdGuardado] = useState<string | null>(null)
  const [anuncio, setAnuncio] = useState('')

  const terminado = estado?.terminado ?? false
  // Con el turno terminado no hay llamada que decidir: el panel no se muestra.
  const llamadaAbierta = apertura !== null && !terminado

  const avanzarUnMinuto = useCallback(async () => (await avanzar(1)) !== null, [avanzar])
  const reproduccion = useReproduccion({
    habilitada: !llamadaAbierta && !terminado,
    avanzando: turno.avanzando,
    version: estado?.version ?? null,
    avanzar: avanzarUnMinuto,
  })
  const { pausar } = reproduccion

  // Al volver al formulario (turno terminado por la persona, perdido o descartado) se limpia todo.
  useEffect(() => {
    limpiarRef.current = () => {
      setApertura(null)
      setResaltadas([])
      setIdGuardado(null)
      setAnuncio('')
      pausar()
      onEstado(BARRA_VACIA)
    }
  }, [pausar, onEstado])

  useEffect(() => {
    onAbierta(llamadaAbierta)
  }, [llamadaAbierta, onAbierta])
  useEffect(() => () => onAbierta(false), [onAbierta])

  const alEstado = useCallback(
    (e: EstadoCasoParaBarra) => {
      setOcupado(e.ocupado)
      onEstado(e)
    },
    [onEstado],
  )

  const iniciar = async (d: Parameters<typeof crear>[0]) => {
    const e = await crear(d)
    if (e) {
      setFiltros(filtrosIniciales())
      setAnuncio(`Turno iniciado. ${textoAnuncio(e)}`)
    }
  }

  const avanzarManual = async (minutos: number) => {
    const e = await avanzar(minutos)
    if (e) setAnuncio(textoAnuncio(e))
  }

  // Anuncio moderado para lectores de pantalla: cada 15 min simulados y al terminar, no cada tick.
  // La primera lectura del turno (creación o recarga) no anuncia: no debe pisar «Turno iniciado…».
  const cubeta = estado ? Math.floor(estado.reloj.minuto / MINUTOS_ANUNCIO) : null
  const estadoRef = useRef(estado)
  useEffect(() => {
    estadoRef.current = estado
  })
  const cubetaAnunciada = useRef<number | null>(null)
  useEffect(() => {
    if (cubeta === null || !estadoRef.current) {
      cubetaAnunciada.current = null
      return
    }
    if (cubetaAnunciada.current === null) {
      cubetaAnunciada.current = cubeta
      return
    }
    if (cubeta !== cubetaAnunciada.current) {
      cubetaAnunciada.current = cubeta
      setAnuncio(textoAnuncio(estadoRef.current))
    }
  }, [cubeta])
  const yaTerminado = useRef(false)
  useEffect(() => {
    if (terminado && !yaTerminado.current && estadoRef.current) {
      setAnuncio(textoAnuncio(estadoRef.current))
    }
    yaTerminado.current = terminado
  }, [terminado])

  const bloqueo: BloqueoCola = terminado
    ? 'terminado'
    : llamadaAbierta
      ? 'abierta'
      : ocupado
        ? 'decision'
        : turno.avanzando
          ? 'avanzando'
          : null

  const abrir = (l: LlamadaCola) => {
    if (bloqueo !== null) return
    pausar() // se pausa solo al abrir una llamada
    setIdGuardado(null)
    setApertura((a) => ({ idLlamada: l.id_llamada, n: (a?.n ?? 0) + 1 }))
  }

  const cerrarLlamada = useCallback(
    (refrescarEstado: boolean) => {
      setApertura(null)
      setResaltadas([])
      onEstado(BARRA_VACIA)
      if (refrescarEstado) void refrescar()
    },
    [onEstado, refrescar],
  )

  const reabrir = useCallback(() => {
    // El turno cambió: se relee (versión nueva) y la llamada se abre de nuevo como intento nuevo
    // (otro id_decision y cronómetro nuevo).
    void refrescar()
    setApertura((a) => (a ? { ...a, n: a.n + 1 } : a))
  }, [refrescar])

  const decidida = useCallback(
    (r: RespuestaDecisionTurno) => {
      setEstado(r.estado)
      setApertura(null)
      setResaltadas([])
      onEstado(BARRA_VACIA)
      setIdGuardado(r.id_decision)
    },
    [onEstado, setEstado],
  )

  const cambiarFiltros = (f: Filtros) => {
    setFiltros(f)
    if (estado) setAnuncio(textoFiltros(estado, f)) // se anuncia solo al cambiar un filtro
  }

  const terminar = () => {
    if (
      estado &&
      !estado.terminado &&
      !window.confirm('¿Terminar el turno? Se descartan las métricas en pantalla.')
    ) {
      return
    }
    reiniciar(null)
  }

  const flotaVisible = useMemo(
    () => (estado ? filtrarFlota(estado.flota, filtros) : []),
    [estado, filtros],
  )
  const colaVisible = useMemo(
    () => (estado ? filtrarCola(estado.cola, filtros) : []),
    [estado, filtros],
  )
  const seleccionada = useMemo(
    () => estado?.cola.find((l) => l.id_llamada === apertura?.idLlamada) ?? null,
    [estado, apertura],
  )

  if (!idTurno || (estado === null && !turno.cargando && turno.errorCarga === null)) {
    return (
      <FormularioTurno
        mensaje={turno.mensajeFormulario}
        creando={turno.creando}
        onIniciar={(d) => void iniciar(d)}
      />
    )
  }
  if (turno.errorCarga !== null) {
    return (
      <main className="formulario-turno">
        <div className="tarjeta-turno">
          <p className="aviso-error" role="alert">
            {turno.errorCarga}
          </p>
          <p>Verifique que la API esté en marcha (puerto 8000).</p>
          <div className="acciones">
            <button type="button" className="boton-primario" onClick={turno.reintentarCarga}>
              Reintentar
            </button>
            <button type="button" className="boton-secundario" onClick={() => reiniciar(null)}>
              Nuevo turno
            </button>
          </div>
        </div>
      </main>
    )
  }
  if (!estado) {
    return (
      <main className="formulario-turno">
        <p className="estado-carga">Cargando turno…</p>
      </main>
    )
  }

  return (
    <>
      <BarraTurno
        estado={estado}
        reproduciendo={reproduccion.activa}
        llamadaAbierta={llamadaAbierta}
        avanzando={turno.avanzando}
        ocupado={ocupado}
        onAvanzar={(m) => void avanzarManual(m)}
        onReproducir={reproduccion.alternar}
        onTerminar={terminar}
      />
      <div className="solo-lectores" role="status" aria-live="polite" aria-atomic="true">
        {anuncio}
      </div>
      {turno.errorAvance && (
        <p className="aviso-error aviso-turno" role="alert">
          {turno.errorAvance}
        </p>
      )}
      {idGuardado && (
        <p className="guardado aviso-turno" role="status">
          Decisión guardada · ID <span className="id-decision">{idGuardado}</span>
        </p>
      )}
      <MetricasTurno metricas={estado.metricas} />
      <main className="torre torre-turno">
        <ColaTurno
          cola={estado.cola}
          abierta={apertura?.idLlamada ?? null}
          bloqueo={bloqueo}
          onAbrir={abrir}
        />
        <section className="centro" aria-label="Mapa y flota del turno">
          <FiltrosTurno
            filtros={filtros}
            onCambiar={cambiarFiltros}
            visibles={{
              moviles: flotaVisible.length,
              flota: estado.flota.length,
              llamadas: colaVisible.length,
              cola: estado.cola.length,
            }}
          />
          <MapaTurno
            flota={flotaVisible}
            llamadas={colaVisible}
            seleccionada={seleccionada}
            resaltadas={resaltadas}
          />
          <TablaFlotaTurno flota={flotaVisible} total={estado.flota.length} zonas={zonas} />
        </section>
        {terminado ? (
          <aside className="derecha" aria-label="Turno terminado">
            <h2>{MENSAJE_TURNO_TERMINADO}</h2>
            <p>
              El turno terminó en el minuto {Math.floor(estado.reloj.minuto)}: ya no se admiten
              decisiones. Use «Nuevo turno» para empezar otro.
            </p>
          </aside>
        ) : apertura ? (
          <LlamadaTurno
            key={`${apertura.idLlamada}|${modalidad}|${apertura.n}`}
            idTurno={estado.id_turno}
            idLlamada={apertura.idLlamada}
            modalidad={modalidad}
            idSesion={idSesion}
            zonas={zonas}
            onEstado={alEstado}
            onResaltadas={setResaltadas}
            onDecidida={decidida}
            onReabrir={reabrir}
            onTurnoPerdido={reiniciar}
            onCerrar={cerrarLlamada}
          />
        ) : (
          <aside className="derecha" aria-label="Recomendación y decisión">
            <h2>Seleccione una llamada de la cola</h2>
            <p>
              Abra una llamada para ver {modalidad === 'ASISTIDA'
                ? 'las alternativas recomendadas'
                : 'las móviles elegibles'}
              . El reloj del turno se detiene mientras decide.
            </p>
          </aside>
        )}
      </main>
    </>
  )
}
