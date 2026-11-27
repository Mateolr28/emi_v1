"""F7: conjuntos de datos para los modelos de IA (se generan desde la preparación F1).

Salida en datos/entrada/ (demo académica con datos ficticios):
- `entrenamiento_viajes.csv`: una fila por participación COMPLETADA con salida y llegada, sin
  llegada atípica. Objetivo: `viaje_observado_min`.
- `entrenamiento_servicios.csv`: una fila por participación con duración operativa válida
  (liberación - llegada, sin negativos, sin atípicas, sin canceladas). Objetivo:
  `duracion_operativa_min`.
- `demanda_historica.csv`: una fila por servicio (para la demanda y la simulación; no es un modelo).

Sin fuga de información futura: solo columnas conocidas en el instante de asignación (más el
objetivo y la fecha de corte). El código EMI es el VIGENTE en la asignación: la última
clasificación con fecha <= fecha_hora_asignacion (como `reglas.codigo_vigente`; si no hubiera,
la clasificación inicial del servicio). Nunca se incluyen `clasificacion_final`,
`requirio_traslado`, `destino`, `estado_cierre`, `fecha_hora_fin_atencion`, la liberación ni la
llegada como variables de entrada (la hora de llegada de la duración es la hora del objetivo
`llegada`, que en el uso real se estima como salida + viaje).
"""
from pathlib import Path

import pandas as pd

from app.calendario import tipo_dia

OBJETIVO_VIAJE = "viaje_observado_min"
OBJETIVO_DURACION = "duracion_operativa_min"

# Columnas que NUNCA pueden ser variables de entrada (sí existen en las fuentes).
PROHIBIDAS_COMO_VARIABLE = frozenset({
    "clasificacion_final", "requirio_traslado", "destino", "estado_cierre",
    "fecha_hora_cierre", "fecha_hora_fin_atencion", "fecha_hora_llegada_destino",
    "fecha_hora_liberacion", "fecha_hora_llegada", "llegada_atipica", "exceso_min",
    "estado", "tiempo_respuesta_min", "viaje_esperado_min",
})

COLUMNAS_VIAJES = [
    "id_servicio", "orden", "fecha", "zona_origen_movil", "id_zona", "tipo_movil",
    "codigo_vigente_asignacion", "tiempo_valle_min", "distancia_km", "factor_trafico",
    "hora_salida", "tipo_dia", "dia_semana", "viaje_formula_min", OBJETIVO_VIAJE,
]
COLUMNAS_SERVICIOS = [
    "id_servicio", "orden", "fecha", "tipo_movil", "codigo_vigente_asignacion",
    "motivo_consulta", "discriminador", "hora_llegada", "tipo_dia", "id_zona", "municipio",
    OBJETIVO_DURACION,
]
COLUMNAS_DEMANDA = [
    "fecha_hora", "hora", "tipo_dia", "clasificacion_inicial", "id_zona", "comuna", "municipio",
    "motivo_consulta", "resuelto_telefonicamente",
]


def _leer(base: Path, nombre: str) -> pd.DataFrame:
    return pd.read_csv(base / f"{nombre}.csv", dtype=str, keep_default_na=False,
                       encoding="utf-8")


def _tipos_dia(fechas: pd.Series) -> list[str]:
    return [tipo_dia(t) for t in fechas]


def _con_clasificacion_vigente(par: pd.DataFrame, cla: pd.DataFrame,
                               srv: pd.DataFrame) -> pd.DataFrame:
    """Añade codigo/motivo/discriminador de la última clasificación con fecha <= asignación."""
    par = par.copy()
    par["_asig"] = pd.to_datetime(par["fecha_hora_asignacion"])
    par["_fila"] = range(len(par))
    cla = cla.copy()
    cla["_cla"] = pd.to_datetime(cla["fecha_hora"])
    cla["_sec"] = cla["secuencia"].astype(int)
    # Orden global por fecha (y secuencia en empate): el último <= asignación es el vigente.
    cla = cla.sort_values(["_cla", "_sec"], kind="stable")
    par = par.sort_values("_asig", kind="stable")
    union = pd.merge_asof(
        par, cla[["id_servicio", "_cla", "codigo", "motivo_consulta", "discriminador"]],
        left_on="_asig", right_on="_cla", by="id_servicio", direction="backward")
    union = union.sort_values("_fila")
    inicial = union["id_servicio"].map(srv.set_index("id_servicio")["clasificacion_inicial"])
    union["codigo_vigente_asignacion"] = union["codigo"].fillna(inicial)
    return union


