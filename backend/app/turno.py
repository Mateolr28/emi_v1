"""F6: simulación sintética de un turno de 4 horas (estado en memoria). Demo académica con datos ficticios.

Una foto inicial de flota (ESC-02 o ESC-04), N llamadas muestreadas del histórico ficticio
(`turno_generador`), un reloj que avanza en pasos y una cola priorizada por R01. La persona decide
UNA solicitud por vez con el motor como apoyo: el sistema recomienda, el despachador decide.

Reglas del turno
- Reloj en minutos desde el inicio (0..240); instante real = fecha_hora_inicio del escenario + minutos.
- Nunca se revelan llamadas futuras: solo llegan (y solo figuran en el estado) las de minuto <= reloj.
  Las resueltas por teléfono se cuentan aparte y no entran a la cola.
- Tope del reloj: `avanzar` no pasa de 240; si al llegar a 240 quedan pendientes se permite una
  PRÓRROGA hasta 300 (`MINUTO_PRORROGA`) para poder despacharlas; el turno termina en 240 sin
  pendientes o en 300. No llegan llamadas nuevas después de 240.
- Línea de tiempo de cada móvil como en F3 (`MovilSim`): EN_RUTA -> EN_ATENCION en la zona de la
  llamada -> libre en esa zona. La duración operativa (llegada -> liberación) sale de un
  `EstimadorDuracion`: el modelo IA de F7 si existe y está activo (MAE de validación mejor que la
  mediana) o, si no, la mediana histórica por (tipo, clasificación). El rótulo del turno dice cuál.
- Viaje (F7): a diferencia de los casos del escenario (F4, donde el pasado se reconstruye SIEMPRE con
  la fórmula), en el turno el estimador configurado (modelo IA activo en sus segmentos, o fórmula)
  se usa también para aplicar las asignaciones: es el futuro propio de la simulación, no un pasado
  ya ocurrido. Las móviles se evalúan en lote (una sola predicción por punto).
- Una decisión pendiente (sin móvil) deja la llamada en la cola con su motivo; se puede decidir
  de nuevo más tarde (el `orden` de la decisión en el registro cuenta los intentos).
- Si un desvío R06 (o una reserva eliminada) deja a una llamada sin móvil, vuelve a la cola y se
  reabre como punto REASIGNACION (su `orden` sigue contando las decisiones guardadas). La móvil
  desviada parte desde su zona de origen (aproximación: no se modela su posición en ruta).
- Km y costo: `km_comprometidos` suma cada decisión guardada completa; `km_efectivos` descuenta,
  de la móvil desviada (o con reserva eliminada), el tramo NO recorrido: `(m - salida) / viaje`
  acotado a [0, 1]. Los acumulados principales (`km_acumulados`, `costo_acumulado`) son los efectivos.
- `segundos_decision` es solo una medición del registro: no mueve el reloj.
- Móviles RETORNANDO de la foto (solo MOV-015 en ESC-02, sin hora de llegada a base): se modelan
  DISPONIBLES desde el minuto 0 en su zona actual (el motor ya las trataba igual).

Concurrencia optimista: `version` (entero) sube en cada avance y en cada decisión aplicada. Las
decisiones llevan `version_vista` (la de la llamada abierta) y el avance `desde_version`; si no
coinciden, 409 `TURNO_CAMBIO`. Un reintento idéntico (mismo `id_decision` ya aplicado) responde 200
aunque la versión haya cambiado. Un turno terminado no admite recomendar ni decidir (409
`TURNO_TERMINADO`), salvo el reintento idéntico.

Coherencia entre el CSV y el turno: todo lo que puede fallar (validación, registro, línea de tiempo
sobre COPIAS de las móviles) se calcula ANTES de guardar; luego se guarda y se aplica (confirmar las
copias). Si `guardar` devuelve creado=False y la decisión no está en la memoria del turno (un
intento anterior guardó y no llegó a aplicar), se aplica igual, por primera vez. Si aplicar falla
tras guardar, se registra el error en el log del servidor, la llamada sigue en la cola con una
`observacion` y la API responde 500 (código `APLICACION_PENDIENTE`): reintentar con el mismo
`id_decision` la aplica. Límite conocido: si entre el fallo y el reintento el turno cambia de
versión, el reintento recibe TURNO_CAMBIO y esa fila del registro queda sin efecto en el turno.

Los turnos se pierden al reiniciar el servidor.
"""
import copy
import logging
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol

