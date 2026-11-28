"""F4: API FastAPI (prefijo /api). Demo académica con datos ficticios.

El sistema recomienda; la persona decide. La decisión de referencia y el comentario del
coordinador solo salen en /api/casos/{id}/revision, después de guardar el ensayo.

No inferencia de la referencia: de cada solicitud solo se lista el punto 1. Los puntos
siguientes (orden > 1) se descubren tras decidir (`siguiente_punto` en la respuesta del POST) y
solo se abren con `tras_decision` (GET) o `tras_decision` en el cuerpo (POST). Abrir una
solicitud POSTERIOR del escenario usa el estado con las decisiones de referencia de las
anteriores: es deliberado («el pasado del escenario ya ocurrió»).

Ejecutar con UN solo worker (el candado entre procesos del registro es de último recurso).

Arranque (desde backend/): ..\\.venv\\Scripts\\python.exe -m uvicorn app.api:app --reload --port 8000
"""
import logging
import uuid
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Annotated, Literal

from fastapi import APIRouter, FastAPI, HTTPException, Path, Query
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import casos, modelos, registro, turno, turno_generador
from app.banco import ROTULO_VIAJE, ejecutar_banco
from app.catalogo import RUTA_ENTRADA
from app.escenarios import leer_csv
from app.metricas import POLITICAS, ROTULO_REF, TRASLADO_ID, resumir

AVISO = "Demo académica con datos ficticios"
AVISO_BANCO = ("Contiene la comparación con las decisiones de referencia; consúltelo después de "
               "los ensayos.")
PATRON_ID = r"^[A-Za-z0-9_.:-]{1,100}$"
_log = logging.getLogger(__name__)
ROTULO_LINEA_BASE = "línea base ficticia"

@asynccontextmanager
async def _ciclo_de_vida(_app: FastAPI):
    """Arranque: carga y precalienta los modelos de IA (F7) para que el primer caso no pague la
    carga. Si falla no se bloquea el arranque: los modelos quedan inactivos con su motivo."""
    try:
        modelos.precalentar()
    except Exception as exc:  # noqa: BLE001
        _log.warning("Precalentamiento de modelos omitido: %r", exc)
    yield


app = FastAPI(title="Despacho de móviles - " + AVISO, version="1", lifespan=_ciclo_de_vida)
app.add_middleware(CORSMiddleware,
                   allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])
router = APIRouter(prefix="/api")


# ------------------------------------------------------------------------ errores

def _error(estado: int, mensaje: str, codigo: str | None = None) -> JSONResponse:
    """`detail` en español para la persona y, si existe, `codigo` estable para el cliente."""
    cuerpo = {"detail": mensaje}
    if codigo:
        cuerpo["codigo"] = codigo
    return JSONResponse(cuerpo, status_code=estado)


def _plural(n) -> str:
    return f"{n:g}" if isinstance(n, (int, float)) else str(n)


def _mensaje_validacion(e: dict) -> str:
    """Traduce al español los errores de validación más comunes de Pydantic (según e['type'])."""
    tipo, ctx = e.get("type", ""), e.get("ctx") or {}
    if tipo == "missing":
        return "campo obligatorio"
    if tipo == "string_too_long":
        return f"texto demasiado largo (máximo {_plural(ctx.get('max_length'))} caracteres)"
    if tipo == "string_too_short":
        return f"texto demasiado corto (mínimo {_plural(ctx.get('min_length'))} caracteres)"
    if tipo == "too_long":
        return f"demasiados elementos (máximo {_plural(ctx.get('max_length'))})"
    if tipo == "greater_than_equal":
        return f"debe ser mayor o igual que {_plural(ctx.get('ge'))}"
    if tipo == "less_than_equal":
        return f"debe ser menor o igual que {_plural(ctx.get('le'))}"
    if tipo == "greater_than":
        return f"debe ser mayor que {_plural(ctx.get('gt'))}"
    if tipo == "less_than":
        return f"debe ser menor que {_plural(ctx.get('lt'))}"
    if tipo == "string_pattern_mismatch":
        return ("formato no válido (solo letras, números y los signos . _ : -, de 1 a 100 "
                "caracteres)")
    if tipo == "finite_number":
        return "debe ser un número finito"
    if tipo == "value_error":   # validadores propios: el mensaje ya está en español
        return str(ctx.get("error") or "valor inválido")
    if tipo in ("enum", "literal_error"):
        # Pydantic escribe «'A' or 'B'» (inglés): se traduce el conector
        opciones = str(ctx.get("expected", "ver documentación")).replace(" or ", " o ")
        return f"valor no permitido (opciones: {opciones})"
    if tipo in ("int_parsing", "int_from_float", "int_type"):
        return "debe ser un número entero"
    if tipo in ("float_parsing", "float_type"):
        return "debe ser un número"
    if tipo == "string_type":
        return "debe ser texto"
    if tipo == "list_type":
        return "debe ser una lista"
    if tipo in ("json_invalid", "model_attributes_type", "model_type"):
        return "el cuerpo de la solicitud no tiene un formato válido"
    return "valor inválido"


