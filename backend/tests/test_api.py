"""F4: API FastAPI (datos reales de datos/entrada; registro en carpeta temporal)."""
import csv
import json
import os
import time

import pytest

from app import registro
from app.catalogo import RAIZ


def decision(id_decision="d1", solicitud="ESC-01-S01", moviles=(("MOV-011", "ATENCION"),),
             modalidad="ASISTIDA", segundos=12.5, orden=1, sesion=None, tras=None, **extra):
    """Cuerpo del POST. Por defecto cada id_decision tiene su propia sesión de ensayo."""
    cuerpo = {"id_decision": id_decision, "id_sesion": sesion if sesion is not None else f"s-{id_decision}",
              "id_solicitud": solicitud, "orden": orden, "modalidad": modalidad,
              "segundos_decision": segundos,
              "moviles": [{"id_movil": m, "rol": r} for m, r in moviles], **extra}
    if tras:
        cuerpo["tras_decision"] = tras
    return cuerpo


R04_ESC04 = (("MOV-016", "PRIMER_RESPONDIENTE_ESTABILIZACION"), ("MOV-013", "ATENCION_Y_TRASLADO"))


def test_salud_y_catalogo(cliente):
    assert cliente.get("/api/salud").json()["estado"] == "ok"
    cat = cliente.get("/api/catalogo").json()
    assert cat["aviso"] == "Demo académica con datos ficticios"
    assert cat["zonas"][0]["lat"] and cat["bases"] and cat["moviles"] and cat["centros"]
    assert "id_escenario" not in json.dumps(cat)


def test_caso_asistido_y_confirmar_tercera_alternativa(cliente):
    caso = cliente.get("/api/casos/ESC-01-S01").json()
    alts = caso["recomendacion"]["alternativas"]
    assert len(alts) == 3 and alts[0]["explicacion"]
    assert [a["moviles"][0]["id_movil"] for a in alts][2] == "MOV-011"
    r = cliente.post("/api/decisiones", json=decision(motivo="Mi criterio."))
    assert r.status_code == 201
    reg = r.json()["registro"]
    assert reg["fue_sugerida"] is True and reg["posicion_sugerida"] == 3
    assert reg["codigo_emi"] == "03"
    lista = cliente.get("/api/decisiones", params={"escenario": "ESC-01"}).json()
    assert len(lista) == 1 and lista[0]["id_solicitud"] == "ESC-01-S01"


def test_doble_post_y_conflicto(cliente):
    assert cliente.post("/api/decisiones", json=decision()).status_code == 201
    r = cliente.post("/api/decisiones", json=decision())
    assert r.status_code == 200 and r.json()["creado"] is False
    assert len(cliente.get("/api/decisiones").json()) == 1
    r = cliente.post("/api/decisiones", json=decision(moviles=(("MOV-003", "ATENCION"),)))
    assert r.status_code == 409
    assert len(cliente.get("/api/decisiones").json()) == 1


def test_fallo_de_escritura_503_y_reintento(cliente, monkeypatch):
    original = registro._escribir_atomico
    llamadas = {"n": 0}

    def falla_una_vez(ruta, filas):
        llamadas["n"] += 1
        if llamadas["n"] == 1:
            raise OSError("fallo simulado")
        original(ruta, filas)
    monkeypatch.setattr(registro, "_escribir_atomico", falla_una_vez)
    r = cliente.post("/api/decisiones", json=decision(segundos=8.125))
    assert r.status_code == 503
    assert r.json()["detail"] == "No se pudo guardar; reintente con el mismo identificador"
    r = cliente.post("/api/decisiones", json=decision(segundos=8.125))
    assert r.status_code == 201
    filas = cliente.get("/api/decisiones").json()
    assert len(filas) == 1 and filas[0]["segundos_decision"] == 8.125


