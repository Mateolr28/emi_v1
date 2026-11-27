"""F3: línea de tiempo de cada móvil (tramos contiguos) y duración operativa histórica.

Todos los intervalos son semiabiertos [inicio, fin) en minutos del escenario (con EPS en los
bordes), de modo que un cambio de estado exactamente en el minuto `m` ya es visible en `m`.

Supuesto rotulado: la duración operativa (llegada -> liberación) es la mediana histórica de
`participaciones.csv` por (tipo de móvil, clasificación), no un modelo (el modelo IA de duración, F7, solo alimenta la simulación de turno).
Demo académica con datos ficticios.
"""
import statistics
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.catalogo import RUTA_ENTRADA, _a_bool
from app.escenarios import leer_csv
from app.motor import Descarte, EstadoMovil
from app.reglas import EPS

LIBRES = ("DISPONIBLE", "RETORNANDO")
OCUPADOS = ("EN_ATENCION", "EN_TRASLADO")

SUPUESTO_DURACION = "mediana histórica, no modelo (el modelo IA de duración solo alimenta la simulación de turno)"

# Resultados de MovilSim.liberar
LIBERADA, YA_LIBRE, NO_APLICA = "liberada", "ya_libre", "no_aplica"


# ------------------------------------------------------------------ duraciones

class Duraciones:
    """Duración operativa (llegada -> liberación) como mediana histórica. Supuesto, no modelo."""

    def __init__(self, por_combinacion: dict[tuple[str, str], float], por_tipo: dict[str, float]):
        self.por_combinacion = por_combinacion
        self.por_tipo = por_tipo

    def de(self, tipo_movil: str, codigo: str) -> tuple[float, str]:
        """(minutos, origen del dato). Si falta la combinación, mediana por tipo de móvil."""
        if (tipo_movil, codigo) in self.por_combinacion:
            return (self.por_combinacion[(tipo_movil, codigo)],
                    f"mediana histórica ({tipo_movil}, {codigo})")
        if tipo_movil in self.por_tipo:
            return (self.por_tipo[tipo_movil],
                    f"mediana histórica ({tipo_movil}); sin datos para el código {codigo}")
        raise KeyError(f"Sin duración histórica para el tipo de móvil {tipo_movil}")


def calcular_duraciones(ruta: Path | str | None = None) -> Duraciones:
    """Medianas de llegada->liberación por (tipo_movil, clasificacion_final) y por tipo_movil.

    Excluye filas con llegada atípica y filas sin llegada o sin liberación (y duraciones negativas).
    """
    base = Path(ruta) if ruta else RUTA_ENTRADA
    comb: dict[tuple[str, str], list[float]] = {}
    tipo: dict[str, list[float]] = {}
    for r in leer_csv(base / "participaciones.csv"):
        if (_a_bool(r["llegada_atipica"]) or not r["fecha_hora_llegada"]
                or not r["fecha_hora_liberacion"] or not r["tipo_movil"]):
            continue
        minutos = (datetime.fromisoformat(r["fecha_hora_liberacion"])
                   - datetime.fromisoformat(r["fecha_hora_llegada"])).total_seconds() / 60
        if minutos < 0:
            continue
        comb.setdefault((r["tipo_movil"], r["clasificacion_final"]), []).append(minutos)
        tipo.setdefault(r["tipo_movil"], []).append(minutos)
    return Duraciones({k: statistics.median(v) for k, v in comb.items()},
                      {k: statistics.median(v) for k, v in tipo.items()})


# ------------------------------------------------------------- estado de móvil

@dataclass
class Tramo:
    """Intervalo [inicio, fin) en minutos del escenario (fin None = abierto/desconocido)."""
    inicio: float
    fin: float | None
    estado: str
    zona: str
    id_solicitud: str | None = None
    codigo_servicio: str | None = None  # solo EN_RUTA
    fin_asumido: bool = False           # `fin` era desconocido y lo fijó una reserva (ver asignar)

    def contiene(self, m: float) -> bool:
        return self.inicio <= m + EPS and (self.fin is None or m < self.fin - EPS)


