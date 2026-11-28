"""F4: estado de un caso (punto de decisión de una solicitud) y evaluación de la elección.

El caso se reconstruye con el simulador de F3 (política «referencia») justo ANTES del punto de
decisión: eventos del minuto y decisiones previas ya aplicadas, pero no la de este punto.
La decisión de referencia y el comentario del coordinador se conservan solo dentro del caso (para
la revisión posterior) y nunca salen en `a_dict`.

«El pasado del escenario ya ocurrió»: para abrir una solicitud posterior del escenario el
simulador aplica las decisiones de REFERENCIA de las solicitudes anteriores (no las del ensayo de
la persona). Es legítimo y deliberado: da a todas las personas el mismo estado de partida. Lo que
no se adelanta es el futuro de la propia solicitud: los puntos posteriores (orden > 1) solo se
descubren y abren tras decidir el anterior (`siguiente_punto`, `tras_decision` en la API).

Dos catálogos (F7, C1): el PASADO del escenario (reconstrucción del estado) usa SIEMPRE el
catálogo en modo `formula`, como el banco: así la flota, el conjunto de elegibles y los descartes
de un punto no dependen del estimador. El estimador configurado (`EMI_ESTIMADOR_VIAJE`, modelo IA
si está activo) se usa SOLO para evaluar el punto actual: elegibles, recomendación, evaluación de
la elección (`construir_registro`) y evaluación de la referencia en la revisión. En el turno
(simulación sintética, F6) el estimador configurado sí se usa también para aplicar las
asignaciones: es el futuro propio de la simulación, no un pasado ya ocurrido.

Demo académica con datos ficticios: el sistema recomienda, el despachador decide.
"""
import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from app import modelos, reglas
from app.catalogo import RUTA_ENTRADA, Catalogo, cargar_catalogo
from app.escenarios import leer_csv
from app.linea_tiempo import Duraciones, calcular_duraciones
from app.metricas import (APOYO_MEDICO, PLAN_AMBULANCIA, PRINCIPAL, REASIGNACION, TRASLADO,
                          tipo_punto)
from app.motor import (Alternativa, Asignacion, Descarte, EstadoMovil, Recomendacion,
                       evaluar_movil, evaluar_plan, fmt)
from app.reglas import EPS
from app.registro import VERSION_ESQUEMA
from app.simulador import Simulador

try:  # M6: hora de Colombia (sin horario de verano, siempre -05:00)
    from zoneinfo import ZoneInfo
    ZONA_HORARIA = ZoneInfo("America/Bogota")
except Exception:  # noqa: BLE001 - sin tzdata (Windows): desfase fijo equivalente
    ZONA_HORARIA = timezone(timedelta(hours=-5))

MODALIDADES = ("MANUAL", "ASISTIDA")
# El despachador automático simulado del turno (F6+) registra su propia modalidad: NO es una
# decisión humana y nunca se acepta por la API de ensayos (`MODALIDADES` es lo que puede elegir
# una persona).
MODALIDAD_AUTOMATICA = "AUTOMATICA"
MODALIDADES_REGISTRO = MODALIDADES + (MODALIDAD_AUTOMATICA,)
ROLES = (reglas.ROL_ATENCION, reglas.ROL_ATENCION_Y_TRASLADO, reglas.ROL_PRIMER_RESPONDIENTE,
         reglas.ROL_APOYO_MEDICO, reglas.ROL_TRASLADO)


class _ErrorConCodigo:
    """Mensaje en español + `codigo` estable opcional (la API lo devuelve junto a `detail`)."""

    def __init__(self, mensaje: str = "", codigo: str | None = None):
        super().__init__(mensaje)
        self.codigo = codigo


class ErrorNoEncontrado(_ErrorConCodigo, LookupError):
    """La solicitud, el escenario o el punto de decisión no existen."""


class ErrorValidacion(_ErrorConCodigo, ValueError):
    """La elección no es válida (móvil descartada, rol inválido, plan imposible...)."""


class ErrorEstado(_ErrorConCodigo, Exception):
    """El caso no se puede abrir por el estado del escenario (p. ej. solicitud cancelada)."""


@lru_cache(maxsize=1)
def _catalogo() -> Catalogo:
    """Catálogo de EVALUACIÓN: estimador de viaje configurado (entorno, por defecto auto)."""
    return cargar_catalogo(RUTA_ENTRADA)


@lru_cache(maxsize=1)
def _catalogo_estado() -> Catalogo:
    """Catálogo del ESTADO (el pasado del escenario): siempre la fórmula."""
    return replace(_catalogo(), modo_viaje="formula")


@lru_cache(maxsize=1)
def _duraciones() -> Duraciones:
    return calcular_duraciones(RUTA_ENTRADA)


@lru_cache(maxsize=1)
def zonas() -> dict[str, dict]:
    return {r["id_zona"]: {"id_zona": r["id_zona"], "municipio": r["municipio"],
                           "comuna": r["comuna"], "lat": float(r["lat_centroide"]),
                           "lon": float(r["lon_centroide"]), "demanda": r["demanda_relativa"]}
            for r in leer_csv(RUTA_ENTRADA / "zonas.csv")}