def test_r04_registro_y_participaciones(cliente):
    caso = cliente.get("/api/casos/ESC-04-S01").json()
    assert caso["recomendacion"]["alternativas"][0]["reglas"] == ["R04"]
    cliente.post("/api/decisiones", json=decision("a", "ESC-01-S01"))  # una fila previa
    n_previas = len(cliente.get("/api/decisiones").json())
    r = cliente.post("/api/decisiones", json=decision("r04", "ESC-04-S01", R04_ESC04))
    assert r.status_code == 201
    reg = r.json()["registro"]
    assert reg["tipo_plan"] == "R04" and reg["moviles"] == ["MOV-016", "MOV-013"]
    assert reg["primera_llegada_min"] == pytest.approx(7.82, abs=0.05)
    assert reg["llegada_ambulancia_min"] == pytest.approx(34.54, abs=0.05)
    assert len(cliente.get("/api/decisiones").json()) == n_previas + 1
    parts = [p for p in cliente.get("/api/decisiones/participaciones").json()
             if p["id_decision"] == "r04"]
    assert [p["rol"] for p in parts] == ["PRIMER_RESPONDIENTE_ESTABILIZACION", "ATENCION_Y_TRASLADO"]


def test_modalidad_manual_sin_ranking_ni_explicaciones(cliente):
    j = cliente.get("/api/casos/ESC-01-S01", params={"modalidad": "MANUAL"}).json()
    texto = json.dumps(j, ensure_ascii=False)
    assert "recomendacion" not in j and "explicacion" not in texto and "alternativas" not in texto
    assert "posicion" not in texto and "preferencia" not in texto
    ids = [e["id_movil"] for e in j["elegibles"]]
    assert ids == sorted(ids) and ids
    assert all(k in j["elegibles"][0] for k in ("llegada_min", "distancia_km", "costo"))
    assert any(d["id_movil"] == "MOV-001" and d["motivo"] for d in j["descartes"])


def test_validaciones_422(cliente):
    r = cliente.post("/api/decisiones", json=decision(moviles=(("MOV-001", "ATENCION_Y_TRASLADO"),)))
    assert r.status_code == 422 and "MOV-001" in r.json()["detail"] and "03" in r.json()["detail"]
    r = cliente.post("/api/decisiones", json=decision(moviles=(("MOV-011", "ATENCION_Y_TRASLADO"),)))
    assert r.status_code == 422 and "trasladar" in r.json()["detail"]
    r = cliente.post("/api/decisiones", json=decision(moviles=(("MOV-011", "INVENTADO"),)))
    assert r.status_code == 422
    # ASISTIDA con móvil no sugerida exige motivo
    caso = cliente.get("/api/casos/ESC-01-S01").json()
    sugeridas = {m["id_movil"] for a in caso["recomendacion"]["alternativas"] for m in a["moviles"]}
    no_sug = next(e for e in caso["elegibles"] if e["id_movil"] not in sugeridas)
    mov = ((no_sug["id_movil"], no_sug["roles_permitidos"][0]),)
    r = cliente.post("/api/decisiones", json=decision(moviles=mov))
    assert r.status_code == 422 and "motivo" in r.json()["detail"]
    r = cliente.post("/api/decisiones", json=decision(moviles=mov, motivo="Conozco la zona."))
    assert r.status_code == 201 and r.json()["registro"]["fue_sugerida"] is False
    assert cliente.post("/api/decisiones", json=decision(solicitud="NO-EXISTE")).status_code == 404
    assert cliente.post("/api/decisiones", json={"id_decision": "x"}).status_code == 422


def test_vmd_con_rol_de_traslado_en_01(cliente):
    # ESC-04-S01 es 01: la VMD solo va como primer respondiente
    r = cliente.post("/api/decisiones", json=decision(
        solicitud="ESC-04-S01", moviles=(("MOV-016", "ATENCION_Y_TRASLADO"),)))
    assert r.status_code == 422


def test_pendiente_exige_motivo(cliente):
    r = cliente.post("/api/decisiones", json=decision(moviles=()))
    assert r.status_code == 422
    r = cliente.post("/api/decisiones", json=decision(moviles=(), motivo="Sin móviles viables."))
    assert r.status_code == 201
    reg = r.json()["registro"]
    assert reg["tipo_plan"] == "PENDIENTE" and reg["moviles"] == [] and reg["cumple"] is None
    assert reg["fue_sugerida"] is None and reg["r04_en_condiciones"] is None  # M5: no aplica


