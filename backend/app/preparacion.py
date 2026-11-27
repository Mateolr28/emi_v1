"""F1: lee las fuentes originales (solo lectura) y genera CSV limpios.

Uso (desde backend/):  python -m app.preparacion [ruta_fuentes] [ruta_salida]
Fuentes: argumento, o variable EMI_FUENTES, o la carpeta por defecto.
Salida por defecto: <raiz>/datos/entrada
F7: además genera entrenamiento_viajes, entrenamiento_servicios y demanda_historica (conjuntos_ia).
"""
import json
import os
import sys
from pathlib import Path

import pandas as pd

from app import conjuntos_ia
from app.calendario import tipo_dia

FUENTES_POR_DEFECTO = r"C:\Users\Usuario\Documents\EstudIA\11"
RAIZ = Path(__file__).resolve().parents[2]
SALIDA_POR_DEFECTO = RAIZ / "datos" / "entrada"

# Umbral para marcar una llegada como atípica: exceso (observado - esperado) en
# minutos. Justificación con la distribución real: ver informe de F1.
UMBRAL_EXCESO_MIN = 45.0


def _es_texto(col: str) -> bool:
    """Columnas que deben leerse como texto (IDs, códigos EMI, horas)."""
    return col.startswith(("id_", "clasificacion", "codigo", "nueva_clasificacion",
                           "hora_", "zona_", "destino"))


def _redondear(df: pd.DataFrame) -> pd.DataFrame:
    """Quita el ruido de flotante: coordenadas 6 decimales, km/min 2 decimales."""
    for col in df.columns:
        if not pd.api.types.is_float_dtype(df[col]):
            continue
        if col.startswith(("lat", "lon")):
            df[col] = df[col].round(6)
        elif "km" in col or "min" in col or "tiempo" in col or col == "factor":
            df[col] = df[col].round(2)
        else:
            df[col] = df[col].round(6)
    return df


def _leer_hoja(archivo: Path, hoja: str) -> pd.DataFrame:
    cols = pd.read_excel(archivo, sheet_name=hoja, nrows=0).columns
    tipos = {c: str for c in cols if _es_texto(c)}
    return pd.read_excel(archivo, sheet_name=hoja, dtype=tipos)


def _guardar(df: pd.DataFrame, salida: Path, nombre: str) -> None:
    _redondear(df).to_csv(salida / f"{nombre}.csv", index=False, encoding="utf-8")


def _preparar_excel(fuentes: Path, salida: Path, archivo: str, hojas: list[str]) -> dict:
    resultado = {}
    for hoja in hojas:
        df = _leer_hoja(fuentes / archivo, hoja)
        if hoja == "factor_trafico":
            # hora entera 0-23 derivada de hora_inicio ("HH:MM")
            df["hora"] = df["hora_inicio"].str.slice(0, 2).astype(int)
        _guardar(df, salida, hoja)
        resultado[hoja] = df
    return resultado


def _preparar_moviles_bases(fuentes: Path, salida: Path) -> None:
    with open(fuentes / "02_moviles_y_bases.json", encoding="utf-8") as f:
        datos = json.load(f)
    for clave in ("bases", "moviles"):
        df = pd.DataFrame(datos[clave])
        if clave == "moviles":
            # observación "" = sin observación: queda vacío
            df["observacion"] = df["observacion"].replace("", None)
        _guardar(df, salida, clave)


