"""F2: carga los CSV de datos/entrada a estructuras en memoria (sin pandas)."""
import csv
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TypeVar

from app import modelos
from app.calendario import tipo_dia

RAIZ = Path(__file__).resolve().parents[2]
RUTA_ENTRADA = RAIZ / "datos" / "entrada"
T = TypeVar("T")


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
    # Estimador de viaje (F7): "formula" | "modelo" | "auto"; None = lo que diga la variable de
    # entorno EMI_ESTIMADOR_VIAJE (por defecto auto). El modo explícito manda sobre el entorno.
    # El banco F3 y la reconstrucción del estado de un caso fijan siempre "formula".
    modo_viaje: str | None = None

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

    def modo(self) -> str:
        """Modo del estimador: el explícito del catálogo manda sobre `EMI_ESTIMADOR_VIAJE`."""
        return self.modo_viaje if self.modo_viaje is not None else modelos.modo_viaje()

    def estimar_viaje(self, valle: float, distancia: float, salida: datetime, tipo_movil: str,
                      codigo: str) -> tuple[float, float, str, str | None]:
        """(viaje usado, viaje por la fórmula, estimador, motivo) en minutos. La fórmula es
        valle × factor de la hora de salida (el factor se aplica una sola vez; KeyError si no hay
        factor). Con el modelo IA en uso el viaje usado es su estimación; si no, la fórmula (el
        motivo explica por qué el modelo no se aplicó a esta consulta, si estaba en uso).
        La IA solo estima el tiempo: no cambia la elegibilidad ni los roles."""
        factor = self.factor(salida)
        formula = valle * factor
        modo = self.modo()
        if modo != "formula":
            ia, motivo = modelos.estimar_viaje(modo, valle, distancia, factor, salida, tipo_movil,
                                               codigo)
            if ia is not None:
                return ia, formula, "modelo", motivo
            return formula, formula, "formula", motivo
        return formula, formula, "formula", None

    def en_lote(self, evaluar: Callable[[], T]) -> T:
        """Ejecuta `evaluar()` (función pura que evalúa TODAS las móviles de un punto) haciendo UNA
        sola predicción del modelo para el conjunto: la primera pasada solo recolecta las
        consultas, se predicen juntas (`predict` con N filas) y la segunda usa los resultados.
        Si una predicción falla (el modelo queda inactivo) la evaluación se repite entera con la
        fórmula, para que todo el caso use el mismo estimador."""
        modo = self.modo()
        if modo == "formula" or not modelos.viaje_usa_modelo(modo):
            return evaluar()
        with modelos.recolectando() as claves:
            evaluar()
        modelos.predecir_lote(claves)
        antes = modelos.fallos()
        resultado = evaluar()
        return resultado if modelos.fallos() == antes else evaluar()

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


def cargar_catalogo(ruta: Path | str | None = None, modo_viaje: str | None = None) -> Catalogo:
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
    return Catalogo(matriz, factores, moviles, demanda, participaciones, modo_viaje)
