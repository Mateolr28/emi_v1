"""F2: fotos de flota y solicitudes a partir de los escenarios de prueba."""
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from app.catalogo import RUTA_ENTRADA, leer_csv as _leer_csv_sin_cache
from app.motor import EstadoMovil
from app.reglas import Solicitud


@lru_cache(maxsize=None)
def _leer_cacheado(ruta: str, mtime_ns: int) -> tuple[dict[str, str], ...]:
    return tuple(_leer_csv_sin_cache(Path(ruta)))


def leer_csv(ruta: Path) -> tuple[dict[str, str], ...]:
    """Lectura cacheada por ruta (se invalida si el archivo cambia). No mutar las filas."""
    ruta = Path(ruta)
    return _leer_cacheado(str(ruta), ruta.stat().st_mtime_ns)


def _ruta(ruta: Path | str | None) -> Path:
    return Path(ruta) if ruta else RUTA_ENTRADA


def inicio_escenario(id_escenario: str, ruta: Path | str | None = None) -> datetime:
    for r in leer_csv(_ruta(ruta) / "escenarios.csv"):
        if r["id_escenario"] == id_escenario:
            return datetime.strptime(r["fecha_hora_inicio"], "%Y-%m-%d %H:%M")
    raise KeyError(f"Escenario desconocido: {id_escenario}")


def instante_de_escenario(id_escenario: str, minuto: float,
                          ruta: Path | str | None = None) -> datetime:
    return inicio_escenario(id_escenario, ruta) + timedelta(minutes=minuto)


def foto_flota(id_escenario: str, minuto: float, ruta: Path | str | None = None) -> list[EstadoMovil]:
    """Estado de la flota en `minuto` desde el inicio del escenario.

    Resta el tiempo transcurrido a min_para_liberarse (si llega a 0 la móvil pasa a
    DISPONIBLE en su zona actual) y aplica los eventos MOVIL_LIBERADA con minuto <= dado.

    Limitación (pendiente para F3): no simula asignaciones previas ni deja móviles
    EN_RUTA (el estado EN_RUTA no se genera aquí).
    """
    base = _ruta(ruta)
    liberadas = {e["id_movil"] for e in leer_csv(base / "eventos.csv")
                 if e["id_escenario"] == id_escenario and e["tipo_evento"] == "MOVIL_LIBERADA"
                 and e["id_movil"] and float(e["minuto"]) <= minuto}
    flota: list[EstadoMovil] = []
    for r in leer_csv(base / "estado_inicial_moviles.csv"):
        if r["id_escenario"] != id_escenario:
            continue
        estado = r["estado"]
        resta = float(r["min_para_liberarse"]) if r["min_para_liberarse"] != "" else None
        if estado in ("EN_ATENCION", "EN_TRASLADO"):
            if r["id_movil"] in liberadas:
                estado, resta = "DISPONIBLE", 0.0
            elif resta is not None:
                resta -= minuto
                if resta <= 0:
                    estado, resta = "DISPONIBLE", 0.0
        flota.append(EstadoMovil(r["id_movil"], estado, r["id_zona_actual"], resta))
    return flota


def solicitud_de_escenario(id_solicitud: str, ruta: Path | str | None = None) -> Solicitud:
    base = _ruta(ruta)
    for r in leer_csv(base / "solicitudes.csv"):
        if r["id_solicitud"] != id_solicitud:
            continue
        esc = r["id_escenario"]
        inicio = inicio_escenario(esc, base)
        recl = [(inicio + timedelta(minutes=float(e["minuto"])), e["nueva_clasificacion"])
                for e in leer_csv(base / "eventos.csv")
                if e["id_solicitud"] == id_solicitud and e["nueva_clasificacion"]]
        return Solicitud(id_solicitud, inicio + timedelta(minutes=float(r["minuto_llegada"])),
                         r["id_zona"], r["clasificacion_inicial"], r["motivo_consulta"],
                         r["discriminador"], recl, esc)
    raise KeyError(f"Solicitud desconocida: {id_solicitud}")