def _marcar_atipicas(par: pd.DataFrame, matriz: pd.DataFrame,
                     factor: pd.DataFrame) -> pd.DataFrame:
    """Añade viaje observado/esperado, exceso y marca de llegada atípica."""
    salida = pd.to_datetime(par["fecha_hora_salida"])
    llegada = pd.to_datetime(par["fecha_hora_llegada"])
    par["viaje_observado_min"] = ((llegada - salida).dt.total_seconds() / 60).round(2)

    valle = matriz.set_index(["zona_origen", "zona_destino"])["tiempo_valle_min"]
    claves = pd.MultiIndex.from_arrays([par["zona_origen_movil"], par["id_zona"]])
    par["_valle"] = valle.reindex(claves).to_numpy()

    tabla = factor.set_index(["tipo_dia", "hora"])["factor"]
    tipos = [tipo_dia(t) if pd.notna(t) else None for t in salida]
    claves = pd.MultiIndex.from_arrays([tipos, salida.dt.hour])
    par["_factor"] = tabla.reindex(claves).to_numpy()

    par["viaje_esperado_min"] = (par["_valle"] * par["_factor"]).round(2)
    par["exceso_min"] = (par["viaje_observado_min"] - par["viaje_esperado_min"]).round(2)
    par["llegada_atipica"] = (par["exceso_min"] >= UMBRAL_EXCESO_MIN).fillna(False)
    return par.drop(columns=["_valle", "_factor"])


def _preparar_servicios(fuentes: Path, salida: Path, matriz: pd.DataFrame,
                        factor: pd.DataFrame) -> None:
    with open(fuentes / "01_servicios_historicos.json", encoding="utf-8") as f:
        servicios = json.load(f)["servicios"]

    filas_srv, filas_cla, filas_par = [], [], []
    for s in servicios:
        base = {k: v for k, v in s.items() if k not in ("clasificaciones", "moviles")}
        base["n_clasificaciones"] = len(s["clasificaciones"])
        base["n_moviles"] = len(s["moviles"])
        filas_srv.append(base)
        for c in s["clasificaciones"]:
            filas_cla.append({"id_servicio": s["id_servicio"], **c})
        for orden, m in enumerate(s["moviles"], start=1):
            filas_par.append({
                "id_servicio": s["id_servicio"],
                "orden": orden,
                "fecha_hora_solicitud": s["fecha_hora_solicitud"],
                "id_zona": s["id_zona"],
                "clasificacion_inicial": s["clasificacion_inicial"],
                "clasificacion_final": s["clasificacion_final"],
                **m,
            })

    srv = pd.DataFrame(filas_srv)
    cla = pd.DataFrame(filas_cla)
    par = _marcar_atipicas(pd.DataFrame(filas_par), matriz, factor)

    # servicio atípico si su primera llegada (orden 1) está marcada
    primera = par[par["orden"] == 1].set_index("id_servicio")["llegada_atipica"]
    srv["llegada_atipica"] = srv["id_servicio"].map(primera).fillna(False).astype(bool)

    _guardar(srv, salida, "servicios")
    _guardar(cla, salida, "clasificaciones")
    _guardar(par, salida, "participaciones")


def preparar(ruta_fuentes, ruta_salida=None) -> Path:
    """Genera todos los CSV derivados. Las fuentes nunca se modifican."""
    fuentes = Path(ruta_fuentes)
    salida = Path(ruta_salida) if ruta_salida else SALIDA_POR_DEFECTO
    salida.mkdir(parents=True, exist_ok=True)

    z = _preparar_excel(fuentes, salida, "05_zonas_y_tiempos.xlsx",
                        ["zonas", "matriz_tiempos", "factor_trafico", "centros_atencion"])
    _preparar_moviles_bases(fuentes, salida)
    _preparar_excel(fuentes, salida, "06_escenarios_referencia.xlsx",
                    ["escenarios", "estado_inicial_moviles", "solicitudes", "eventos",
                     "decision_despachador"])
    _preparar_excel(fuentes, salida, "07_indicadores.xlsx",
                    ["kpis", "linea_base_por_clasificacion", "resultados_esperados"])
    _preparar_servicios(fuentes, salida, z["matriz_tiempos"], z["factor_trafico"])
    conjuntos_ia.generar(salida)  # F7: conjuntos para los modelos de IA
    return salida


if __name__ == "__main__":
    origen = (sys.argv[1] if len(sys.argv) > 1
              else os.environ.get("EMI_FUENTES", FUENTES_POR_DEFECTO))
    destino = sys.argv[2] if len(sys.argv) > 2 else None
    print("Generado en:", preparar(origen, destino))