def test_revision_solo_tras_guardar(cliente):
    url = "/api/casos/ESC-01-S01/revision"
    par = {"orden": 1, "id_decision": "d1", "id_sesion": "s-d1"}
    assert cliente.get(url, params=par).status_code == 403
    cliente.post("/api/decisiones", json=decision())
    assert cliente.get("/api/casos/ESC-02-S01/revision", params=par).status_code == 403
    assert cliente.get(url, params={**par, "id_sesion": "otra"}).status_code == 403  # I6
    assert cliente.get(url, params={"orden": 1, "id_decision": "d1"}).status_code == 422
    r = cliente.get(url, params=par)
    assert r.status_code == 200
    j = r.json()
    assert j["referencia"][0]["id_movil"] == "MOV-011"
    assert j["referencia"][0]["comentario_coordinador"] == "Correcta."
    assert j["comparacion"]["misma_movil"] is True
    assert j["evaluacion_referencia"]["llegada_min"] == pytest.approx(j["elegido"]["llegada_min"])
    assert j["siguiente_punto"] is None


def _claves_anidadas(x):
    """Todas las claves de un JSON, a cualquier profundidad."""
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from _claves_anidadas(v)
    elif isinstance(x, list):
        for v in x:
            yield from _claves_anidadas(v)


def test_escenarios_solicitudes_y_casos_no_filtran_la_referencia(cliente):
    escs = cliente.get("/api/escenarios").json()
    assert len(escs) == 14 and escs[0]["n_solicitudes"] == 6
    cuerpos = [json.dumps(escs, ensure_ascii=False)]
    todas = []
    for e in escs:
        sols = cliente.get(f"/api/escenarios/{e['id_escenario']}/solicitudes").json()
        todas += sols
        cuerpos.append(json.dumps(sols, ensure_ascii=False))
    # C1(a): estructura (no solo cadenas): un único punto por solicitud, el de orden 1
    for sol in todas:
        assert len(sol["puntos_decision"]) <= 1  # una solicitud sin atender no tiene punto
        for punto in sol["puntos_decision"]:
            assert set(punto) == {"orden", "tipo_punto", "minuto"}
            assert punto["orden"] == 1 and punto["tipo_punto"] == "PRINCIPAL"
    assert sum(len(s["puntos_decision"]) for s in todas) > 50
    texto = "\n".join(cuerpos)
    for tipo in ("PLAN_AMBULANCIA", "APOYO_MEDICO", "REASIGNACION", "TRASLADO"):
        assert tipo not in texto
    esc04 = cliente.get("/api/escenarios/ESC-04/solicitudes").json()[0]["puntos_decision"]
    assert [p["tipo_punto"] for p in esc04] == ["PRINCIPAL"]
    for sid, mod in (("ESC-01-S01", "ASISTIDA"), ("ESC-01-S01", "MANUAL"),
                     ("ESC-04-S01", "ASISTIDA")):
        caso = cliente.get(f"/api/casos/{sid}", params={"modalidad": mod}).json()
        assert "siguiente_punto" not in set(_claves_anidadas(caso))
        cuerpos.append(json.dumps(caso, ensure_ascii=False))
    todo = "\n".join(cuerpos)
    for prohibido in ("comentario_coordinador", "movil_referencia", "justificacion", "Correcta.",
                      "tiempo_hoja"):
        assert prohibido not in todo
    assert cliente.get("/api/escenarios/ESC-99/solicitudes").status_code == 404
    assert cliente.get("/api/casos/NO-EXISTE").status_code == 404


def test_puntos_posteriores_exigen_tras_decision(cliente):
    url = "/api/casos/ESC-04-S01"
    # sin tras_decision, o con una que no existe: 403 (y no 404: no se revela si el punto existe)
    assert cliente.get(url, params={"orden": 2}).status_code == 403
    assert cliente.get("/api/casos/ESC-01-S01", params={"orden": 5}).status_code == 403
    r = cliente.get(url, params={"orden": 2, "tras_decision": "no-existe"})
    assert r.status_code == 403 and "tras_decision" in r.json()["detail"]
    # una decisión de otra solicitud o de otro orden no sirve
    cliente.post("/api/decisiones", json=decision("otra", "ESC-01-S01"))
    assert cliente.get(url, params={"orden": 2, "tras_decision": "otra"}).status_code == 403
    r = cliente.post("/api/decisiones", json=decision("a", "ESC-04-S01", R04_ESC04))
    assert r.status_code == 201
    assert cliente.get(url, params={"orden": 3, "tras_decision": "a"}).status_code == 403
    ok = cliente.get(url, params={"orden": 2, "tras_decision": "a"})
    assert ok.status_code == 200 and ok.json()["tipo_punto"] == "PLAN_AMBULANCIA"
    # POST de un punto posterior: mismo requisito (campo tras_decision)
    amb = (("MOV-013", "ATENCION_Y_TRASLADO"),)
    r = cliente.post("/api/decisiones", json=decision("b", "ESC-04-S01", amb, orden=2))
    assert r.status_code == 403
    r = cliente.post("/api/decisiones", json=decision("b", "ESC-04-S01", amb, orden=2,
                                                       tras="otra"))
    assert r.status_code == 403
    r = cliente.post("/api/decisiones", json=decision("b", "ESC-04-S01", amb, orden=2, tras="a"))
    assert r.status_code == 201
    # con tras_decision válido pero sin punto 2 en esa solicitud: 404
    r = cliente.get("/api/casos/ESC-01-S01", params={"orden": 2, "tras_decision": "otra"})
    assert r.status_code == 404


