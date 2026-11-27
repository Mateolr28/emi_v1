"""F6: generador de llamadas sintéticas para la simulación de un turno de 4 horas.

Demo académica con datos ficticios. Las llamadas se muestrean del histórico ficticio
(`servicios.csv` + `clasificaciones.csv`); no se copia ningún dato personal (el histórico no lo
tiene) y los identificadores son sintéticos (`T001`, `T002`...), dentro del turno.

Perfil: para cada hora de la ventana [inicio, inicio+4 h) se toman los servicios históricos de esa
hora del día cuyo tipo de día (`calendario.tipo_dia` sobre la fecha del servicio) es el del
instante de esa hora en el escenario. Si la ventana cruza la medianoche (ESC-04: sábado 21:00 ->
domingo 01:00) la hora 00 usa el tipo de día del DÍA SIGUIENTE (domingo), no el del sábado.
Las N llamadas se reparten entre las horas en proporción a la TASA POR DÍA de cada hora (servicios
del pool / días distintos del pool; método del mayor resto, determinista): así una hora cuyo tipo de
día aparece pocas veces en el histórico (la hora 00 del domingo en ESC-04) no queda sobreponderada
por tener menos o más días de datos que las demás, con minutos uniformes dentro de la hora, y cada una toma sus atributos de un
servicio histórico de su hora muestreado con reemplazo.

Volumen: el valor por defecto (200 llamadas en 4 h) es unas 4 veces el histórico de la franja
(~53-55 llamadas por día entre las 18:00 y las 22:00 en el histórico ficticio). Es un ESCENARIO DE
ESTRÉS configurable (`n`), no una réplica de la demanda real.

Las llamadas resueltas por teléfono (estado_cierre RESUELTO_TELEFONICAMENTE: orientación, código
06) no entran a la cola de despacho: el turno las cuenta aparte.
"""
import random
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.calendario import tipo_dia
from app.catalogo import RUTA_ENTRADA
from app.escenarios import inicio_escenario, leer_csv

FOTOS = ("ESC-02", "ESC-04")
VENTANA_MIN = 240
N_POR_DEFECTO = 200
SEMILLA_POR_DEFECTO = 2026
ESTADO_TELEFONICO = "RESUELTO_TELEFONICAMENTE"
ROTULO_ORIENTACION = "resuelta por orientación telefónica"


@dataclass(frozen=True)
class Llamada:
    id_llamada: str
    minuto: float               # minutos desde el inicio del turno, en [0, 240)
    id_zona: str
    comuna: str
    municipio: str
    clasificacion: str          # clasificacion_inicial (código EMI, texto)
    motivo_consulta: str
    discriminador: str
    resuelta_telefono: bool     # orientación telefónica: no entra a la cola de despacho


def validar_foto(foto: str) -> None:
    if foto not in FOTOS:
        raise ValueError(f"Foto inicial no válida «{foto}» (use {' o '.join(FOTOS)}).")


def _reparto(pesos: list[float], n: int) -> list[int]:
    """Reparte `n` en proporción a `pesos` (mayor resto; desempate por posición)."""
    total = sum(pesos)
    if total <= 0:
        raise ValueError("No hay servicios históricos en la franja del turno.")
    cuotas = [n * p / total for p in pesos]
    base = [int(c) for c in cuotas]
    faltan = n - sum(base)
    orden = sorted(range(len(pesos)), key=lambda i: (-(cuotas[i] - base[i]), i))
    for i in orden[:faltan]:
        base[i] += 1
    return base


def _pools_por_hora(inicio: datetime) -> tuple[list[list[dict]], list[int]]:
    """Por cada hora de la ventana, los servicios históricos de esa hora y tipo de día, y la
    cantidad de días distintos que aportan esos servicios."""
    if inicio.minute or inicio.second:
        raise ValueError("El turno debe empezar en punto (hora cerrada).")
    horas = [inicio + timedelta(hours=k) for k in range(VENTANA_MIN // 60)]
    claves = [(tipo_dia(h), h.hour) for h in horas]
    pools: list[list[dict]] = [[] for _ in horas]
    dias: list[set] = [set() for _ in horas]
    for r in leer_csv(RUTA_ENTRADA / "servicios.csv"):
        f = datetime.fromisoformat(r["fecha_hora_solicitud"])
        clave = (tipo_dia(f), f.hour)
        for k, c in enumerate(claves):
            if clave == c:
                pools[k].append(r)
                dias[k].add(f.date())
    return pools, [len(d) for d in dias]


def _pesos(pools: list[list[dict]], dias: list[int]) -> list[float]:
    """Tasa por día de cada hora: servicios del pool / días distintos del pool (0 si no hay)."""
    return [len(p) / d if d else 0.0 for p, d in zip(pools, dias)]


def perfil_por_hora(foto: str) -> list[float]:
    """Proporción de las llamadas que le toca a cada hora de la ventana (suma 1)."""
    validar_foto(foto)
    pools, dias = _pools_por_hora(inicio_escenario(foto))
    pesos = _pesos(pools, dias)
    total = sum(pesos)
    if total <= 0:
        raise ValueError("No hay servicios históricos en la franja del turno.")
    return [p / total for p in pesos]


def generar_llamadas(foto: str, n: int = N_POR_DEFECTO, semilla: int = SEMILLA_POR_DEFECTO
                     ) -> list[Llamada]:
    """`n` llamadas del turno, ordenadas por minuto de llegada. Determinista por (foto, n, semilla)."""
    validar_foto(foto)
    if n < 1:
        raise ValueError("El número de llamadas debe ser al menos 1.")
    inicio = inicio_escenario(foto)
    pools, dias = _pools_por_hora(inicio)
    cuentas = _reparto(_pesos(pools, dias), n)
    clasif = {r["id_servicio"]: r for r in leer_csv(RUTA_ENTRADA / "clasificaciones.csv")
              if r["secuencia"] == "1"}
    azar = random.Random(semilla)
    crudas: list[tuple[float, dict]] = []
    for k, (pool, cuenta) in enumerate(zip(pools, cuentas)):
        for _ in range(cuenta):
            minuto = min(round(k * 60 + azar.uniform(0, 60), 3), VENTANA_MIN - 0.001)
            crudas.append((minuto, azar.choice(pool)))
    crudas.sort(key=lambda x: x[0])
    llamadas = []
    for i, (minuto, s) in enumerate(crudas, start=1):
        c = clasif.get(s["id_servicio"], {})
        llamadas.append(Llamada(
            f"T{i:03d}", minuto, s["id_zona"], s["comuna"], s["municipio"],
            s["clasificacion_inicial"], c.get("motivo_consulta", ""), c.get("discriminador", ""),
            s["estado_cierre"] == ESTADO_TELEFONICO))
    return llamadas