class MovilSim:
    """Línea de tiempo de una móvil: tramos contiguos; el último queda libre (o abierto)."""

    def __init__(self, id_movil: str, tramos: list[Tramo]):
        self.id_movil = id_movil
        self.tramos = tramos

    @classmethod
    def inicial(cls, id_movil: str, estado: str, zona: str, min_para_liberarse: float | None
                ) -> "MovilSim":
        if estado in OCUPADOS and min_para_liberarse is not None and min_para_liberarse > 0:
            return cls(id_movil, [Tramo(0.0, min_para_liberarse, estado, zona),
                                  Tramo(min_para_liberarse, None, "DISPONIBLE", zona)])
        if estado in OCUPADOS and min_para_liberarse is not None:  # ya liberada
            estado = "DISPONIBLE"
        return cls(id_movil, [Tramo(0.0, None, estado, zona)])

    def _indice(self, m: float) -> int:
        for i, t in enumerate(self.tramos):
            if t.contiene(m):
                return i
        return len(self.tramos) - 1

    def tramo_en(self, m: float) -> Tramo:
        return self.tramos[self._indice(m)]

    def estado_en(self, m: float) -> EstadoMovil:
        t = self.tramo_en(m)
        if t.estado == "EN_RUTA":
            return EstadoMovil(self.id_movil, "EN_RUTA", t.zona, None, t.codigo_servicio)
        if t.estado in OCUPADOS:
            resta = None if t.fin is None else max(t.fin - m, 0.0)
            return EstadoMovil(self.id_movil, t.estado, t.zona, resta)
        if t.estado == "FUERA_SERVICIO":
            return EstadoMovil(self.id_movil, t.estado, t.zona, None)
        return EstadoMovil(self.id_movil, t.estado, t.zona, 0.0)

    def reserva_en(self, m: float) -> str | None:
        """Solicitud para la que está reservada (ocupada ahora, con salida futura ya comprometida)."""
        i = self._indice(m)
        if self.tramos[i].estado in OCUPADOS and i + 1 < len(self.tramos):
            siguiente = self.tramos[i + 1]
            if siguiente.estado == "EN_RUTA" and siguiente.id_solicitud:
                return siguiente.id_solicitud
        return None

    def asignar(self, m: float, salida: float, llegada: float, liberacion: float,
                zona_destino: str, id_solicitud: str, codigo: str
                ) -> tuple[str | None, list[str]]:
        """Compromete la móvil con una solicitud.

        Devuelve (solicitud desviada por R06 si la móvil iba EN_RUTA a otra, solicitudes cuyas
        reservas posteriores se eliminaron). Quien llama debe devolverlas a la cola."""
        i = self._indice(m)
        t = self.tramos[i]
        desviada = t.id_solicitud if t.estado == "EN_RUTA" else None
        if t.estado in OCUPADOS:
            if t.fin is None:  # liberación desconocida: se asume que sale al decidir
                t.fin = max(salida, t.inicio)
                t.fin_asumido = True
        else:
            t.fin = m  # libre o EN_RUTA (desvío): el tramo termina al decidir
        eliminadas = list(dict.fromkeys(
            x.id_solicitud for x in self.tramos[i + 1:]
            if x.id_solicitud and x.id_solicitud not in (desviada, id_solicitud)))
        del self.tramos[i + 1:]
        self.tramos += [Tramo(salida, llegada, "EN_RUTA", t.zona, id_solicitud, codigo),
                        Tramo(llegada, liberacion, "EN_ATENCION", zona_destino, id_solicitud),
                        Tramo(liberacion, None, "DISPONIBLE", zona_destino)]
        return desviada, eliminadas

    def liberar(self, m: float) -> tuple[str, float | None]:
        """Evento MOVIL_LIBERADA en `m`.

        - Ocupada: la ocupación termina en `m` (lo posterior se corre en el tiempo): LIBERADA.
        - Ya libre según la línea prevista (mediana): no se alarga retroactivamente: YA_LIBRE y el
          minuto desde el que figuraba libre (None si lo estaba desde el inicio).
        - EN_RUTA / fuera de servicio: NO_APLICA."""
        i = self._indice(m)
        t = self.tramos[i]
        if t.estado in LIBRES:
            return YA_LIBRE, (t.inicio if i > 0 else None)
        if t.estado not in OCUPADOS:
            return NO_APLICA, None
        t.fin_asumido = False
        if t.fin is None:
            t.fin = m
            del self.tramos[i + 1:]
            self.tramos.append(Tramo(m, None, "DISPONIBLE", t.zona))
        else:
            delta = m - t.fin
            t.fin = m
            for posterior in self.tramos[i + 1:]:
                posterior.inicio += delta
                if posterior.fin is not None:
                    posterior.fin += delta
        return LIBERADA, None

    def en_sitio(self, id_solicitud: str, m: float) -> bool:
        """¿Está atendiendo en sitio esa solicitud en `m`? (intervalo semiabierto)."""
        return any(t.id_solicitud == id_solicitud and t.estado == "EN_ATENCION" and t.contiene(m)
                   for t in self.tramos)

    def _ultima_atencion(self, id_solicitud: str, m: float) -> int | None:
        idx = [j for j, t in enumerate(self.tramos)
               if t.id_solicitud == id_solicitud and t.estado == "EN_ATENCION"
               and t.inicio <= m + EPS]
        return idx[-1] if idx else None

    def atendio_en_sitio(self, id_solicitud: str, m: float) -> bool:
        """¿Llegó a atender esa solicitud en `m` o antes (aunque ya figure libre)?"""
        return self._ultima_atencion(id_solicitud, m) is not None

    def retener(self, m: float, id_solicitud: str | None = None) -> list[str] | None:
        """Deja la atención en sitio abierta (liberación desconocida) hasta `fijar_liberacion`.

        Devuelve las solicitudes cuyas reservas posteriores se eliminaron (None si no hay
        atención en sitio en `m`)."""
        for i, t in enumerate(self.tramos):
            if t.estado == "EN_ATENCION" and t.contiene(m) and (
                    id_solicitud is None or t.id_solicitud == id_solicitud):
                eliminadas = list(dict.fromkeys(
                    x.id_solicitud for x in self.tramos[i + 1:] if x.id_solicitud))
                t.fin = None
                t.fin_asumido = False
                del self.tramos[i + 1:]
                return eliminadas
        return None

    def reabrir(self, id_solicitud: str, m: float) -> bool:
        """La atención ya había terminado según la mediana, pero la móvil sigue libre y sin
        compromisos: se reabre en `m` (queda en sitio, liberación desconocida). False si no se
        pudo (no atendió esa solicitud o ya está comprometida con otra)."""
        j = self._ultima_atencion(id_solicitud, m)
        if j is None or self.tramos[j].contiene(m):
            return False
        if j != len(self.tramos) - 2 or self.tramos[-1].estado != "DISPONIBLE":
            return False
        atencion, libre = self.tramos[j], self.tramos[-1]
        if libre.inicio >= m - EPS:
            self.tramos.pop()
            atencion.fin, atencion.fin_asumido = None, False
        else:
            libre.fin = m
            self.tramos.append(Tramo(m, None, "EN_ATENCION", atencion.zona, id_solicitud))
        return True

    def fijar_liberacion(self, minuto: float) -> None:
        """Cierra una atención abierta: la móvil queda libre en esa zona desde `minuto`."""
        t = self.tramos[-1]
        if t.estado in OCUPADOS and t.fin is None:
            t.fin = max(minuto, t.inicio)
            self.tramos.append(Tramo(t.fin, None, "DISPONIBLE", t.zona))

    def cancelar(self, id_solicitud: str, m: float, zona_solicitud: str) -> bool:
        """CANCELACION: la móvil queda DISPONIBLE en la zona de la solicitud (aproximación: su
        destino). Si la salida era futura (reserva), se anula y vuelve a su ocupación previa
        (con `fin` desconocido si la reserva lo había fijado)."""
        for j, t in enumerate(self.tramos):
            if t.id_solicitud != id_solicitud or (t.fin is not None and t.fin <= m + EPS):
                continue
            if t.inicio <= m + EPS:
                t.fin = m
                del self.tramos[j + 1:]
                self.tramos.append(Tramo(m, None, "DISPONIBLE", zona_solicitud))
            else:
                del self.tramos[j:]
                previo = self.tramos[-1]
                if previo.fin_asumido:  # M2: restaura la liberación desconocida
                    previo.fin, previo.fin_asumido = None, False
                elif previo.fin is not None:
                    self.tramos.append(Tramo(previo.fin, None, "DISPONIBLE", previo.zona))
            return True
        return False


# ------------------------------------------------------------------- flota del motor

def flota_para_motor(moviles: Iterable[MovilSim], m: float, tipo_de: Callable[[str], str]
                     ) -> tuple[list[EstadoMovil], list[Descarte]]:
    """Flota que se ofrece al motor en `m` y móviles reservadas (salida futura ya comprometida)
    descartadas con su motivo. Compartida por el simulador de F3 y el turno de F6."""
    flota: list[EstadoMovil] = []
    extra: list[Descarte] = []
    for mov in moviles:
        reserva = mov.reserva_en(m)
        if reserva:
            extra.append(Descarte(mov.id_movil, tipo_de(mov.id_movil),
                                  f"reservada para {reserva} (ya comprometida)"))
        else:
            flota.append(mov.estado_en(m))
    return flota, extra