@app.exception_handler(RequestValidationError)
async def _validacion(_request, exc: RequestValidationError):
    partes = []
    for e in exc.errors():
        loc = [x for x in e.get("loc", ()) if x not in ("body", "query", "path")]
        if e.get("type") in ("json_invalid", "model_attributes_type", "model_type"):
            loc = [x for x in loc if not isinstance(x, int)]   # posición del error, no un campo
        campo = ".".join(str(x) for x in loc)
        partes.append(f"{campo or 'solicitud'}: {_mensaje_validacion(e)}")
    return _error(422, "Solicitud inválida (" + "; ".join(partes) + ").")


@app.exception_handler(StarletteHTTPException)
async def _http(_request, exc: StarletteHTTPException):
    textos = {404: "Recurso no encontrado.", 405: "Método no permitido."}
    detalle = exc.detail if isinstance(exc.detail, str) and exc.detail not in (
        "Not Found", "Method Not Allowed") else textos.get(exc.status_code, "Error en la solicitud.")
    return _error(exc.status_code, detalle)


@app.exception_handler(casos.ErrorNoEncontrado)
async def _no_encontrado(_request, exc):
    return _error(404, str(exc.args[0]), exc.codigo)


@app.exception_handler(casos.ErrorValidacion)
async def _invalido(_request, exc):
    return _error(422, str(exc), exc.codigo)


@app.exception_handler(casos.ErrorEstado)
async def _estado(_request, exc):
    return _error(409, str(exc), exc.codigo)


@app.exception_handler(turno.ErrorAplicacion)
async def _aplicacion(_request, exc):
    return _error(500, str(exc), "APLICACION_PENDIENTE")


@app.exception_handler(registro.RegistroInvalido)
async def _registro_invalido(_request, exc):
    return _error(500, str(exc))


@app.exception_handler(registro.ErrorLectura)
async def _registro_ilegible(_request, exc):
    _log.warning("No se pudo leer el registro: %s", exc)
    return _error(503, "No se pudo leer el registro de decisiones; reintente en unos segundos.")


@app.exception_handler(Exception)
async def _inesperado(_request, exc):
    _log.error("Error no controlado: %r", exc)  # sin traza hacia el cliente
    return _error(500, "Error interno del servidor")


# ------------------------------------------------------------------------- datos

@lru_cache(maxsize=1)
def _catalogo_api() -> dict:
    def filas(nombre):
        return [dict(r) for r in leer_csv(RUTA_ENTRADA / nombre)]
    return {
        "aviso": AVISO,
        "zonas": [{"id_zona": z["id_zona"], "municipio": z["municipio"], "comuna": z["comuna"],
                   "lat": z["lat"], "lon": z["lon"], "demanda": z["demanda"]}
                  for z in casos.zonas().values()],
        "bases": [{"id_base": r["id_base"], "nombre": r["nombre_base"], "municipio": r["municipio"],
                   "id_zona": r["id_zona"], "lat": float(r["lat"]), "lon": float(r["lon"])}
                  for r in filas("bases.csv")],
        "moviles": [{"id_movil": r["id_movil"], "tipo_movil": r["tipo_movil"],
                     "id_base": r["id_base"], "costo_km": float(r["costo_km"]),
                     "costo_hora": float(r["costo_hora"]),
                     "activo": r["activo"].strip().casefold() in ("true", "1", "si", "sí")}
                    for r in filas("moviles.csv")],
        "centros": [{"id_destino": r["id_destino"], "nombre": r["nombre"], "id_zona": r["id_zona"],
                     "nivel_complejidad": r["nivel_complejidad"]}
                    for r in filas("centros_atencion.csv")],
    }