def test_siguiente_punto_aparece_tras_decidir(cliente):
    r = cliente.post("/api/decisiones", json=decision("a", "ESC-04-S01", R04_ESC04))
    assert r.json()["siguiente_punto"] == {"orden": 2, "tipo_punto": "PLAN_AMBULANCIA",
                                           "minuto": 22.0}
    r = cliente.post("/api/decisiones", json=decision("a", "ESC-04-S01", R04_ESC04))  # idempotente
    assert r.status_code == 200 and r.json()["siguiente_punto"]["orden"] == 2
    assert cliente.post("/api/decisiones", json=decision("z")).json()["siguiente_punto"] is None
    rev = cliente.get("/api/casos/ESC-04-S01/revision",
                      params={"id_decision": "a", "id_sesion": "s-a"}).json()
    assert rev["siguiente_punto"]["tipo_punto"] == "PLAN_AMBULANCIA"
    # M9: la revisión de un R04 incluye solo la ambulancia de su plan (fila de orden 2)
    assert [(f["orden"], f["id_movil"]) for f in rev["referencia"]] == [
        (1, "MOV-016"), (2, "MOV-013")]


def test_flujo_completo_esc04(cliente):
    caso1 = cliente.get("/api/casos/ESC-04-S01").json()
    assert caso1["tipo_punto"] == "PRINCIPAL" and caso1["recomendacion"]["alternativas"]
    p1 = cliente.post("/api/decisiones", json=decision("f1", "ESC-04-S01", R04_ESC04))
    assert p1.status_code == 201 and p1.json()["siguiente_punto"]["orden"] == 2
    caso2 = cliente.get("/api/casos/ESC-04-S01",
                        params={"orden": 2, "tras_decision": "f1"}).json()
    primera = caso2["recomendacion"]["alternativas"][0]["moviles"][0]
    assert caso2["tipo_punto"] == "PLAN_AMBULANCIA"
    assert primera["rol"] == "ATENCION_Y_TRASLADO"          # M4: el mismo rol que se acepta
    assert all(e["roles_permitidos"] == ["ATENCION_Y_TRASLADO"]
               for e in caso2["elegibles"] if e["tipo_movil"] in ("TAM", "TAB"))
    p2 = cliente.post("/api/decisiones", json=decision(
        "f2", "ESC-04-S01", ((primera["id_movil"], "ATENCION_Y_TRASLADO"),), orden=2, tras="f1"))
    assert p2.status_code == 201
    reg = p2.json()["registro"]
    assert reg["cumple"] is None and reg["margen_min"] is None  # M4: no medible en este punto
    assert reg["fue_sugerida"] is True and p2.json()["siguiente_punto"] is None
    rev = cliente.get("/api/casos/ESC-04-S01/revision",
                      params={"orden": 2, "id_decision": "f2", "id_sesion": "s-f2"})
    assert rev.status_code == 200 and rev.json()["referencia"][0]["id_movil"] == "MOV-013"


