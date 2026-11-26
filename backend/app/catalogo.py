"""F2: carga los CSV de datos/entrada a estructuras en memoria (sin pandas)."""
import csv
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from app.calendario import tipo_dia

RAIZ = Path(__file__).resolve().parents[2]
RUTA_ENTRADA = RAIZ / "datos" / "entrada"


@dataclass
class InfoMovil:
    id_movil: str
    tipo_movil: str
    costo_km: float
    costo_hora: float
    activo: bool = True


@dataclass
class Participacion:
    id_movil: str
    fecha_hora_asignacion: datetime


@dataclass
class Catalogo:
    # (zona_origen, zona_destino) -> (distancia_km, tiempo_valle_min)
    matriz: dict[tuple[str, str], tuple[float, float]]
    # (tipo_dia, hora 0-23) -> factor de tráfico
    factores: dict[tuple[str, int], float]
    moviles: dict[str, InfoMovil]
    demanda_zonas: dict[str, str]  # id_zona -> ALTA / MEDIA / BAJA
    participaciones: list[Participacion] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._por_movil: dict[str, list[datetime]] = {}
        for p in self.participaciones:
            self._por_movil.setdefault(p.id_movil, []).append(p.fecha_hora_asignacion)

    def factor(self, instante: datetime) -> float:
        """Factor de tráfico del tipo de día y hora del instante dado."""
        clave = (tipo_dia(instante), instante.hour)
        if clave not in self.factores:
            raise KeyError(f"Sin factor de tráfico para {clave}")
        return self.factores[clave]

    def carga_historica(self, id_movil: str, instante: datetime) -> int | None:
        """Nº de participaciones con asignación anterior al instante.

        None (desconocida, no 0) si la móvil no aparece en el histórico.
        """
        fechas = self._por_movil.get(id_movil)
        if fechas is None:
            return None
        return sum(1 for f in fechas if f < instante)


def _a_bool(valor: str) -> bool:
    """'true', '1', 'sí'/'si' (sin distinguir mayúsculas) => True."""
    return (valor or "").strip().casefold() in ("true", "1", "sí", "si")


def leer_csv(ruta: Path) -> list[dict[str, str]]:
    with open(ruta, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def cargar_catalogo(ruta: Path | str | None = None) -> Catalogo:
    ruta = Path(ruta) if ruta else RUTA_ENTRADA
    matriz = {(r["zona_origen"], r["zona_destino"]):
              (float(r["distancia_km"]), float(r["tiempo_valle_min"]))
              for r in leer_csv(ruta / "matriz_tiempos.csv")}
    factores = {(r["tipo_dia"], int(r["hora"])): float(r["factor"])
                for r in leer_csv(ruta / "factor_trafico.csv")}
    moviles = {r["id_movil"]: InfoMovil(r["id_movil"], r["tipo_movil"], float(r["costo_km"]),
                                        float(r["costo_hora"]), _a_bool(r["activo"]))
               for r in leer_csv(ruta / "moviles.csv")}
    demanda = {r["id_zona"]: r["demanda_relativa"] for r in leer_csv(ruta / "zonas.csv")}
    participaciones = [Participacion(r["id_movil"], datetime.fromisoformat(r["fecha_hora_asignacion"]))
                       for r in leer_csv(ruta / "participaciones.csv")
                       if r["id_movil"] and r["fecha_hora_asignacion"]]
    return Catalogo(matriz, factores, moviles, demanda, participaciones)