@router.get("/salud")
def salud():
    return {"estado": "ok", "aviso": AVISO}


@router.get("/catalogo")
def catalogo():
    return _catalogo_api()


@router.get("/escenarios")
def escenarios():
    n: dict[str, int] = {}
    for r in leer_csv(RUTA_ENTRADA / "solicitudes.csv"):
        n[r["id_escenario"]] = n.get(r["id_escenario"], 0) + 1
    return [{"id_escenario": r["id_escenario"], "nombre": r["nombre"],
             "descripcion": r["descripcion"], "fecha_hora_inicio": r["fecha_hora_inicio"],
             "tipo_dia": r["tipo_dia"], "n_solicitudes": n.get(r["id_escenario"], 0)}
            for r in leer_csv(RUTA_ENTRADA / "escenarios.csv")]


@router.get("/escenarios/{id_escenario}/solicitudes")
def solicitudes_de_escenario(id_escenario: str):
    if not any(r["id_escenario"] == id_escenario
               for r in leer_csv(RUTA_ENTRADA / "escenarios.csv")):
        raise casos.ErrorNoEncontrado(f"No existe el escenario {id_escenario}.")
    zs = casos.zonas()
    salida = []
    for r in leer_csv(RUTA_ENTRADA / "solicitudes.csv"):
        if r["id_escenario"] != id_escenario:
            continue
        z = zs.get(r["id_zona"], {})
        salida.append({"id_solicitud": r["id_solicitud"], "minuto_llegada": float(r["minuto_llegada"]),
                       "codigo": r["clasificacion_inicial"], "id_zona": r["id_zona"],
                       "municipio": z.get("municipio"), "comuna": z.get("comuna"),
                       "lat": z.get("lat"), "lon": z.get("lon"),
                       "motivo_consulta": r["motivo_consulta"], "discriminador": r["discriminador"],
                       # solo el punto 1: los siguientes se descubren tras decidir
                       "puntos_decision": [p] if (p := casos.primer_punto(r["id_solicitud"]))
                       else []})
    return salida


# ------------------------------------------------------------------------- casos

Modalidad = Literal["ASISTIDA", "MANUAL"]


def _exigir_tras_decision(id_solicitud: str, orden: int, tras_decision: str | None) -> None:
    """Un punto de orden k > 1 solo se abre si ya se guardó una decisión del punto k-1 de la
    misma solicitud (así no se infiere la existencia ni el tipo del punto siguiente)."""
    if orden <= 1:
        return
    previa = registro.obtener(tras_decision) if tras_decision else None
    if (previa is None or previa["id_solicitud"] != id_solicitud
            or previa["orden"] != orden - 1):
        raise HTTPException(403, "Este punto se abre después de guardar la decisión del punto "
                                 "anterior de la misma solicitud (parámetro tras_decision).")


@router.get("/casos/{id_solicitud}")
def caso(id_solicitud: str, orden: int = Query(1, ge=1), modalidad: Modalidad = "ASISTIDA",
         tras_decision: str | None = Query(None, pattern=PATRON_ID)):
    """Estado de un punto de decisión. orden > 1 exige `tras_decision` (decisión del punto previo).
    Las solicitudes posteriores del escenario parten del estado con las decisiones de referencia
    de las anteriores (el pasado del escenario ya ocurrió)."""
    _exigir_tras_decision(id_solicitud, orden, tras_decision)
    return casos.a_dict(casos.abrir_caso(id_solicitud, orden), modalidad)


class MovilElegida(BaseModel):
    id_movil: str = Field(max_length=20)
    rol: str = Field(max_length=60)