def test_puntos_traslado_plan_y_reasignacion_se_pueden_guardar(cliente):
    # TRASLADO (ESC-06-S01 orden 2)
    assert cliente.post("/api/decisiones", json=decision("t1", "ESC-06-S01", modalidad="MANUAL")).status_code == 201
    r = cliente.post("/api/decisiones", json=decision(
        "t2", "ESC-06-S01", (("MOV-010", "TRASLADO"),), orden=2, tras="t1", modalidad="MANUAL"))
    assert r.status_code == 201 and r.json()["registro"]["roles"] == ["TRASLADO"]
    # REASIGNACION (ESC-12-S01 orden 2)
    assert cliente.post("/api/decisiones", json=decision(
        "r1", "ESC-12-S01", (("MOV-004", "ATENCION"),), modalidad="MANUAL")).status_code == 201
    r = cliente.post("/api/decisiones", json=decision(
        "r2", "ESC-12-S01", (("MOV-005", "ATENCION"),), orden=2, tras="r1", modalidad="MANUAL"))
    assert r.status_code == 201 and r.json()["registro"]["orden"] == 2
    # PLAN_AMBULANCIA (ESC-04-S01 orden 2)
    cliente.post("/api/decisiones", json=decision("p1", "ESC-04-S01", R04_ESC04, modalidad="MANUAL"))
    r = cliente.post("/api/decisiones", json=decision(
        "p2", "ESC-04-S01", (("MOV-013", "ATENCION_Y_TRASLADO"),), orden=2, tras="p1", modalidad="MANUAL"))
    assert r.status_code == 201 and r.json()["registro"]["tipo_plan"] == "SIMPLE"


def test_apoyo_medico_sugerido_es_el_d07_del_plan_principal(cliente):
    cliente.post("/api/decisiones", json=decision(
        "a1", "ESC-03-S03", (("MOV-017", "ATENCION_Y_TRASLADO"),)))
    caso = cliente.get("/api/casos/ESC-03-S03", params={"orden": 2, "tras_decision": "a1"}).json()
    assert caso["tipo_punto"] == "APOYO_MEDICO"
    alts = caso["recomendacion"]["alternativas"]
    assert len(alts) == 1 and alts[0]["posicion"] == 1 and alts[0]["reglas"] == ["D07"]
    assert [(m["id_movil"], m["tipo_movil"], m["rol"]) for m in alts[0]["moviles"]] == [
        ("MOV-018", "VMD", "APOYO_MEDICO")]
    assert any(e["id_movil"] == "MOV-018" and e["roles_permitidos"] == ["APOYO_MEDICO"]
               for e in caso["elegibles"])
    r = cliente.post("/api/decisiones", json=decision(
        "a2", "ESC-03-S03", (("MOV-018", "APOYO_MEDICO"),), orden=2, tras="a1"))
    assert r.status_code == 201  # sin motivo: era la sugerida
    reg = r.json()["registro"]
    assert reg["fue_sugerida"] is True and reg["posicion_sugerida"] == 1
    assert reg["roles"] == ["APOYO_MEDICO"]


def test_r04_en_condiciones_y_fuera_de_condiciones(cliente):
    # ESC-04-S01: R04 sugerido por el motor -> en condiciones, sin advertencia de «fuera»
    reg = cliente.post("/api/decisiones", json=decision("a", "ESC-04-S01", R04_ESC04)
                       ).json()["registro"]
    assert reg["r04_en_condiciones"] is True and reg["fue_sugerida"] is True
    assert not any("fuera de condiciones" in a for a in reg["advertencias"])
    # ESC-03-S01 (código 01): una TAM llegaba en tiempo; VMD + ambulancia queda fuera de condiciones
    r = cliente.post("/api/decisiones", json=decision(
        "b", "ESC-03-S01", (("MOV-015", "PRIMER_RESPONDIENTE_ESTABILIZACION"),
                            ("MOV-013", "ATENCION_Y_TRASLADO")), modalidad="MANUAL"))
    assert r.status_code == 201
    reg = r.json()["registro"]
    assert reg["tipo_plan"] == "R04" and reg["r04_en_condiciones"] is False
    adv = [a for a in reg["advertencias"] if a.startswith("R04 fuera de condiciones del motor: ")]
    assert len(adv) == 1 and "MOV-013" in adv[0] and "cumpl" in adv[0]
    # VMD sola en 01: se dice que la persona no asignó ambulancia (había ambulancias calculables)
    r = cliente.post("/api/decisiones", json=decision(
        "c", "ESC-03-S01", (("MOV-015", "PRIMER_RESPONDIENTE_ESTABILIZACION"),),
        modalidad="MANUAL"))
    reg = r.json()["registro"]
    assert "ambulancia no asignada por la persona" in reg["advertencias"]
    assert not any("ninguna ambulancia tiene llegada calculable" in a for a in reg["advertencias"])
    assert reg["r04_en_condiciones"] is False