from app import casos, modelos, reglas, registro, turno_generador
from app.catalogo import RUTA_ENTRADA
from app.escenarios import inicio_escenario, leer_csv
from app.linea_tiempo import LIBRES, MovilSim, flota_para_motor
from app.metricas import PRINCIPAL, REASIGNACION
from app.motor import recomendar
from app.reglas import EPS, Solicitud
from app.turno_generador import Llamada

DURACION_MIN = turno_generador.VENTANA_MIN
MINUTO_PRORROGA = 300
PASO_MAX_MIN = 60
META_R02_MIN = reglas.R02_META_SEG / 60
AVISO = "Demo académica con datos ficticios"
CODIGOS = ("01", "02", "07", "03", "06")
ROTULO_DURACION = "mediana histórica (supuesto; el modelo IA no mejoró la referencia)"
ROTULO_R02 = ("R02 medido con el reloj simulado (paso de 1–15 min), no con los segundos de "
              "decisión")
ROTULO_R06 = "la móvil desviada parte desde su zona de origen (aproximación)"
_log = logging.getLogger(__name__)


class ErrorAplicacion(Exception):
    """La decisión quedó guardada en el registro pero no se pudo aplicar al turno."""


class EstimadorDuracion(Protocol):
    """Interfaz del estimador de duración (F7: mediana o modelo IA): duración operativa (llegada a la zona -> liberación) en minutos."""
    rotulo: str

    def duracion(self, tipo_movil: str, codigo: str, solicitud: reglas.Solicitud | None = None,
                 llegada: datetime | None = None, municipio: str = "") -> tuple[float, str]:
        """(minutos, origen del dato). `solicitud`, `llegada` (estimada) y `municipio` son el
        contexto que usa el modelo IA; la mediana los ignora."""


class EstimadorMediana:
    """Mediana histórica por (tipo de móvil, clasificación): supuesto, no modelo."""
    rotulo = ROTULO_DURACION

    def duracion(self, tipo_movil: str, codigo: str, solicitud: reglas.Solicitud | None = None,
                 llegada: datetime | None = None, municipio: str = "") -> tuple[float, str]:
        return casos._duraciones().de(tipo_movil, codigo)


def estimador_por_defecto() -> EstimadorDuracion:
    """El modelo IA de duración si existe y está activo; si no, la mediana histórica. Solo
    alimenta la disponibilidad de la simulación (cuándo queda libre cada móvil)."""
    if modelos.cargar_modelos()["duracion"].activo:
        try:
            return modelos.EstimadorDuracionModelo()
        except Exception as exc:  # nunca romper el turno por la IA
            _log.warning("No se pudo crear el estimador de duración IA: %r", exc)
    return EstimadorMediana()


@dataclass
class _Parte:
    """Lo comprometido por una móvil en una decisión (para prorratear un desvío R06)."""
    km: float
    costo: float
    salida: float                     # minuto del turno en que sale
    viaje: float                      # minutos de viaje


@dataclass
class _Despacho:
    """Una llamada atendida: lo necesario para las métricas (se descarta si vuelve a la cola)."""
    codigo: str
    espera_min: float                 # hasta la asignación
    cumple: bool | None
    partes: dict[str, _Parte] = field(default_factory=dict)   # por id_movil


@dataclass
class _Aplicacion:
    """Resultado de planificar una decisión sobre COPIAS de las móviles (nada se ha tocado)."""
    copias: dict[str, MovilSim]
    partes: dict[str, _Parte]
    devueltas: list[tuple[str, str]]  # (llamada desviada o con reserva eliminada, id_movil)


