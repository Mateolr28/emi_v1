"""F7: entrenamiento reproducible de los modelos de IA (Random Forest).

Uso (desde backend/):  python -m app.entrenamiento [--corte AAAA-MM-DD]

La IA SOLO estima dos cantidades: el tiempo de viaje y la duración operativa. No clasifica, no
cambia el código clínico ni la elegibilidad por rol y no decide. Demo académica con datos
ficticios: las métricas son de validación temporal sobre datos ficticios, no resultados
productivos.

Validación TEMPORAL (no aleatoria): se entrena con las participaciones cuya fecha de asignación es
ANTERIOR al corte y se valida con las posteriores (fecha >= corte). Fecha de corte por defecto: el
primer día que deja al menos el 80 % de los días del histórico para entrenar (los datos van del
2026-03-16 al 2026-05-01: 47 días distintos por las asignaciones después de la medianoche del 30
de abril; el corte queda en 2026-04-23: 38 días para entrenar y 9 para validar). Sin fuga: solo
variables conocidas en el instante de asignación (ver `conjuntos_ia`); el código EMI es el vigente
en la asignación.

Decisiones de diseño
- Viaje: el modelo predice el COCIENTE observado / (valle × factor) y se multiplica por la fórmula.
  Así conserva la estructura multiplicativa de la fórmula (la escala la aporta el par de zonas y el
  tráfico), el árbol solo aprende la corrección por tipo de móvil, código, hora y día, y no necesita
  extrapolar minutos ni IDs de zona (que quedarían en one-hot gigante). Referencia (baseline):
  valle × factor. El cociente predicho se recorta al rango observado en entrenamiento (percentiles
  1-99) y el artefacto guarda ese rango (valle máximo, rango del factor) para volver a la fórmula
  fuera de dominio.
- Viaje HÍBRIDO por segmento de código (I2): dentro del periodo de entrenamiento se hace una
  validación temporal INTERNA (últimos ~20 % de días del entrenamiento) y se decide en qué grupos
  de código (`urgente` 01/02, `no_urgente` 07/03/06) el modelo mejora a la fórmula. Esa decisión
  NO mira la validación final. Luego se reentrena con todo el entrenamiento (antes del corte) y se
  reporta en la validación final el MAE del híbrido (modelo en los segmentos activos, fórmula en el
  resto), del modelo puro, de la fórmula y de una referencia más fuerte: mediana del cociente
  observado/fórmula por código (calculada en train) × fórmula. `activo` = el híbrido mejora a la
  fórmula en la validación final.
- Duración: el modelo predice los minutos (criterio de error absoluto, ver CRITERIO_DURACION). Referencia: mediana por (tipo de móvil, código) calculada
  SOLO con el conjunto de entrenamiento (respaldo: mediana por tipo, luego la global).
- Reproducibilidad: `random_state` fijo y `n_jobs=1` (determinismo). El modelo guardado es el
  entrenado con los datos anteriores al corte (el mismo que se validó; no se reentrena con todo).
- `activo` = mejora (MAE referencia - MAE del modelo, que en el viaje es el del híbrido) > 0.
- Latencia: N_ARBOLES = 40 por defecto (la predicción en uso es en lote; ver README para el MAE
  medido con 40 y con 200 árboles).
- Artefactos verificables (I5): `metricas.json` guarda el sha256 de cada joblib, la versión de
  scikit-learn y el nº de variables; los archivos se escriben de forma atómica (`.tmp` +
  `os.replace`, con `metricas.json` al final). La carpeta de modelos debe ser de confianza
  (joblib carga pickles).
- Hiperparámetros: `buscar_hiperparametros` (validación temporal interna, con su semilla) elige hoja
  mínima y `max_features`; se invoca con `--buscar` y no forma parte del entrenamiento normal.
"""
import argparse
import itertools
import json
import math
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestRegressor

from app import modelos
from app.catalogo import RUTA_ENTRADA
from app.conjuntos_ia import OBJETIVO_DURACION, OBJETIVO_VIAJE
from app.linea_tiempo import calcular_duraciones