def test_limites_de_tamano_422_y_registro_legible(cliente, ruta_registro):
    base = decision("ok1")
    assert cliente.post("/api/decisiones", json=base).status_code == 201
    r = cliente.post("/api/decisiones", json=decision("m", motivo="x" * 2000))
    assert r.status_code == 422
    assert "texto demasiado largo (máximo 1000 caracteres)" in r.json()["detail"]
    assert cliente.post("/api/decisiones", json=decision("m", motivo="x" * 1000)).status_code == 201
    for malo in ("a,b", "a\nb", "a\n", "con espacio", "", "x" * 101, "a;b", 'a"b'):
        assert cliente.post("/api/decisiones", json=decision(malo)).status_code == 422, repr(malo)
        assert cliente.post("/api/decisiones",
                            json=decision("bueno", sesion=malo)).status_code == 422, repr(malo)
    for campo, valor in (("id_solicitud", "S" * 41), ("segundos_decision", 90000),
                         ("segundos_decision", -1)):
        assert cliente.post("/api/decisiones", json={**base, "id_decision": "n",
                                                       campo: valor}).status_code == 422
    tres = {**base, "id_decision": "n", "moviles": [{"id_movil": f"MOV-0{i}", "rol": "ATENCION"}
                                                       for i in range(3)]}
    r = cliente.post("/api/decisiones", json=tres)
    assert r.status_code == 422 and "demasiados elementos" in r.json()["detail"]
    for campo, valor in (("id_movil", "M" * 21), ("rol", "R" * 61)):
        mov = {"id_movil": "MOV-011", "rol": "ATENCION", campo: valor}
        assert cliente.post("/api/decisiones", json={**base, "id_decision": "n",
                                                       "moviles": [mov]}).status_code == 422
    assert [d["id_decision"] for d in cliente.get("/api/decisiones").json()] == ["ok1", "m"]
    with open(ruta_registro, encoding="utf-8", newline="") as f:
        assert len(list(csv.DictReader(f))) == 2


def test_csv_neutraliza_formulas_y_la_api_devuelve_el_texto_original(cliente, ruta_registro):
    formula = '=HYPERLINK("http://x","clic")'
    r = cliente.post("/api/decisiones", json=decision("-f1", motivo=formula))
    assert r.status_code == 201 and r.json()["registro"]["motivo"] == formula
    assert r.json()["registro"]["id_decision"] == "-f1"
    with open(ruta_registro, encoding="utf-8", newline="") as f:
        fila = next(csv.DictReader(f))
    assert fila["motivo"] == "'" + formula and fila["id_decision"] == "'-f1"
    assert fila["segundos_decision"] == "12.5" and fila["orden"] == "1"  # numéricas intactas
    lista = cliente.get("/api/decisiones").json()
    assert lista[0]["motivo"] == formula and lista[0]["id_decision"] == "-f1"
    # idempotencia con texto neutralizado
    assert cliente.post("/api/decisiones", json=decision("-f1", motivo=formula)).status_code == 200
    # un motivo que ya empieza por comilla se conserva (ida y vuelta inequívoca)
    textos = ("'=ya", "''", "'hola", "+1", "@x", "-5")
    for i, texto in enumerate(textos):
        r = cliente.post("/api/decisiones", json=decision(f"q{i}", motivo=texto))
        assert r.json()["registro"]["motivo"] == texto
    assert [d["motivo"] for d in cliente.get("/api/decisiones").json()][1:] == list(textos)


def test_sesion_de_ensayo_una_decision_por_punto(cliente):
    assert cliente.post("/api/decisiones", json=decision("a", sesion="S1")).status_code == 201
    r = cliente.post("/api/decisiones", json=decision(
        "b", moviles=(("MOV-003", "ATENCION"),), sesion="S1", motivo="otra"))
    assert r.status_code == 409
    assert r.json()["detail"] == "Ya registró una decisión para este punto en esta sesión."
    assert r.json()["codigo"] == "DUPLICADO_SESION"
    assert cliente.post("/api/decisiones", json=decision("c", sesion="S2")).status_code == 201
    cuerpo = decision("e")
    cuerpo.pop("id_sesion")
    r = cliente.post("/api/decisiones", json=cuerpo)
    assert r.status_code == 422 and "id_sesion: campo obligatorio" in r.json()["detail"]
    reg = cliente.get("/api/decisiones").json()[0]
    assert reg["id_sesion"] == "S1" and reg["revision_vista_en"] is None