@lru_cache(maxsize=1)
def _solicitudes_por_id() -> dict[str, dict[str, str]]:
    return {r["id_solicitud"]: dict(r) for r in leer_csv(RUTA_ENTRADA / "solicitudes.csv")}


@lru_cache(maxsize=1)
def _puntos_por_solicitud() -> dict[tuple[str, int], dict]:
    """(id_solicitud, orden) -> {orden, tipo_punto, minuto} de la fila de referencia.
    Solo se sirve de aquí el punto SIGUIENTE a uno ya decidido."""
    return {(r["id_solicitud"], int(r["orden_movil"])):
            {"orden": int(r["orden_movil"]), "tipo_punto": tipo_punto(r["rol"], int(r["orden_movil"])),
             "minuto": float(r["minuto_asignacion"])}
            for r in leer_csv(RUTA_ENTRADA / "decision_despachador.csv")}


def primer_punto(id_solicitud: str) -> dict | None:
    """Punto 1 de la solicitud (el único que se lista antes de decidir)."""
    p = _puntos_por_solicitud().get((id_solicitud, 1))
    return dict(p) if p else None


def siguiente_punto(id_solicitud: str, orden: int) -> dict | None:
    """Punto de decisión que sigue a (id_solicitud, orden), o None si no hay. Solo debe
    mostrarse DESPUÉS de guardar la decisión de `orden`."""
    p = _puntos_por_solicitud().get((id_solicitud, orden + 1))
    return dict(p) if p else None


@dataclass
class Caso:
    id_solicitud: str
    id_escenario: str
    orden: int
    tipo_punto: str
    minuto: float
    instante: datetime
    codigo: str
    objetivo_min: float
    posible_traslado: bool
    solicitud: reglas.Solicitud
    flota_total: list[EstadoMovil]          # toda la flota (para mostrar)
    flota_motor: list[EstadoMovil]          # la que se ofrece al motor (sin reservadas)
    reservadas: dict[str, str]              # id_movil -> solicitud para la que está reservada
    elegibles: list[Asignacion]             # evaluadas con el motor (estimador configurado)
    descartes: list[Descarte]               # no elegibles, con motivo, por id_movil
    recomendacion: Recomendacion
    solo_traslado: bool = False
    instante_ref: datetime | None = None
    simulador: Simulador | None = field(default=None, repr=False)
    # Datos de referencia: solo para la revisión posterior, nunca en `a_dict`.
    fila_referencia: dict[str, str] = field(default_factory=dict, repr=False)

    @property
    def desde(self) -> str:
        return "la reclasificación" if self.instante_ref is not None else "la solicitud"


# ------------------------------------------------------------------- abrir caso

def _kwargs_motor(tipo: str, instante_ref: datetime | None) -> dict:
    if tipo == TRASLADO:
        return {"solo_traslado": True, "instante_referencia": instante_ref}
    if tipo == PLAN_AMBULANCIA:
        return {"solo_traslado": True}
    return {}


def evaluar_elegibles(flota_motor: list[EstadoMovil], extra: list[Descarte], sol: reglas.Solicitud,
                      codigo: str, traslado: bool, instante: datetime,
                      instante_ref: datetime | None = None, solo_traslado: bool = False
                      ) -> tuple[list[Asignacion], list[Descarte]]:
    """Evalúa cada móvil ofrecida al motor (estimador de viaje configurado): (elegibles, descartes), ambos
    por id_movil. `extra` son las descartes previas (móviles reservadas). Compartido con F6."""
    origen = instante_ref or sol.hora_solicitud
    base_min = (instante - origen).total_seconds() / 60
    desfase = (origen - sol.hora_solicitud).total_seconds() / 60
    elegibles: list[Asignacion] = []
    descartes: list[Descarte] = list(extra)
    cat = _catalogo()
    # Una sola predicción del modelo (N filas) para todas las móviles del punto.
    resultados = cat.en_lote(lambda: [
        evaluar_movil(est, sol, codigo, traslado, instante, base_min, cat, solo_traslado)
        for est in flota_motor])
    for r in resultados:
        if isinstance(r, Descarte):
            descartes.append(r)
        elif solo_traslado and r.tipo_movil not in reglas.TIPOS_AMBULANCIA:
            descartes.append(Descarte(r.id_movil, r.tipo_movil,
                                      "necesidad de traslado: solo ambulancias (R03)"))
        else:
            r.desde_solicitud_min = r.llegada_min + desfase
            elegibles.append(r)
    elegibles.sort(key=lambda a: a.id_movil)
    descartes.sort(key=lambda d: d.id_movil)
    return elegibles, descartes


