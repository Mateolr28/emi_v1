"""F7: conjuntos de datos, entrenamiento temporal, modelos y su integración (demo ficticia)."""
import csv
import json
import logging
import shutil
from datetime import datetime

import joblib
import pandas as pd
import pytest
import sklearn
from sklearn.dummy import DummyRegressor

from app import api, casos, conjuntos_ia, entrenamiento, modelos, reglas, registro, turno
from app.catalogo import RUTA_ENTRADA, InfoMovil
from app.motor import Asignacion, Descarte, EstadoMovil, evaluar_movil, recomendar
from tests.test_motor import INSTANTE, hacer_catalogo, libre, sol
from tests.test_turno import ID, avanzar, cuerpo_decision, decidir, estado, inyectar, ll, \
    primera_alternativa


# ------------------------------------------------------------------- fixtures

@pytest.fixture(scope="module")
def entrada_ia(tmp_path_factory):
    """Conjuntos generados en una carpeta temporal desde los CSV de F1 (+ participaciones, que
    usa la referencia de la línea de tiempo)."""
    base = tmp_path_factory.mktemp("entrada_ia")
    conjuntos_ia.generar(RUTA_ENTRADA, base)
    shutil.copy(RUTA_ENTRADA / "participaciones.csv", base / "participaciones.csv")
    return base


@pytest.fixture(scope="module")
def entrenado(entrada_ia, tmp_path_factory):
    """Entrenamiento pequeño (pocos árboles) en una carpeta temporal."""
    salida = tmp_path_factory.mktemp("modelos")
    metricas = entrenamiento.entrenar(entrada=entrada_ia, salida=salida, n_arboles=5)
    return salida, metricas


@pytest.fixture
def almacen_turnos(monkeypatch):
    nuevo = turno.AlmacenTurnos()
    monkeypatch.setattr(api, "_turnos", nuevo)
    return nuevo


RANGO = {"cociente_min": 0.01, "cociente_max": 100.0, "valle_max": 1000.0, "factor_min": 0.0,
         "factor_max": 100.0}


def escribir_modelos(carpeta, cociente=0.5, minutos=10.0, viaje_activo=True, duracion_activo=True,
                     version=None, segmentos=modelos.CODIGOS, rango=None):
    """Modelos de juguete (constantes) con el formato real, para probar la integración."""
    carpeta.mkdir(parents=True, exist_ok=True)
    cat_v = {k: list(v) for k, v in modelos.CATEGORICAS_VIAJE.items()}
    cat_d = {k: list(v) for k, v in modelos.CATEGORICAS_DURACION_FIJAS.items()}
    cat_d.update({"motivo_consulta": ["Dolor abdominal en adulto"], "discriminador": ["x"],
                  "municipio": ["Medellín"]})
    archivos = {}
    for nombre, cte, num, cat in (("viaje", cociente, modelos.NUMERICAS_VIAJE, cat_v),
                                  ("duracion", minutos, modelos.NUMERICAS_DURACION, cat_d)):
        registro_ = {c: 0 for c in num} | {c: vals[0] for c, vals in cat.items()}
        x = [modelos.codificar(registro_, num, cat)]
        modelo = DummyRegressor(strategy="constant", constant=cte).fit(x, [cte])
        art = {"modelo": modelo, "numericas": list(num), "categoricas": cat}
        if nombre == "viaje":
            art |= {"rango": rango or RANGO, "segmentos_activos": list(segmentos)}
        ruta = carpeta / modelos.ARCHIVOS[nombre]
        joblib.dump(art, ruta)
        archivos[nombre] = {"archivo": ruta.name, "sha256": modelos.huella(ruta),
                            "n_variables": len(x[0])}
    meta = {"version_esquema": modelos.VERSION_ESQUEMA,
            "version_sklearn": version or sklearn.__version__, "semilla": 1,
            "entrenado_en": "2026-05-02T10:00:00", "corte": "2026-04-23", "archivos": archivos,
            "viaje": {"activo": viaje_activo, "mae_modelo": 2.0, "mae_referencia": 3.0,
                      "mejora": 1.0, "n_entrenamiento": 10, "n_validacion": 5,
                      "corte": "2026-04-23", "segmentos_activos": list(segmentos)},
            "duracion": {"activo": duracion_activo, "mae_modelo": 12.0, "mae_referencia": 13.0,
                         "mejora": 1.0, "n_entrenamiento": 10, "n_validacion": 5,
                         "corte": "2026-04-23"}}
    (carpeta / modelos.ARCHIVO_METRICAS).write_text(json.dumps(meta), encoding="utf-8")
    modelos.reiniciar()


class Contador:
    """Envuelve un modelo cargado para contar las llamadas a predict (y las filas) o fallar."""

    def __init__(self, modelo, falla=False):
        self.modelo, self.falla, self.llamadas = modelo, falla, []
        self.n_features_in_ = modelo.n_features_in_

    def predict(self, filas):
        self.llamadas.append(len(filas))
        if self.falla:
            raise RuntimeError("fallo simulado")
        return self.modelo.predict(filas)


def envolver(nombre, falla=False):
    est = modelos.cargar_modelos()[nombre]
    contador = Contador(est.artefacto["modelo"], falla)
    est.artefacto["modelo"] = contador
    return contador


def usar(monkeypatch, carpeta, modo):
    monkeypatch.setenv("EMI_MODELOS", str(carpeta))
    monkeypatch.setenv("EMI_ESTIMADOR_VIAJE", modo)
    modelos.reiniciar()


# ------------------------------------------------------------------ conjuntos

