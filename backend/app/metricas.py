"""F3: filas del banco y métricas (resumen por solicitud) de la reproducción de escenarios.

Reglas de medición (decisiones de F3):
- Km y costo: cada móvil efectivamente aplicada se cuenta exactamente una vez, en el punto donde se
  aplica (plan R04 y apoyo D07 incluidos). Las filas ya cubiertas por el plan quedan en None.
- Cumplimiento y llegada media son POR SOLICITUD (no por fila): una entrada por solicitud con la
  llegada de la primera móvil que realmente llega (la del reemplazo si la primera fue desviada).
- Las solicitudes sin móvil cuentan como «no atendidas» (y como no cumple en el denominador).
- TRASLADO (ambulancia tras una reclasificación en sitio) se mide desde la reclasificación en un
  apartado propio y no entra en la media general.
Demo académica con datos ficticios.
"""
import csv
import statistics
from dataclasses import dataclass, field
from pathlib import Path

from app import reglas
from app.catalogo import RAIZ, Catalogo
from app.motor import Asignacion, Recomendacion
from app.reglas import EPS

POLITICAS = ("referencia", "motor")
RUTA_RESULTADOS = RAIZ / "datos" / "resultados"

# Tipos de punto de decisión (según rol y orden de la fila de referencia)
PRINCIPAL = "PRINCIPAL"
REASIGNACION = "REASIGNACION"          # orden > 1 con rol ATENCION: reemplaza a la móvil desviada
PLAN_AMBULANCIA = "PLAN_AMBULANCIA"    # segunda móvil: ambulancia del plan R04
APOYO_MEDICO = "APOYO_MEDICO"          # segunda móvil: apoyo sugerido D07
TRASLADO = "TRASLADO"                  # segunda móvil: ambulancia tras reclasificación en sitio
TIPOS_SEGUNDA_MOVIL = (PLAN_AMBULANCIA, APOYO_MEDICO, TRASLADO)

ROTULO_REF = {
    "referencia": "referencia del despachador sobre su propio estado",
    "motor": "referencia evaluada en el estado del motor",
}


def tipo_punto(rol: str, orden: int) -> str:
    if rol == reglas.ROL_TRASLADO:
        return TRASLADO
    if rol == reglas.ROL_APOYO_MEDICO:
        return APOYO_MEDICO
    if rol == reglas.ROL_ATENCION_Y_TRASLADO and orden > 1:
        return PLAN_AMBULANCIA
    return REASIGNACION if orden > 1 else PRINCIPAL


# ------------------------------------------------------------------ filas (puntos)

COLUMNAS = [
    "id_escenario", "id_solicitud", "orden", "minuto", "tipo_punto", "codigo_vigente",
    "rol_referencia", "movil_referencia", "tiempo_hoja_min", "viaje_hoja_recalculado_min",
    "viaje_ref_estado_min", "llegada_ref_recalculada_min", "movil_motor", "moviles_plan_motor",
    "llegada_motor_min", "cumple_ref", "cumple_motor", "km_ref", "km_motor", "costo_ref",
    "costo_motor", "coincide", "ya_cubierto_por_plan", "reglas_motor", "advertencias_d03",
    "ref_en_alternativas", "posicion_ref", "motivo_descarte_ref", "observaciones",
    "comentario_coordinador", "politica", "rotulo_ref",
]


@dataclass
class Punto:
    id_escenario: str
    id_solicitud: str
    orden: int
    minuto: float
    tipo_punto: str
    codigo_vigente: str
    rol_referencia: str
    movil_referencia: str
    comentario_coordinador: str = ""
    politica: str = "referencia"
    tiempo_hoja_min: float | None = None
    viaje_hoja_recalculado_min: float | None = None
    viaje_ref_estado_min: float | None = None
    llegada_ref_recalculada_min: float | None = None
    movil_motor: str | None = None
    moviles_plan_motor: list[str] = field(default_factory=list)
    llegada_motor_min: float | None = None
    cumple_ref: bool | None = None
    cumple_motor: bool | None = None
    km_ref: float | None = None
    km_motor: float | None = None
    costo_ref: float | None = None
    costo_motor: float | None = None
    coincide: bool = False
    ya_cubierto_por_plan: bool = False
    reglas_motor: list[str] = field(default_factory=list)
    advertencias_d03: list[str] = field(default_factory=list)
    ref_en_alternativas: bool | None = None
    posicion_ref: int | None = None
    motivo_descarte_ref: str = ""
    observaciones: list[str] = field(default_factory=list)
    # No van al CSV: se conservan para pruebas y análisis.
    recomendacion: Recomendacion | None = field(default=None, repr=False)
    asig_ref: Asignacion | None = field(default=None, repr=False)
    parte_motor: Asignacion | None = field(default=None, repr=False)
    contado_motor: list[Asignacion] = field(default_factory=list, repr=False)  # km/costo del motor

    @property
    def rotulo_ref(self) -> str:
        return ROTULO_REF[self.politica]

    def a_fila(self) -> dict[str, str]:
        return {c: _celda(getattr(self, c)) for c in COLUMNAS}