@lru_cache(maxsize=512)
def abrir_caso(id_solicitud: str, orden: int = 1) -> Caso:
    """Estado justo antes del punto de decisión (id_solicitud, orden). Determinista y cacheado."""
    fila_sol = _solicitudes_por_id().get(id_solicitud)
    if fila_sol is None:
        raise ErrorNoEncontrado(f"No existe la solicitud {id_solicitud}.", "SOLICITUD_NO_EXISTE")
    esc = fila_sol["id_escenario"]
    sim = Simulador(esc, "referencia", _catalogo_estado(), RUTA_ENTRADA, _duraciones())
    try:
        fila, m = sim.avanzar_hasta_punto(id_solicitud, orden)
    except KeyError:
        raise ErrorNoEncontrado(
            f"La solicitud {id_solicitud} no tiene el punto de decisión {orden}.",
            "PUNTO_NO_EXISTE") from None
    if id_solicitud in sim.cerradas:
        raise ErrorEstado(f"La solicitud {id_solicitud} fue cancelada antes de este punto.",
                          "SOLICITUD_CANCELADA")

    sol = sim.solicitudes[id_solicitud]
    instante = sim.inicio + timedelta(minutes=m)
    codigo = reglas.codigo_vigente(sol, instante)
    tipo = tipo_punto(fila["rol"], orden)
    solo_traslado = tipo in (TRASLADO, PLAN_AMBULANCIA)
    instante_ref = None
    if tipo == TRASLADO:
        nec = sim.necesidad_abierta(id_solicitud)
        instante_ref = sim.inicio + timedelta(minutes=nec.minuto) if nec else None
    traslado = solo_traslado or reglas.posible_traslado(sol.motivo_consulta, sol.discriminador)

    flota_motor, extra = sim.flota_para_motor(m)

    def recomendar(elegibles: list[Asignacion], descartes: list[Descarte]) -> Recomendacion:
        if tipo == APOYO_MEDICO:
            rec = _recomendacion_apoyo(sim, id_solicitud, codigo,
                                       float(reglas.OBJETIVO_MIN[codigo]), instante, traslado,
                                       elegibles, descartes, flota_motor, "la solicitud")
        else:
            rec = sim.recomendar_en(id_solicitud, m, _catalogo(),
                                    **_kwargs_motor(tipo, instante_ref))
        if tipo == PLAN_AMBULANCIA:  # M4: mismo rol que se acepta y que registra la decisión
            for alt in rec.alternativas:
                alt.asignaciones = [replace(a, rol=reglas.ROL_ATENCION_Y_TRASLADO)
                                    for a in alt.asignaciones]
        return rec

    return armar_caso(sol, esc, orden, tipo, m, instante, codigo, traslado, sim.flota(m),
                      flota_motor, extra, recomendar, solo_traslado, instante_ref, sim, dict(fila))


def armar_caso(sol: reglas.Solicitud, id_escenario: str, orden: int, tipo_punto: str, minuto: float,
               instante: datetime, codigo: str, traslado: bool, flota_total: list[EstadoMovil],
               flota_motor: list[EstadoMovil], extra: list[Descarte],
               recomendar: Callable[[list[Asignacion], list[Descarte]], Recomendacion],
               solo_traslado: bool = False, instante_ref: datetime | None = None,
               simulador: Simulador | None = None, fila_referencia: dict[str, str] | None = None
               ) -> Caso:
    """Caso común a F4 (`abrir_caso`) y F6 (turno): evalúa las elegibles con la fórmula del motor,
    pide la recomendación (`recomendar(elegibles, descartes)`; quien la arma agrega las reservadas
    `extra` a sus descartadas) y construye el `Caso`."""
    elegibles, descartes = evaluar_elegibles(flota_motor, extra, sol, codigo, traslado, instante,
                                             instante_ref, solo_traslado)
    rec = recomendar(elegibles, descartes)
    objetivo = float(reglas.OBJETIVO_MIN[codigo])
    return Caso(sol.id_solicitud, id_escenario, orden, tipo_punto, minuto, instante, codigo,
                objetivo, rec.posible_traslado, sol, flota_total, flota_motor,
                {d.id_movil: d.motivo for d in extra}, elegibles, descartes, rec, solo_traslado,
                instante_ref, simulador, fila_referencia or {})


def _recomendacion_apoyo(sim: Simulador, id_solicitud: str, codigo: str, objetivo: float,
                         instante: datetime, traslado: bool, elegibles: list[Asignacion],
                         descartes: list[Descarte], flota_motor: list[EstadoMovil],
                         desde: str) -> Recomendacion:
    """I2: en el punto APOYO_MEDICO la única sugerencia es el apoyo D07 (VMD con rol
    APOYO_MEDICO) del plan del punto principal, evaluado con el estado actual."""
    plan = sim.plan_de(id_solicitud)
    alt0 = plan.alternativas[0] if plan and plan.alternativas else None
    sugerido = alt0.apoyo_sugerido if alt0 is not None else None
    mensajes: list[str] = []
    alternativas: list[Alternativa] = []
    if sugerido is None:
        mensajes.append("El motor no sugirió apoyo médico (D07) en el punto principal")
    else:
        actual = next((a for a in elegibles if a.id_movil == sugerido.id_movil), None)
        if actual is None:
            mensajes.append(f"El apoyo sugerido {sugerido.id_movil} ya no está disponible")
        else:
            alt = evaluar_plan([replace(actual, rol=reglas.ROL_APOYO_MEDICO,
                                        advertencias=list(actual.advertencias))],
                               objetivo, flota_motor, _catalogo(), instante, desde)
            alt.posicion = 1
            alt.reglas.append("D07")
            alt.explicacion = "Apoyo médico sugerido (D07): " + alt.explicacion
            alternativas.append(alt)
    return Recomendacion(id_solicitud, codigo, objetivo, instante, traslado, alternativas,
                         list(descartes), mensajes)