def _filas(nombre):
    with open(RUTA_ENTRADA / f"{nombre}.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_conteos_de_los_conjuntos(entrada_ia):
    par = _filas("participaciones")
    viajes = [r for r in par if r["estado"] == "COMPLETADO" and r["fecha_hora_salida"]
              and r["fecha_hora_llegada"] and r["llegada_atipica"] == "False"
              and r["viaje_observado_min"] and float(r["viaje_observado_min"]) > 0]
    duraciones = [r for r in par if r["estado"] == "COMPLETADO" and r["fecha_hora_llegada"]
                  and r["fecha_hora_liberacion"] and r["llegada_atipica"] == "False"
                  and datetime.fromisoformat(r["fecha_hora_liberacion"])
                  >= datetime.fromisoformat(r["fecha_hora_llegada"])]
    tipos = {"codigo_vigente_asignacion": str}
    v = pd.read_csv(entrada_ia / "entrenamiento_viajes.csv", dtype=tipos)
    s = pd.read_csv(entrada_ia / "entrenamiento_servicios.csv", dtype=tipos)
    d = pd.read_csv(entrada_ia / "demanda_historica.csv", dtype={"clasificacion_inicial": str})
    assert len(v) == len(viajes) and len(s) == len(duraciones)
    assert len(d) == len(_filas("servicios"))
    assert (v["viaje_observado_min"] > 0).all() and (s["duracion_operativa_min"] >= 0).all()
    assert set(v["codigo_vigente_asignacion"]) <= {"01", "02", "03", "06", "07"}   # texto
    excluidas = {(r["id_servicio"], r["orden"]) for r in par
                 if r["llegada_atipica"] == "True" or r["estado"] != "COMPLETADO"}
    for df in (v, s):
        assert not ({(a, str(b)) for a, b in zip(df["id_servicio"], df["orden"])} & excluidas)
    esperadas = {"fecha_hora", "hora", "tipo_dia", "clasificacion_inicial", "id_zona", "comuna",
                 "municipio", "motivo_consulta", "resuelto_telefonicamente"}
    assert set(d.columns) == esperadas
    tel = sum(1 for r in _filas("servicios") if r["estado_cierre"] == "RESUELTO_TELEFONICAMENTE")
    assert int(d["resuelto_telefonicamente"].sum()) == tel


def test_los_conjuntos_del_proyecto_coinciden_con_los_generados(entrada_ia):
    """Los CSV de datos/entrada son los que produce la preparación."""
    for nombre in ("entrenamiento_viajes", "entrenamiento_servicios", "demanda_historica"):
        ruta = RUTA_ENTRADA / f"{nombre}.csv"
        assert ruta.exists(), f"falta {ruta.name}: ejecute app.preparacion"
        assert ruta.read_bytes() == (entrada_ia / f"{nombre}.csv").read_bytes()


def test_sin_columnas_prohibidas_como_variables(entrada_ia):
    prohibidas = conjuntos_ia.PROHIBIDAS_COMO_VARIABLE
    for nombre in ("entrenamiento_viajes", "entrenamiento_servicios", "demanda_historica"):
        columnas = set(pd.read_csv(entrada_ia / f"{nombre}.csv", nrows=0).columns)
        assert not (columnas & prohibidas), nombre
    viajes = set(pd.read_csv(entrada_ia / "entrenamiento_viajes.csv", nrows=0).columns)
    servicios = set(pd.read_csv(entrada_ia / "entrenamiento_servicios.csv", nrows=0).columns)
    entradas_viaje = set(modelos.NUMERICAS_VIAJE) | set(modelos.CATEGORICAS_VIAJE)
    entradas_dur = (set(modelos.NUMERICAS_DURACION) | set(modelos.CATEGORICAS_DURACION_FIJAS)
                    | set(modelos.CATEGORICAS_DURACION_APRENDIDAS))
    assert entradas_viaje <= viajes and entradas_dur <= servicios
    assert not (entradas_viaje | entradas_dur) & prohibidas
    assert not ({"viaje_observado_min", "duracion_operativa_min"} & (entradas_viaje | entradas_dur))


def test_variables_del_modelo_entrenado_sin_prohibidas(entrenado):
    _, m = entrenado
    for clave in ("viaje", "duracion"):
        columnas = {v.split("=")[0] for v in m[clave]["variables"]}
        assert not (columnas & conjuntos_ia.PROHIBIDAS_COMO_VARIABLE)


def _tabla(ruta, nombre, columnas, filas):
    with open(ruta / f"{nombre}.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columnas)
        w.writeheader()
        w.writerows(filas)


def test_codigo_vigente_en_la_asignacion_no_usa_reclasificacion_posterior(tmp_path):
    srv = [{"id_servicio": "S1", "fecha_hora_solicitud": "2026-03-16T10:00:00",
            "clasificacion_inicial": "07", "id_zona": "Z2", "comuna": "c", "municipio": "m",
            "estado_cierre": "TRASLADADO"}]
    cla = [{"id_servicio": "S1", "secuencia": s, "codigo": c, "motivo_consulta": mot,
            "discriminador": "d", "fecha_hora": f}
           for s, c, mot, f in ((1, "07", "Inicial", "2026-03-16T10:02:00"),
                                (2, "02", "En sitio", "2026-03-16T10:40:00"))]
    base = {"id_servicio": "S1", "zona_origen_movil": "Z1", "id_zona": "Z2", "tipo_movil": "TAB",
            "estado": "COMPLETADO", "llegada_atipica": "False"}
    par = [{**base, "orden": 1, "fecha_hora_asignacion": "2026-03-16T10:05:00",
            "fecha_hora_salida": "2026-03-16T10:06:00", "fecha_hora_llegada": "2026-03-16T10:20:00",
            "fecha_hora_liberacion": "2026-03-16T11:00:00"},
           {**base, "orden": 2, "fecha_hora_asignacion": "2026-03-16T10:45:00",
            "fecha_hora_salida": "2026-03-16T10:46:00", "fecha_hora_llegada": "2026-03-16T11:00:00",
            "fecha_hora_liberacion": "2026-03-16T12:00:00"}]
    _tabla(tmp_path, "servicios", list(srv[0]), srv)
    _tabla(tmp_path, "clasificaciones", list(cla[0]), cla)
    _tabla(tmp_path, "participaciones", list(par[0]), par)
    _tabla(tmp_path, "matriz_tiempos", ["zona_origen", "zona_destino", "tiempo_valle_min",
                                        "distancia_km"],
           [{"zona_origen": "Z1", "zona_destino": "Z2", "tiempo_valle_min": 10,
             "distancia_km": 4}])
    _tabla(tmp_path, "factor_trafico", ["tipo_dia", "hora", "factor"],
           [{"tipo_dia": "LUNES_A_VIERNES", "hora": h, "factor": 1.5} for h in range(24)])
    r = conjuntos_ia.generar(tmp_path, tmp_path / "salida")
    for nombre in ("entrenamiento_viajes", "entrenamiento_servicios"):
        df = r[nombre].sort_values("orden")
        assert list(df["codigo_vigente_asignacion"]) == ["07", "02"]   # el 02 llega DESPUÉS
    servicios = r["entrenamiento_servicios"].sort_values("orden")
    assert list(servicios["motivo_consulta"]) == ["Inicial", "En sitio"]
    v = r["entrenamiento_viajes"].sort_values("orden").iloc[0]
    assert v["factor_trafico"] == 1.5 and v["viaje_formula_min"] == 15.0
    assert v["viaje_observado_min"] == 14.0 and v["fecha"] == "2026-03-16"


# ---------------------------------------------------------------- entrenamiento

def test_corte_temporal(entrada_ia):
    df = entrenamiento.cargar_viajes(entrada_ia)
    corte = entrenamiento.fecha_corte_por_defecto(df["fecha"])
    train, val = entrenamiento.dividir(df, corte)
    assert train["fecha"].max() < corte <= val["fecha"].min()
    assert len(train) + len(val) == len(df)
    dias = sorted(set(df["fecha"]))
    assert dias.index(corte) / len(dias) >= 0.8 > (dias.index(corte) - 1) / len(dias)
    with pytest.raises(ValueError):
        entrenamiento.dividir(df, "2020-01-01")


def test_corte_explicito_y_metricas(entrada_ia, tmp_path):
    m = entrenamiento.entrenar("2026-04-10", entrada=entrada_ia, salida=tmp_path, n_arboles=3)
    for clave in ("viaje", "duracion"):
        x = m[clave]
        assert x["corte"] == "2026-04-10" and x["n_entrenamiento"] > 0 and x["n_validacion"] > 0
        assert x["mejora"] == pytest.approx(x["mae_referencia"] - x["mae_modelo"], abs=2e-4)
        assert x["activo"] == (round(x["mae_referencia"] - x["mae_modelo"], 4) > 0)
    assert set(m["viaje"]["por_tipo_movil"]) == {"TAM", "TAB", "VMD"}
    assert "01" in m["duracion"]["por_codigo"]
    assert m["version_sklearn"] == sklearn.__version__ and m["semilla"] == 2026
    guardado = json.loads((tmp_path / "metricas.json").read_text(encoding="utf-8"))
    assert guardado["corte"] == "2026-04-10" and "activo" in guardado["viaje"]
    assert (tmp_path / "viaje.joblib").exists() and (tmp_path / "duracion.joblib").exists()


def test_entrenamiento_determinista(entrada_ia, tmp_path):
    """Mismas métricas, mismas predicciones y mismo sha256 de los joblib (M11)."""
    def entrenar(sub):
        m = entrenamiento.entrenar(entrada=entrada_ia, salida=tmp_path / sub, n_arboles=4)
        for k in ("entrenado_en", "segundos_entrenamiento"):
            m.pop(k)
        return m
    a, b = entrenar("a"), entrenar("b")
    assert a == b
    assert a["archivos"]["viaje"]["sha256"] == b["archivos"]["viaje"]["sha256"]
    df = entrenamiento.cargar_viajes(entrada_ia).head(200)
    art = [joblib.load(tmp_path / s_ / "viaje.joblib") for s_ in ("a", "b")]
    x = [entrenamiento._matriz(df, x_["numericas"], x_["categoricas"]) for x_ in art]
    assert (art[0]["modelo"].predict(x[0]) == art[1]["modelo"].predict(x[1])).all()


def test_entrenamiento_hibrido_segmentos_y_referencias(entrenado, entrada_ia):
    """I2: segmentos elegidos con la validación interna (antes del corte); métricas del híbrido,
    del modelo puro, de la fórmula y de la referencia fuerte; por código y por tipo."""
    carpeta, m = entrenado
    v = m["viaje"]
    ev = v["seleccion_segmentos"]
    assert ev["corte_interno"] < m["corte"]                       # no toca la validación final
    assert ev["n_entrenamiento_interno"] + ev["n_validacion_interno"] == v["n_entrenamiento"]
    assert set(ev["grupos"]) == {"urgente", "no_urgente"}
    assert ev["grupos"]["urgente"]["codigos"] == ["01", "02"]
    assert ev["grupos"]["no_urgente"]["codigos"] == ["07", "03", "06"]
    esperados = [c for g, x in ev["grupos"].items() if x["activo"]
                 for c in modelos.GRUPOS_CODIGO[g]]
    assert sorted(v["segmentos_activos"]) == sorted(esperados)
    assert v["mae_modelo"] == v["mae_hibrido"]                    # lo que se usa
    assert v["mejora"] == pytest.approx(v["mae_formula"] - v["mae_hibrido"], abs=2e-4)
    assert v["activo"] == (round(v["mae_formula"] - v["mae_hibrido"], 4) > 0)
    assert v["mae_modelo_puro"] is not None and v["mae_referencia_fuerte"] is not None
    for c, g in v["por_codigo"].items():
        assert {"n", "mae_modelo", "mae_hibrido", "mae_formula", "mae_mediana_cociente",
                "usa_ia"} <= set(g)
        assert g["usa_ia"] == (c in v["segmentos_activos"])
        if not g["usa_ia"]:                      # fuera de los segmentos activos: la fórmula
            assert g["mae_hibrido"] == g["mae_formula"]
    assert {"mae_hibrido", "mae_mediana_cociente"} <= set(v["por_tipo_movil"]["TAB"])
    # la referencia fuerte es la mediana del cociente por código calculada en train
    viajes = entrenamiento.cargar_viajes(entrada_ia)
    train, _ = entrenamiento.dividir(viajes, m["corte"])
    cociente = train["viaje_observado_min"] / (train["tiempo_valle_min"] * train["factor_trafico"])
    med02 = float(cociente[train["codigo_vigente_asignacion"] == "02"].median())
    assert v["mediana_cociente_por_codigo"]["02"] == pytest.approx(med02, abs=1e-4)
    # artefacto: rango de entrenamiento y segmentos; huellas, versión y nº de variables
    art = joblib.load(carpeta / "viaje.joblib")
    assert art["segmentos_activos"] == v["segmentos_activos"]
    assert art["rango"]["valle_max"] == float(train["tiempo_valle_min"].max())
    assert art["rango"]["cociente_min"] < art["rango"]["cociente_max"]
    for nombre in ("viaje", "duracion"):
        a = m["archivos"][nombre]
        assert a["sha256"] == modelos.huella(carpeta / a["archivo"])
        assert a["n_variables"] == len(m[nombre]["variables"])
    assert m["version_sklearn"] == sklearn.__version__


def test_busqueda_de_hiperparametros_temporal_interna(entrada_ia):
    df = entrenamiento.cargar_viajes(entrada_ia)
    corte = entrenamiento.fecha_corte_por_defecto(df["fecha"])
    rejilla = {"hoja_min": (10, 40), "max_features": (1.0,)}
    r = entrenamiento.buscar_hiperparametros("viaje", df, corte, semilla=7, n_arboles=3,
                                             rejilla=rejilla)
    assert len(r) == 2 and r == sorted(r, key=lambda x: x["mae_interno"])
    assert all(x["semilla"] == 7 and x["corte_interno"] < corte for x in r)
    assert r == entrenamiento.buscar_hiperparametros("viaje", df, corte, semilla=7, n_arboles=3,
                                                     rejilla=rejilla)
    sv = entrenamiento.cargar_servicios(entrada_ia)
    d = entrenamiento.buscar_hiperparametros("duracion", sv, corte, n_arboles=3,
                                             rejilla={"hoja_min": (30,), "max_features": (0.33,)})
    assert len(d) == 1 and d[0]["mae_interno"] > 0


def test_escritura_atomica_sin_temporales_y_con_huellas(entrada_ia, tmp_path, monkeypatch):
    m = entrenamiento.entrenar(entrada=entrada_ia, salida=tmp_path, n_arboles=3)
    assert not list(tmp_path.glob("*.tmp"))
    antes = {f.name: f.read_bytes() for f in tmp_path.iterdir()}
    # un fallo a mitad de un nuevo entrenamiento deja el juego anterior intacto (y sin .tmp)
    original = joblib.dump
    llamadas = []

    def falla_en_la_segunda(obj, ruta, *a, **k):
        llamadas.append(ruta)
        if len(llamadas) == 2:
            raise OSError("disco lleno")
        return original(obj, ruta, *a, **k)

    monkeypatch.setattr(entrenamiento.joblib, "dump", falla_en_la_segunda)
    with pytest.raises(OSError):
        entrenamiento.entrenar(entrada=entrada_ia, salida=tmp_path, n_arboles=5)
    assert not list(tmp_path.glob("*.tmp"))
    assert (tmp_path / "metricas.json").read_bytes() == antes["metricas.json"]   # al final
    assert (tmp_path / "duracion.joblib").read_bytes() == antes["duracion.joblib"]
    assert m["archivos"]["duracion"]["sha256"] == modelos.huella(tmp_path / "duracion.joblib")



@pytest.mark.lenta
def test_entrenamiento_completo_lento(entrada_ia, tmp_path):
    """Entrenamiento completo (200 árboles, ~45 s; por defecto son 40): el híbrido del viaje mejora
    a la fórmula, usa IA al menos en los códigos urgentes y la duración se evalúa igual."""
    m = entrenamiento.entrenar(entrada=entrada_ia, salida=tmp_path, n_arboles=200)
    v = m["viaje"]
    assert v["activo"] and v["mae_hibrido"] < v["mae_formula"]
    assert {"01", "02"} <= set(v["segmentos_activos"])
    assert v["mae_hibrido"] <= v["mae_modelo_puro"] + 0.05


# ----------------------------------------------------------------------- carga

def test_sin_entrenar_inactivo_con_motivo():
    est = modelos.estado_modelos()
    assert est["viaje"]["activo"] is False and "sin entrenar" in est["viaje"]["motivo"]
    assert est["viaje_en_uso"] == "formula" and est["duracion_en_uso"] == "mediana"


def test_modelo_entrenado_activo_segun_mejora(entrenado, monkeypatch):
    carpeta, m = entrenado
    usar(monkeypatch, carpeta, "auto")
    est = modelos.cargar_modelos()
    for clave in ("viaje", "duracion"):
        assert est[clave].activo == m[clave]["activo"]
        assert (est[clave].motivo is None) == m[clave]["activo"]


def test_version_distinta_de_sklearn_inactivo(tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", version="0.0.1")
    usar(monkeypatch, tmp_path / "m", "auto")
    est = modelos.estado_modelos()
    assert not est["viaje"]["activo"] and "versión de scikit-learn distinta" in est["viaje"]["motivo"]
    assert est["viaje"]["mae_modelo"] == 2.0 and est["viaje_en_uso"] == "formula"


def test_archivo_corrupto_o_ausente_inactivo(tmp_path, monkeypatch):
    carpeta = tmp_path / "m"
    escribir_modelos(carpeta)
    (carpeta / "viaje.joblib").write_bytes(b"no es un joblib")
    (carpeta / "duracion.joblib").unlink()
    usar(monkeypatch, carpeta, "auto")
    est = modelos.estado_modelos()
    assert not est["viaje"]["activo"] and "huella sha256" in est["viaje"]["motivo"]
    assert not est["duracion"]["activo"] and "falta el archivo" in est["duracion"]["motivo"]
    # contenido corrupto con la huella al día: se detecta al deserializar
    meta = json.loads((carpeta / "metricas.json").read_text(encoding="utf-8"))
    meta["archivos"]["viaje"]["sha256"] = modelos.huella(carpeta / "viaje.joblib")
    (carpeta / "metricas.json").write_text(json.dumps(meta), encoding="utf-8")
    modelos.reiniciar()
    assert "corrupto" in modelos.estado_modelos()["viaje"]["motivo"]
    (carpeta / "metricas.json").write_text("{no es json", encoding="utf-8")
    modelos.reiniciar()
    assert "ilegible" in modelos.estado_modelos()["viaje"]["motivo"]


def test_modelo_que_no_mejora_auto_usa_formula_y_modelo_lo_fuerza(tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", viaje_activo=False)
    usar(monkeypatch, tmp_path / "m", "auto")
    est = modelos.estado_modelos()
    assert not est["viaje"]["activo"] and "no mejora" in est["viaje"]["motivo"]
    assert est["viaje_en_uso"] == "formula" and est["viaje_forzado"] is False
    usar(monkeypatch, tmp_path / "m", "modelo")     # M2: «modelo» lo fuerza, rotulado
    est = modelos.estado_modelos()
    assert est["viaje_en_uso"] == "modelo" and est["viaje_forzado"] is True
    cat = hacer_catalogo({"A": 10.0}, tipos={"A": "TAB"})
    a = recomendar(sol("07"), [libre("A")], INSTANTE, cat).alternativas[0].asignaciones[0]
    assert a.estimador_viaje == "modelo" and "forzado" in a.estimador_viaje_motivo


def test_api_modelos_no_se_rompe_con_modelos_danados(cliente, tmp_path, monkeypatch):
    carpeta = tmp_path / "m"
    escribir_modelos(carpeta)
    (carpeta / "viaje.joblib").write_bytes(b"basura")
    usar(monkeypatch, carpeta, "auto")
    r = cliente.get("/api/modelos")
    assert r.status_code == 200
    j = r.json()
    assert j["viaje"]["activo"] is False and j["viaje"]["motivo"]
    assert j["duracion"]["activo"] is True and j["viaje_en_uso"] == "formula"
    assert "datos ficticios" in j["rotulo"] and "no son resultados productivos" in j["rotulo"]
    assert cliente.get("/api/casos/ESC-01-S01").status_code == 200   # sigue recomendando


def test_api_modelos_con_modelo_activo(cliente, tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m")
    usar(monkeypatch, tmp_path / "m", "auto")
    j = cliente.get("/api/modelos").json()
    assert j["modo_viaje"] == "auto" and j["viaje_en_uso"] == "modelo"
    assert j["viaje_segmentos_ia"] == list(modelos.CODIGOS) and j["viaje_segmentos_formula"] == []
    assert "nunca sus umbrales, la elegibilidad ni los roles" in j["efectos"]
    assert j["viaje"]["id_modelo"] == "2026-05-02T10:00:00+" + j["viaje"]["sha256"][:8]
    assert j["viaje"]["corte"] == "2026-04-23" and j["viaje"]["n_entrenamiento"] == 10
    assert j["viaje"]["mejora"] == 1.0 and j["duracion_en_uso"] == "modelo"
    assert cliente.post("/api/modelos").status_code == 405     # sin entrenamiento por la API


# ------------------------------------------------------------- viaje en el motor

FLOTA = {"A": 10.0, "B": 14.0, "C": 8.0, "D": 12.0}
TIPOS = {"A": "TAB", "B": "TAM", "C": "VMD", "D": "TAB"}


def _estados():
    return [libre("A"), libre("B"), libre("C"), EstadoMovil("D", "EN_ATENCION", "Z-D", 5.0)]


def test_formula_reproduce_f2_aunque_haya_modelos(tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m")
    cat = hacer_catalogo(FLOTA, tipos=TIPOS)
    usar(monkeypatch, tmp_path / "m", "formula")
    rec = recomendar(sol("07"), _estados(), INSTANTE, cat)
    visto = 0
    for alt in rec.alternativas:
        for a in alt.asignaciones:
            visto += 1
            assert a.estimador_viaje == "formula"
            assert a.viaje_min == FLOTA[a.id_movil] and a.viaje_formula_min == a.viaje_min
            assert "modelo IA" not in alt.explicacion
    assert visto


def test_modelo_cambia_el_viaje_pero_no_elegibilidad_ni_roles(tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", cociente=0.5)
    cat = hacer_catalogo(FLOTA, tipos=TIPOS)
    cat.moviles["Z"] = InfoMovil("Z", "TAB", 0.0, 60.0, True)
    cat.moviles["Y"] = InfoMovil("Y", "TAB", 0.0, 60.0, False)       # inactiva
    flota = _estados() + [EstadoMovil("Z", "FUERA_SERVICIO", "Z-Z", None),
                          EstadoMovil("Y", "DISPONIBLE", "Z-A", 0.0)]

    def evaluar(modo):
        usar(monkeypatch, tmp_path / "m", modo)
        return {e.id_movil: evaluar_movil(e, sol("02"), "02", False, INSTANTE, 0.0, cat)
                for e in flota}

    f, m = evaluar("formula"), evaluar("modelo")
    assert f.keys() == m.keys()
    asignadas = 0
    for k in f:
        assert type(f[k]) is type(m[k])
        if isinstance(f[k], Descarte):
            assert f[k] == m[k]
            continue
        asignadas += 1
        assert (f[k].rol, f[k].preferencia, f[k].estado, f[k].espera_min) == \
            (m[k].rol, m[k].preferencia, m[k].estado, m[k].espera_min)
        assert m[k].estimador_viaje == "modelo" and f[k].estimador_viaje == "formula"
        assert m[k].viaje_formula_min == pytest.approx(f[k].viaje_min)
        assert m[k].viaje_min == pytest.approx(0.5 * f[k].viaje_min)
        assert m[k].distancia_km == f[k].distancia_km
        assert m[k].costo == pytest.approx(m[k].viaje_min / 60 * 60.0)   # el costo usa el viaje usado
        assert m[k].llegada_min == pytest.approx(m[k].espera_min + m[k].viaje_min)
    assert asignadas >= 3 and any(isinstance(v, Descarte) for v in f.values())


def test_reglas_y_explicacion_usan_el_viaje_del_modelo(tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", cociente=0.5)
    cat = hacer_catalogo({"A": 30.0}, tipos={"A": "TAB"})
    usar(monkeypatch, tmp_path / "m", "formula")
    f = recomendar(sol("02"), [libre("A")], INSTANTE, cat)
    usar(monkeypatch, tmp_path / "m", "modelo")
    m = recomendar(sol("02"), [libre("A")], INSTANTE, cat)
    assert not f.alternativas[0].cumple          # 30 min > objetivo de 02
    assert m.alternativas[0].cumple              # 15 min con el modelo: cumplimiento por el usado
    alt = m.alternativas[0]
    assert alt.llegada_primera_min == pytest.approx(15.0)
    assert "viaje estimado por el modelo IA 15,0 min (fórmula: 30,0 min)" in alt.explicacion
    assert isinstance(alt.asignaciones[0], Asignacion)


def test_auto_sin_modelos_entrenados_usa_formula(monkeypatch, tmp_path):
    usar(monkeypatch, tmp_path / "no_existe", "auto")
    cat = hacer_catalogo({"A": 10.0}, tipos={"A": "TAB"})
    a = recomendar(sol("07"), [libre("A")], INSTANTE, cat).alternativas[0].asignaciones[0]
    assert a.estimador_viaje == "formula" and a.viaje_min == 10.0


def test_valor_desconocido_de_la_variable_usa_formula_con_aviso(monkeypatch, tmp_path, caplog):
    """M1: solo `auto` (o sin definir) usa el modelo; un valor desconocido o vacío, la fórmula."""
    escribir_modelos(tmp_path / "m")
    cat = hacer_catalogo({"A": 10.0}, tipos={"A": "TAB"})
    usar(monkeypatch, tmp_path / "m", "auto")
    a = recomendar(sol("07"), [libre("A")], INSTANTE, cat).alternativas[0].asignaciones[0]
    assert a.estimador_viaje == "modelo"
    monkeypatch.delenv("EMI_ESTIMADOR_VIAJE")          # sin definir = auto
    assert recomendar(sol("07"), [libre("A")], INSTANTE, cat).alternativas[0] \
        .asignaciones[0].estimador_viaje == "modelo"
    modelos._avisados.clear()
    for modo in ("", "raro"):
        usar(monkeypatch, tmp_path / "m", modo)
        with caplog.at_level(logging.WARNING, logger="app.modelos"):
            a = recomendar(sol("07"), [libre("A")], INSTANTE, cat).alternativas[0] \
                .asignaciones[0]
        assert a.estimador_viaje == "formula" and a.viaje_min == 10.0
        assert f"EMI_ESTIMADOR_VIAJE={modo!r} desconocido" in caplog.text
        assert modelos.estado_modelos()["modo_viaje"] == "formula"
        assert modelos.estado_modelos()["modo_viaje_valor_invalido"] == modo


def test_catalogo_con_modo_formula_fijo_ignora_la_variable(monkeypatch, tmp_path):
    escribir_modelos(tmp_path / "m")
    usar(monkeypatch, tmp_path / "m", "modelo")
    cat = hacer_catalogo({"A": 10.0}, tipos={"A": "TAB"})
    cat.modo_viaje = "formula"        # lo que usa el banco F3
    a = recomendar(sol("07"), [libre("A")], INSTANTE, cat).alternativas[0].asignaciones[0]
    assert a.estimador_viaje == "formula"


def test_banco_usa_siempre_formula(tmp_path, monkeypatch):
    from app import banco
    escribir_modelos(tmp_path / "m")
    usar(monkeypatch, tmp_path / "m", "modelo")
    r_modelo = banco.ejecutar_banco("referencia", ["ESC-02"])
    usar(monkeypatch, tmp_path / "m", "formula")
    r_formula = banco.ejecutar_banco("referencia", ["ESC-02"])
    assert r_modelo.puntos == r_formula.puntos
    assert "fórmula" in banco.ROTULO_VIAJE


def test_api_y_registro_exponen_el_estimador(cliente, tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", cociente=0.5)
    usar(monkeypatch, tmp_path / "m", "modelo")
    casos.abrir_caso.cache_clear()
    try:
        caso = cliente.get("/api/casos/ESC-01-S01").json()
        alt = caso["recomendacion"]["alternativas"][0]["moviles"][0]
        assert alt["estimador_viaje"] == "modelo"
        assert alt["viaje_min"] == pytest.approx(0.5 * alt["viaje_formula_min"], abs=1e-6)
        r = cliente.post("/api/decisiones", json={
            "id_decision": "dia-1", "id_sesion": "s1", "id_solicitud": "ESC-01-S01", "orden": 1,
            "modalidad": "ASISTIDA", "segundos_decision": 5,
            "moviles": [{"id_movil": alt["id_movil"], "rol": alt["rol"]}], "motivo": "prueba"})
        assert r.status_code == 201, r.text
        fila = cliente.get("/api/decisiones").json()[0]
        det = fila["detalle"][0]
        assert det["estimador_viaje"] == "modelo" and det["viaje_min"] == alt["viaje_min"]
    finally:
        casos.abrir_caso.cache_clear()


# ------------------------------------------------------------------- duración

def test_estimador_duracion_modelo_y_mediana(tmp_path, monkeypatch):
    assert isinstance(turno.estimador_por_defecto(), turno.EstimadorMediana)
    assert turno.EstimadorMediana.rotulo == (
        "mediana histórica (supuesto; el modelo IA no mejoró la referencia)")
    escribir_modelos(tmp_path / "m", minutos=10.0)
    usar(monkeypatch, tmp_path / "m", "auto")
    est = turno.estimador_por_defecto()
    assert isinstance(est, modelos.EstimadorDuracionModelo)
    assert est.rotulo == "modelo IA (MAE 12,0 vs mediana 13,0 min)"
    s = sol("07", motivo_consulta="Dolor abdominal en adulto", discriminador="x")
    minutos, origen = est.duracion("TAB", "07", s, datetime(2026, 3, 17, 10, 0), "Medellín")
    assert minutos == 10.0 and "modelo IA" in origen


def test_turno_usa_modelo_de_duracion_si_esta_activo(cliente, almacen_turnos, tmp_path,
                                                     monkeypatch):
    escribir_modelos(tmp_path / "m", minutos=7.0)
    usar(monkeypatch, tmp_path / "m", "formula")
    t = inyectar(almacen_turnos, "ESC-02", [ll("T001", 1)])
    assert isinstance(t.estimador, modelos.EstimadorDuracionModelo)
    assert any(r.startswith("Duración operativa: modelo IA (MAE 12,0 vs mediana 13,0")
               for r in estado(cliente)["rotulos"])
    avanzar(cliente, 5)
    caso = cliente.get(f"/api/turnos/{ID}/llamadas/T001").json()
    (id_movil, rol), = primera_alternativa(caso)
    r = decidir(cliente, cuerpo_decision("d1", "T001", [(id_movil, rol)],
                                         version_vista=caso["version"]))
    assert r.status_code == 201, r.text
    mov = t._moviles[id_movil]
    atencion = next(x for x in mov.tramos
                    if x.estado == "EN_ATENCION" and x.id_solicitud == "T001")
    assert atencion.fin - atencion.inicio == pytest.approx(7.0)   # duración del modelo


def test_turno_sin_modelo_usa_mediana(cliente, almacen_turnos):
    t = inyectar(almacen_turnos, "ESC-02", [ll("T001", 1)])
    assert isinstance(t.estimador, turno.EstimadorMediana)
    assert any(r == "Duración operativa: mediana histórica (supuesto; el modelo IA no mejoró "
               "la referencia)" for r in estado(cliente)["rotulos"])


# ----------------------------------------------------- artefactos verificables (I5)

def test_huella_alterada_no_se_deserializa(tmp_path, monkeypatch):
    carpeta = tmp_path / "m"
    escribir_modelos(carpeta)
    with open(carpeta / "viaje.joblib", "ab") as f:
        f.write(b"\0")                        # alterado después de entrenar
    usar(monkeypatch, carpeta, "auto")

    def no_debe_cargarse(*_a, **_k):
        raise AssertionError("joblib.load antes de verificar la huella")
    monkeypatch.setattr(joblib, "load", no_debe_cargarse)
    est = modelos.estado_modelos()
    assert not est["viaje"]["activo"] and "huella sha256" in est["viaje"]["motivo"]
    assert est["viaje_en_uso"] == "formula"


def test_metricas_sin_huella_o_con_esquema_distinto_inactivo(tmp_path, monkeypatch):
    carpeta = tmp_path / "m"
    escribir_modelos(carpeta)
    ruta = carpeta / "metricas.json"
    meta = json.loads(ruta.read_text(encoding="utf-8"))
    sin = {**meta, "archivos": {}}
    ruta.write_text(json.dumps(sin), encoding="utf-8")
    usar(monkeypatch, carpeta, "auto")
    assert "no guarda la huella" in modelos.estado_modelos()["viaje"]["motivo"]
    ruta.write_text(json.dumps({**meta, "version_esquema": 1}), encoding="utf-8")
    modelos.reiniciar()
    assert "esquema" in modelos.estado_modelos()["viaje"]["motivo"]


def test_artefacto_con_otra_version_o_n_variables_distinto_inactivo(tmp_path, monkeypatch):
    carpeta = tmp_path / "m"
    escribir_modelos(carpeta)
    # nº de variables: el modelo se ajustó con menos columnas que el esquema
    art = joblib.load(carpeta / "viaje.joblib")
    art["modelo"] = DummyRegressor(strategy="constant", constant=1.0).fit([[0.0, 1.0]], [1.0])
    joblib.dump(art, carpeta / "viaje.joblib")
    meta = json.loads((carpeta / "metricas.json").read_text(encoding="utf-8"))
    meta["archivos"]["viaje"]["sha256"] = modelos.huella(carpeta / "viaje.joblib")
    # versión del artefacto distinta de la instalada (con huella válida)
    art2 = joblib.load(carpeta / "duracion.joblib")
    art2["version_sklearn"] = "0.0.1"
    joblib.dump(art2, carpeta / "duracion.joblib")
    meta["archivos"]["duracion"]["sha256"] = modelos.huella(carpeta / "duracion.joblib")
    (carpeta / "metricas.json").write_text(json.dumps(meta), encoding="utf-8")
    usar(monkeypatch, carpeta, "auto")
    est = modelos.estado_modelos()
    assert not est["viaje"]["activo"] and "espera 2 variables" in est["viaje"]["motivo"]
    assert not est["duracion"]["activo"] and "otra versión de scikit-learn" in \
        est["duracion"]["motivo"]


# ------------------------------------------------- activación por segmento (I2) y dominio

def _viaje(modo="auto", valle=10.0, codigo="02", tipo="TAB", factor=1.0, forzar_cat=None):
    cat = hacer_catalogo({"A": valle}, tipos={"A": tipo}, factores=(
        {(td, h): factor for td in modelos.TIPOS_DIA for h in range(24)}))
    cat.modo_viaje = forzar_cat
    return recomendar(sol(codigo), [libre("A")], INSTANTE, cat).alternativas[0].asignaciones[0]


def test_segmentos_inactivos_usan_formula_con_motivo(tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", cociente=0.5, segmentos=("01", "02"))
    usar(monkeypatch, tmp_path / "m", "auto")
    u = _viaje(codigo="02")
    assert u.estimador_viaje == "modelo" and u.viaje_min == pytest.approx(5.0)
    assert u.estimador_viaje_motivo is None
    n = _viaje(codigo="07")
    assert n.estimador_viaje == "formula" and n.viaje_min == 10.0
    assert "no mejora la fórmula en este segmento" in n.estimador_viaje_motivo
    est = modelos.estado_modelos()
    assert est["viaje_segmentos_ia"] == ["01", "02"]
    assert est["viaje_segmentos_formula"] == ["07", "03", "06"]
    usar(monkeypatch, tmp_path / "m", "modelo")                # forzado: todos los códigos
    f = _viaje(codigo="07")
    assert f.estimador_viaje == "modelo" and "forzado" in f.estimador_viaje_motivo


def test_modo_explicito_del_catalogo_manda_sobre_el_entorno(tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", viaje_activo=False)
    usar(monkeypatch, tmp_path / "m", "formula")
    assert _viaje(forzar_cat="modelo").estimador_viaje == "modelo"     # forzado aunque no supere
    assert _viaje(forzar_cat="auto").estimador_viaje == "formula"      # auto: solo si activo
    usar(monkeypatch, tmp_path / "m", "modelo")
    assert _viaje(forzar_cat="formula").estimador_viaje == "formula"
    assert _viaje().estimador_viaje == "modelo"                        # sin modo: manda el entorno


def test_fuera_de_dominio_usa_formula_con_motivo(tmp_path, monkeypatch):
    rango = {**RANGO, "valle_max": 20.0, "factor_min": 0.9, "factor_max": 1.5}
    escribir_modelos(tmp_path / "m", rango=rango)
    usar(monkeypatch, tmp_path / "m", "auto")
    assert _viaje(valle=15.0).estimador_viaje == "modelo"
    grande = _viaje(valle=25.0)
    assert grande.estimador_viaje == "formula" and grande.viaje_min == 25.0
    assert "fuera del rango de entrenamiento" in grande.estimador_viaje_motivo
    ft = _viaje(factor=2.0)
    assert ft.estimador_viaje == "formula" and "factor de tráfico" in ft.estimador_viaje_motivo
    # tipo de móvil, código o tipo de día desconocidos
    salida = datetime(2026, 3, 17, 10, 0)
    for args, texto in (((15.0, 15.0, 1.0, salida, "XYZ", "02"), "tipo de móvil XYZ"),
                        ((15.0, 15.0, 1.0, salida, "TAB", "99"), "código 99"),
                        ((15.0, 15.0, 1.0, datetime(2026, 3, 17, 10, 0), "TAB", "02"), None)):
        minutos, motivo = modelos.estimar_viaje("auto", *args)
        if texto:
            assert minutos is None and texto in motivo
        else:
            assert minutos == pytest.approx(7.5) and motivo is None


def test_cociente_recortado_al_rango_de_entrenamiento(tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", cociente=50.0, rango={**RANGO, "cociente_max": 2.0})
    usar(monkeypatch, tmp_path / "m", "auto")
    assert _viaje(valle=10.0).viaje_min == pytest.approx(20.0)         # 2,0 × fórmula, no 50 ×


# --------------------------------------------------------- lote, interruptor y duración

def test_prediccion_en_lote_una_sola_llamada_por_punto(tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", cociente=0.5)
    usar(monkeypatch, tmp_path / "m", "auto")
    modelos.cargar_modelos()
    c = envolver("viaje")
    cat = hacer_catalogo(FLOTA, tipos=TIPOS)
    rec = recomendar(sol("07"), _estados(), INSTANTE, cat)
    assert c.llamadas == [4]                        # 4 móviles, UNA llamada con 4 filas
    asignadas = {a.id_movil: a for alt in rec.alternativas for a in alt.asignaciones}
    assert asignadas and all(a.estimador_viaje == "modelo" for a in asignadas.values())
    recomendar(sol("07"), _estados(), INSTANTE, cat)
    assert c.llamadas == [4]                        # lo ya predicho viene de la caché


def test_abrir_caso_predice_en_lote(tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", cociente=0.5)
    usar(monkeypatch, tmp_path / "m", "auto")
    modelos.cargar_modelos()
    c = envolver("viaje")
    caso = casos.abrir_caso("ESC-01-S01")
    assert len(c.llamadas) == 1 and 0 < c.llamadas[0] <= len(caso.elegibles)  # filas distintas
    assert all(a.estimador_viaje == "modelo" for a in caso.elegibles)


def test_fallo_de_prediccion_activa_el_interruptor(tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", cociente=0.5)
    usar(monkeypatch, tmp_path / "m", "auto")
    modelos.cargar_modelos()
    c = envolver("viaje", falla=True)
    cat = hacer_catalogo(FLOTA, tipos=TIPOS)
    rec = recomendar(sol("07"), _estados(), INSTANTE, cat)
    # todo el caso usa el mismo estimador: la fórmula
    asignadas = [a for alt in rec.alternativas for a in alt.asignaciones]
    assert asignadas and all(a.estimador_viaje == "formula" for a in asignadas)
    assert all(a.viaje_min == FLOTA[a.id_movil] for a in asignadas)
    est = modelos.estado_modelos()
    assert est["viaje"]["activo"] is False and "fallo de predicción" in est["viaje"]["motivo"]
    assert est["viaje_en_uso"] == "formula" and "reiniciar" in est["viaje"]["motivo"]
    # queda inactivo hasta reiniciar: no vuelve a llamar al modelo (ni siquiera en «modelo»)
    usar_antes = len(c.llamadas)
    modelos.cargar_modelos()["viaje"]      # misma caché
    monkeypatch.setenv("EMI_ESTIMADOR_VIAJE", "modelo")
    a = recomendar(sol("07"), _estados(), INSTANTE, cat).alternativas[0].asignaciones[0]
    assert a.estimador_viaje == "formula" and len(c.llamadas) == usar_antes
    modelos.reiniciar()                    # reiniciar rearma el interruptor
    assert modelos.estado_modelos()["viaje"]["activo"] is True


def test_duracion_cae_a_la_mediana_si_el_modelo_falla(tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", minutos=10.0)
    usar(monkeypatch, tmp_path / "m", "auto")
    est = modelos.EstimadorDuracionModelo()
    envolver("duracion", falla=True)
    s_ = sol("07", motivo_consulta="Dolor abdominal en adulto", discriminador="x")
    minutos, origen = est.duracion("TAB", "07", s_, datetime(2026, 3, 17, 10, 0), "Medellín")
    assert origen == "mediana (fallo del modelo)" and minutos == casos._duraciones().de("TAB", "07")[0]
    assert est.disponible() is False and not modelos.cargar_modelos()["duracion"].activo
    assert modelos.estado_modelos()["duracion_en_uso"] == "mediana"
    # las siguientes consultas siguen con la mediana
    assert est.duracion("TAB", "07", s_, datetime(2026, 3, 17, 10, 0), "Medellín")[1] == \
        "mediana (fallo del modelo)"


def test_duracion_con_n_variables_distinto_queda_inactiva(tmp_path, monkeypatch):
    carpeta = tmp_path / "m"
    escribir_modelos(carpeta)
    art = joblib.load(carpeta / "duracion.joblib")
    art["modelo"] = DummyRegressor(strategy="constant", constant=1.0).fit([[0.0]], [1.0])
    joblib.dump(art, carpeta / "duracion.joblib")
    meta = json.loads((carpeta / "metricas.json").read_text(encoding="utf-8"))
    meta["archivos"]["duracion"]["sha256"] = modelos.huella(carpeta / "duracion.joblib")
    (carpeta / "metricas.json").write_text(json.dumps(meta), encoding="utf-8")
    usar(monkeypatch, carpeta, "auto")
    est = modelos.estado_modelos()
    assert not est["duracion"]["activo"] and "variables" in est["duracion"]["motivo"]
    assert est["duracion_en_uso"] == "mediana"


# --------------------------------------------- el pasado siempre con fórmula (C1) y efectos

def _puntos():
    return sorted(casos._puntos_por_solicitud())


def _abrir_todos():
    salida = {}
    for sid, orden in _puntos():
        try:
            salida[(sid, orden)] = casos.abrir_caso(sid, orden)
        except casos.ErrorEstado:
            salida[(sid, orden)] = None          # solicitud cancelada antes del punto
    return salida


def test_estado_del_caso_no_depende_del_estimador_64_puntos(entrenado, monkeypatch):
    """La flota, el conjunto de elegibles y los descartes son idénticos con fórmula y con modelo
    (forzado, para que el modelo se aplique en todos los códigos); solo cambia el viaje."""
    carpeta, _ = entrenado
    usar(monkeypatch, carpeta, "formula")
    casos.abrir_caso.cache_clear()
    formula = _abrir_todos()
    usar(monkeypatch, carpeta, "modelo")
    casos.abrir_caso.cache_clear()
    modelo = _abrir_todos()
    assert len(formula) == 64 and formula.keys() == modelo.keys()
    cambios = abiertos = 0
    for clave, f in formula.items():
        m = modelo[clave]
        assert (f is None) == (m is None)
        if f is None:
            continue
        abiertos += 1
        assert f.simulador.cat.modo_viaje == "formula" and m.simulador.cat.modo_viaje == "formula"
        assert f.flota_total == m.flota_total, clave
        assert f.flota_motor == m.flota_motor and f.reservadas == m.reservadas, clave
        assert [a.id_movil for a in f.elegibles] == [a.id_movil for a in m.elegibles], clave
        assert f.descartes == m.descartes, clave
        assert (f.minuto, f.instante, f.codigo) == (m.minuto, m.instante, m.codigo)
        assert all(a.estimador_viaje == "formula" for a in f.elegibles)
        for a in m.elegibles:
            assert a.estimador_viaje == "modelo", clave
            assert (a.estado, a.espera_min, a.distancia_km) == next(
                (b.estado, b.espera_min, b.distancia_km) for b in f.elegibles
                if b.id_movil == a.id_movil)
        cambios += any(a.viaje_min != b.viaje_min for a, b in zip(m.elegibles, f.elegibles))
    assert abiertos >= 60 and cambios > 0        # el modelo sí cambió el viaje de algunos puntos


def test_revision_evalua_la_referencia_con_el_estimador_configurado(tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", cociente=0.5)
    usar(monkeypatch, tmp_path / "m", "modelo")
    caso = casos.abrir_caso("ESC-01-S01")
    elegida = caso.recomendacion.alternativas[0].asignaciones[0]
    reg = casos.construir_registro(caso, "d1", "s1", "ASISTIDA", 3.0,
                                   [(elegida.id_movil, elegida.rol)])
    assert reg["detalle_json"][0]["estimador_viaje"] == "modelo"
    assert reg["detalle_json"][0]["modelo_viaje_id"].startswith("2026-05-02T10:00:00+")
    rev = casos.revision(caso, {**reg, "moviles": reg["moviles"], "roles": reg["roles"]})
    ev = [r["evaluacion"] for r in rev["referencia"] if r["evaluacion"]]
    assert ev and all(e["estimador_viaje"] == "modelo" for e in ev)
    assert all(e["viaje_min"] == pytest.approx(0.5 * e["viaje_formula_min"]) for e in ev)


def test_estimador_puede_cambiar_r04_y_costo_pero_no_umbrales_ni_elegibilidad(tmp_path,
                                                                           monkeypatch):
    """I6: con la fórmula la ambulancia llega tarde y hay R04; con el modelo llega a tiempo y ya
    no. Los umbrales, la elegibilidad y los roles son los mismos."""
    escribir_modelos(tmp_path / "m", cociente=0.5)
    cat = hacer_catalogo({"A": 30.0, "C": 10.0}, tipos={"A": "TAB", "C": "VMD"})
    flota = [libre("A"), libre("C")]
    umbrales = (reglas.OBJETIVO_MIN, reglas.VENTAJA_R04_MIN, reglas.BANDA_D02_MIN,
                reglas.COBERTURA_D03_MIN)
    usar(monkeypatch, tmp_path / "m", "formula")
    f = recomendar(sol("02"), flota, INSTANTE, cat)
    usar(monkeypatch, tmp_path / "m", "modelo")
    m = recomendar(sol("02"), flota, INSTANTE, cat)
    assert "R04" in f.alternativas[0].reglas
    assert all("R04" not in alt.reglas for alt in m.alternativas)      # el estimador cambió la regla
    assert m.alternativas[0].costo_total != f.alternativas[0].costo_total      # y el costo
    assert umbrales == (reglas.OBJETIVO_MIN, reglas.VENTAJA_R04_MIN, reglas.BANDA_D02_MIN,
                        reglas.COBERTURA_D03_MIN)
    assert (m.objetivo_min, m.codigo_vigente) == (f.objetivo_min, f.codigo_vigente)
    assert reglas.VENTAJA_R04_MIN == 12.0 and reglas.COBERTURA_D03_MIN == 20.0
    # la VMD sigue siendo solo estabilización y la ambulancia sigue elegible, con sus roles
    assert {d.id_movil for d in m.descartadas} == {"C"} and \
        {d.id_movil for d in f.descartadas} == set()
    ids_m = {a.id_movil for alt in m.alternativas for a in alt.asignaciones}
    assert ids_m == {"A"} and m.alternativas[0].asignaciones[0].rol == reglas.ROL_ATENCION_Y_TRASLADO


def test_advertencia_d03_aclara_que_la_cobertura_usa_la_formula():
    demanda = {"Z-S": "BAJA", "Z-A": "ALTA"}
    cat = hacer_catalogo({"A": 10.0, "B": 14.0}, tipos={"A": "TAM", "B": "TAB"}, demanda=demanda,
                         extra_matriz={("Z-A", "Z-A"): (0.0, 5.0)})
    rec = recomendar(sol("07"), [libre("A")], INSTANTE, cat)
    adv = [a for alt in rec.alternativas for a in alt.advertencias if a.startswith("D03")]
    assert adv and all(a.endswith("(cobertura calculada con la fórmula)") for a in adv)


# ---------------------------------------------------------------- API y exportación

def test_arranque_precalienta_los_modelos_sin_bloquear_si_falla(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    escribir_modelos(tmp_path / "m")
    usar(monkeypatch, tmp_path / "m", "auto")
    llamadas = []
    original = modelos.precalentar
    monkeypatch.setattr(modelos, "precalentar", lambda: (llamadas.append(1), original())[1])
    with TestClient(api.app) as c:
        assert llamadas == [1] and tmp_path.joinpath("m").exists()
        assert c.get("/api/modelos").json()["viaje"]["activo"] is True
    def rota():
        raise RuntimeError("boom")
    monkeypatch.setattr(modelos, "precalentar", rota)
    with TestClient(api.app) as c:                      # no bloquea el arranque
        assert c.get("/api/modelos").status_code == 200


def test_precalentar_no_lanza_con_modelos_danados(tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m")
    (tmp_path / "m" / "viaje.joblib").write_bytes(b"x")
    usar(monkeypatch, tmp_path / "m", "auto")
    estado = modelos.precalentar()
    assert estado == {"viaje": False, "duracion": True}


def test_participaciones_exportan_estimador_y_formula(cliente, tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", cociente=0.5)
    usar(monkeypatch, tmp_path / "m", "modelo")
    alt = cliente.get("/api/casos/ESC-01-S01").json()["recomendacion"]["alternativas"][0]["moviles"][0]
    r = cliente.post("/api/decisiones", json={
        "id_decision": "dia-2", "id_sesion": "s1", "id_solicitud": "ESC-01-S01", "orden": 1,
        "modalidad": "ASISTIDA", "segundos_decision": 5,
        "moviles": [{"id_movil": alt["id_movil"], "rol": alt["rol"]}], "motivo": "prueba"})
    assert r.status_code == 201, r.text
    fila = cliente.get("/api/decisiones/participaciones").json()[0]
    assert fila["estimador_viaje"] == "modelo"
    assert fila["viaje_formula_min"] == pytest.approx(alt["viaje_formula_min"])
    assert fila["modelo_viaje_id"].startswith("2026-05-02T10:00:00+")
    assert registro.expandir_participaciones()[0]["modelo_viaje_id"] == fila["modelo_viaje_id"]