SEMILLA = 2026
N_ARBOLES = 40
BUSQUEDA_ARBOLES = 20
# Viaje: la búsqueda (`--buscar`, validación temporal interna) da MAE interno 2,62-2,72 min según la
# hoja mínima (5-40) y max_features: diferencias de ~0,03 min entre 10 y 40, sin importancia; se
# conserva 10. Árboles: híbrido 2,32 min con 40 y con 200 (validación final; el modelo puro 2,37 en
# ambos), duración 13,53 vs 13,52 min: 40 árboles basta y reduce la latencia.
HOJA_MIN_VIAJE = 10
HOJA_MIN_DURACION = 30
# Duración: el error de las duraciones es muy asimétrico (traslados largos), así que el criterio
# es el error absoluto (hoja = mediana), el mismo que la métrica. Hoja mínima y max_features se
# eligieron con una validación temporal INTERNA dentro del periodo de entrenamiento (nunca con la
# validación final), con `buscar_hiperparametros`: MAE interno 12,45-12,47 min frente a 12,63 de la
# mediana.
CRITERIO_DURACION = "absolute_error"
MAX_FEATURES_DURACION = 0.33
MAX_FEATURES_VIAJE = 1.0
FRACCION_ENTRENAMIENTO = 0.8
FRACCION_VALIDACION_INTERNA = 0.2
PERCENTIL_BAJO, PERCENTIL_ALTO = 1, 99      # recorte del cociente (M3)
VERSION_ESQUEMA = modelos.VERSION_ESQUEMA
# Rejillas de la búsqueda de hiperparámetros: (hoja mínima, max_features)
REJILLAS = {"viaje": {"hoja_min": (5, 10, 20, 40), "max_features": (0.5, 1.0)},
            "duracion": {"hoja_min": (15, 30, 60), "max_features": (0.33, 0.66)}}


# ----------------------------------------------------------------------- datos

def _leer(entrada: Path, nombre: str) -> pd.DataFrame:
    df = pd.read_csv(entrada / f"{nombre}.csv", dtype=str, keep_default_na=False,
                     encoding="utf-8")
    return df


def _numericos(df: pd.DataFrame, columnas) -> pd.DataFrame:
    for c in columnas:
        df[c] = pd.to_numeric(df[c])
    return df


def cargar_viajes(entrada: Path) -> pd.DataFrame:
    df = _leer(entrada, "entrenamiento_viajes")
    return _numericos(df, ["tiempo_valle_min", "distancia_km", "factor_trafico", "hora_salida",
                           "dia_semana", OBJETIVO_VIAJE])


def cargar_servicios(entrada: Path) -> pd.DataFrame:
    df = _leer(entrada, "entrenamiento_servicios")
    return _numericos(df, ["hora_llegada", OBJETIVO_DURACION])


def fecha_corte_por_defecto(fechas) -> str:
    """Primer día tal que los días anteriores sean al menos el 80 % de los días distintos."""
    dias = sorted(set(fechas))
    if len(dias) < 2:
        raise ValueError("Se necesitan al menos 2 días distintos para una validación temporal")
    n_entrenamiento = min(max(math.ceil(FRACCION_ENTRENAMIENTO * len(dias)), 1), len(dias) - 1)
    return dias[n_entrenamiento]