# ------------------------------------------------------------------ serialización

def asignacion_a_dict(a: Asignacion, con_preferencia: bool = True) -> dict:
    info = _catalogo().moviles.get(a.id_movil)
    d = {"id_movil": a.id_movil, "tipo_movil": a.tipo_movil, "rol": a.rol,
         "zona_origen": a.id_zona_origen, "estado": a.estado, "espera_min": a.espera_min,
         "salida": a.salida.isoformat(), "viaje_min": a.viaje_min, "llegada_min": a.llegada_min,
         "viaje_formula_min": a.viaje_formula_min, "estimador_viaje": a.estimador_viaje,
         "estimador_viaje_motivo": a.estimador_viaje_motivo,
         "distancia_km": a.distancia_km, "costo": a.costo,
         # tarifas del catálogo con las que se calculó el costo (explicación del costo)
         "costo_km": info.costo_km if info else None,
         "costo_hora": info.costo_hora if info else None,
         "advertencias": list(a.advertencias),
         "desde_solicitud_min": a.desde_solicitud_min}
    if con_preferencia:
        d["preferencia"] = a.preferencia
    return d


def llegada_con_formula(alt: Alternativa) -> tuple[float, bool]:
    """Llegada de la primera móvil si el viaje se estimara con la fórmula (valle × factor) y si
    cumpliría el objetivo. Solo cambia el viaje de esa móvil: las reglas y el resto no se tocan.
    Con la fórmula (o sin dato de fórmula) coincide con la llegada de la alternativa."""
    primera = alt.asignaciones[0]
    llegada = alt.llegada_primera_min
    if primera.estimador_viaje == "modelo" and primera.viaje_formula_min is not None:
        llegada = llegada - primera.viaje_min + primera.viaje_formula_min
    objetivo = alt.llegada_primera_min + alt.margen_min
    return llegada, llegada <= objetivo + EPS


def alternativa_a_dict(alt: Alternativa) -> dict:
    llegada_formula, cumple_formula = llegada_con_formula(alt)
    return {"posicion": alt.posicion,
            "moviles": [asignacion_a_dict(a) for a in alt.asignaciones],
            "llegada_primera_min": alt.llegada_primera_min, "cumple": alt.cumple,
            "llegada_formula_min": llegada_formula, "cumple_formula": cumple_formula,
            "margen_min": alt.margen_min, "costo_total": alt.costo_total,
            "reglas": list(alt.reglas), "advertencias": list(alt.advertencias),
            "explicacion": alt.explicacion,
            "apoyo_sugerido": asignacion_a_dict(alt.apoyo_sugerido) if alt.apoyo_sugerido else None,
            "ambulancia_pendiente": alt.ambulancia_pendiente,
            "ventaja_r04_min": alt.ventaja_r04_min,
            "llegada_ambulancia_min": alt.llegada_ambulancia_min}


def roles_permitidos(caso: Caso, tipo_movil: str) -> list[str]:
    """Roles que la persona puede dar a una móvil de ese tipo en este punto."""
    if tipo_movil in reglas.TIPOS_AMBULANCIA:
        if caso.tipo_punto == TRASLADO:
            return [reglas.ROL_TRASLADO]
        if caso.tipo_punto == APOYO_MEDICO:
            return []
        return [reglas.ROL_ATENCION_Y_TRASLADO]
    if tipo_movil == "VMD":
        if caso.tipo_punto == APOYO_MEDICO:
            return [reglas.ROL_APOYO_MEDICO]
        if caso.tipo_punto in (PRINCIPAL, REASIGNACION):
            if caso.codigo in ("01", "02"):
                return [reglas.ROL_PRIMER_RESPONDIENTE]
            return [reglas.ROL_ATENCION]
    return []