def test_zona_horaria_en_la_fecha_de_registro(cliente):
    r = cliente.post("/api/decisiones", json=decision())
    assert r.json()["registro"]["fecha_hora_registro"].endswith("-05:00")


def test_solicitud_cancelada_responde_409(cliente, monkeypatch):
    from app import casos
    original = casos.Simulador.avanzar_hasta_punto

    def cancelando(self, id_solicitud, orden):
        resultado = original(self, id_solicitud, orden)
        self.cerradas.add(id_solicitud)
        return resultado
    monkeypatch.setattr(casos.Simulador, "avanzar_hasta_punto", cancelando)
    casos.abrir_caso.cache_clear()
    try:
        r = cliente.get("/api/casos/ESC-01-S01")
        assert r.status_code == 409 and "cancelada" in r.json()["detail"]
        assert r.json()["codigo"] == "SOLICITUD_CANCELADA"
        assert cliente.post("/api/decisiones", json=decision()).status_code == 409
    finally:
        monkeypatch.undo()
        casos.abrir_caso.cache_clear()


def test_mensajes_de_validacion_en_espanol_y_error_generico(cliente, cliente_sin_excepciones,
                                                            monkeypatch):
    r = cliente.post("/api/decisiones", json={"id_decision": "x"})
    d = r.json()["detail"]
    assert r.status_code == 422 and "campo obligatorio" in d and "Field required" not in d
    cuerpo = decision("v")
    r = cliente.post("/api/decisiones", json={**cuerpo, "modalidad": "OTRA", "orden": 0,
                                               "segundos_decision": "mucho"})
    d = r.json()["detail"]
    assert "valor no permitido" in d and "mayor o igual que 1" in d and "debe ser un número" in d
    r = cliente.get("/api/casos/ESC-01-S01", params={"orden": "x"})
    assert "debe ser un número entero" in r.json()["detail"]
    r = cliente.post("/api/decisiones", json={**cuerpo, "segundos_decision": 1e9})
    assert "menor o igual que 86400" in r.json()["detail"]
    r = cliente.post("/api/decisiones", content="{no es json",
                     headers={"content-type": "application/json"})
    assert r.status_code == 422 and "formato válido" in r.json()["detail"]

    from app import casos

    def explota(*_a, **_k):
        raise RuntimeError("secreto-interno")
    monkeypatch.setattr(casos, "abrir_caso", explota)
    r = cliente_sin_excepciones.get("/api/casos/ESC-01-S01")
    assert r.status_code == 500 and r.json() == {"detail": "Error interno del servidor"}
    assert "secreto" not in r.text and "Traceback" not in r.text


def test_registro_corrupto_o_de_otro_esquema_500_en_espanol(cliente, ruta_registro):
    ruta_registro.parent.mkdir(parents=True)
    ruta_registro.write_text("id_decision,fecha\nx,y\n", encoding="utf-8")
    for r in (cliente.get("/api/decisiones"), cliente.get("/api/decisiones/participaciones"),
              cliente.post("/api/decisiones", json=decision())):
        assert r.status_code == 500
        assert "formato distinto al esperado (versión de esquema 2)" in r.json()["detail"]
        assert "respáldelo y revíselo" in r.json()["detail"]
    assert ruta_registro.read_text(encoding="utf-8") == "id_decision,fecha\nx,y\n"  # intacto


def test_fila_con_valor_no_convertible_indica_la_fila(cliente, ruta_registro):
    cliente.post("/api/decisiones", json=decision("a"))
    cliente.post("/api/decisiones", json=decision("b", "ESC-01-S02", (("MOV-005", "ATENCION"),)))
    texto = ruta_registro.read_text(encoding="utf-8")
    ruta_registro.write_text(texto.replace(",12.5,", ",abc,", 1), encoding="utf-8")
    r = cliente.get("/api/decisiones")
    assert r.status_code == 500 and "fila 2" in r.json()["detail"]
    r = cliente.get("/api/casos/ESC-01-S01/revision",
                    params={"id_decision": "a", "id_sesion": "s-a"})
    assert r.status_code == 500


