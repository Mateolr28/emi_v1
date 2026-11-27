"""Auditoría final: compatibilidad y tarifas en la respuesta, resultado con la fórmula, R02 en el
caso por escenario, comparación de ensayos por sesión y mensajes de validación en español."""
import pytest

from app import casos, registro
from tests.test_api import decision
from tests.test_ia import escribir_modelos, usar

# ESC-02-S01 (código 02): la alternativa 1 es MOV-025 (TAB) con viaje por fórmula de 24,48 min.
COCIENTE = 0.576    # 24,48 × 0,576 ≈ 14,1 min: con el modelo la llegada pasa a cumplir
TAB = (("MOV-025", "ATENCION_Y_TRASLADO"),)


def _alt1(cliente, solicitud="ESC-02-S01"):
    return cliente.get(f"/api/casos/{solicitud}").json()["recomendacion"]["alternativas"][0]


def test_tarifas_y_preferencia_en_la_respuesta(cliente):
    caso = cliente.get("/api/casos/ESC-02-S01").json()
    moviles = {m["id_movil"]: m for m in cliente.get("/api/catalogo").json()["moviles"]}
    for alt in caso["recomendacion"]["alternativas"]:
        a = alt["moviles"][0]
        assert a["costo_km"] == moviles[a["id_movil"]]["costo_km"]
        assert a["costo_hora"] == moviles[a["id_movil"]]["costo_hora"]
        assert a["preferencia"] in ("PREFERIDA", "PERMITIDA", "NO_RECOMENDADA",
                                    "SOLO_ESTABILIZACION")
        assert a["costo"] == pytest.approx(a["distancia_km"] * a["costo_km"]
                                           + a["viaje_min"] / 60 * a["costo_hora"])
    assert caso["recomendacion"]["alternativas"][0]["moviles"][0]["preferencia"] == "PREFERIDA"
    assert caso["posible_traslado"] in (True, False)


def test_manual_no_revela_preferencias_ni_ranking(cliente):
    caso = cliente.get("/api/casos/ESC-02-S01", params={"modalidad": "MANUAL"}).json()
    assert "recomendacion" not in caso
    assert all("preferencia" not in e for e in caso["elegibles"])
    assert all("llegada_formula_min" not in e for e in caso["elegibles"])


def test_con_formula_igual_a_la_llegada_si_la_formula_decide(cliente):
    alt = _alt1(cliente)
    assert alt["llegada_formula_min"] == pytest.approx(alt["llegada_primera_min"])
    assert alt["cumple_formula"] is False and alt["cumple"] is False


def test_resultado_con_formula_cuando_decide_el_modelo(cliente, tmp_path, monkeypatch):
    escribir_modelos(tmp_path / "m", cociente=COCIENTE)
    usar(monkeypatch, tmp_path / "m", "modelo")
    casos._catalogo.cache_clear()
    casos._catalogo_estado.cache_clear()
    casos.abrir_caso.cache_clear()
    alt = _alt1(cliente)
    m = alt["moviles"][0]
    assert m["estimador_viaje"] == "modelo"
    assert m["viaje_formula_min"] == pytest.approx(24.48)           # la fórmula no cambia
    assert m["viaje_min"] == pytest.approx(24.48 * COCIENTE)
    assert alt["cumple"] is True and alt["llegada_primera_min"] < 20
    # con la fórmula: 1 min de base + 24,48 de viaje = 25,48 > 20 (excede el objetivo)
    assert alt["llegada_formula_min"] == pytest.approx(25.48)
    assert alt["cumple_formula"] is False
    assert alt["llegada_formula_min"] - alt["llegada_primera_min"] == pytest.approx(
        m["viaje_formula_min"] - m["viaje_min"])


# --------------------------------------------------------------------------- R02

def _guardar(cliente, id_, solicitud, segundos, moviles, **extra):
    r = cliente.post("/api/decisiones", json=decision(id_, solicitud, moviles, segundos=segundos,
                                                       **extra))
    assert r.status_code == 201, r.text
    return r.json()["registro"]