@dataclass
class _Decision:
    clave: tuple
    registro: dict


def _clave(id_llamada, modalidad, moviles, motivo, segundos, id_sesion) -> tuple:
    return (id_llamada, modalidad, tuple(sorted(moviles)), (motivo or "").strip(),
            float(segundos), id_sesion.strip())


def _error_estado(mensaje: str, codigo: str) -> casos.ErrorEstado:
    return casos.ErrorEstado(mensaje, codigo)


class Turno:
    def __init__(self, foto: str, n_llamadas: int = turno_generador.N_POR_DEFECTO,
                 semilla: int = turno_generador.SEMILLA_POR_DEFECTO, id_turno: str = "TUR-LOCAL",
                 estimador: EstimadorDuracion | None = None,
                 llamadas: list[Llamada] | None = None):
        turno_generador.validar_foto(foto)
        self.foto, self.semilla, self.id_turno = foto, semilla, id_turno
        self.estimador = estimador or estimador_por_defecto()
        self.inicio = inicio_escenario(foto)
        self._llamadas = (list(llamadas) if llamadas is not None
                          else turno_generador.generar_llamadas(foto, n_llamadas, semilla))
        self.n_llamadas = len(self._llamadas)
        self.id_escenario = f"TURNO-{foto}-{semilla}"
        self.reloj = 0.0
        self.version = 0
        self._lock = threading.RLock()
        self._moviles: dict[str, MovilSim] = {
            r["id_movil"]: MovilSim.inicial(
                r["id_movil"], "DISPONIBLE" if r["estado"] == "RETORNANDO" else r["estado"],
                r["id_zona_actual"],
                float(r["min_para_liberarse"]) if r["min_para_liberarse"] != "" else None)
            for r in leer_csv(RUTA_ENTRADA / "estado_inicial_moviles.csv")
            if r["id_escenario"] == foto}
        self._pos = 0                                       # próximas llamadas por revelar
        self._llegadas: dict[str, Llamada] = {}             # reveladas, por id
        self._solicitudes: dict[str, Solicitud] = {}
        self._cola: list[str] = []                          # pendientes (sin ordenar)
        self._telefono: list[str] = []                      # resueltas por orientación
        self._despachos: dict[str, _Despacho] = {}
        self._intentos: dict[str, int] = {}                 # decisiones guardadas por llamada
        self._motivo_pendiente: dict[str, str] = {}
        self._reasignadas: set[str] = set()                 # volvieron a la cola por un desvío R06
        self._observaciones: dict[str, str] = {}
        self._decisiones: dict[str, _Decision] = {}         # por id_decision (idempotencia)
        self._km_comprometido = self._costo_comprometido = 0.0
        self._km_efectivo = self._costo_efectivo = 0.0
        self._revelar()

    # ------------------------------------------------------------------ reloj
    @property
    def instante(self) -> datetime:
        return self.inicio + timedelta(minutes=self.reloj)

    def _limite(self) -> float:
        if self.reloj < DURACION_MIN - EPS:
            return float(DURACION_MIN)
        return float(MINUTO_PRORROGA) if self._cola else float(DURACION_MIN)

    @property
    def terminado(self) -> bool:
        return self.reloj >= DURACION_MIN - EPS and (not self._cola or self.reloj >= MINUTO_PRORROGA - EPS)

    def _revelar(self) -> None:
        while (self._pos < len(self._llamadas)
               and self._llamadas[self._pos].minuto <= self.reloj + EPS):
            ll = self._llamadas[self._pos]
            self._pos += 1
            self._llegadas[ll.id_llamada] = ll
            if ll.resuelta_telefono:
                self._telefono.append(ll.id_llamada)
                continue
            self._solicitudes[ll.id_llamada] = Solicitud(
                ll.id_llamada, self.inicio + timedelta(minutes=ll.minuto), ll.id_zona,
                ll.clasificacion, ll.motivo_consulta, ll.discriminador, [], self.id_escenario)
            self._cola.append(ll.id_llamada)

    def _exigir_version(self, version: int | None, mensaje: str) -> None:
        if version is not None and version != self.version:
            raise _error_estado(mensaje, "TURNO_CAMBIO")

    def avanzar(self, minutos: float, desde_version: int | None = None) -> None:
        """Avanza el reloj 1..60 min (se recorta al tope: 240, o 300 con pendientes). Con
        `desde_version` distinta de la actual lanza TURNO_CAMBIO (evita un doble avance)."""
        if (isinstance(minutos, bool) or not isinstance(minutos, (int, float))
                or not (1 <= minutos <= PASO_MAX_MIN)):
            raise casos.ErrorValidacion(f"Los minutos a avanzar deben estar entre 1 y {PASO_MAX_MIN}.")
        with self._lock:
            self._exigir_version(
                desde_version, "El turno cambió desde la última lectura (otro avance o decisión); "
                "se vuelve a leer el estado.")
            nuevo = min(self.reloj + minutos, self._limite())
            if nuevo <= self.reloj + EPS:
                raise _error_estado("El turno ya terminó: no se puede avanzar más.",
                                    "TURNO_TERMINADO")
            self.reloj = nuevo
            self.version += 1
            self._revelar()   # las móviles se liberan solas: su línea de tiempo es función del reloj

    # ------------------------------------------------------------------ flota
    def _tipo(self, id_movil: str) -> str:
        info = casos._catalogo().moviles.get(id_movil)
        return info.tipo_movil if info else "?"

    def _libre_en(self, mov: MovilSim) -> float | None:
        """Minutos hasta quedar libre para una móvil EN_RUTA (None si no se conoce)."""
        t = mov.tramo_en(self.reloj)
        i = mov.tramos.index(t)
        fin = next((x.inicio for x in mov.tramos[i + 1:] if x.estado == "DISPONIBLE"), None)
        return None if fin is None else max(fin - self.reloj, 0.0)

    def _flota_dict(self) -> list[dict]:
        zs = casos.zonas()
        salida = []
        for mov in self._moviles.values():
            est = mov.estado_en(self.reloj)
            tramo = mov.tramo_en(self.reloj)
            zona = zs.get(est.id_zona_actual, {})
            resta = est.min_para_liberarse
            if est.estado == "EN_RUTA":
                resta = self._libre_en(mov)
            servicio = ({"id_llamada": tramo.id_solicitud, "estado": tramo.estado}
                        if tramo.id_solicitud and tramo.estado in ("EN_RUTA", "EN_ATENCION") else None)
            salida.append({"id_movil": mov.id_movil, "tipo_movil": self._tipo(mov.id_movil),
                           "estado": est.estado, "id_zona_actual": est.id_zona_actual,
                           "lat": zona.get("lat"), "lon": zona.get("lon"),
                           "min_para_liberarse": resta, "servicio_actual": servicio,
                           "reservada_para": mov.reserva_en(self.reloj)})
        return salida

    # ------------------------------------------------------------------ cola
    def _cola_ordenada(self) -> list[Solicitud]:
        return reglas.ordenar_cola([self._solicitudes[i] for i in self._cola], self.instante)

    def _cola_dict(self) -> list[dict]:
        zs = casos.zonas()
        salida = []
        for pos, sol in enumerate(self._cola_ordenada(), start=1):
            ll = self._llegadas[sol.id_solicitud]
            codigo = reglas.codigo_vigente(sol, self.instante)
            objetivo = float(reglas.OBJETIVO_MIN[codigo])
            espera = max(self.reloj - ll.minuto, 0.0)
            z = zs.get(ll.id_zona, {})
            salida.append({
                "posicion": pos, "id_llamada": ll.id_llamada, "minuto_llegada": ll.minuto,
                "hora_solicitud": sol.hora_solicitud.isoformat(), "codigo": codigo,
                "objetivo_min": objetivo, "espera_min": espera,
                "excede_objetivo": espera > objetivo + EPS,
                "meta_r02_min": META_R02_MIN if codigo in ("01", "02") else None,
                "excede_meta_r02": (espera > META_R02_MIN + EPS) if codigo in ("01", "02") else None,
                "id_zona": ll.id_zona, "comuna": ll.comuna, "municipio": ll.municipio,
                "lat": z.get("lat"), "lon": z.get("lon"),
                "motivo_consulta": ll.motivo_consulta, "discriminador": ll.discriminador,
                "intentos_previos": self._intentos.get(ll.id_llamada, 0),
                "motivo_pendiente": self._motivo_pendiente.get(ll.id_llamada),
                "reasignada": ll.id_llamada in self._reasignadas,
                "observacion": self._observaciones.get(ll.id_llamada)})
        return salida

    # ------------------------------------------------------------------ caso
    def _exigir_en_cola(self, id_llamada: str) -> None:
        if id_llamada in self._cola:
            return
        if id_llamada in self._despachos:
            raise _error_estado(f"La llamada {id_llamada} ya tiene una decisión de despacho.",
                                "LLAMADA_YA_DESPACHADA")
        raise casos.ErrorNoEncontrado(f"La llamada {id_llamada} no está en la cola de este turno.",
                                      "LLAMADA_NO_EN_COLA")

    def _exigir_no_terminado(self) -> None:
        if self.terminado:
            raise _error_estado("El turno terminó: no se admiten decisiones.", "TURNO_TERMINADO")

    def _caso(self, id_llamada: str) -> casos.Caso:
        sol = self._solicitudes[id_llamada]
        instante = self.instante
        codigo = reglas.codigo_vigente(sol, instante)
        traslado = reglas.posible_traslado(sol.motivo_consulta, sol.discriminador)
        flota_motor, extra = flota_para_motor(self._moviles.values(), self.reloj, self._tipo)

        def recomendacion(_elegibles, _descartes):
            rec = recomendar(sol, flota_motor, instante, casos._catalogo())
            rec.descartadas.extend(extra)
            return rec

        tipo = REASIGNACION if id_llamada in self._reasignadas else PRINCIPAL
        return casos.armar_caso(
            sol, self.id_escenario, self._intentos.get(id_llamada, 0) + 1, tipo, self.reloj,
            instante, codigo, traslado,
            [mov.estado_en(self.reloj) for mov in self._moviles.values()], flota_motor, extra,
            recomendacion)

    def recomendar(self, id_llamada: str, modalidad: str) -> dict:
        """Caso para decidir (misma forma que /api/casos) con la flota al reloj actual. Solo si la
        llamada está en la cola y el turno no terminó. En MANUAL no hay ranking ni explicaciones.
        Incluye `version`: la que debe devolver la decisión (`version_vista`)."""
        if modalidad not in casos.MODALIDADES:
            raise casos.ErrorValidacion(f"Modalidad inválida «{modalidad}» (use MANUAL o ASISTIDA).")
        with self._lock:
            self._exigir_no_terminado()
            self._exigir_en_cola(id_llamada)
            caso = self._caso(id_llamada)
            ll = self._llegadas[id_llamada]
            z = casos.zonas().get(ll.id_zona, {})
            solicitud = {"id_solicitud": ll.id_llamada, "id_zona": ll.id_zona,
                         "municipio": ll.municipio, "comuna": ll.comuna,
                         "lat": z.get("lat"), "lon": z.get("lon"), "minuto_llegada": ll.minuto,
                         "hora_solicitud": caso.solicitud.hora_solicitud.isoformat(),
                         "codigo_inicial": ll.clasificacion, "motivo_consulta": ll.motivo_consulta,
                         "discriminador": ll.discriminador}
            out = casos.a_dict(caso, modalidad, solicitud)
            out["id_turno"] = self.id_turno
            out["version"] = self.version
            out["espera_min"] = max(self.reloj - ll.minuto, 0.0)
            out["duracion_operativa"] = self.estimador.rotulo
            return out

    # -------------------------------------------------------------- decisión
    def decidir(self, id_decision: str, id_sesion: str, id_llamada: str, modalidad: str,
                segundos_decision: float, moviles: list[tuple[str, str]],
                motivo: str | None = None, version_vista: int | None = None
                ) -> tuple[dict, bool]:
        """Valida, guarda en el registro (idempotente) y aplica la elección a las líneas de tiempo.
        Devuelve (registro guardado, creado). Lanza las excepciones de `casos` (validación, estado
        con `codigo`, no encontrado), de `registro` (conflicto, escritura, candado) y
        `ErrorAplicacion` si se guardó pero no se pudo aplicar (ver docstring del módulo)."""
        with self._lock:
            clave_id = (id_decision or "").strip()
            clave = _clave(id_llamada, modalidad, [f"{i}:{r}" for i, r in moviles], motivo,
                           segundos_decision, id_sesion)
            previa = self._decisiones.get(clave_id)
            if previa is not None:   # reintento: no se vuelve a aplicar nada (aunque cambie la versión)
                if previa.clave != clave:
                    raise registro.ErrorConflicto(
                        f"Ya existe una decisión con el identificador {id_decision} y contenido "
                        "distinto.")
                return previa.registro, False
            self._exigir_no_terminado()
            self._exigir_en_cola(id_llamada)
            self._exigir_version(version_vista, "El turno cambió desde que abrió la llamada; "
                                                "vuelva a abrirla.")
            # --- todo lo que puede fallar, ANTES de guardar
            caso = self._caso(id_llamada)
            ev = casos.evaluar_eleccion(caso, moviles) if moviles else None
            reg = casos.construir_registro(
                caso, id_decision, id_sesion, modalidad, segundos_decision, moviles, motivo,
                origen="SIMULACION", id_solicitud=f"{self.id_turno}:{id_llamada}", evaluacion=ev)
            plan = self._planear(ev, caso) if ev else None
            guardado, creado = registro.guardar(reg)
            # Si creado=False, un intento anterior guardó esta decisión y no llegó a aplicarla (la
            # memoria del turno no la tiene): se aplica igual, por primera vez.
            try:
                self._aplicar(caso, plan, guardado, motivo)
            except Exception as exc:  # noqa: BLE001 - queda guardada: estado claro y reintento
                _log.error("Decisión %s guardada en el registro pero no aplicada al turno %s: %r",
                           clave_id, self.id_turno, exc)
                self._observaciones[id_llamada] = (
                    "La decisión quedó guardada en el registro pero no se aplicó al turno; "
                    "reintente con el mismo identificador.")
                raise ErrorAplicacion(
                    "La decisión se guardó, pero no se pudo aplicar al turno; reintente con el "
                    "mismo identificador.") from exc
            self._decisiones[clave_id] = _Decision(clave, guardado)
            return guardado, creado

    def _planear(self, ev: casos.Evaluacion, caso: casos.Caso) -> _Aplicacion:
        """Línea de tiempo de cada móvil elegida sobre una COPIA (minutos del turno). Puede fallar
        (duración desconocida...): por eso se hace antes de guardar. No toca el turno."""
        sid = caso.id_solicitud
        sol = self._solicitudes[sid]
        copias, partes, devueltas = {}, {}, []
        for a in ev.asignaciones:
            salida = (a.salida - self.inicio).total_seconds() / 60
            llegada = salida + a.viaje_min
            zona = casos.zonas().get(sol.id_zona, {})
            dur, _origen = self.estimador.duracion(
                a.tipo_movil, caso.codigo, sol, self.inicio + timedelta(minutes=llegada),
                zona.get("municipio", ""))
            copia = copy.deepcopy(self._moviles[a.id_movil])
            desviada, eliminadas = copia.asignar(self.reloj, salida, llegada, llegada + dur,
                                                 sol.id_zona, sid, caso.codigo)
            copias[a.id_movil] = copia
            partes[a.id_movil] = _Parte(float(a.distancia_km), float(a.costo), salida, a.viaje_min)
            devueltas += [(otra, a.id_movil) for otra in [desviada, *eliminadas]
                          if otra and otra != sid]
        return _Aplicacion(copias, partes, devueltas)

    def _aplicar(self, caso: casos.Caso, plan: _Aplicacion | None, guardado: dict,
                 motivo: str | None) -> None:
        """Confirma lo planeado (solo asignaciones: no hay nada que calcule ni falle a medias)."""
        sid = caso.id_solicitud
        if plan is None:   # pendiente: sigue en la cola con el motivo
            self._motivo_pendiente[sid] = (motivo or "").strip()
            self._observaciones.pop(sid, None)
            self._intentos[sid] = self._intentos.get(sid, 0) + 1
            self.version += 1
            return
        despacho = _Despacho(caso.codigo, max(self.reloj - self._llegadas[sid].minuto, 0.0),
                             guardado["cumple"], dict(plan.partes))
        self._moviles.update(plan.copias)
        self._intentos[sid] = self._intentos.get(sid, 0) + 1
        self._cola.remove(sid)
        self._motivo_pendiente.pop(sid, None)
        self._observaciones.pop(sid, None)
        self._despachos[sid] = despacho
        for p in plan.partes.values():
            self._km_comprometido += p.km
            self._costo_comprometido += p.costo
            self._km_efectivo += p.km
            self._costo_efectivo += p.costo
        for otra, id_movil in plan.devueltas:
            self._devolver_a_cola(otra, id_movil, sid)
        self.version += 1

    def _devolver_a_cola(self, sid: str, id_movil: str, destino: str) -> None:
        """Desvío R06 o reserva eliminada: la llamada pierde esa móvil y el tramo que ésta no llegó
        a recorrer se descuenta de los km y el costo efectivos; sin móviles, vuelve a la cola."""
        d = self._despachos.get(sid)
        if d is None:
            return
        parte = d.partes.pop(id_movil, None)
        if parte is not None:
            if parte.viaje > EPS:
                frac = min(max((self.reloj - parte.salida) / parte.viaje, 0.0), 1.0)
            else:
                frac = 1.0 if self.reloj >= parte.salida - EPS else 0.0
            self._km_efectivo -= parte.km * (1 - frac)
            self._costo_efectivo -= parte.costo * (1 - frac)
        if not d.partes:
            del self._despachos[sid]
            self._cola.append(sid)
            self._reasignadas.add(sid)
            self._observaciones[sid] = (f"Desviada: la móvil {id_movil} se reasignó a la llamada "
                                        f"{destino} (R06); vuelve a la cola.")

    # -------------------------------------------------------------- métricas
    def metricas(self) -> dict:
        with self._lock:
            return self._metricas()

    def _metricas(self) -> dict:
        """Cumplimiento sin sesgo de supervivencia: las pendientes que ya exceden el objetivo (o la
        meta R02) cuentan como incumplidas en el denominador; la espera de las despachadas
        (hasta la asignación) y la de las pendientes (hasta ahora) van por separado."""
        cola = self._cola_dict()
        por_codigo = {}
        for c in CODIGOS:
            ds = [d for d in self._despachos.values() if d.codigo == c]
            pend = [x for x in cola if x["codigo"] == c]
            medibles = [d for d in ds if d.cumple is not None]
            vencidas = sum(1 for x in pend if x["excede_objetivo"])
            cumplen = sum(1 for d in medibles if d.cumple)
            den = len(medibles) + vencidas
            llegadas = sum(1 for i, ll in self._llegadas.items()
                           if i in self._solicitudes and ll.clasificacion == c)
            fila = {"llegadas": llegadas, "despachadas": len(ds), "pendientes": len(pend),
                    "medidas": len(medibles), "pendientes_vencidas": vencidas,
                    "cumplen_objetivo": cumplen, "denominador_objetivo": den,
                    "pct_cumple": round(100 * cumplen / den, 1) if den else None,
                    "espera_asignacion_media_min": (round(sum(d.espera_min for d in ds) / len(ds), 2)
                                                    if ds else None),
                    "espera_actual_media_min": (round(sum(x["espera_min"] for x in pend) / len(pend), 2)
                                                if pend else None)}
            if c in ("01", "02"):
                vencidas_r02 = sum(1 for x in pend if x["excede_meta_r02"])
                fila["meta_r02_min"] = META_R02_MIN
                fila["cumplen_r02"] = sum(1 for d in ds if d.espera_min <= META_R02_MIN + EPS)
                fila["denominador_r02"] = len(ds) + vencidas_r02
            por_codigo[c] = fila
        ocupacion: dict[str, dict] = {}
        for mov in self._moviles.values():
            est = mov.estado_en(self.reloj)
            if est.estado == "FUERA_SERVICIO":
                continue
            o = ocupacion.setdefault(self._tipo(mov.id_movil), {"ocupadas": 0, "activas": 0})
            o["activas"] += 1
            o["ocupadas"] += est.estado not in LIBRES
        return {"llamadas_llegadas": len(self._llegadas),
                "resueltas_telefono": len(self._telefono),
                "rotulo_resueltas_telefono": turno_generador.ROTULO_ORIENTACION,
                "rotulo_r02": ROTULO_R02,
                "despachadas": len(self._despachos), "pendientes": len(self._cola),
                "pendientes_exceden_objetivo": sum(1 for x in cola if x["excede_objetivo"]),
                "por_codigo": por_codigo,
                "km_comprometidos": round(self._km_comprometido, 3),
                "km_efectivos": round(self._km_efectivo, 3),
                "costo_comprometido": round(self._costo_comprometido, 2),
                "costo_efectivo": round(self._costo_efectivo, 2),
                "km_acumulados": round(self._km_efectivo, 3),
                "costo_acumulado": round(self._costo_efectivo, 2), "ocupacion": ocupacion,
                "decisiones_guardadas": sum(self._intentos.values())}

    # ---------------------------------------------------------------- estado
    def estado(self) -> dict:
        with self._lock:
            return {
                "id_turno": self.id_turno, "foto": self.foto, "semilla": self.semilla,
                "n_llamadas": self.n_llamadas, "id_escenario": self.id_escenario, "aviso": AVISO,
                "version": self.version,
                "rotulos": [
                    f"Simulación sintética: {self.n_llamadas} llamadas muestreadas del histórico "
                    "ficticio; no es una réplica de producción",
                    f"Duración operativa: {self.estimador.rotulo}",
                    f"R06: {ROTULO_R06}"],
                "reloj": {"minuto": self.reloj, "instante": self.instante.isoformat(),
                          "inicio": self.inicio.isoformat(), "duracion_min": DURACION_MIN,
                          "limite_min": self._limite() if not self.terminado else self.reloj,
                          "prorroga": self.reloj >= DURACION_MIN - EPS and bool(self._cola)},
                "terminado": self.terminado,
                "cola": self._cola_dict(), "flota": self._flota_dict(),
                "metricas": self._metricas()}


# ------------------------------------------------------------------- almacén

MAX_TURNOS = 20


class AlmacenTurnos:
    """Turnos en memoria (máximo 20: se descarta el menos usado). Se pierden al reiniciar."""

    def __init__(self, maximo: int = MAX_TURNOS):
        self.maximo = maximo
        self._turnos: "OrderedDict[str, Turno]" = OrderedDict()
        self._lock = threading.Lock()

    def agregar(self, turno: Turno) -> None:
        with self._lock:
            self._turnos[turno.id_turno] = turno
            self._turnos.move_to_end(turno.id_turno)
            while len(self._turnos) > self.maximo:
                self._turnos.popitem(last=False)

    def obtener(self, id_turno: str) -> Turno:
        with self._lock:
            t = self._turnos.get(id_turno)
            if t is None:
                raise casos.ErrorNoEncontrado(
                    f"El turno se descartó (límite de {self.maximo} turnos en memoria) o el "
                    "servidor se reinició.", "TURNO_NO_EXISTE")
            self._turnos.move_to_end(id_turno)
            return t

    def __len__(self) -> int:
        return len(self._turnos)