def _sin_prefijo_reservado(v: str) -> str:
    """`AUTO-` está reservado al despachador simulado: ninguna persona lo usa como identificador."""
    if v.upper().startswith(turno.PREFIJO_RESERVADO):
        raise ValueError(f"los identificadores que empiezan por «{turno.PREFIJO_RESERVADO}» están "
                         "reservados al despachador simulado")
    return v


class DecisionIn(BaseModel):
    id_decision: str = Field(pattern=PATRON_ID)
    id_sesion: str = Field(pattern=PATRON_ID)     # UUID del navegador (sesión de ensayo)
    id_solicitud: str = Field(max_length=40)
    orden: int = Field(1, ge=1)
    modalidad: Modalidad
    segundos_decision: float = Field(ge=0, le=86400, allow_inf_nan=False)
    moviles: list[MovilElegida] = Field(default_factory=list, max_length=2)
    motivo: str | None = Field(None, max_length=1000)
    tras_decision: str | None = Field(None, pattern=PATRON_ID)  # obligatorio si orden > 1

    _reservados = field_validator("id_decision", "id_sesion")(_sin_prefijo_reservado)


_ERRORES_REGISTRO = (registro.ErrorDuplicadoSesion, registro.ErrorConflicto,
                     registro.ErrorCandado, registro.ErrorEscritura)


def _error_registro(exc: Exception) -> JSONResponse:
    """Respuesta de error de `registro.guardar` (compartida por /decisiones y los turnos)."""
    if isinstance(exc, registro.ErrorDuplicadoSesion):
        return _error(409, "Ya registró una decisión para este punto en esta sesión.",
                      "DUPLICADO_SESION")
    if isinstance(exc, registro.ErrorConflicto):
        return _error(409, f"{exc} Use un identificador nuevo para una decisión distinta.",
                      "CONFLICTO_ID")
    if isinstance(exc, registro.ErrorCandado):
        return JSONResponse({"detail": "El registro está ocupado; reintente con el mismo "
                                       "identificador", "codigo": "REGISTRO_OCUPADO"},
                            status_code=503, headers={"Retry-After": "1"})
    return _error(503, "No se pudo guardar; reintente con el mismo identificador",
                  "ERROR_ESCRITURA")


@router.post("/decisiones")
def crear_decision(d: DecisionIn):
    _exigir_tras_decision(d.id_solicitud, d.orden, d.tras_decision)
    c = casos.abrir_caso(d.id_solicitud, d.orden)
    reg = casos.construir_registro(c, d.id_decision, d.id_sesion, d.modalidad,
                                   d.segundos_decision,
                                   [(m.id_movil, m.rol) for m in d.moviles], d.motivo)
    try:
        guardado, creado = registro.guardar(reg)
    except _ERRORES_REGISTRO as exc:
        return _error_registro(exc)
    return JSONResponse({"id_decision": guardado["id_decision"], "creado": creado,
                         "registro": guardado,
                         "siguiente_punto": casos.siguiente_punto(d.id_solicitud, d.orden)},
                        status_code=201 if creado else 200)


@router.get("/decisiones")
def decisiones(escenario: str | None = None, codigo: str | None = None,
               modalidad: str | None = None, origen: str | None = None):
    return registro.listar({"escenario": escenario, "codigo": codigo, "modalidad": modalidad,
                            "origen": origen})


@router.get("/decisiones/comparacion")
def comparacion(id_sesion: str = Query(pattern=PATRON_ID)):
    """Solo lectura: de los puntos (origen CASO) que ESTA sesión ya decidió, lo elegido frente a la
    referencia evaluada en el mismo estado con el mismo estimador. Nunca incluye puntos que la
    sesión no decidió ni los de otras sesiones."""
    return {"id_sesion": id_sesion, "aviso": AVISO, "comparaciones": casos.comparar_sesion(
        registro.listar({"id_sesion": id_sesion, "origen": "CASO"}))}


@router.get("/decisiones/participaciones")
def participaciones(escenario: str | None = None, codigo: str | None = None,
                    modalidad: str | None = None, origen: str | None = None):
    return registro.expandir_participaciones(registro.listar(
        {"escenario": escenario, "codigo": codigo, "modalidad": modalidad, "origen": origen}))


