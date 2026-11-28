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
- `segundos_decision` de una persona es solo una medición del registro: no mueve el reloj. El
  despachador simulado sí lo gasta como tiempo simulado (ver más abajo).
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

Despachador simulado (opcional, `despachador="automatico"`): un actor DENTRO de la simulación
sintética (nunca decide sobre pacientes reales). Cuando está libre, en un instante `t` recorre la
cola en orden R01 y reevalúa en silencio cada llamada (sin consumir tiempo ni registrar nada) hasta
la primera que tenga alguna alternativa aplicable: esa es la que toma (nunca se salta una más grave
que ya tiene alternativas por esperar un reintento). Pasa `segundos_por_decision` segundos
simulados decidiendo y la asignación se aplica (y el motor la evalúa de nuevo) en
`t + segundos/60`: la espera hasta la asignación y R02 incluyen ese tiempo propio de decisión. Elige
la alternativa n.º 1 del motor (si no es aplicable, la n.º 2 y siguientes; incluye un plan R04).
Una llamada sin alternativas aplicables queda pendiente con su motivo (solo en memoria y en el
feed: las filas PENDIENTE del despachador simulado NO se guardan en el registro; las pendientes
humanas sí). Si nada se puede decidir no consume tiempo: espera al siguiente evento (llegada de una
llamada, fin de su ocupación, el instante en que una móvil queda libre o un reintento cada
`REINTENTO_MIN` minutos, que solo sirve de despertar). Es determinista y no depende del tamaño de
los avances. Se registra con origen SIMULACION, modalidad AUTOMATICA y sesión propia del turno
(`AUTO-<id_turno>`; los identificadores que empiezan por `AUTO-` están reservados y la API los
rechaza a las personas). Un conflicto de identificador en el registro no atasca el turno: se
anota en el log y en la llamada y se usa el siguiente sufijo de intento.

`llamadas_abiertas` de `avanzar` (máximo `MAX_ABIERTAS` = 5; la API rechaza más con 422): las
llamadas que la persona tiene abiertas. El despachador simulado no las toma ni las deja a medias:
si estaba decidiendo una que la persona abrió en ese lapso, la suelta (queda libre y sigue con otra).
Con más de 5 abiertas el cliente debe cerrar alguna: el límite acota el costo de cada avance.

Persistencia del avance automático: las filas se acumulan y se guardan en UN solo lote al final del
avance (`registro.guardar_lote`, por anexado). Si el lote falla se restaura el estado previo al
avance (el reloj no se mueve, la versión sí sube) y se puede reintentar: las mismas decisiones se
vuelven a calcular con los mismos identificadores. Con `despachador="persona"` el comportamiento es
el de siempre.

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
ROTULO_DESPACHADOR = ("Despachador simulado: elige la recomendación n.º 1 del motor; no es una "
                      "decisión humana")