def a_dict(caso: Caso, modalidad: str, solicitud: dict | None = None) -> dict:
    """Respuesta de la API. En MANUAL no hay ranking, explicaciones ni apoyo sugerido.
    `solicitud` (F6) reemplaza el bloque de la solicitud, que por defecto sale del escenario."""
    sol, zs = caso.solicitud, zonas()
    z = zs.get(sol.id_zona, {})
    flota = []
    for est in caso.flota_total:
        info = _catalogo().moviles.get(est.id_movil)
        zona = zs.get(est.id_zona_actual, {})
        flota.append({"id_movil": est.id_movil, "tipo_movil": info.tipo_movil if info else "?",
                      "estado": est.estado, "id_zona_actual": est.id_zona_actual,
                      "lat": zona.get("lat"), "lon": zona.get("lon"),
                      "min_para_liberarse": est.min_para_liberarse,
                      "reservada": caso.reservadas.get(est.id_movil)})
    elegibles = []
    for a in caso.elegibles:
        d = asignacion_a_dict(a, con_preferencia=False)
        d.pop("rol")
        d["roles_permitidos"] = roles_permitidos(caso, a.tipo_movil)
        elegibles.append(d)
    out = {
        "modalidad": modalidad,
        "id_escenario": caso.id_escenario,
        "solicitud": solicitud if solicitud is not None else {
            "id_solicitud": sol.id_solicitud, "id_zona": sol.id_zona,
            "municipio": z.get("municipio"), "comuna": z.get("comuna"),
            "lat": z.get("lat"), "lon": z.get("lon"),
            "minuto_llegada": float(_solicitudes_por_id()[caso.id_solicitud]["minuto_llegada"]),
            "hora_solicitud": sol.hora_solicitud.isoformat(),
            "codigo_inicial": sol.codigo_inicial, "motivo_consulta": sol.motivo_consulta,
            "discriminador": sol.discriminador},
        "orden": caso.orden, "tipo_punto": caso.tipo_punto,
        "minuto": caso.minuto, "instante": caso.instante.isoformat(),
        "codigo_vigente": caso.codigo, "objetivo_min": caso.objetivo_min,
        "posible_traslado": caso.posible_traslado,
        "medido_desde": caso.desde,
        "flota": flota,
        "elegibles": elegibles,
        "descartes": [{"id_movil": d.id_movil, "tipo_movil": d.tipo_movil, "motivo": d.motivo}
                      for d in caso.descartes],
    }
    if modalidad == "ASISTIDA":
        rec = caso.recomendacion
        out["recomendacion"] = {
            "alternativas": [alternativa_a_dict(a) for a in rec.alternativas],
            "descartadas": [{"id_movil": d.id_movil, "tipo_movil": d.tipo_movil,
                             "motivo": d.motivo} for d in rec.descartadas],
            "mensajes": list(rec.mensajes)}
    return out


# --------------------------------------------------------------------- elección

@dataclass
class Evaluacion:
    asignaciones: list[Asignacion]
    alternativa: Alternativa
    tipo_plan: str                  # SIMPLE | R04
    posicion_sugerida: int | None
    fue_sugerida: bool
    advertencias: list[str] = field(default_factory=list)
    r04_en_condiciones: bool | None = None   # None si no es un plan R04

    @property
    def llegada_ambulancia_min(self) -> float | None:
        return self.alternativa.llegada_ambulancia_min

    @property
    def km_total(self) -> float:
        return float(sum(a.distancia_km for a in self.asignaciones))


