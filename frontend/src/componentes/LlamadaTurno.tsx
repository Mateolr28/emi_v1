import { useEffect, useState } from 'react'
import { ErrorApi, guardarDecisionTurno, obtenerCasoTurno } from '../api'
import { useEnvioDecision, type ControladorEnvio } from '../envio'
import type {
  CasoTurno,
  CuerpoDecisionTurno,
  Modalidad,
  RespuestaDecisionTurno,
} from '../tipos'
import { clasificarErrorTurno } from '../turnoLogica'
import type { MapaZonas } from '../zonas'
import PanelDecision, { type BaseCuerpo, type EstadoCasoParaBarra } from './PanelDecision'

interface Props {
  idTurno: string
  idLlamada: string
  modalidad: Modalidad
  idSesion: string
  zonas: MapaZonas
  onEstado: (e: EstadoCasoParaBarra) => void
  onResaltadas: (ids: string[]) => void
  /** 201/200: el turno trae el estado actualizado y la llamada se cierra. */
  onDecidida: (r: RespuestaDecisionTurno) => void
  /** El turno cambió mientras la llamada estaba abierta: se relee y se abre de nuevo (intento nuevo). */
  onReabrir: () => void
  /** El servidor ya no tiene el turno (404): vuelve al formulario con su mensaje. */
  onTurnoPerdido: (mensaje: string) => void
  /** Cierra la llamada; `refrescar` pide releer el turno (resultado incierto o llamada perdida). */
  onCerrar: (refrescar: boolean) => void
}

const SALIDA_INCIERTA =
  'No se sabe si la decisión quedó guardada. Si cierra la llamada ahora, se vuelve a leer el estado del turno: ' +
  'si la decisión sí se guardó, la llamada ya no estará en la cola. ¿Cerrar de todos modos?'

const BARRA_VACIA: EstadoCasoParaBarra = {
  instante: null,
  guardado: false,
  inicio: null,
  congelado: null,
  ocupado: false,
}

/** Una llamada abierta del turno: carga el caso y reutiliza el panel de decisión del caso. */
export default function LlamadaTurno({
  idTurno,
  idLlamada,
  modalidad,
  idSesion,
  zonas,
  onEstado,
  onResaltadas,
  onDecidida,
  onReabrir,
  onTurnoPerdido,
  onCerrar,
}: Props) {
  const [caso, setCaso] = useState<CasoTurno | null>(null)
  const [error, setError] = useState<ErrorApi | null>(null)
  const [intento, setIntento] = useState(0)
  // Una decisión nueva por cada apertura (el componente se monta por llamada).
  const [idDecision] = useState(() => crypto.randomUUID())

  const controlador: ControladorEnvio<CuerpoDecisionTurno, RespuestaDecisionTurno> = {
    enviar: (cuerpo) => guardarDecisionTurno(idTurno, cuerpo),
    clasificar: clasificarErrorTurno,
  }
  const envio = useEnvioDecision<CuerpoDecisionTurno, RespuestaDecisionTurno>(
    null,
    onDecidida,
    controlador,
  )

  useEffect(() => {
    let vigente = true
    obtenerCasoTurno(idTurno, idLlamada, modalidad)
      .then((c) => {
        if (vigente) setCaso(c)
      })
      .catch((e: unknown) => {
        if (vigente) {
          setError(e instanceof ErrorApi ? e : new ErrorApi(0, 'No se pudo cargar la llamada.'))
        }
      })
    return () => {
      vigente = false
    }
  }, [idTurno, idLlamada, modalidad, intento])

  const sinCaso = caso === null
  useEffect(() => {
    if (sinCaso) onEstado(BARRA_VACIA)
  }, [sinCaso, onEstado])

  const estadoEnvio = envio.estado
  const turnoInexistente =
    error?.codigo === 'TURNO_NO_EXISTE'
      ? error.message
      : estadoEnvio.tipo === 'terminal' && estadoEnvio.codigo === 'TURNO_NO_EXISTE'
        ? estadoEnvio.mensaje
        : null
  useEffect(() => {
    if (turnoInexistente !== null) onTurnoPerdido(turnoInexistente)
  }, [turnoInexistente, onTurnoPerdido])

  if (error) {
    // 404/409: la llamada ya no está en la cola (se decidió o el turno cambió); reintentar no sirve.
    const perdida = error.estado === 404 || error.estado === 409
    return (
      <aside className="derecha" aria-label="Llamada">
        <p className="aviso-error" role="alert">
          {error.message}
        </p>
        <div className="acciones">
          {!perdida && (
            <button
              type="button"
              className="boton-secundario"
              onClick={() => {
                setError(null)
                setIntento((n) => n + 1)
              }}
            >
              Reintentar
            </button>
          )}
          <button type="button" className="boton-secundario" onClick={() => onCerrar(true)}>
            Volver a la cola
          </button>
        </div>
      </aside>
    )
  }
  if (!caso) {
    return (
      <aside className="derecha" aria-label="Llamada">
        <p className="estado-carga">Cargando llamada…</p>
      </aside>
    )
  }

  const armarCuerpo = (base: BaseCuerpo): CuerpoDecisionTurno => ({
    ...base,
    id_llamada: idLlamada,
    version_vista: caso.version,
  })
  const tipo = estadoEnvio.tipo
  const turnoCambio = estadoEnvio.tipo === 'terminal' && estadoEnvio.codigo === 'TURNO_CAMBIO'

  return (
    <PanelDecision
      caso={caso}
      modalidad={modalidad}
      zonas={zonas}
      idSesion={idSesion}
      idDecision={idDecision}
      envio={envio}
      armarCuerpo={armarCuerpo}
      onEstado={onEstado}
      onResaltadas={onResaltadas}
      etiquetaSalir="Cerrar llamada"
      onSalir={() => onCerrar(tipo === 'incierto' || tipo === 'terminal')}
      mensajeSalidaIncierta={SALIDA_INCIERTA}
      accionesTerminal={
        turnoCambio && (
          <button type="button" className="boton-primario" onClick={onReabrir}>
            Reabrir llamada
          </button>
        )
      }
      pie={
        <p className="detalle">
          Duración operativa: {caso.duracion_operativa}. El reloj está detenido mientras decide.
        </p>
      }
    />
  )
}