def test_r02_se_guarda_en_01_02_con_los_segundos_reales(cliente):
    rapido = _guardar(cliente, "r1", "ESC-02-S01", 120, TAB)
    lento = _guardar(cliente, "r2", "ESC-02-S01", 120.5, TAB, motivo="x")
    assert [d["cumple_r02"] for d in rapido["detalle"]] == [True]     # <= 120 s cumple
    assert [d["cumple_r02"] for d in lento["detalle"]] == [False]
    assert len(registro.COLUMNAS) == 31 and registro.VERSION_ESQUEMA == "2"   # sin columnas nuevas


def test_r02_no_aplica_a_otros_codigos_ni_a_pendientes_ni_al_turno(cliente):
    otro = _guardar(cliente, "r3", "ESC-01-S01", 300, (("MOV-011", "ATENCION"),))
    assert "cumple_r02" not in otro["detalle"][0]                      # código 03
    pend = _guardar(cliente, "r4", "ESC-02-S01", 300, (), motivo="espero")
    assert pend["detalle"] == []
    caso = casos.abrir_caso("ESC-02-S01", 1)
    reg = casos.construir_registro(caso, "t1", "s", "ASISTIDA", 300, list(TAB),
                                   origen="SIMULACION")
    assert "cumple_r02" not in reg["detalle_json"][0]


# ------------------------------------------------------------------- comparación

def test_comparacion_solo_puntos_decididos_por_la_sesion(cliente):
    _guardar(cliente, "a1", "ESC-01-S01", 10, (("MOV-011", "ATENCION"),), sesion="A")
    _guardar(cliente, "a2", "ESC-02-S01", 10, TAB, sesion="A")
    _guardar(cliente, "a3", "ESC-01-S02", 10, (), sesion="A", motivo="pendiente")
    _guardar(cliente, "b1", "ESC-01-S03", 10, TAB, sesion="B",
             motivo="otra")
    r = cliente.get("/api/decisiones/comparacion", params={"id_sesion": "A"})
    assert r.status_code == 200
    filas = r.json()["comparaciones"]
    # nada de la sesión B, nada no decidido y la pendiente no se compara
    assert {f["id_solicitud"] for f in filas} == {"ESC-01-S01", "ESC-02-S01"}
    f = next(x for x in filas if x["id_solicitud"] == "ESC-02-S01")
    assert f["elegido"]["moviles"] == ["MOV-025"] and f["referencia"]["moviles"]
    assert f["elegido"]["llegada_min"] == pytest.approx(25.48)
    assert f["referencia"]["llegada_min"] is not None and f["referencia"]["cumple"] is not None
    # coincide con la revisión del propio caso
    rev = cliente.get("/api/casos/ESC-02-S01/revision",
                      params={"id_decision": "a2", "id_sesion": "A"}).json()
    assert f["referencia"]["llegada_min"] == rev["evaluacion_referencia"]["llegada_min"]
    assert f["misma_movil"] == rev["comparacion"]["misma_movil"]
    otra = cliente.get("/api/decisiones/comparacion", params={"id_sesion": "B"}).json()
    assert [x["id_solicitud"] for x in otra["comparaciones"]] == ["ESC-01-S03"]


def test_comparacion_sin_sesion_o_sin_decisiones(cliente):
    assert cliente.get("/api/decisiones/comparacion",
                       params={"id_sesion": "nadie"}).json()["comparaciones"] == []
    assert cliente.get("/api/decisiones/comparacion").status_code == 422
    assert cliente.get("/api/decisiones/comparacion",
                       params={"id_sesion": "con espacio"}).status_code == 422


def test_comparacion_no_lee_ni_escribe_el_registro(cliente, ruta_registro):
    assert cliente.get("/api/decisiones/comparacion", params={"id_sesion": "A"}).status_code == 200
    assert not ruta_registro.exists()          # solo lectura: no crea el archivo


# ------------------------------------------------------------- validación en español

def test_literal_en_espanol_y_json_invalido_sin_indices(cliente):
    r = cliente.post("/api/decisiones", json=decision(modalidad="OTRA"))
    assert r.status_code == 422
    assert "'ASISTIDA' o 'MANUAL'" in r.json()["detail"]
    assert " or " not in r.json()["detail"]
    r = cliente.post("/api/decisiones", content=b"{no es json",
                     headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    detalle = r.json()["detail"]
    assert "el cuerpo de la solicitud no tiene un formato válido" in detalle
    assert detalle.startswith("Solicitud inválida (solicitud: ")      # sin «0:» ni índices