def test_lecturas_no_crean_archivos_y_tolera_bom(cliente, ruta_registro):
    assert cliente.get("/api/decisiones").json() == []
    assert cliente.get("/api/decisiones/participaciones").json() == []
    assert cliente.get("/api/casos/ESC-01-S01/revision",
                       params={"id_decision": "a", "id_sesion": "s"}).status_code == 403
    assert cliente.get("/api/casos/ESC-04-S01", params={"orden": 2,
                                                          "tras_decision": "a"}).status_code == 403
    assert not ruta_registro.exists() and not ruta_registro.parent.exists()
    cliente.post("/api/decisiones", json=decision())
    ruta_registro.write_text(ruta_registro.read_text(encoding="utf-8"), encoding="utf-8-sig")
    assert ruta_registro.read_bytes().startswith(b"\xef\xbb\xbf")
    assert len(cliente.get("/api/decisiones").json()) == 1


def test_error_de_lectura_503(cliente, ruta_registro, monkeypatch):
    cliente.post("/api/decisiones", json=decision())

    def falla(_ruta):
        raise PermissionError("bloqueado")
    monkeypatch.setattr(registro, "_leer", falla)
    for url in ("/api/decisiones", "/api/decisiones/participaciones"):
        r = cliente.get(url)
        assert r.status_code == 503 and "No se pudo leer el registro" in r.json()["detail"]


def test_candado_ocupado_503_y_candado_viejo_se_elimina(cliente, ruta_registro, monkeypatch):
    candado = ruta_registro.with_name(ruta_registro.name + ".lock")
    candado.parent.mkdir(parents=True)
    candado.write_text("otro proceso")
    monkeypatch.setattr(registro, "TIMEOUT_CANDADO_S", 0.2)
    r = cliente.post("/api/decisiones", json=decision())
    assert r.status_code == 503 and "ocupado" in r.json()["detail"]
    assert candado.exists() and not ruta_registro.exists()  # no se borra un candado ajeno vigente
    os.utime(candado, (time.time() - 120, time.time() - 120))  # abandonado hace 2 minutos
    r = cliente.post("/api/decisiones", json=decision())
    assert r.status_code == 201
    assert not candado.exists()  # lo retira el nuevo dueño y se libera al terminar


def test_banco_resumen_incluye_aviso_de_referencia(cliente):
    j = cliente.get("/api/banco/resumen").json()
    assert j["aviso"] == ("Contiene la comparación con las decisiones de referencia; consúltelo "
                          "después de los ensayos.")


def test_caso_de_traslado_usa_la_necesidad_del_simulador(cliente):
    cliente.post("/api/decisiones", json=decision("t1", "ESC-06-S01", modalidad="MANUAL"))
    j = cliente.get("/api/casos/ESC-06-S01", params={"orden": 2, "tras_decision": "t1"}).json()
    assert j["tipo_punto"] == "TRASLADO" and j["medido_desde"] == "la reclasificación"
    assert all(e["tipo_movil"] in ("TAM", "TAB") for e in j["elegibles"])
    assert j["recomendacion"]["alternativas"]


def test_banco_resumen_coincide_con_csv(cliente):
    j = cliente.get("/api/banco/resumen", params={"politica": "referencia"}).json()
    ruta = RAIZ / "datos" / "resultados" / "banco_referencia_resumen.csv"
    with open(ruta, encoding="utf-8", newline="") as f:
        total = next(r for r in csv.DictReader(f) if r["id_escenario"] == "TOTAL")
    t = j["total"]
    assert t["n_puntos"] == int(total["n_puntos"])
    assert t["cumple_ref"] == int(total["cumple_ref"])
    for k in ("km_ref", "km_motor", "costo_ref", "costo_motor", "llegada_media_ref_min",
              "llegada_media_motor_min"):
        assert t[k] == pytest.approx(float(total[k]), abs=1e-3)
    assert len(j["escenarios"]) == 14 and j["traslado"]["id_escenario"] == "TRASLADO"
    assert j["rotulo_ref"]
    assert cliente.get("/api/banco/resumen", params={"politica": "x"}).status_code == 422


def test_indicadores(cliente):
    j = cliente.get("/api/indicadores").json()
    assert len(j["kpis"]) == 12 and j["rotulo"] == "línea base ficticia"
    assert len(j["linea_base_por_clasificacion"]) == 5
    assert j["linea_base_por_clasificacion"][0]["clasificacion"] == "01"


def test_cors_solo_origenes_locales(cliente):
    ok = cliente.get("/api/salud", headers={"Origin": "http://localhost:5173"})
    assert ok.headers["access-control-allow-origin"] == "http://localhost:5173"
    otro = cliente.get("/api/salud", headers={"Origin": "http://malo.example"})
    assert "access-control-allow-origin" not in otro.headers