@router.get("/casos/{id_solicitud}/revision")
def revision(id_solicitud: str, id_decision: str = Query(pattern=PATRON_ID),
             id_sesion: str = Query(pattern=PATRON_ID),
             orden: int = Query(1, ge=1)):
    guardada = registro.obtener(id_decision)
    if (guardada is None or guardada["id_solicitud"] != id_solicitud
            or guardada["orden"] != orden or guardada["id_sesion"] != id_sesion):
        return _error(403, "La revisión solo está disponible después de guardar su decisión "
                           "para este caso en esta sesión.")
    return casos.revision(casos.abrir_caso(id_solicitud, orden), guardada)


# ------------------------------------------------------------------------ turnos (F6)

_turnos = turno.AlmacenTurnos()
PatronLlamada = Path(pattern=PATRON_ID)


class TurnoIn(BaseModel):
    foto: Literal["ESC-02", "ESC-04"]
    n_llamadas: int = Field(turno_generador.N_POR_DEFECTO, ge=1, le=400)
    semilla: int | None = Field(None, ge=0, le=2**31 - 1)  # sin semilla: SEMILLA_POR_DEFECTO (2026)
    # Quién decide en la simulación: la persona (por defecto aquí) o el despachador simulado, que
    # elige la recomendación n.º 1 del motor (actor simulado; no es una decisión humana).
    despachador: Literal["persona", "automatico"] = "persona"
    segundos_por_decision: float = Field(
        turno.SEGUNDOS_DECISION_DEFECTO, strict=True, ge=turno.SEGUNDOS_DECISION_MIN,
        le=turno.SEGUNDOS_DECISION_MAX, allow_inf_nan=False)


class AvanzarIn(BaseModel):
    minutos: float = Field(strict=True, ge=1, le=turno.PASO_MAX_MIN, allow_inf_nan=False)
    # Versión del turno que la persona leyó; si cambió, 409 TURNO_CAMBIO (evita doble avance).
    desde_version: int = Field(strict=True, ge=0)
    # Llamadas que la persona tiene abiertas: el despachador simulado no las toca.
    llamadas_abiertas: list[Annotated[str, Field(pattern=PATRON_ID, max_length=40)]] = Field(
        default_factory=list, max_length=turno.MAX_ABIERTAS)


class DespachadorIn(BaseModel):
    despachador: Literal["persona", "automatico"]
    segundos_por_decision: float | None = Field(
        None, strict=True, ge=turno.SEGUNDOS_DECISION_MIN, le=turno.SEGUNDOS_DECISION_MAX, allow_inf_nan=False)
    desde_version: int = Field(strict=True, ge=0)


class DecisionTurnoIn(BaseModel):
    id_decision: str = Field(pattern=PATRON_ID)
    id_sesion: str = Field(pattern=PATRON_ID)
    id_llamada: str = Field(pattern=PATRON_ID, max_length=40)
    modalidad: Modalidad
    segundos_decision: float = Field(ge=0, le=86400, allow_inf_nan=False)
    moviles: list[MovilElegida] = Field(default_factory=list, max_length=2)
    motivo: str | None = Field(None, max_length=1000)
    # `version` de la respuesta de la llamada; si el turno cambió, 409 TURNO_CAMBIO.
    version_vista: int = Field(strict=True, ge=0)

    _reservados = field_validator("id_decision", "id_sesion")(_sin_prefijo_reservado)


@router.post("/turnos")
def crear_turno(d: TurnoIn):
    semilla = turno_generador.SEMILLA_POR_DEFECTO if d.semilla is None else d.semilla
    t = turno.Turno(d.foto, d.n_llamadas, semilla, id_turno="TUR-" + uuid.uuid4().hex[:10],
                    despachador=d.despachador, segundos_por_decision=d.segundos_por_decision)
    _turnos.agregar(t)
    return JSONResponse({"id_turno": t.id_turno, "estado": t.estado()}, status_code=201)


@router.get("/turnos/{id_turno}")
def estado_turno(id_turno: str = Path(pattern=PATRON_ID)):
    return _turnos.obtener(id_turno).estado()