def evaluar_eleccion(caso: Caso, moviles_elegidos: list[tuple[str, str]]) -> Evaluacion:
    """Evalúa con la fórmula del motor lo que eligió la persona: [(id_movil, rol)].

    Una sola móvil elegible, o un plan R04 (VMD con PRIMER_RESPONDIENTE_ESTABILIZACION +
    ambulancia con ATENCION_Y_TRASLADO) en códigos 01/02. Lanza ErrorValidacion con el motivo."""
    if not moviles_elegidos:
        raise ErrorValidacion("Elija al menos una móvil o marque la decisión como pendiente.")
    if len(moviles_elegidos) > 2:
        raise ErrorValidacion("Una decisión admite una móvil o un plan R04 de dos móviles.")
    ids = [i for i, _ in moviles_elegidos]
    if len(set(ids)) != len(ids):
        raise ErrorValidacion("No se puede repetir la misma móvil en la decisión.")
    por_id = {a.id_movil: a for a in caso.elegibles}
    descartes = {d.id_movil: d for d in caso.descartes}
    asigs: list[Asignacion] = []
    for id_movil, rol in moviles_elegidos:
        if rol not in ROLES:
            raise ErrorValidacion(f"Rol inválido «{rol}» para {id_movil}.")
        if id_movil in descartes:
            d = descartes[id_movil]
            raise ErrorValidacion(f"La móvil {id_movil} ({d.tipo_movil}) no se puede elegir: "
                                  f"{d.motivo}.")
        a = por_id.get(id_movil)
        if a is None:
            raise ErrorValidacion(f"La móvil {id_movil} no existe en la flota de este caso.")
        if rol not in roles_permitidos(caso, a.tipo_movil):
            if a.tipo_movil == "VMD" and rol in (reglas.ROL_ATENCION_Y_TRASLADO, reglas.ROL_TRASLADO):
                raise ErrorValidacion(f"La VMD {id_movil} no puede trasladar: el rol {rol} es solo "
                                      "para ambulancias (R03).")
            extra = (" En códigos 01/02 la VMD solo participa como primer respondiente (plan R04)."
                     if a.tipo_movil == "VMD" and caso.codigo in ("01", "02") else "")
            raise ErrorValidacion(f"El rol {rol} no es válido para {id_movil} ({a.tipo_movil}) en "
                                  f"este punto ({caso.tipo_punto}).{extra}")
        asigs.append(replace(a, rol=rol, advertencias=list(a.advertencias)))

    if len(asigs) == 2:
        if caso.tipo_punto not in (PRINCIPAL, REASIGNACION) or caso.codigo not in ("01", "02"):
            raise ErrorValidacion("El plan de dos móviles (R04) solo aplica a la primera "
                                  "respuesta de códigos 01 y 02.")
        asigs.sort(key=lambda a: a.rol != reglas.ROL_PRIMER_RESPONDIENTE)  # VMD primero
        if (asigs[0].rol != reglas.ROL_PRIMER_RESPONDIENTE
                or asigs[1].rol != reglas.ROL_ATENCION_Y_TRASLADO):
            raise ErrorValidacion("El plan R04 es una VMD (PRIMER_RESPONDIENTE_ESTABILIZACION) más "
                                  "una ambulancia (ATENCION_Y_TRASLADO).")
    alt = evaluar_plan(asigs, caso.objetivo_min, caso.flota_motor, _catalogo(), caso.instante,
                       caso.desde)
    conjunto = {a.id_movil for a in asigs}
    posicion = next((s.posicion for s in caso.recomendacion.alternativas
                     if {a.id_movil for a in s.asignaciones} == conjunto), None)
    tipo_plan = "R04" if "R04" in alt.reglas else "SIMPLE"
    advertencias = list(alt.advertencias)
    r04 = None
    if tipo_plan == "R04":
        # I3: se registra con fidelidad lo que eligió la persona; no se bloquea.
        advertencias = ["ambulancia no asignada por la persona"
                        if a.startswith("Ambulancia pendiente de asignar") else a
                        for a in advertencias]
        r04, motivo = _r04_en_condiciones(caso, asigs[0])
        if not r04:
            advertencias.append(f"R04 fuera de condiciones del motor: {motivo}")
    return Evaluacion(asigs, alt, tipo_plan, posicion, posicion is not None, advertencias, r04)


def _r04_en_condiciones(caso: Caso, vmd: Asignacion) -> tuple[bool, str | None]:
    """¿Habría activado el motor el plan R04? Solo si ninguna ambulancia viable cumplía el objetivo
    y la VMD llega >= 12 min antes que la primera ambulancia viable (o no había ambulancia)."""
    ambulancias = [a for a in caso.elegibles if a.tipo_movil in reglas.TIPOS_AMBULANCIA]
    cumplen = [a for a in ambulancias if a.llegada_min <= caso.objetivo_min + EPS]
    if cumplen:
        mejor = min(cumplen, key=lambda a: (a.llegada_min, a.id_movil))
        return False, (f"la ambulancia {mejor.id_movil} llegaba en {fmt(mejor.llegada_min)} min y "
                       f"cumplía el objetivo de {fmt(caso.objetivo_min)} min")
    if ambulancias:
        primera = min(ambulancias, key=lambda a: (a.llegada_min, a.id_movil))
        ventaja = primera.llegada_min - vmd.llegada_min
        if ventaja < reglas.VENTAJA_R04_MIN - EPS:
            return False, (f"la VMD {vmd.id_movil} llega solo {fmt(ventaja)} min antes que la "
                           f"primera ambulancia viable ({primera.id_movil}); el motor exige al "
                           f"menos {fmt(reglas.VENTAJA_R04_MIN)} min")
    return True, None


def detalle_asignacion(a: Asignacion) -> dict:
    info = _catalogo().moviles.get(a.id_movil)
    return {"id_movil": a.id_movil, "tipo": a.tipo_movil, "rol": a.rol,
            "zona_origen": a.id_zona_origen, "estado": a.estado, "espera_min": a.espera_min,
            "viaje_min": a.viaje_min, "llegada_min": a.llegada_min,
            "estimador_viaje": a.estimador_viaje, "viaje_formula_min": a.viaje_formula_min,
            "estimador_viaje_motivo": a.estimador_viaje_motivo,
            # id del modelo que estimó el viaje (entrenado_en + sha256 corto); None con la fórmula
            "modelo_viaje_id": modelos.id_modelo("viaje") if a.estimador_viaje == "modelo" else None,
            "distancia_km": a.distancia_km, "costo_km": info.costo_km if info else None,
            "costo_hora": info.costo_hora if info else None, "costo": a.costo}