def dividir(df: pd.DataFrame, corte: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Entrenamiento: fecha < corte. Validación: fecha >= corte (las fechas son AAAA-MM-DD)."""
    train, val = df[df["fecha"] < corte], df[df["fecha"] >= corte]
    if train.empty or val.empty:
        raise ValueError(f"El corte {corte} deja vacío el entrenamiento o la validación")
    return train.reset_index(drop=True), val.reset_index(drop=True)


# ------------------------------------------------------------------ utilidades

def _mae(real, pred) -> float:
    return float(np.mean(np.abs(np.asarray(real, float) - np.asarray(pred, float))))


def _r(x: float | None, n: int = 4) -> float | None:
    return None if x is None else round(float(x), n)


def _matriz(df: pd.DataFrame, numericas, categoricas) -> np.ndarray:
    return np.array([modelos.codificar(r, numericas, categoricas)
                     for r in df.to_dict("records")], dtype=float)


def _por_grupo(df: pd.DataFrame, columna: str, real: str, modelo, referencia) -> dict:
    salida = {}
    for valor in sorted(df[columna].unique()):
        m = (df[columna] == valor).to_numpy()
        salida[str(valor)] = {"n": int(m.sum()),
                              "mae_modelo": _r(_mae(df.loc[m, real], modelo[m])),
                              "mae_referencia": _r(_mae(df.loc[m, real], referencia[m]))}
    return salida


def _bosque(semilla: int, n_arboles: int, hoja_min: int, criterio: str = "squared_error",
            max_features: float = 1.0) -> RandomForestRegressor:
    return RandomForestRegressor(n_estimators=n_arboles, min_samples_leaf=hoja_min,
                                 criterion=criterio, max_features=max_features,
                                 random_state=semilla, n_jobs=1)


def _resumen(nombre: str, objetivo: str, referencia: str, corte: str, train: pd.DataFrame,
             val: pd.DataFrame, mae_modelo: float, mae_ref: float, variables: list[str],
             extra: dict) -> dict:
    mejora = mae_ref - mae_modelo
    return {"nombre": nombre, "objetivo": objetivo, "referencia": referencia, "corte": corte,
            "n_entrenamiento": int(len(train)), "n_validacion": int(len(val)),
            "mae_modelo": _r(mae_modelo), "mae_referencia": _r(mae_ref), "mejora": _r(mejora),
            "mejora_pct": _r(100 * mejora / mae_ref, 2) if mae_ref else None,
            "activo": bool(round(mejora, 4) > 0), "variables": variables, **extra}


# ----------------------------------------------------------------------- viaje

def _dias_internos(train: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    """Validación temporal INTERNA: los últimos ~20 % de días del entrenamiento (fecha >=
    corte interno) validan; el resto entrena. Nunca toca la validación final."""
    dias = sorted(set(train["fecha"]))
    if len(dias) < 2:
        raise ValueError("Se necesitan al menos 2 días de entrenamiento para la validación interna")
    n_val = min(max(round(FRACCION_VALIDACION_INTERNA * len(dias)), 1), len(dias) - 1)
    corte = dias[len(dias) - n_val]
    return (train[train["fecha"] < corte].reset_index(drop=True),
            train[train["fecha"] >= corte].reset_index(drop=True), corte)


def _base(df: pd.DataFrame) -> np.ndarray:
    return (df["tiempo_valle_min"] * df["factor_trafico"]).to_numpy()


def _rango_viaje(train: pd.DataFrame) -> dict:
    """Rango observado en el entrenamiento (M3/M4): cociente (percentiles 1-99), valle máximo y
    rango del factor de tráfico."""
    cociente = train[OBJETIVO_VIAJE].to_numpy() / _base(train)
    return {"cociente_min": float(np.percentile(cociente, PERCENTIL_BAJO)),
            "cociente_max": float(np.percentile(cociente, PERCENTIL_ALTO)),
            "valle_max": float(train["tiempo_valle_min"].max()),
            "factor_min": float(train["factor_trafico"].min()),
            "factor_max": float(train["factor_trafico"].max()),
            "percentiles": [PERCENTIL_BAJO, PERCENTIL_ALTO]}


def _ajustar_viaje(train: pd.DataFrame, semilla: int, n_arboles: int,
                   hoja_min: int = HOJA_MIN_VIAJE, max_features: float = MAX_FEATURES_VIAJE):
    num, cat = list(modelos.NUMERICAS_VIAJE), {k: list(v) for k, v in
                                               modelos.CATEGORICAS_VIAJE.items()}
    bosque = _bosque(semilla, n_arboles, hoja_min, max_features=max_features)
    bosque.fit(_matriz(train, num, cat), train[OBJETIVO_VIAJE].to_numpy() / _base(train))
    return bosque, num, cat


def _predecir_viaje(bosque, df: pd.DataFrame, rango: dict, num, cat) -> np.ndarray:
    """Minutos por el modelo: cociente recortado al rango de entrenamiento × fórmula."""
    cociente = bosque.predict(_matriz(df, num, cat))
    cociente = np.clip(cociente, rango["cociente_min"], rango["cociente_max"])
    return np.maximum(cociente, 0.05) * _base(df)


def _codigos_de(df: pd.DataFrame) -> np.ndarray:
    return df["codigo_vigente_asignacion"].to_numpy()


def seleccionar_segmentos(train: pd.DataFrame, semilla: int, n_arboles: int,
                          hoja_min: int = HOJA_MIN_VIAJE) -> tuple[list[str], dict]:
    """I2: en qué grupos de código mejora el modelo a la fórmula, con una validación temporal
    interna dentro del entrenamiento. Devuelve (códigos activos, evidencia)."""
    interno_t, interno_v, corte_interno = _dias_internos(train)
    bosque, num, cat = _ajustar_viaje(interno_t, semilla, n_arboles, hoja_min)
    rango = _rango_viaje(interno_t)
    pred = _predecir_viaje(bosque, interno_v, rango, num, cat)
    base = _base(interno_v)
    real, codigos = interno_v[OBJETIVO_VIAJE].to_numpy(), _codigos_de(interno_v)
    grupos, activos = {}, []
    for grupo, cods in modelos.GRUPOS_CODIGO.items():
        m = np.isin(codigos, cods)
        n = int(m.sum())
        mae_m = _mae(real[m], pred[m]) if n else None
        mae_f = _mae(real[m], base[m]) if n else None
        activo = bool(n and round(mae_f - mae_m, 4) > 0)
        grupos[grupo] = {"codigos": list(cods), "n": n, "mae_modelo": _r(mae_m),
                         "mae_formula": _r(mae_f), "activo": activo}
        if activo:
            activos += [c for c in modelos.CODIGOS if c in cods]
    por_codigo = {}
    for c in modelos.CODIGOS:
        m = codigos == c
        if m.any():
            por_codigo[c] = {"n": int(m.sum()), "mae_modelo": _r(_mae(real[m], pred[m])),
                             "mae_formula": _r(_mae(real[m], base[m]))}
    evidencia = {"corte_interno": corte_interno, "n_entrenamiento_interno": int(len(interno_t)),
                 "n_validacion_interno": int(len(interno_v)),
                 "criterio": "el modelo mejora a la fórmula (MAE) en el grupo", "grupos": grupos,
                 "por_codigo": por_codigo}
    return activos, evidencia


def _metricas_grupo(df: pd.DataFrame, columna: str, resultado: dict, activos: list[str]) -> dict:
    """Por valor de `columna`: n y MAE del modelo puro, del híbrido, de la fórmula y de la
    referencia fuerte (`mae_referencia` = fórmula, la referencia estándar)."""
    real = df[OBJETIVO_VIAJE].to_numpy()
    salida = {}
    for valor in sorted(df[columna].unique()):
        m = (df[columna] == valor).to_numpy()
        g = {"n": int(m.sum()),
             "mae_modelo": _r(_mae(real[m], resultado["puro"][m])),
             "mae_hibrido": _r(_mae(real[m], resultado["hibrido"][m])),
             "mae_formula": _r(_mae(real[m], resultado["formula"][m])),
             "mae_mediana_cociente": _r(_mae(real[m], resultado["fuerte"][m]))}
        g["mae_referencia"] = g["mae_formula"]
        if columna == "codigo_vigente_asignacion":
            g["usa_ia"] = str(valor) in activos
        salida[str(valor)] = g
    return salida


def entrenar_viaje(df: pd.DataFrame, corte: str, semilla: int, n_arboles: int
                   ) -> tuple[dict, dict]:
    train, val = dividir(df, corte)
    # 1) Segmentos activos: validación temporal interna, sin tocar la validación final.
    activos, evidencia = seleccionar_segmentos(train, semilla, n_arboles)
    # 2) Modelo final con TODO el entrenamiento (antes del corte).
    bosque, num, cat = _ajustar_viaje(train, semilla, n_arboles)
    rango = _rango_viaje(train)
    base_t, base_v = _base(train), _base(val)
    puro = _predecir_viaje(bosque, val, rango, num, cat)
    en_activo = np.isin(_codigos_de(val), activos)
    hibrido = np.where(en_activo, puro, base_v)
    # Referencia fuerte: mediana del cociente observado/fórmula por código (calculada en train).
    cociente_t = train[OBJETIVO_VIAJE].to_numpy() / base_t
    global_ = float(np.median(cociente_t))
    medianas = {str(c): float(np.median(cociente_t[_codigos_de(train) == c]))
                for c in sorted(set(_codigos_de(train)))}
    fuerte = np.array([medianas.get(str(c), global_) for c in _codigos_de(val)]) * base_v
    real = val[OBJETIVO_VIAJE]
    resultado = {"puro": puro, "hibrido": hibrido, "formula": base_v, "fuerte": fuerte}
    val = val.assign(_pred=hibrido, _base=base_v)
    metricas = _resumen(
        "viaje", "cociente observado / (valle × factor) × fórmula (híbrido por código)",
        modelos.REFERENCIA_VIAJE, corte, train, val, _mae(real, hibrido), _mae(real, base_v),
        modelos.nombres_variables(num, cat),
        {"mae_hibrido": _r(_mae(real, hibrido)), "mae_modelo_puro": _r(_mae(real, puro)),
         "mae_formula": _r(_mae(real, base_v)),
         "mae_referencia_fuerte": _r(_mae(real, fuerte)),
         "referencia_fuerte": "mediana del cociente observado/fórmula por código (train) × fórmula",
         "mediana_cociente_por_codigo": {k: _r(v) for k, v in medianas.items()},
         "segmentos_activos": activos,
         "grupos_activos": [g for g, x in evidencia["grupos"].items() if x["activo"]],
         "seleccion_segmentos": evidencia, "rango": rango,
         "por_tipo_movil": _metricas_grupo(val, "tipo_movil", resultado, activos),
         "por_codigo": _metricas_grupo(val, "codigo_vigente_asignacion", resultado, activos),
         "hiperparametros": {"n_estimators": n_arboles, "min_samples_leaf": HOJA_MIN_VIAJE,
                             "criterion": "squared_error", "max_features": MAX_FEATURES_VIAJE,
                             "random_state": semilla, "n_jobs": 1}})
    artefacto = {"modelo": bosque, "numericas": num, "categoricas": cat,
                 "objetivo": "cociente", "version_sklearn": sklearn.__version__,
                 "semilla": semilla, "rango": rango, "segmentos_activos": activos}
    return artefacto, metricas


# ------------------------------------------------------------ búsqueda de hiperparámetros

def buscar_hiperparametros(nombre: str, df: pd.DataFrame, corte: str, semilla: int = SEMILLA,
                           n_arboles: int = BUSQUEDA_ARBOLES, rejilla: dict | None = None
                           ) -> list[dict]:
    """Búsqueda de hiperparámetros con validación temporal INTERNA del entrenamiento (fecha <
    `corte`; nunca usa la validación final). `nombre` es «viaje» o «duracion»; la rejilla por
    defecto está en `REJILLAS`. Devuelve las combinaciones ordenadas por MAE interno, con la
    semilla usada (reproducible)."""
    train, _ = dividir(df, corte)
    interno_t, interno_v, corte_interno = _dias_internos(train)
    rejilla = rejilla or REJILLAS[nombre]
    resultados = []
    for hoja, mf in itertools.product(rejilla["hoja_min"], rejilla["max_features"]):
        if nombre == "viaje":
            bosque, num, cat = _ajustar_viaje(interno_t, semilla, n_arboles, hoja, mf)
            pred = _predecir_viaje(bosque, interno_v, _rango_viaje(interno_t), num, cat)
            real = interno_v[OBJETIVO_VIAJE]
            mae_ref = _mae(real, _base(interno_v))
        else:
            cat = {k: list(v) for k, v in modelos.CATEGORICAS_DURACION_FIJAS.items()}
            for col in modelos.CATEGORICAS_DURACION_APRENDIDAS:
                cat[col] = sorted(interno_t[col].unique())
            num = list(modelos.NUMERICAS_DURACION)
            bosque = _bosque(semilla, n_arboles, hoja, CRITERIO_DURACION, mf)
            bosque.fit(_matriz(interno_t, num, cat), interno_t[OBJETIVO_DURACION].to_numpy())
            pred = np.maximum(bosque.predict(_matriz(interno_v, num, cat)), 1.0)
            real = interno_v[OBJETIVO_DURACION]
            med = MedianaDuracion(interno_t)
            mae_ref = _mae(real, [med.de(t, c) for t, c in zip(
                interno_v["tipo_movil"], interno_v["codigo_vigente_asignacion"])])
        resultados.append({"hoja_min": hoja, "max_features": mf, "mae_interno": _r(_mae(real, pred)),
                           "mae_referencia_interno": _r(mae_ref), "semilla": semilla,
                           "n_arboles": n_arboles, "corte_interno": corte_interno})
    return sorted(resultados, key=lambda r: r["mae_interno"])


# -------------------------------------------------------------------- duración

class MedianaDuracion:
    """Mediana por (tipo, código) con respaldo por tipo y global; solo con datos de entrenamiento."""

    def __init__(self, train: pd.DataFrame):
        y = OBJETIVO_DURACION
        self.global_ = float(train[y].median())
        self.por_tipo = train.groupby("tipo_movil")[y].median().to_dict()
        self.por_comb = train.groupby(["tipo_movil", "codigo_vigente_asignacion"])[y].median() \
            .to_dict()

    def de(self, tipo: str, codigo: str) -> float:
        return float(self.por_comb.get((tipo, codigo), self.por_tipo.get(tipo, self.global_)))


def entrenar_duracion(df: pd.DataFrame, corte: str, semilla: int, n_arboles: int,
                      entrada: Path) -> tuple[dict, dict]:
    train, val = dividir(df, corte)
    cat = {k: list(v) for k, v in modelos.CATEGORICAS_DURACION_FIJAS.items()}
    for col in modelos.CATEGORICAS_DURACION_APRENDIDAS:   # categorías solo del entrenamiento
        cat[col] = sorted(train[col].unique())
    num = list(modelos.NUMERICAS_DURACION)
    bosque = _bosque(semilla, n_arboles, HOJA_MIN_DURACION, CRITERIO_DURACION,
                      MAX_FEATURES_DURACION)
    bosque.fit(_matriz(train, num, cat), train[OBJETIVO_DURACION].to_numpy())
    pred = np.maximum(bosque.predict(_matriz(val, num, cat)), 1.0)
    mediana = MedianaDuracion(train)
    base = np.array([mediana.de(t, c) for t, c in
                     zip(val["tipo_movil"], val["codigo_vigente_asignacion"])])
    # Referencia adicional: la mediana de la línea de tiempo actual (F3), calculada con TODOS los
    # datos (incluida la validación): es optimista y solo sirve de contexto.
    try:
        actual = calcular_duraciones(entrada)
        medianas_f3 = np.array([_de_f3(actual, t, c, mediana) for t, c in
                                zip(val["tipo_movil"], val["codigo_vigente_asignacion"])])
        mae_f3 = _mae(val[OBJETIVO_DURACION], medianas_f3)
    except (OSError, KeyError):
        mae_f3 = None
    val = val.assign(_pred=pred, _base=base)
    metricas = _resumen(
        "duracion", "minutos de liberación - llegada", modelos.REFERENCIA_DURACION, corte, train,
        val, _mae(val[OBJETIVO_DURACION], pred), _mae(val[OBJETIVO_DURACION], base),
        modelos.nombres_variables(num, cat),
        {"por_tipo_movil": _por_grupo(val, "tipo_movil", OBJETIVO_DURACION, pred, base),
         "por_codigo": _por_grupo(val, "codigo_vigente_asignacion", OBJETIVO_DURACION, pred, base),
         "mae_mediana_linea_tiempo_actual": _r(mae_f3),
         "nota_mediana_linea_tiempo_actual": "mediana por (tipo, código final) con todos los "
                                             "datos, incluida la validación: referencia optimista",
         "hiperparametros": {"n_estimators": n_arboles, "min_samples_leaf": HOJA_MIN_DURACION,
                             "criterion": CRITERIO_DURACION,
                             "max_features": MAX_FEATURES_DURACION,
                             "random_state": semilla, "n_jobs": 1}})
    artefacto = {"modelo": bosque, "numericas": num, "categoricas": cat, "objetivo": "minutos",
                 "version_sklearn": sklearn.__version__, "semilla": semilla}
    return artefacto, metricas


def _de_f3(actual, tipo: str, codigo: str, respaldo: MedianaDuracion) -> float:
    try:
        return actual.de(tipo, codigo)[0]
    except KeyError:
        return respaldo.de(tipo, codigo)


# -------------------------------------------------------------------- principal

def entrenar(corte: str | None = None, entrada: Path | str | None = None,
             salida: Path | str | None = None, semilla: int = SEMILLA,
             n_arboles: int = N_ARBOLES) -> dict:
    """Entrena ambos modelos, guarda `viaje.joblib`, `duracion.joblib` y `metricas.json` en
    `salida` (por defecto datos/modelos o EMI_MODELOS) y devuelve las métricas."""
    entrada = Path(entrada) if entrada else RUTA_ENTRADA
    salida = Path(salida) if salida else modelos.ruta_modelos()
    inicio = time.perf_counter()
    viajes, servicios = cargar_viajes(entrada), cargar_servicios(entrada)
    fechas = sorted(set(viajes["fecha"]) | set(servicios["fecha"]))
    if corte is None:
        corte = fecha_corte_por_defecto(fechas)
    else:
        datetime.strptime(corte, "%Y-%m-%d")  # formato válido
    art_v, met_v = entrenar_viaje(viajes, corte, semilla, n_arboles)
    art_d, met_d = entrenar_duracion(servicios, corte, semilla, n_arboles, entrada)
    segundos = time.perf_counter() - inicio

    salida.mkdir(parents=True, exist_ok=True)
    archivos = {}
    for nombre, art, met in (("viaje", art_v, met_v), ("duracion", art_d, met_d)):
        destino = salida / modelos.ARCHIVOS[nombre]
        _escribir_atomico(destino, lambda tmp, art=art: joblib.dump(art, tmp, compress=3))
        archivos[nombre] = {"archivo": destino.name, "sha256": modelos.huella(destino),
                            "n_variables": len(met["variables"]),
                            "bytes": destino.stat().st_size}
    metricas = {"version_esquema": VERSION_ESQUEMA, "version_sklearn": sklearn.__version__,
                "semilla": semilla, "entrenado_en": datetime.now().isoformat(timespec="seconds"),
                "corte": corte, "fecha_min": fechas[0], "fecha_max": fechas[-1],
                "segundos_entrenamiento": round(segundos, 2), "n_arboles": n_arboles,
                "aviso": modelos.ROTULO_MODELOS, "archivos": archivos, "viaje": met_v,
                "duracion": met_d}
    # metricas.json al final: si algo falla antes, queda el juego anterior (y sus huellas)
    _escribir_atomico(salida / modelos.ARCHIVO_METRICAS, lambda tmp: tmp.write_text(
        json.dumps(metricas, ensure_ascii=False, indent=2), encoding="utf-8"))
    modelos.reiniciar()
    return metricas


def _escribir_atomico(destino: Path, escribir) -> None:
    """Escribe en `destino.tmp` y lo mueve con `os.replace` (nunca queda un archivo a medias)."""
    tmp = destino.with_name(destino.name + ".tmp")
    try:
        escribir(tmp)
        os.replace(tmp, destino)
    finally:
        if tmp.exists():
            tmp.unlink()


def _f(x) -> str:
    return "-" if x is None else f"{x:.2f}"


def imprimir(m: dict) -> None:
    print(f"Modelos IA (demo académica con datos ficticios). {modelos.ROTULO_MODELOS}.")
    print(f"scikit-learn {m['version_sklearn']}, semilla {m['semilla']}; datos "
          f"{m['fecha_min']} .. {m['fecha_max']}; corte {m['corte']} (entrenamiento: fecha < corte; "
          f"validación: fecha >= corte); {m['segundos_entrenamiento']} s")
    for clave in ("viaje", "duracion"):
        x = m[clave]
        print(f"\n[{clave}] n entrenamiento {x['n_entrenamiento']}, n validación "
              f"{x['n_validacion']}")
        print(f"  MAE modelo {_f(x['mae_modelo'])} min vs referencia {_f(x['mae_referencia'])} min "
              f"({x['referencia']}); mejora {_f(x['mejora'])} min ({_f(x['mejora_pct'])} %); "
              f"{'ACTIVO' if x['activo'] else 'INACTIVO'}")
        if x.get("segmentos_activos") is not None and clave == "viaje":
            ev = x["seleccion_segmentos"]
            print(f"  segmentos con IA: {', '.join(x['segmentos_activos']) or 'ninguno'} "
                  f"(evidencia interna, corte {ev['corte_interno']}: "
                  + "; ".join(f"{g} modelo {_f(v['mae_modelo'])} vs fórmula {_f(v['mae_formula'])}"
                              for g, v in ev["grupos"].items()) + ")")
            print(f"  validación final: híbrido {_f(x['mae_hibrido'])}, modelo puro "
                  f"{_f(x['mae_modelo_puro'])}, fórmula {_f(x['mae_formula'])}, referencia fuerte "
                  f"(mediana del cociente por código) {_f(x['mae_referencia_fuerte'])}")
        if x.get("mae_mediana_linea_tiempo_actual") is not None:
            print(f"  MAE mediana (tipo, código) de la línea de tiempo actual "
                  f"{_f(x['mae_mediana_linea_tiempo_actual'])} min (optimista: usa la validación)")
        for etiqueta, grupos in (("tipo", x["por_tipo_movil"]), ("código", x.get("por_codigo", {}))):
            for k, g in grupos.items():
                extra = (f", híbrido {_f(g['mae_hibrido'])}, mediana cociente "
                         f"{_f(g['mae_mediana_cociente'])}" if "mae_hibrido" in g else "")
                print(f"  por {etiqueta} {k}: n {g['n']}, modelo {_f(g['mae_modelo'])}, "
                      f"referencia {_f(g['mae_referencia'])}{extra}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Entrena los modelos de IA (viaje y duración)")
    ap.add_argument("--corte", help="fecha de corte AAAA-MM-DD (por defecto, ~80 %% de los días)")
    ap.add_argument("--semilla", type=int, default=SEMILLA)
    ap.add_argument("--arboles", type=int, default=N_ARBOLES)
    ap.add_argument("--buscar", action="store_true",
                    help="solo busca hiperparámetros (validación temporal interna) y no entrena")
    args = ap.parse_args(argv)
    try:
        if args.buscar:
            entrada = RUTA_ENTRADA
            viajes, servicios = cargar_viajes(entrada), cargar_servicios(entrada)
            corte = args.corte or fecha_corte_por_defecto(
                sorted(set(viajes["fecha"]) | set(servicios["fecha"])))
            for nombre, df in (("viaje", viajes), ("duracion", servicios)):
                print(f"[{nombre}] validación temporal interna (corte final {corte}, semilla "
                      f"{args.semilla})")
                for r in buscar_hiperparametros(nombre, df, corte, args.semilla):
                    print(f"  hoja {r['hoja_min']}, max_features {r['max_features']}: MAE interno "
                          f"{_f(r['mae_interno'])} (referencia {_f(r['mae_referencia_interno'])})")
            return 0
        imprimir(entrenar(args.corte, semilla=args.semilla, n_arboles=args.arboles))
    except (ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