def _viajes(par: pd.DataFrame, matriz: pd.DataFrame, factor: pd.DataFrame) -> pd.DataFrame:
    p = par[(par["estado"] == "COMPLETADO") & (par["fecha_hora_salida"] != "")
            & (par["fecha_hora_llegada"] != "") & (par["llegada_atipica"] == "False")].copy()
    salida = pd.to_datetime(p["fecha_hora_salida"])
    llegada = pd.to_datetime(p["fecha_hora_llegada"])
    p[OBJETIVO_VIAJE] = ((llegada - salida).dt.total_seconds() / 60).round(2)
    p = p[p[OBJETIVO_VIAJE] > 0].copy()
    salida = pd.to_datetime(p["fecha_hora_salida"])
    mx = matriz.set_index(["zona_origen", "zona_destino"])
    claves = pd.MultiIndex.from_arrays([p["zona_origen_movil"], p["id_zona"]])
    p["tiempo_valle_min"] = pd.to_numeric(mx["tiempo_valle_min"]).reindex(claves).to_numpy()
    p["distancia_km"] = pd.to_numeric(mx["distancia_km"]).reindex(claves).to_numpy()
    p["hora_salida"] = salida.dt.hour
    p["tipo_dia"] = _tipos_dia(salida)
    p["dia_semana"] = salida.dt.day_of_week
    tabla = factor.set_index(["tipo_dia", "hora"])["factor"].astype(float)
    p["factor_trafico"] = tabla.reindex(
        pd.MultiIndex.from_arrays([p["tipo_dia"], p["hora_salida"]])).to_numpy()
    p["fecha"] = pd.to_datetime(p["fecha_hora_asignacion"]).dt.strftime("%Y-%m-%d")
    p["viaje_formula_min"] = (p["tiempo_valle_min"] * p["factor_trafico"]).round(2)
    p = p.dropna(subset=["tiempo_valle_min", "factor_trafico"])
    p = p[p["viaje_formula_min"] > 0]
    return p[COLUMNAS_VIAJES].reset_index(drop=True)


def _servicios(par: pd.DataFrame, srv: pd.DataFrame) -> pd.DataFrame:
    p = par[(par["estado"] == "COMPLETADO") & (par["fecha_hora_llegada"] != "")
            & (par["fecha_hora_liberacion"] != "") & (par["llegada_atipica"] == "False")].copy()
    llegada = pd.to_datetime(p["fecha_hora_llegada"])
    libera = pd.to_datetime(p["fecha_hora_liberacion"])
    p[OBJETIVO_DURACION] = ((libera - llegada).dt.total_seconds() / 60).round(2)
    p = p[p[OBJETIVO_DURACION] >= 0].copy()
    llegada = pd.to_datetime(p["fecha_hora_llegada"])
    p["hora_llegada"] = llegada.dt.hour
    p["tipo_dia"] = _tipos_dia(llegada)
    p["fecha"] = pd.to_datetime(p["fecha_hora_asignacion"]).dt.strftime("%Y-%m-%d")
    p["municipio"] = p["id_servicio"].map(srv.set_index("id_servicio")["municipio"])
    return p[COLUMNAS_SERVICIOS].reset_index(drop=True)


def _demanda(srv: pd.DataFrame, cla: pd.DataFrame) -> pd.DataFrame:
    inicial = (cla.assign(_sec=cla["secuencia"].astype(int)).sort_values("_sec")
               .drop_duplicates("id_servicio").set_index("id_servicio")["motivo_consulta"])
    d = srv.copy()
    f = pd.to_datetime(d["fecha_hora_solicitud"])
    d["fecha_hora"] = d["fecha_hora_solicitud"]
    d["hora"] = f.dt.hour
    d["tipo_dia"] = _tipos_dia(f)
    d["motivo_consulta"] = d["id_servicio"].map(inicial).fillna("")
    d["resuelto_telefonicamente"] = d["estado_cierre"] == "RESUELTO_TELEFONICAMENTE"
    return d[COLUMNAS_DEMANDA].sort_values("fecha_hora", kind="stable").reset_index(drop=True)


def generar(entrada: Path | str, salida: Path | str | None = None) -> dict[str, pd.DataFrame]:
    """Lee los CSV de F1 en `entrada` y escribe los tres conjuntos en `salida` (por defecto la
    misma carpeta). Devuelve los DataFrames por nombre."""
    entrada = Path(entrada)
    salida = Path(salida) if salida else entrada
    salida.mkdir(parents=True, exist_ok=True)
    srv, cla = _leer(entrada, "servicios"), _leer(entrada, "clasificaciones")
    par = _leer(entrada, "participaciones")
    matriz, factor = _leer(entrada, "matriz_tiempos"), _leer(entrada, "factor_trafico")
    factor["hora"] = factor["hora"].astype(int)

    par = _con_clasificacion_vigente(par, cla, srv)
    resultado = {
        "entrenamiento_viajes": _viajes(par, matriz, factor),
        "entrenamiento_servicios": _servicios(par, srv),
        "demanda_historica": _demanda(srv, cla),
    }
    for nombre, df in resultado.items():
        df.to_csv(salida / f"{nombre}.csv", index=False, encoding="utf-8")
    return resultado