def construir_registro(caso: Caso, id_decision: str, id_sesion: str, modalidad: str,
                       segundos_decision: float, moviles: list[tuple[str, str]],
                       motivo: str | None = None, origen: str = "CASO",
                       id_solicitud: str | None = None, evaluacion: "Evaluacion | None" = None
                       ) -> dict:
    """Registro de decisión (valores tipados) con todas las métricas recalculadas en el servidor.

    `cumple` de un plan R04 se mide por la primera llegada (la VMD). En un punto
    PLAN_AMBULANCIA `cumple` y `margen_min` quedan vacíos (no es medible: lo medido es la
    primera llegada del punto principal).

    F6: `origen` («CASO» o «SIMULACION»), `id_solicitud` (identificador a registrar si difiere del
    del caso) y `evaluacion` (ya calculada con `evaluar_eleccion`, para no repetirla)."""
    if not id_decision or not id_decision.strip():
        raise ErrorValidacion("Falta el identificador de la decisión.")
    if not id_sesion or not id_sesion.strip():
        raise ErrorValidacion("Falta el identificador de la sesión de ensayo.")
    if modalidad not in MODALIDADES_REGISTRO:
        raise ErrorValidacion(f"Modalidad inválida «{modalidad}» (use MANUAL o ASISTIDA).")
    if not isinstance(segundos_decision, (int, float)) or not math.isfinite(segundos_decision) \
            or segundos_decision < 0:
        raise ErrorValidacion("La duración de la decisión debe ser un número de segundos >= 0.")
    motivo = (motivo or "").strip()
    base = {
        "id_decision": id_decision.strip(), "id_sesion": id_sesion.strip(),
        "fecha_hora_registro": datetime.now(ZONA_HORARIA).isoformat(timespec="milliseconds"),
        "origen": origen, "id_escenario": caso.id_escenario,
        "id_solicitud": id_solicitud or caso.id_solicitud,
        "orden": caso.orden, "minuto_decision": caso.minuto,
        "instante_decision": caso.instante.isoformat(), "codigo_emi": caso.codigo,
        "objetivo_min": caso.objetivo_min, "modalidad": modalidad,
        "segundos_decision": float(segundos_decision),
    }
    if not moviles:
        if not motivo:
            raise ErrorValidacion("Una decisión pendiente (sin móvil) exige un motivo.")
        return {**base, "posicion_sugerida": None, "fue_sugerida": None, "tipo_plan": "PENDIENTE",
                "r04_en_condiciones": None, "moviles": [], "roles": [], "detalle_json": [], "primera_llegada_min": None,
                "llegada_ambulancia_min": None, "cumple": None, "margen_min": None,
                "km_total": None, "costo_total": None, "reglas": [], "advertencias": [],
                "motivo": motivo, "version_esquema": VERSION_ESQUEMA, "revision_vista_en": None}
    ev = evaluacion or evaluar_eleccion(caso, moviles)
    if modalidad == "ASISTIDA" and not ev.fue_sugerida and not motivo:
        raise ErrorValidacion("Eligió una móvil que el sistema no sugirió: explique el motivo.")
    alt = ev.alternativa
    medible = caso.tipo_punto != PLAN_AMBULANCIA
    detalle = [detalle_asignacion(a) for a in ev.asignaciones]
    if origen == "CASO" and caso.codigo in ("01", "02"):
        # R02 (paso a despacho <= 120 s) con los segundos reales de la persona. Se guarda dentro
        # de cada elemento del detalle (sin columnas nuevas). En el turno (origen SIMULACION) el
        # reloj es simulado y no se mide aquí. Una decisión pendiente no despacha: sin R02.
        cumple_r02 = reglas.evaluar_r02(segundos_decision)
        for d in detalle:
            d["cumple_r02"] = cumple_r02
    return {**base, "posicion_sugerida": ev.posicion_sugerida, "fue_sugerida": ev.fue_sugerida,
            "tipo_plan": ev.tipo_plan, "r04_en_condiciones": ev.r04_en_condiciones, "moviles": [a.id_movil for a in ev.asignaciones],
            "roles": [a.rol for a in ev.asignaciones],
            "detalle_json": detalle,
            "primera_llegada_min": min(a.llegada_min for a in ev.asignaciones),
            "llegada_ambulancia_min": ev.llegada_ambulancia_min,
            "cumple": alt.cumple if medible else None,
            "margen_min": alt.margen_min if medible else None, "km_total": ev.km_total,
            "costo_total": alt.costo_total, "reglas": list(alt.reglas),
            "advertencias": ev.advertencias, "motivo": motivo,
            "version_esquema": VERSION_ESQUEMA, "revision_vista_en": None}


# -------------------------------------------------------------------- revisión

