"""F2: constantes y ayudas de las reglas de despacho (R01-R07, D02-D08)."""
from dataclasses import dataclass, field
from datetime import datetime

# Objetivo en minutos desde la solicitud hasta la llegada de la primera móvil.
OBJETIVO_MIN: dict[str, float] = {"01": 15, "02": 20, "07": 45, "03": 90, "06": 180}
# R01: menor número = mayor prioridad.
PRIORIDAD: dict[str, int] = {"01": 0, "02": 1, "07": 2, "03": 3, "06": 4}

# Tolerancia numérica única para toda comparación de frontera con minutos en float.
EPS = 1e-9

# Umbrales (en minutos salvo indicación).
BANDA_D02_MIN = 3.0        # diferencia estrictamente menor => misma banda
VENTAJA_R04_MIN = 12.0     # ventaja mínima de la VMD (>=) para activar R04
COBERTURA_D03_MIN = 20.0   # una zona ALTA está cubierta si una ambulancia llega en <= 20
R02_META_SEG = 120         # R02: paso a despacho en <= 120 s para 01/02

# Preferencias de compatibilidad, de mejor a peor (las NO_PERMITIDA se descartan).
PREFERIDA, PERMITIDA, NO_RECOMENDADA = "PREFERIDA", "PERMITIDA", "NO_RECOMENDADA"
NO_PERMITIDA, SOLO_ESTABILIZACION = "NO_PERMITIDA", "SOLO_ESTABILIZACION"
RANGO_PREFERENCIA = {PREFERIDA: 0, PERMITIDA: 1, NO_RECOMENDADA: 2}

# Roles
ROL_ATENCION = "ATENCION"
ROL_ATENCION_Y_TRASLADO = "ATENCION_Y_TRASLADO"
ROL_PRIMER_RESPONDIENTE = "PRIMER_RESPONDIENTE_ESTABILIZACION"
ROL_APOYO_MEDICO = "APOYO_MEDICO"
ROL_TRASLADO = "TRASLADO"  # ambulancia que traslada a un paciente ya atendido en sitio

# R03: solo las ambulancias trasladan.
TIPOS_AMBULANCIA = ("TAM", "TAB")
TIPOS_CONOCIDOS = ("TAM", "TAB", "VMD")

# Compatibilidad (código, tipo) -> preferencia.
_COMPATIBILIDAD: dict[tuple[str, str], str] = {
    ("01", "TAM"): PREFERIDA, ("01", "TAB"): PERMITIDA, ("01", "VMD"): SOLO_ESTABILIZACION,
    ("02", "TAB"): PREFERIDA, ("02", "TAM"): PERMITIDA, ("02", "VMD"): SOLO_ESTABILIZACION,
    ("07", "VMD"): PREFERIDA, ("07", "TAM"): NO_RECOMENDADA,
    ("03", "VMD"): PREFERIDA, ("03", "TAB"): NO_RECOMENDADA, ("03", "TAM"): NO_PERMITIDA,
    ("06", "VMD"): PREFERIDA, ("06", "TAB"): NO_PERMITIDA, ("06", "TAM"): NO_PERMITIDA,
}


def compatibilidad(codigo: str, tipo_movil: str, posible_traslado: bool) -> str:
    """Preferencia de un tipo de móvil para un código. 07+TAB depende del traslado."""
    if (codigo, tipo_movil) == ("07", "TAB"):
        return PERMITIDA if posible_traslado else NO_RECOMENDADA
    return _COMPATIBILIDAD[(codigo, tipo_movil)]


@dataclass
class Solicitud:
    """Solicitud ya clasificada. `clasificaciones` = (fecha, código) posteriores al ingreso."""
    id_solicitud: str
    hora_solicitud: datetime
    id_zona: str
    codigo_inicial: str
    motivo_consulta: str = ""
    discriminador: str = ""
    clasificaciones: list[tuple[datetime, str]] = field(default_factory=list)
    id_escenario: str | None = None


def codigo_vigente(solicitud: Solicitud, instante: datetime) -> str:
    """R07: última clasificación conocida con fecha <= instante (si no hay, la inicial)."""
    codigo = solicitud.codigo_inicial
    for fecha, nuevo in sorted(solicitud.clasificaciones, key=lambda x: x[0]):
        if fecha <= instante:
            codigo = nuevo
    return codigo


def ordenar_cola(solicitudes: list[Solicitud], instante: datetime) -> list[Solicitud]:
    """R01: por prioridad del código vigente al `instante` y, a igual prioridad, orden de llegada."""
    return sorted(solicitudes,
                  key=lambda s: (PRIORIDAD[codigo_vigente(s, instante)], s.hora_solicitud))


def evaluar_r02(segundos_desde_paso_a_despacho: float) -> bool:
    """R02 (01/02): cumple si el paso a despacho tarda <= 120 s."""
    return segundos_desde_paso_a_despacho <= R02_META_SEG


def posible_traslado(motivo_consulta: str, discriminador: str) -> bool:
    """D06: deriva si es posible que el paciente requiera traslado.

    Interpretación: basta con que se cumpla cualquiera de los criterios (motivo
    "Caídas", motivo "Trauma craneal", discriminador "Deformidad o dolor moderado
    en extremidad" o "Signos de deshidratación").
    """
    return (_norm(motivo_consulta) in MOTIVOS_TRASLADO
            or _norm(discriminador) in DISCRIMINADORES_TRASLADO)


def _norm(texto: str) -> str:
    """Espacios colapsados y sin distinguir mayúsculas/minúsculas."""
    return " ".join((texto or "").split()).casefold()


MOTIVOS_TRASLADO = {_norm(x) for x in ("Caídas", "Trauma craneal")}
DISCRIMINADORES_TRASLADO = {_norm(x) for x in ("Deformidad o dolor moderado en extremidad",
                                                "Signos de deshidratación")}
