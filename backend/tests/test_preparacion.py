import os
from pathlib import Path

import pandas as pd
import pytest

from app.preparacion import FUENTES_POR_DEFECTO, preparar

FUENTES = Path(os.environ.get("EMI_FUENTES", FUENTES_POR_DEFECTO))


def _estado_fuentes():
    return {p.name: (p.stat().st_mtime_ns, p.stat().st_size) for p in FUENTES.iterdir()}


@pytest.fixture(scope="session")
def salida(tmp_path_factory):
    if not FUENTES.exists():
        pytest.skip(f"No existe la carpeta de fuentes: {FUENTES}")
    antes = _estado_fuentes()
    destino = tmp_path_factory.mktemp("entrada")
    preparar(FUENTES, destino)
    # las fuentes originales no deben cambiar
    assert _estado_fuentes() == antes
    return destino


def leer(salida, nombre, **kw):
    return pd.read_csv(salida / f"{nombre}.csv", **kw)


def test_conteos_tablas_pequenas(salida):
    esperado = {
        "zonas": 62, "matriz_tiempos": 3844, "factor_trafico": 72,
        "centros_atencion": 10, "bases": 8, "moviles": 26, "escenarios": 14,
        "solicitudes": 58, "eventos": 11, "decision_despachador": 64,
        "estado_inicial_moviles": 364, "kpis": 12,
        "linea_base_por_clasificacion": 5,
    }
    for nombre, n in esperado.items():
        assert len(leer(salida, nombre)) == n, nombre


def test_factor_trafico_24_por_tipo_dia(salida):
    f = leer(salida, "factor_trafico")
    assert (f.groupby("tipo_dia").size() == 24).all()
    assert f["tipo_dia"].nunique() == 3
    assert sorted(f["hora"].unique()) == list(range(24))


def test_moviles(salida):
    m = leer(salida, "moviles")
    activos = m[m["activo"]]
    assert len(activos) == 24
    assert activos["tipo_movil"].value_counts().to_dict() == {"TAM": 4, "TAB": 8, "VMD": 12}
    assert sorted(m[~m["activo"]]["id_movil"]) == ["MOV-012", "MOV-024"]


def test_servicios_y_participaciones(salida):
    srv = leer(salida, "servicios", dtype=str)
    par = leer(salida, "participaciones")
    assert len(srv) == 10402
    assert len(par) == 10197
    n = srv["n_moviles"].astype(int).value_counts()
    assert n[1] == 9479 and n[2] == 359
    assert srv["estado_cierre"].value_counts().to_dict() == {
        "ATENDIDO_EN_SITIO": 7962, "TRASLADADO": 1641,
        "RESUELTO_TELEFONICAMENTE": 562, "CANCELADO_POR_USUARIO": 186,
        "NO_UBICADO": 51,
    }


def test_codigos_como_texto(salida):
    srv = leer(salida, "servicios", dtype=str)
    assert set(srv["clasificacion_final"]) == {"01", "02", "07", "03", "06"}
    cla = leer(salida, "clasificaciones", dtype=str)
    assert set(cla["codigo"]) <= {"01", "02", "07", "03", "06"}
    # al leer sin forzar tipos, el texto del CSV conserva el cero inicial
    crudo = (salida / "servicios.csv").read_text(encoding="utf-8")
    assert ",01," in crudo or ",02," in crudo


def test_valores_puntuales(salida):
    mt = leer(salida, "matriz_tiempos").set_index(["zona_origen", "zona_destino"])
    a = mt.loc[("Z-MED-07-01", "Z-MED-06-02")]
    assert a["tiempo_valle_min"] == 15.3 and a["distancia_km"] == 5.34
    assert mt.loc[("Z-MED-11-02", "Z-MED-11-03")]["tiempo_valle_min"] == 10
    f = leer(salida, "factor_trafico").set_index(["tipo_dia", "hora"])["factor"]
    assert f[("SABADO", 21)] == 1.1
    assert f[("LUNES_A_VIERNES", 18)] == 1.6


def test_min_para_liberarse_vacio_si_fuera_de_servicio(salida):
    e = leer(salida, "estado_inicial_moviles")
    fila = e[(e["id_escenario"] == "ESC-01") & (e["id_movil"] == "MOV-012")].iloc[0]
    assert pd.isna(fila["min_para_liberarse"])


def test_sin_ruido_de_flotante(salida):
    z = leer(salida, "zonas", dtype=str)
    for col in ("lat_centroide", "lon_centroide"):
        decimales = z[col].str.split(".").str[1].str.len()
        assert decimales.max() <= 6


def test_canal_nulo_queda_vacio(salida):
    srv = leer(salida, "servicios")
    assert srv["canal"].isna().any()
    assert not (srv["canal"] == "0").any()


def test_llegadas_atipicas(salida):
    srv = leer(salida, "servicios")
    pct = srv["llegada_atipica"].mean() * 100
    assert 1 <= pct <= 3
    par = leer(salida, "participaciones")
    for col in ("viaje_observado_min", "viaje_esperado_min", "exceso_min"):
        assert col in par.columns
    # sin filas borradas ni valores inventados: sin llegada, exceso vacío
    sin_llegada = par[par["fecha_hora_llegada"].isna()]
    assert sin_llegada["exceso_min"].isna().all()
    assert not sin_llegada["llegada_atipica"].any()