def revision(caso: Caso, decision: dict) -> dict:
    """Referencia del despachador histórico, su evaluación con el motor (estimador configurado: cada
    evaluación indica `estimador_viaje`) en el mismo estado y la comparación con lo elegido. `decision` es el registro guardado (tipado)."""
    base = RUTA_ENTRADA
    filas = [r for r in leer_csv(base / "decision_despachador.csv")
             if r["id_solicitud"] == caso.id_solicitud and int(r["orden_movil"]) == caso.orden]
    # Si lo elegido fue un plan R04, la referencia incluye la ambulancia de SU plan: la fila
    # PLAN_AMBULANCIA que sigue a este punto (no cualquier otra de la solicitud).
    if decision["tipo_plan"] == "R04":
        filas += [r for r in leer_csv(base / "decision_despachador.csv")
                  if r["id_solicitud"] == caso.id_solicitud
                  and int(r["orden_movil"]) == caso.orden + 1
                  and tipo_punto(r["rol"], int(r["orden_movil"])) == PLAN_AMBULANCIA]
    sim = caso.simulador
    referencia, evaluadas = [], []
    for r in filas:
        asig, nota = sim.evaluar_referencia(
            r["id_movil"], caso.solicitud, caso.minuto, caso.codigo, caso.instante_ref,
            solo_traslado=tipo_punto(r["rol"], int(r["orden_movil"])) == TRASLADO,
            catalogo=_catalogo())
        referencia.append({"orden": int(r["orden_movil"]), "id_movil": r["id_movil"],
                           "tipo_movil": r["tipo_movil"], "rol": r["rol"],
                           "zona_origen": r["zona_origen_movil"],
                           "tiempo_hoja_min": float(r["tiempo_estimado_llegada_min"]),
                           "minuto_asignacion": float(r["minuto_asignacion"]),
                           "justificacion": r["justificacion_despachador"],
                           "comentario_coordinador": r["comentario_coordinador"],
                           "evaluacion": asignacion_a_dict(replace(asig, rol=r["rol"]))
                           if asig else None,
                           "nota_evaluacion": nota})
        if asig is not None:
            evaluadas.append(asig)
    completa = len(evaluadas) == len(filas) and bool(evaluadas)
    ref = {"llegada_min": min(a.llegada_min for a in evaluadas) if completa else None,
           "km": float(sum(a.distancia_km for a in evaluadas)) if completa else None,
           "costo": float(sum(a.costo for a in evaluadas)) if completa else None,
           "cumple": (min(a.llegada_min for a in evaluadas) <= caso.objetivo_min + EPS)
           if completa else None}
    ids_ref = {r["id_movil"] for r in filas}
    ids_el = set(decision["moviles"])
    principal_ref = next((r["id_movil"] for r in filas if int(r["orden_movil"]) == caso.orden), None)
    el = {"llegada_min": decision["primera_llegada_min"], "km": decision["km_total"],
          "costo": decision["costo_total"], "cumple": decision["cumple"]}

    def dif(a, b):
        return None if a is None or b is None else a - b
    return {"id_solicitud": caso.id_solicitud, "orden": caso.orden,
            "id_decision": decision["id_decision"],
            "siguiente_punto": siguiente_punto(caso.id_solicitud, caso.orden),
            "referencia": referencia, "evaluacion_referencia": ref,
            "elegido": {"moviles": decision["moviles"], "roles": decision["roles"], **el},
            "comparacion": {
                "misma_movil": bool(decision["moviles"]) and decision["moviles"][0] == principal_ref,
                "mismo_plan": ids_ref == ids_el,
                "llegada_elegida_min": el["llegada_min"], "llegada_referencia_min": ref["llegada_min"],
                "diferencia_llegada_min": dif(el["llegada_min"], ref["llegada_min"]),
                "cumple_elegida": el["cumple"], "cumple_referencia": ref["cumple"],
                "km_elegido": el["km"], "km_referencia": ref["km"],
                "costo_elegido": el["costo"], "costo_referencia": ref["costo"]}}


def comparar_sesion(decisiones: list[dict]) -> list[dict]:
    """Una fila por decisión (ya filtradas por sesión y origen CASO por quien llama): lo elegido y
    la referencia evaluada en el mismo estado (reutiliza `revision`). Las pendientes no se
    comparan (no hay elección que medir)."""
    filas = []
    for d in decisiones:
        if d["origen"] != "CASO" or not d["moviles"]:
            continue
        try:
            rev = revision(abrir_caso(d["id_solicitud"], d["orden"]), d)
        except (ErrorNoEncontrado, ErrorEstado):
            continue
        c = rev["comparacion"]
        ref = rev["evaluacion_referencia"]
        filas.append({
            "id_decision": d["id_decision"], "id_escenario": d["id_escenario"],
            "id_solicitud": d["id_solicitud"], "orden": d["orden"], "codigo": d["codigo_emi"],
            "modalidad": d["modalidad"], "tipo_plan": d["tipo_plan"],
            "estimador_viaje": next((m.get("estimador_viaje") for m in d["detalle"]), None),
            "elegido": {"moviles": d["moviles"], "llegada_min": c["llegada_elegida_min"],
                        "cumple": c["cumple_elegida"], "km": c["km_elegido"],
                        "costo": c["costo_elegido"]},
            "referencia": {"moviles": [r["id_movil"] for r in rev["referencia"]],
                           "llegada_min": ref["llegada_min"], "cumple": ref["cumple"],
                           "km": ref["km"], "costo": ref["costo"]},
            "misma_movil": c["misma_movil"]})
    return filas