@router.post("/turnos/{id_turno}/avanzar")
def avanzar_turno(d: AvanzarIn, id_turno: str = Path(pattern=PATRON_ID)):
    t = _turnos.obtener(id_turno)
    try:
        decisiones = t.avanzar(d.minutos, d.desde_version, d.llamadas_abiertas)
    except _ERRORES_REGISTRO as exc:   # el avance se deshizo: se reintenta tal cual
        return _error_registro(exc)
    return {**t.estado(), "decisiones_avance": decisiones}


@router.post("/turnos/{id_turno}/despachador")
def despachador_turno(d: DespachadorIn, id_turno: str = Path(pattern=PATRON_ID)):
    """Cambia en caliente quién decide (persona / despachador simulado) y los segundos por decisión."""
    t = _turnos.obtener(id_turno)
    t.configurar_despachador(d.despachador, d.segundos_por_decision, d.desde_version)
    return t.estado()


@router.get("/turnos/{id_turno}/llamadas/{id_llamada}")
def caso_turno(id_turno: str = Path(pattern=PATRON_ID), id_llamada: str = PatronLlamada,
               modalidad: Modalidad = "ASISTIDA"):
    return _turnos.obtener(id_turno).recomendar(id_llamada, modalidad)


@router.post("/turnos/{id_turno}/decisiones")
def decidir_turno(d: DecisionTurnoIn, id_turno: str = Path(pattern=PATRON_ID)):
    t = _turnos.obtener(id_turno)
    try:
        guardado, creado = t.decidir(d.id_decision, d.id_sesion, d.id_llamada, d.modalidad,
                                     d.segundos_decision,
                                     [(m.id_movil, m.rol) for m in d.moviles], d.motivo,
                                     d.version_vista)
    except _ERRORES_REGISTRO as exc:
        return _error_registro(exc)
    return JSONResponse({"id_decision": guardado["id_decision"], "creado": creado,
                         "registro": guardado, "estado": t.estado()},
                        status_code=201 if creado else 200)


# ------------------------------------------------------------------------- banco

@lru_cache(maxsize=len(POLITICAS))
def _resumen_banco(politica: str) -> dict:
    filas = resumir(ejecutar_banco(politica))
    return {"politica": politica, "rotulo_ref": ROTULO_REF[politica],
            "escenarios": [f for f in filas if f["id_escenario"] not in ("TOTAL", TRASLADO_ID)],
            "total": next(f for f in filas if f["id_escenario"] == "TOTAL"),
            "traslado": next(f for f in filas if f["id_escenario"] == TRASLADO_ID),
            "aviso": AVISO_BANCO, "rotulo_demo": AVISO, "rotulo_viaje": ROTULO_VIAJE}


@router.get("/banco/resumen")
def banco_resumen(politica: Literal["referencia", "motor"] = "referencia"):
    return _resumen_banco(politica)


# ----------------------------------------------------------------------- modelos IA

@router.get("/modelos")
def modelos_ia():
    """Estado y métricas de los modelos de IA (F7). Solo lectura: se entrena por línea de
    comandos (`python -m app.entrenamiento`). Nunca falla por un modelo ausente o corrupto."""
    return modelos.estado_modelos()


# --------------------------------------------------------------------- indicadores

def _numero(v: str):
    try:
        return float(v)
    except (TypeError, ValueError):
        return v if v != "" else None


@router.get("/indicadores")
def indicadores():
    kpis = [{**dict(r), "rotulo": ROTULO_LINEA_BASE}
            for r in leer_csv(RUTA_ENTRADA / "kpis.csv")]
    base = []
    for r in leer_csv(RUTA_ENTRADA / "linea_base_por_clasificacion.csv"):
        base.append({k: (v if k in ("clasificacion", "descripcion", "escala_manchester")
                         else _numero(v)) for k, v in r.items()})
    return {"rotulo": ROTULO_LINEA_BASE, "aviso": AVISO,
            "nota": "Valores de referencia ficticios: no son resultados de ningún ensayo.",
            "kpis": kpis, "linea_base_por_clasificacion": base}


app.include_router(router)