def _celda(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "True" if v else "False"
    if isinstance(v, float):
        return f"{v:.3f}"
    if isinstance(v, list):
        return "; ".join(str(x) for x in v)
    return str(v)


def viaje_hoja_recalculado(fila: dict[str, str], id_zona_solicitud: str, catalogo: Catalogo,
                           instante_salida) -> float | None:
    """Viaje = valle × factor de la hora de salida, desde `zona_origen_movil` de la hoja."""
    par = catalogo.matriz.get((fila["zona_origen_movil"], id_zona_solicitud))
    if par is None:
        return None
    return par[1] * catalogo.factor(instante_salida)


# ------------------------------------------------------- resultados por solicitud

@dataclass
class Llegada:
    """Llegada (desde la solicitud) de la primera móvil que llega, y el objetivo de su código."""
    minuto: float
    objetivo: float

    @property
    def cumple(self) -> bool:
        return self.minuto <= self.objetivo + EPS


@dataclass
class ResultadoSolicitud:
    """Una entrada por solicitud. None = sin móvil (no atendida) en ese lado."""
    id_escenario: str
    id_solicitud: str
    ref: Llegada | None = None
    motor: Llegada | None = None
    cancelada: bool = False
    nota: str = ""


@dataclass
class ResultadoTraslado:
    """Ambulancia de traslado tras una reclasificación en sitio, medida desde esa reclasificación."""
    id_escenario: str
    id_solicitud: str
    minuto_reclasificacion: float
    ref: Llegada | None = None
    motor: Llegada | None = None


@dataclass
class ResultadoBanco:
    politica: str
    puntos: list[Punto] = field(default_factory=list)
    solicitudes: list[ResultadoSolicitud] = field(default_factory=list)
    traslados: list[ResultadoTraslado] = field(default_factory=list)


# ----------------------------------------------------------------------- resumen

COLUMNAS_RESUMEN = [
    "id_escenario", "n_puntos", "coincidencias", "n_solicitudes", "cumple_ref", "cumple_motor",
    "no_atendidas_ref", "no_atendidas_motor", "km_ref", "km_motor", "costo_ref", "costo_motor",
    "llegada_media_ref_min", "llegada_media_motor_min", "rotulo_ref",
]
TRASLADO_ID = "TRASLADO"


def _suma(valores) -> float:
    return float(sum(v for v in valores if v is not None))


def _media(llegadas: list[Llegada | None]) -> float | None:
    vals = [x.minuto for x in llegadas if x is not None]
    return statistics.fmean(vals) if vals else None


def _fila_cumplimiento(esc: str, unidades: list) -> dict[str, object]:
    """Cumplimiento y llegada media de una lista de ResultadoSolicitud/ResultadoTraslado."""
    return {
        "id_escenario": esc,
        "n_solicitudes": len(unidades),
        "cumple_ref": sum(1 for u in unidades if u.ref and u.ref.cumple),
        "cumple_motor": sum(1 for u in unidades if u.motor and u.motor.cumple),
        "no_atendidas_ref": sum(1 for u in unidades if u.ref is None),
        "no_atendidas_motor": sum(1 for u in unidades if u.motor is None),
        "llegada_media_ref_min": _media([u.ref for u in unidades]),
        "llegada_media_motor_min": _media([u.motor for u in unidades]),
    }


def resumir(resultado: ResultadoBanco) -> list[dict[str, object]]:
    """Resumen por escenario, fila TOTAL (sin TRASLADO) y apartado TRASLADO al final.

    n_solicitudes = solicitudes del escenario (denominador de cumplimiento; las no atendidas
    cuentan como no cumple). km y costo suman las móviles aplicadas, cada una una vez, y en el
    TOTAL incluyen las ambulancias de traslado (que son móviles aplicadas)."""
    ids = list(dict.fromkeys(p.id_escenario for p in resultado.puntos))
    rotulo = ROTULO_REF[resultado.politica]
    filas: list[dict[str, object]] = []
    for esc in ids + ["TOTAL"]:
        ps = [p for p in resultado.puntos if esc == "TOTAL" or p.id_escenario == esc]
        ss = [s for s in resultado.solicitudes if esc == "TOTAL" or s.id_escenario == esc]
        fila = _fila_cumplimiento(esc, ss)
        fila.update({
            "n_puntos": len(ps),
            "coincidencias": sum(p.coincide for p in ps),
            "km_ref": _suma(p.km_ref for p in ps),
            "km_motor": _suma(p.km_motor for p in ps),
            "costo_ref": _suma(p.costo_ref for p in ps),
            "costo_motor": _suma(p.costo_motor for p in ps),
            "rotulo_ref": rotulo,
        })
        filas.append(fila)
    traslado = _fila_cumplimiento(TRASLADO_ID, resultado.traslados)
    traslado.update({"n_puntos": sum(p.tipo_punto == TRASLADO for p in resultado.puntos),
                     "rotulo_ref": rotulo})
    filas.append(traslado)
    return filas


def no_atendidas(resultado: ResultadoBanco) -> dict[str, list[str]]:
    """Ids de solicitudes sin móvil por lado ('referencia' y 'motor' de cada escenario)."""
    return {"ref": [s.id_solicitud for s in resultado.solicitudes if s.ref is None],
            "motor": [s.id_solicitud for s in resultado.solicitudes if s.motor is None]}


# --------------------------------------------------------------------------- CSV

def _escribir(ruta: Path, columnas: list[str], filas: list[dict[str, str]]) -> None:
    with open(ruta, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, columnas, lineterminator="\n")
        w.writeheader()
        w.writerows(filas)


def escribir_csv(resultado: ResultadoBanco, carpeta: Path | str | None = None
                 ) -> tuple[Path, Path]:
    """Guarda banco_<politica>.csv y banco_<politica>_resumen.csv (crea la carpeta)."""
    carpeta = Path(carpeta) if carpeta else RUTA_RESULTADOS
    carpeta.mkdir(parents=True, exist_ok=True)
    pol = resultado.politica
    detalle, resumen = carpeta / f"banco_{pol}.csv", carpeta / f"banco_{pol}_resumen.csv"
    _escribir(detalle, COLUMNAS, [p.a_fila() for p in resultado.puntos])
    _escribir(resumen, COLUMNAS_RESUMEN,
              [{c: _celda(f.get(c)) for c in COLUMNAS_RESUMEN} for f in resumir(resultado)])
    return detalle, resumen