PERSONA, AUTOMATICO = "persona", "automatico"
DESPACHADORES = (PERSONA, AUTOMATICO)
SEGUNDOS_DECISION_MIN, SEGUNDOS_DECISION_MAX, SEGUNDOS_DECISION_DEFECTO = 10.0, 600.0, 60.0
REINTENTO_MIN = 3.0               # minutos simulados entre reintentos de una llamada sin móviles
MOTIVO_SIN_MOVILES = "Sin móviles elegibles en este momento (despachador simulado)"
MOTIVO_NINGUNA = "Ninguna recomendación aplicable en este momento (despachador simulado)"
MOTIVO_AUTOMATICO = "Decisión del despachador simulado (recomendación n.º 1)"
PREFIJO_RESERVADO = "AUTO-"       # identificadores de decisión y sesión del despachador simulado
MAX_INTENTOS_ID = 5               # sufijos probados ante un conflicto de identificador
ADVERTENCIA_AUTOMATICA = "decisión del despachador simulado"
MAX_FEED = 20
MAX_ABIERTAS = 5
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
                 llamadas: list[Llamada] | None = None, despachador: str = PERSONA,
                 segundos_por_decision: float = SEGUNDOS_DECISION_DEFECTO):
        turno_generador.validar_foto(foto)
        self._validar_despachador(despachador, segundos_por_decision)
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
        self.despachador, self.segundos_por_decision = despachador, float(segundos_por_decision)
        self.id_sesion_auto = f"AUTO-{id_turno}"
        self._libre_despachador = 0.0                       # minuto en que queda libre
        self._reintento_en: dict[str, float] = {}           # llamada -> minuto del próximo despertar
        self._en_curso: tuple[str, float] | None = None     # (llamada que decide, minuto en que termina)
        self._despertar: float | None = None                # próximo instante en que vale la pena mirar
        self._excluidas_vistas: frozenset = frozenset()     # llamadas_abiertas del último avance
        self._conflicto_auto: set[str] = set()              # sin identificador libre: la decide la persona
        self._lote: list[dict] | None = None                # filas del avance automático por guardar
        self._feed: list[dict] = []                         # decisiones aplicadas, en orden
        self._revelar()

    @staticmethod
    def _validar_despachador(despachador, segundos) -> None:
        if despachador not in DESPACHADORES:
            raise casos.ErrorValidacion(
                f"Despachador inválido «{despachador}» (use persona o automatico).")
        if (isinstance(segundos, bool) or not isinstance(segundos, (int, float))
                or segundos != segundos
                or not (SEGUNDOS_DECISION_MIN <= segundos <= SEGUNDOS_DECISION_MAX)):
            raise casos.ErrorValidacion(
                f"Los segundos por decisión deben estar entre {SEGUNDOS_DECISION_MIN:g} y "
                f"{SEGUNDOS_DECISION_MAX:g}.")

    @property
    def automatico(self) -> bool:
        return self.despachador == AUTOMATICO

    def configurar_despachador(self, despachador: str, segundos_por_decision: float | None = None,
                               desde_version: int | None = None) -> None:
        """Cambia el modo en caliente. Si el modo no cambia no hace nada (ni sube la versión). Al
        pasar a automático el despachador simulado queda libre en el reloj actual o cuando
        terminaba su ocupación, lo que sea más tarde; la llamada que estaba decidiendo se suelta.
        Con `desde_version` distinta lanza TURNO_CAMBIO; sobre un turno terminado, TURNO_TERMINADO."""
        segundos = (self.segundos_por_decision if segundos_por_decision is None
                    else segundos_por_decision)
        self._validar_despachador(despachador, segundos)
        with self._lock:
            if self.terminado:
                raise _error_estado("El turno terminó: no se puede cambiar el despachador.",
                                    "TURNO_TERMINADO")
            self._exigir_version(desde_version, "El turno cambió desde la última lectura; se "
                                                "vuelve a leer el estado.")
            if despachador == self.despachador:
                return
            self.despachador, self.segundos_por_decision = despachador, float(segundos)
            self._en_curso = None
            self._despertar = None
            self._libre_despachador = max(self._libre_despachador, self.reloj)
            self.version += 1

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

    def avanzar(self, minutos: float, desde_version: int | None = None,
                llamadas_abiertas: tuple | list = ()) -> list[dict]:
        """Avanza el reloj 1..60 min (se recorta al tope: 240, o 300 con pendientes). Con
        `desde_version` distinta de la actual lanza TURNO_CAMBIO (evita un doble avance).
        `llamadas_abiertas`: las que la persona tiene abiertas; el despachador simulado no las
        toca. Devuelve las decisiones aplicadas durante el avance (vacío si decide la persona)."""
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
            antes = len(self._feed)
            if self.automatico:
                foto = self._instantanea()
                self._lote = []
                try:
                    self._avanzar_automatico(nuevo, frozenset(llamadas_abiertas))
                    self._revelar()
                    self._guardar_lote()
                except BaseException:   # nada quedó a medias: se vuelve al estado previo al avance
                    self._restaurar(foto)
                    raise
                finally:
                    self._lote = None
                    self.version += 1
            else:
                try:
                    self.reloj = nuevo
                    self._revelar()   # las móviles se liberan solas: su línea de tiempo es función del reloj
                finally:
                    self.version += 1
            return [dict(d) for d in self._feed[antes:]]

    # ------------------------------------------------------- despachador simulado
    _ATRIBUTOS_SIMPLES = (
        "reloj", "version", "_pos", "_km_comprometido", "_costo_comprometido", "_km_efectivo",
        "_costo_efectivo", "_libre_despachador", "_en_curso", "_despertar", "_excluidas_vistas")
    _ATRIBUTOS_COLECCION = (
        "_llegadas", "_solicitudes", "_cola", "_telefono", "_intentos", "_motivo_pendiente",
        "_reasignadas", "_observaciones", "_decisiones", "_reintento_en", "_feed",
        "_conflicto_auto")

    def _instantanea(self) -> dict:
        """Copia de lo que cambia durante un avance automático (para volver atrás si el lote del
        registro no se puede guardar). Las líneas de tiempo se reemplazan por copias al aplicar y
        los registros guardados no se mutan: basta copiar los contenedores."""
        foto = {a: getattr(self, a) for a in self._ATRIBUTOS_SIMPLES}
        foto.update({a: copy.copy(getattr(self, a)) for a in self._ATRIBUTOS_COLECCION})
        foto["_moviles"] = copy.deepcopy(self._moviles)
        foto["_despachos"] = copy.deepcopy(self._despachos)
        return foto

    def _restaurar(self, foto: dict) -> None:
        for a, v in foto.items():
            setattr(self, a, v)

    def _guardar_lote(self) -> None:
        lote, self._lote = self._lote or [], None
        if lote:
            registro.guardar_lote(lote)

    def _avanzar_automatico(self, objetivo: float, excluidas: frozenset) -> None:
        """Avanza por eventos hasta `objetivo`: llegadas, fin de la ocupación del despachador,
        despertares (reintentos, móviles que quedan libres). Actúa solo en instantes < objetivo
        (así el resultado no depende de cómo se parta el avance); el reloj termina en `objetivo`
        salvo que el turno acabe antes."""
        if excluidas != self._excluidas_vistas:
            self._excluidas_vistas = excluidas
            self._despertar = None
        t = self.reloj
        while t < objetivo - EPS:
            self.reloj = t
            self._revelar()
            if self.terminado:
                return
            self._paso_despachador(t, excluidas)
            t = min(self._proximo_evento(t), objetivo)
        self.reloj = objetivo

    def _proximo_evento(self, t: float) -> float:
        eventos = []
        if self._pos < len(self._llamadas):
            eventos.append(self._llamadas[self._pos].minuto)
        if self._en_curso is not None:
            eventos.append(self._en_curso[1])
        else:
            eventos.append(self._libre_despachador)
            if self._despertar is not None:
                eventos.append(self._despertar)
        return min((e for e in eventos if e > t + EPS), default=float("inf"))

    def _paso_despachador(self, t: float, excluidas: frozenset) -> None:
        if self._en_curso is not None and t >= self._en_curso[1] - EPS:
            self._cerrar_decision(t, excluidas)
        if (self._en_curso is None and t >= self._libre_despachador - EPS
                and (self._despertar is None or t >= self._despertar - EPS)):
            sid = self._elegir_llamada(t, excluidas)
            if sid is not None:
                fin = t + self.segundos_por_decision / 60
                self._en_curso, self._libre_despachador, self._despertar = (sid, fin), fin, None
            else:
                self._despertar = self._calcular_despertar(t, excluidas)

    def _calcular_despertar(self, t: float, excluidas: frozenset) -> float | None:
        """Próximo instante en que algo pudo cambiar para una llamada que hoy no se puede decidir:
        llegada de otra llamada, un reintento o el momento en que una móvil queda libre."""
        eventos = []
        if self._pos < len(self._llamadas):
            eventos.append(self._llamadas[self._pos].minuto)
        pendientes = [i for i in self._cola if i not in excluidas and i not in self._conflicto_auto]
        if pendientes:
            eventos += [r for i, r in self._reintento_en.items() if i in pendientes]
            eventos += [tr.inicio for mov in self._moviles.values() for tr in mov.tramos
                        if tr.estado == "DISPONIBLE"]
        return min((e for e in eventos if e > t + EPS), default=None)

    def _alternativa_aplicable(self, caso: casos.Caso
                               ) -> tuple[list | None, casos.Evaluacion | None, str]:
        """La primera alternativa del motor que pasa la evaluación (la n.º 1 si es aplicable):
        (móviles elegidas, evaluación, motivo). Sin ninguna: (None, None, motivo de pendiente)."""
        alternativas = caso.recomendacion.alternativas
        if not alternativas:
            return None, None, MOTIVO_SIN_MOVILES
        for n, alt in enumerate(alternativas, start=1):
            elegidas = [(a.id_movil, a.rol) for a in alt.asignaciones]
            try:
                ev = casos.evaluar_eleccion(caso, elegidas)
            except casos.ErrorValidacion:   # no es aplicable ahora: se prueba la siguiente
                continue
            ev.advertencias.append(ADVERTENCIA_AUTOMATICA)
            motivo = (MOTIVO_AUTOMATICO if n == 1 else
                      f"Decisión del despachador simulado (recomendación n.º {n})")
            return elegidas, ev, motivo
        return None, None, MOTIVO_NINGUNA

    def _elegir_llamada(self, t: float, excluidas: frozenset) -> str | None:
        """El despachador, libre en `t`, recorre la cola R01 y reevalúa en silencio cada llamada
        por delante: devuelve la primera con alguna alternativa aplicable (None si ninguna). Las
        que no la tienen quedan pendientes (una sola vez, en memoria) y se vuelven a mirar en el
        siguiente evento; nada se registra ni consume tiempo."""
        for sol in self._cola_ordenada():
            sid = sol.id_solicitud
            if sid in excluidas or sid in self._conflicto_auto:
                continue
            elegidas, _ev, motivo = self._alternativa_aplicable(self._caso(sid))
            if elegidas:
                self._reintento_en.pop(sid, None)
                return sid
            self._marcar_pendiente_auto(sid, motivo)
            if self._reintento_en.get(sid, -1.0) <= t + EPS:
                self._reintento_en[sid] = t + REINTENTO_MIN
        return None

    def _marcar_pendiente_auto(self, sid: str, motivo: str) -> None:
        """Pendiente del despachador simulado: solo en memoria (no se guarda en el registro)."""
        if sid in self._motivo_pendiente:
            return
        self._motivo_pendiente[sid] = motivo
        ll = self._llegadas[sid]
        self._feed.append({
            "id_decision": f"{PREFIJO_RESERVADO}{self.id_turno}-{sid}-PENDIENTE-{self.reloj:.3f}",
            "minuto": self.reloj, "id_llamada": sid,
            "codigo": reglas.codigo_vigente(self._solicitudes[sid], self.instante),
            "moviles": [], "pendiente": True, "tipo_plan": "PENDIENTE", "llegada_min": None,
            "llegada_ambulancia_min": None, "espera_min": max(self.reloj - ll.minuto, 0.0),
            "cumple": None, "automatica": True, "modalidad": casos.MODALIDAD_AUTOMATICA,
            "motivo": motivo})

    def _cerrar_decision(self, t: float, excluidas: frozenset) -> None:
        """Termina el tiempo de decisión: el motor evalúa en `t` y se aplica la elección."""
        sid, _fin = self._en_curso
        self._en_curso = None
        self._despertar = None
        if sid not in self._cola or sid in excluidas:   # la decidió la persona o la tiene abierta
            return
        caso = self._caso(sid)
        elegidas, ev, motivo = self._alternativa_aplicable(caso)
        if not elegidas:   # en estos segundos cambió la flota: queda pendiente
            self._marcar_pendiente_auto(sid, motivo)
            self._reintento_en[sid] = t + REINTENTO_MIN
            return
        self._decidir_automatica(sid, caso, elegidas, ev, motivo)
        self._reintento_en.pop(sid, None)

    def _decidir_automatica(self, sid: str, caso: casos.Caso, elegidas: list,
                            ev: casos.Evaluacion, motivo: str) -> None:
        """Registra y aplica la decisión. Ante un conflicto de identificador en el registro (otro
        contenido con el mismo id) no propaga el error: lo deja en el log y en la llamada y
        prueba el siguiente sufijo de intento; agotados, la llamada queda para la persona."""
        base = self._intentos.get(sid, 0) + 1
        for k in range(MAX_INTENTOS_ID + 1):
            id_decision = f"{PREFIJO_RESERVADO}{self.id_turno}-{sid}-{base + k}"
            try:
                self._decidir(id_decision, self.id_sesion_auto, sid, casos.MODALIDAD_AUTOMATICA,
                              self.segundos_por_decision, elegidas, motivo, None, caso=caso,
                              evaluacion=ev)
                return
            except registro.ErrorConflicto as exc:
                _log.warning("Conflicto de identificador %s en el turno %s: %s", id_decision,
                             self.id_turno, exc)
                self._observaciones[sid] = (
                    f"Conflicto de identificador en el registro ({id_decision}); el despachador "
                    "simulado probó otro.")
        self._conflicto_auto.add(sid)
        self._observaciones[sid] = ("El despachador simulado no pudo registrar su decisión "
                                    "(conflicto de identificadores): decida usted esta llamada.")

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
        if modalidad not in casos.MODALIDADES:
            raise casos.ErrorValidacion(f"Modalidad inválida «{modalidad}» (use MANUAL o ASISTIDA).")
        if any((x or "").upper().startswith(PREFIJO_RESERVADO) for x in (id_decision, id_sesion)):
            raise casos.ErrorValidacion(
                f"Los identificadores que empiezan por «{PREFIJO_RESERVADO}» están reservados al "
                "despachador simulado.")
        with self._lock:
            return self._decidir(id_decision, id_sesion, id_llamada, modalidad, segundos_decision,
                                 moviles, motivo, version_vista)

    def _decidir(self, id_decision: str, id_sesion: str, id_llamada: str, modalidad: str,
                 segundos_decision: float, moviles: list[tuple[str, str]], motivo: str | None,
                 version_vista: int | None, caso: casos.Caso | None = None,
                 evaluacion: casos.Evaluacion | None = None) -> tuple[dict, bool]:
        """Cuerpo de `decidir` (con el candado tomado). El despachador simulado pasa el `caso` y la
        `evaluacion` ya calculados para no repetir el motor."""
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
        caso = caso or self._caso(id_llamada)
        ev = (evaluacion or casos.evaluar_eleccion(caso, moviles)) if moviles else None
        reg = casos.construir_registro(
            caso, id_decision, id_sesion, modalidad, segundos_decision, moviles, motivo,
            origen="SIMULACION", id_solicitud=f"{self.id_turno}:{id_llamada}", evaluacion=ev)
        plan = self._planear(ev, caso) if ev else None
        if modalidad == casos.MODALIDAD_AUTOMATICA and self._lote is not None:
            guardado, creado = registro.preparar(reg)   # se guarda en el lote al final del avance
        else:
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
        if modalidad == casos.MODALIDAD_AUTOMATICA and self._lote is not None and creado:
            self._lote.append(reg)
        self._anotar(guardado, id_llamada, modalidad == casos.MODALIDAD_AUTOMATICA)
        return guardado, creado

    def _anotar(self, guardado: dict, id_llamada: str, automatica: bool) -> None:
        """Entrada del feed «últimas decisiones» (una por decisión aplicada)."""
        detalle = guardado.get("detalle") or []
        self._feed.append({
            "id_decision": guardado["id_decision"], "minuto": self.reloj, "id_llamada": id_llamada,
            "codigo": guardado["codigo_emi"],
            "moviles": [{"id_movil": m["id_movil"], "rol": m["rol"], "tipo_movil": m["tipo"]}
                        for m in detalle],
            "pendiente": not detalle, "tipo_plan": guardado["tipo_plan"],
            "llegada_min": guardado["primera_llegada_min"],
            "llegada_ambulancia_min": guardado["llegada_ambulancia_min"],
            "espera_min": max(self.reloj - self._llegadas[id_llamada].minuto, 0.0),
            "cumple": guardado["cumple"], "automatica": automatica,
            "modalidad": guardado["modalidad"], "motivo": guardado["motivo"] or None})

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
        self._despertar = None   # la flota o la cola cambian: el despachador simulado vuelve a mirar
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
                "decisiones_guardadas": sum(self._intentos.values()),
                "decisiones_automaticas": sum(1 for d in self._feed
                                             if d["automatica"] and not d["pendiente"])}

    # ---------------------------------------------------------------- estado
    def estado(self) -> dict:
        with self._lock:
            return {
                "id_turno": self.id_turno, "foto": self.foto, "semilla": self.semilla,
                "n_llamadas": self.n_llamadas, "id_escenario": self.id_escenario, "aviso": AVISO,
                "version": self.version,
                "despachador": self.despachador,
                "segundos_por_decision": self.segundos_por_decision,
                "despachador_libre_en": (round(self._libre_despachador, 3)
                                         if self.automatico else None),
                "rotulo_despachador": ROTULO_DESPACHADOR if self.automatico else None,
                "ultimas_decisiones": [dict(d) for d in reversed(self._feed[-MAX_FEED:])],
                "rotulos": [
                    f"Simulación sintética: {self.n_llamadas} llamadas muestreadas del histórico "
                    "ficticio; no es una réplica de producción",
                    f"Duración operativa: {self.estimador.rotulo}",
                    f"R06: {ROTULO_R06}",
                    *([ROTULO_DESPACHADOR] if self.automatico else [])],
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
