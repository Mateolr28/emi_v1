"""F6: simulación sintética de un turno (generador, reloj, cola, decisiones y API)."""
import json
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest

from app import api, casos, registro, turno, turno_generador
from app.calendario import tipo_dia
from app.catalogo import RUTA_ENTRADA
from app.escenarios import inicio_escenario, leer_csv
from app.turno_generador import Llamada, generar_llamadas

ROL_VMD = "PRIMER_RESPONDIENTE_ESTABILIZACION"
ID = "TUR-PRUEBA"


def ll(id_llamada, minuto, codigo="07", zona="Z-MED-10-03", tel=False):
    return Llamada(id_llamada, minuto, zona, "10 - La Candelaria", "Medellín", codigo,
                   "Dolor abdominal en adulto", "Dolor moderado", tel)


@pytest.fixture
def almacen(monkeypatch):
    nuevo = turno.AlmacenTurnos()
    monkeypatch.setattr(api, "_turnos", nuevo)
    return nuevo


def crear(cliente, **cuerpo):
    r = cliente.post("/api/turnos", json={"foto": "ESC-02", "n_llamadas": 20, **cuerpo})
    assert r.status_code == 201, r.text
    return r.json()["id_turno"], r.json()["estado"]


def inyectar(almacen, foto, llamadas, id_turno=ID):
    t = turno.Turno(foto, len(llamadas), 1, id_turno, llamadas=llamadas)
    almacen.agregar(t)
    return t


def estado(cliente, id_turno=ID):
    return cliente.get(f"/api/turnos/{id_turno}").json()


def avanzar(cliente, minutos, id_turno=ID, desde=None):
    """POST avanzar con la versión actual (o `desde`)."""
    if desde is None:
        desde = estado(cliente, id_turno)["version"]
    return cliente.post(f"/api/turnos/{id_turno}/avanzar",
                        json={"minutos": minutos, "desde_version": desde})


def cuerpo_decision(id_decision, id_llamada, moviles, sesion="ses-1", **extra):
    return {"id_decision": id_decision, "id_sesion": sesion, "id_llamada": id_llamada,
            "modalidad": "ASISTIDA", "segundos_decision": 8.0,
            "moviles": [{"id_movil": m, "rol": r} for m, r in moviles], **extra}


def decidir(cliente, cuerpo, id_turno=ID):
    """POST decisión; sin `version_vista` usa la versión actual del turno."""
    if "version_vista" not in cuerpo:
        cuerpo = {**cuerpo, "version_vista": estado(cliente, id_turno)["version"]}
    return cliente.post(f"/api/turnos/{id_turno}/decisiones", json=cuerpo)


def primera_alternativa(caso):
    return [(m["id_movil"], m["rol"]) for m in caso["recomendacion"]["alternativas"][0]["moviles"]]


# ------------------------------------------------------------------ generador

def test_generador_determinista():
    a = generar_llamadas("ESC-02", 50, 7)
    assert a == generar_llamadas("ESC-02", 50, 7)
    assert a != generar_llamadas("ESC-02", 50, 8)
    assert [x.id_llamada for x in a] == [f"T{i:03d}" for i in range(1, 51)]


@pytest.mark.parametrize("foto", ["ESC-02", "ESC-04"])
def test_generador_ventana_y_tipo_de_dia(foto):
    llamadas = generar_llamadas(foto, 200, 2026)
    assert len(llamadas) == 200
    assert all(0 <= x.minuto <= 239.999 for x in llamadas)
    assert all(round(x.minuto, 3) == x.minuto for x in llamadas)
    assert [x.minuto for x in llamadas] == sorted(x.minuto for x in llamadas)
    inicio = inicio_escenario(foto)
    historico = set()
    for r in leer_csv(RUTA_ENTRADA / "servicios.csv"):
        f = datetime.fromisoformat(r["fecha_hora_solicitud"])
        historico.add((tipo_dia(f), f.hour, r["id_zona"], r["clasificacion_inicial"],
                       r["estado_cierre"] == "RESUELTO_TELEFONICAMENTE"))
    horas = set()
    for x in llamadas:
        real = inicio + timedelta(minutes=x.minuto)
        horas.add(real.hour)
        # la llamada sale de un servicio de la misma hora y del tipo de día DEL DÍA DE LA LLAMADA
        assert (tipo_dia(real), real.hour, x.id_zona, x.clasificacion,
                x.resuelta_telefono) in historico
    esperadas = {18, 19, 20, 21} if foto == "ESC-02" else {21, 22, 23, 0}
    assert horas == esperadas
    if foto == "ESC-04":  # la hora 00 es del domingo (día siguiente al inicio)
        despues = [inicio + timedelta(minutes=x.minuto) for x in llamadas if x.minuto >= 180]
        assert despues and all(d.date() > inicio.date() and tipo_dia(d) == "DOMINGO_FESTIVO"
                               for d in despues)


def test_generador_foto_invalida():
    with pytest.raises(ValueError):
        generar_llamadas("ESC-01")


def test_perfil_por_hora_normalizado_y_hora_00_no_sobreponderada_en_esc04():
    """Peso por hora = servicios del pool / días distintos del pool (no el conteo crudo)."""
    inicio = inicio_escenario("ESC-04")
    claves = [(tipo_dia(inicio + timedelta(hours=k)), (inicio + timedelta(hours=k)).hour)
              for k in range(4)]
    servicios = [0] * 4
    dias: list[set] = [set() for _ in range(4)]
    for r in leer_csv(RUTA_ENTRADA / "servicios.csv"):
        f = datetime.fromisoformat(r["fecha_hora_solicitud"])
        for k, c in enumerate(claves):
            if (tipo_dia(f), f.hour) == c:
                servicios[k] += 1
                dias[k].add(f.date())
    tasas = [n / len(d) for n, d in zip(servicios, dias)]
    esperado = [t / sum(tasas) for t in tasas]
    perfil = turno_generador.perfil_por_hora("ESC-04")
    assert sum(perfil) == pytest.approx(1.0)
    assert perfil == pytest.approx(esperado)
    # la hora 00 (domingo) aporta pocos servicios por día frente al conteo crudo: no se sobrepondera
    crudo = servicios[3] / sum(servicios)
    assert len(dias[3]) != len(dias[0]) and perfil[3] < crudo
    # y las llamadas generadas siguen la proporción por día
    llamadas = generar_llamadas("ESC-04", 400, 5)
    en_hora_00 = sum(1 for x in llamadas if x.minuto >= 180)
    assert en_hora_00 / 400 == pytest.approx(perfil[3], abs=0.005)


# ---------------------------------------------------------------- reloj y cola

def test_telefono_no_entra_en_cola_y_no_se_revelan_futuras():
    t = turno.Turno("ESC-02", 200, 2026, "TUR-X")
    assert t.n_llamadas == 200
    todas = generar_llamadas("ESC-02", 200, 2026)
    t.avanzar(15)
    est = t.estado()
    llegadas = [x for x in todas if x.minuto <= 15]
    esperadas_cola = {x.id_llamada for x in llegadas if not x.resuelta_telefono}
    assert {c["id_llamada"] for c in est["cola"]} == esperadas_cola
    assert est["metricas"]["resueltas_telefono"] == sum(x.resuelta_telefono for x in llegadas)
    assert all(c["minuto_llegada"] <= 15 for c in est["cola"])
    # ni siquiera aparece el identificador de una llamada futura
    visibles = set(re.findall(r"T\d{3}", json.dumps(est)))
    assert visibles <= {x.id_llamada for x in llegadas}
    assert est["metricas"]["llamadas_llegadas"] == len(llegadas)
    assert len([x for x in todas if x.minuto > 15]) > 0


def test_respuesta_de_la_llamada_no_trae_datos_futuros(cliente, almacen):
    llamadas = [ll("T001", 1), ll("T002", 2, "01"), ll("T003", 9), ll("T004", 30, "02")]
    inyectar(almacen, "ESC-02", llamadas)
    assert avanzar(cliente, 5).status_code == 200
    for modalidad in ("ASISTIDA", "MANUAL"):
        r = cliente.get(f"/api/turnos/{ID}/llamadas/T001?modalidad={modalidad}")
        assert r.status_code == 200
        assert set(re.findall(r"T\d{3}", r.text)) <= {"T001", "T002"}
        assert r.json()["solicitud"]["minuto_llegada"] <= 5
    caso = cliente.get(f"/api/turnos/{ID}/llamadas/T001").json()
    assert caso["instante"] == "2026-03-19T18:05:00" and caso["minuto"] == 5
    assert caso["version"] == estado(cliente)["version"]
    assert cliente.get(f"/api/turnos/{ID}/llamadas/T003").status_code == 404   # aún no llega


def test_cola_orden_r01_con_espera_y_meta_r02():
    t = turno.Turno("ESC-02", 3, 1, "TUR-X", llamadas=[
        ll("T001", 1, "03"), ll("T002", 2, "01"), ll("T003", 3, "02")])
    t.avanzar(10)
    cola = t.estado()["cola"]
    assert [c["id_llamada"] for c in cola] == ["T002", "T003", "T001"]
    c01 = cola[0]
    assert c01["espera_min"] == pytest.approx(8.0) and c01["objetivo_min"] == 15
    assert c01["excede_meta_r02"] is True and cola[2]["excede_meta_r02"] is None
    t.avanzar(10)
    cola = {c["id_llamada"]: c for c in t.estado()["cola"]}
    assert cola["T002"]["excede_objetivo"] is True and cola["T003"]["excede_objetivo"] is False
    assert t.estado()["metricas"]["pendientes_exceden_objetivo"] == 1


def test_avanzar_limites_y_prorroga():
    t = turno.Turno("ESC-02", 1, 1, "TUR-X", llamadas=[ll("T001", 5)])
    for minutos in (0, 61, 0.5, True, "5"):
        with pytest.raises(casos.ErrorValidacion):
            t.avanzar(minutos)
    for _ in range(4):
        t.avanzar(60)
    assert t.reloj == 240 and not t.terminado          # queda una pendiente: hay prórroga
    t.avanzar(60)
    assert t.reloj == 300 and t.terminado
    with pytest.raises(casos.ErrorEstado) as e:
        t.avanzar(1)
    assert e.value.codigo == "TURNO_TERMINADO"
    sin_pendientes = turno.Turno("ESC-02", 1, 1, "TUR-Y", llamadas=[ll("T001", 5, tel=True)])
    for _ in range(4):
        sin_pendientes.avanzar(60)
    assert sin_pendientes.terminado and sin_pendientes.reloj == 240


def test_avanzar_estricto_y_desde_version_obligatorio(cliente, almacen):
    inyectar(almacen, "ESC-02", [ll("T001", 1)])
    r = cliente.post(f"/api/turnos/{ID}/avanzar", json={"minutos": True, "desde_version": 0})
    assert r.status_code == 422 and "minutos" in r.json()["detail"]
    r = cliente.post(f"/api/turnos/{ID}/avanzar", json={"minutos": "5", "desde_version": 0})
    assert r.status_code == 422
    r = cliente.post(f"/api/turnos/{ID}/avanzar", json={"minutos": 5})
    assert r.status_code == 422 and "desde_version: campo obligatorio" in r.json()["detail"]
    r = cliente.post(f"/api/turnos/{ID}/avanzar", json={"minutos": 5, "desde_version": True})
    assert r.status_code == 422
    assert estado(cliente)["reloj"]["minuto"] == 0


def test_moviles_retornando_de_la_foto_se_modelan_disponibles():
    est = turno.Turno("ESC-02", 1, 1, "TUR-X", llamadas=[ll("T001", 300, tel=True)]).estado()
    movil = next(m for m in est["flota"] if m["id_movil"] == "MOV-015")
    assert movil["estado"] == "DISPONIBLE" and movil["min_para_liberarse"] == 0
    assert not any(m["estado"] == "RETORNANDO" for m in est["flota"])


# -------------------------------------------------------------------- decisión

def test_movil_asignada_no_disponible_hasta_liberarse_y_vuelve_en_la_zona(cliente, almacen):
    inyectar(almacen, "ESC-02", [ll("T001", 1, "07", "Z-MED-10-03"),
                                 ll("T002", 2, "07", "Z-MED-16-02")])
    avanzar(cliente, 5)
    caso = cliente.get(f"/api/turnos/{ID}/llamadas/T001").json()
    libre = next(e for e in caso["elegibles"] if e["estado"] == "DISPONIBLE"
                 and e["tipo_movil"] == "VMD")
    id_movil, rol = libre["id_movil"], libre["roles_permitidos"][0]
    r = decidir(cliente, cuerpo_decision("d1", "T001", [(id_movil, rol)], motivo="prueba"))
    assert r.status_code == 201, r.text
    est = r.json()["estado"]
    assert [c["id_llamada"] for c in est["cola"]] == ["T002"]
    movil = next(m for m in est["flota"] if m["id_movil"] == id_movil)
    assert movil["estado"] == "EN_RUTA" and movil["servicio_actual"]["id_llamada"] == "T001"
    # estricto: la móvil comprometida NO es elegible para la otra llamada (07 no desvía un 07)
    otro = cliente.get(f"/api/turnos/{ID}/llamadas/T002").json()
    assert id_movil not in {e["id_movil"] for e in otro["elegibles"]}
    motivo = next(d["motivo"] for d in otro["descartes"] if d["id_movil"] == id_movil)
    assert "en ruta no desviable" in motivo
    estados = [movil]
    for _ in range(4):
        estados.append(next(m for m in avanzar(cliente, 60).json()["flota"]
                            if m["id_movil"] == id_movil))
    final = estados[-1]
    assert final["estado"] == "DISPONIBLE" and final["id_zona_actual"] == "Z-MED-10-03"
    assert final["servicio_actual"] is None


def test_r04_reserva_la_ambulancia_en_esc04(cliente, almacen, ruta_registro):
    t = inyectar(almacen, "ESC-04", [ll("T001", 1, "01", "Z-MED-09-02")])
    avanzar(cliente, 2)
    caso = cliente.get(f"/api/turnos/{ID}/llamadas/T001?modalidad=MANUAL").json()
    assert "recomendacion" not in caso
    vmd = next(e for e in caso["elegibles"] if e["tipo_movil"] == "VMD")
    amb = next(e for e in caso["elegibles"] if e["tipo_movil"] in ("TAM", "TAB"))
    assert amb["estado"] in ("EN_ATENCION", "EN_TRASLADO") and amb["espera_min"] > 0
    r = decidir(cliente, {
        **cuerpo_decision("d1", "T001", [(vmd["id_movil"], ROL_VMD),
                                         (amb["id_movil"], "ATENCION_Y_TRASLADO")]),
        "modalidad": "MANUAL"})
    assert r.status_code == 201, r.text
    reg = r.json()["registro"]
    assert reg["tipo_plan"] == "R04"
    # la llegada de la ambulancia queda registrada con la fórmula del motor
    assert reg["llegada_ambulancia_min"] == pytest.approx(amb["llegada_min"])
    assert reg["primera_llegada_min"] == pytest.approx(vmd["llegada_min"])
    flota = {m["id_movil"]: m for m in r.json()["estado"]["flota"]}
    assert flota[vmd["id_movil"]]["estado"] == "EN_RUTA"
    # la ambulancia estaba ocupada: queda reservada para la llamada y sale cuando se libere
    assert flota[amb["id_movil"]]["reservada_para"] == "T001"
    assert flota[amb["id_movil"]]["estado"] in ("EN_ATENCION", "EN_TRASLADO")
    tramos = t._moviles[amb["id_movil"]].tramos
    en_ruta = next(x for x in tramos if x.estado == "EN_RUTA" and x.id_solicitud == "T001")
    previo = tramos[tramos.index(en_ruta) - 1]
    assert previo.fin == pytest.approx(2 + amb["espera_min"])      # se libera a esa hora
    assert en_ruta.inicio >= previo.fin - 1e-9                       # y solo entonces sale
    assert en_ruta.fin - en_ruta.inicio == pytest.approx(amb["viaje_min"])


def test_decision_idempotente_registro_y_conflictos(cliente, almacen, ruta_registro):
    inyectar(almacen, "ESC-02", [ll("T001", 1), ll("T002", 2)])
    avanzar(cliente, 5)
    caso = cliente.get(f"/api/turnos/{ID}/llamadas/T001").json()
    alt = caso["recomendacion"]["alternativas"][0]["moviles"][0]
    cuerpo = cuerpo_decision("d1", "T001", [(alt["id_movil"], alt["rol"])],
                             version_vista=caso["version"])
    r1 = decidir(cliente, cuerpo)
    r2 = decidir(cliente, cuerpo)
    assert (r1.status_code, r2.status_code) == (201, 200)
    assert r2.json()["creado"] is False
    m1, m2 = r1.json()["estado"]["metricas"], r2.json()["estado"]["metricas"]
    assert m1 == m2 and m2["despachadas"] == 1 and m2["decisiones_guardadas"] == 1
    assert len(registro.listar()) == 1
    # mismo id con otro contenido: conflicto; otra decisión de la misma llamada: 409 con código
    c = decidir(cliente, {**cuerpo, "segundos_decision": 99})
    assert c.status_code == 409 and c.json()["codigo"] == "CONFLICTO_ID"
    otra = decidir(cliente, cuerpo_decision("d2", "T001", [(alt["id_movil"], alt["rol"])]))
    assert otra.status_code == 409 and otra.json()["codigo"] == "LLAMADA_YA_DESPACHADA"
    # llamada inexistente o futura: 404 en español
    r = cliente.get(f"/api/turnos/{ID}/llamadas/T099")
    assert r.status_code == 404 and "no está en la cola" in r.json()["detail"]
    assert r.json()["codigo"] == "LLAMADA_NO_EN_COLA"
    # el registro es de simulación y lleva el escenario y la solicitud del turno
    (d,) = registro.listar()
    assert d["origen"] == "SIMULACION" and d["id_escenario"] == "TURNO-ESC-02-1"
    assert d["id_solicitud"] == "TUR-PRUEBA:T001" and d["minuto_decision"] == 5.0
    assert d["instante_decision"] == "2026-03-19T18:05:00" and d["tipo_plan"] == "SIMPLE"
    assert d["detalle"] and d["motivo"] == ""


def test_pendiente_exige_motivo_y_sigue_en_cola(cliente, almacen, ruta_registro):
    inyectar(almacen, "ESC-02", [ll("T001", 1)])
    avanzar(cliente, 5)
    sin = decidir(cliente, cuerpo_decision("d1", "T001", []))
    assert sin.status_code == 422
    r = decidir(cliente, cuerpo_decision("d1", "T001", [], motivo="Sin móvil adecuada"))
    assert r.status_code == 201
    cola = r.json()["estado"]["cola"]
    assert cola[0]["id_llamada"] == "T001" and cola[0]["motivo_pendiente"] == "Sin móvil adecuada"
    assert r.json()["estado"]["metricas"]["pendientes"] == 1
    # se puede decidir después (segundo intento, misma sesión)
    caso = cliente.get(f"/api/turnos/{ID}/llamadas/T001").json()
    assert caso["orden"] == 2
    r = decidir(cliente, cuerpo_decision("d2", "T001", primera_alternativa(caso)))
    assert r.status_code == 201 and r.json()["estado"]["metricas"]["despachadas"] == 1


def test_validaciones_en_espanol(cliente, almacen, ruta_registro):
    inyectar(almacen, "ESC-02", [ll("T001", 1)])
    avanzar(cliente, 5)
    r = decidir(cliente, cuerpo_decision("d1", "T001", [("MOV-999", "ATENCION")]))
    assert r.status_code == 422 and "no existe" in r.json()["detail"]
    r = cliente.post(f"/api/turnos/{ID}/avanzar", json={"minutos": 90, "desde_version": 1})
    assert r.status_code == 422 and "menor o igual" in r.json()["detail"]
    r = cliente.post("/api/turnos", json={"foto": "ESC-01"})
    assert r.status_code == 422
    r = cliente.post("/api/turnos", json={"foto": "ESC-02", "n_llamadas": 401})
    assert r.status_code == 422 and "menor o igual que 400" in r.json()["detail"]
    r = cliente.post(f"/api/turnos/{ID}/decisiones", json=cuerpo_decision("d1", "T001", []))
    assert r.status_code == 422 and "version_vista: campo obligatorio" in r.json()["detail"]


def test_codigos_estables_tambien_en_decisiones_del_caso(cliente):
    r = cliente.post("/api/decisiones", json={
        "id_decision": "x1", "id_sesion": "s", "id_solicitud": "NO-EXISTE", "orden": 1,
        "modalidad": "MANUAL", "segundos_decision": 1, "moviles": [], "motivo": "m"})
    assert r.status_code == 404 and r.json()["codigo"] == "SOLICITUD_NO_EXISTE"
    assert "No existe la solicitud" in r.json()["detail"]


# ------------------------------------------------------- turno terminado y prórroga

def test_turno_terminado_rechaza_recomendar_y_decidir_pero_no_el_reintento(
        cliente, almacen, ruta_registro):
    inyectar(almacen, "ESC-02", [ll("T001", 5), ll("T002", 6)])
    for _ in range(4):
        avanzar(cliente, 60)
    est = estado(cliente)
    assert est["reloj"]["minuto"] == 240 and est["reloj"]["prorroga"] and not est["terminado"]
    caso = cliente.get(f"/api/turnos/{ID}/llamadas/T001").json()
    cuerpo = cuerpo_decision("d1", "T001", primera_alternativa(caso), version_vista=caso["version"])
    assert decidir(cliente, cuerpo).status_code == 201
    # queda T002 pendiente: la prórroga sigue; la decidimos y el turno termina en 240
    caso2 = cliente.get(f"/api/turnos/{ID}/llamadas/T002").json()
    cuerpo2 = cuerpo_decision("d2", "T002", primera_alternativa(caso2))
    r = decidir(cliente, cuerpo2)
    assert r.status_code == 201 and r.json()["estado"]["terminado"] is True
    assert r.json()["estado"]["reloj"]["minuto"] == 240
    # ya terminó: no se recomienda ni se decide (409 TURNO_TERMINADO)...
    r = cliente.get(f"/api/turnos/{ID}/llamadas/T001")
    assert r.status_code == 409 and r.json()["codigo"] == "TURNO_TERMINADO"
    assert r.json()["detail"] == "El turno terminó: no se admiten decisiones."
    r = decidir(cliente, cuerpo_decision("d3", "T001", primera_alternativa(caso)))
    assert r.status_code == 409 and r.json()["codigo"] == "TURNO_TERMINADO"
    assert avanzar(cliente, 1).json()["codigo"] == "TURNO_TERMINADO"
    # ...pero el reintento idéntico de una decisión ya aplicada sigue respondiendo 200
    r = decidir(cliente, cuerpo2)
    assert r.status_code == 200 and r.json()["creado"] is False
    assert len(registro.listar()) == 2


def test_prorroga_con_decisiones(cliente, almacen, ruta_registro):
    inyectar(almacen, "ESC-02", [ll("T001", 5)])
    for _ in range(4):
        avanzar(cliente, 60)
    assert estado(cliente)["reloj"]["prorroga"] is True
    # una decisión PENDIENTE en la prórroga no termina el turno
    r = decidir(cliente, cuerpo_decision("d1", "T001", [], motivo="Espero ambulancia"))
    assert r.status_code == 201 and r.json()["estado"]["terminado"] is False
    est = avanzar(cliente, 60).json()
    assert est["reloj"]["minuto"] == 300 and est["terminado"] is True
    assert est["metricas"]["pendientes"] == 1 and est["metricas"]["despachadas"] == 0
    assert decidir(cliente, cuerpo_decision("d2", "T001", [], motivo="x")).status_code == 409


# ------------------------------------------------------- coherencia CSV y turno

def test_fallo_entre_guardar_y_aplicar_deja_un_estado_claro_y_se_cura_al_reintentar(
        cliente, almacen, ruta_registro, monkeypatch, caplog):
    inyectar(almacen, "ESC-02", [ll("T001", 1)])
    avanzar(cliente, 5)
    caso = cliente.get(f"/api/turnos/{ID}/llamadas/T001").json()
    (id_movil, rol), = primera_alternativa(caso)
    cuerpo = cuerpo_decision("d1", "T001", [(id_movil, rol)], version_vista=caso["version"])
    antes = next(m for m in estado(cliente)["flota"] if m["id_movil"] == id_movil)
    original = turno.Turno._aplicar
    intentos = []

    def falla_la_primera(self, *args, **kwargs):
        intentos.append(1)
        if len(intentos) == 1:
            raise RuntimeError("fallo forzado")
        return original(self, *args, **kwargs)
    monkeypatch.setattr(turno.Turno, "_aplicar", falla_la_primera)

    with caplog.at_level(logging.ERROR, logger="app.turno"):
        r = decidir(cliente, cuerpo)
    assert r.status_code == 500 and r.json()["codigo"] == "APLICACION_PENDIENTE"
    assert "mismo identificador" in r.json()["detail"]
    assert "guardada en el registro pero no aplicada" in caplog.text and "fallo forzado" in caplog.text
    # el CSV tiene la decisión; el turno NO: la llamada sigue en la cola con una observación
    assert [d["id_decision"] for d in registro.listar()] == ["d1"]
    est = estado(cliente)
    assert [c["id_llamada"] for c in est["cola"]] == ["T001"]
    assert "no se aplicó al turno" in est["cola"][0]["observacion"]
    assert est["metricas"]["despachadas"] == 0 and est["version"] == caso["version"]
    movil = next(m for m in est["flota"] if m["id_movil"] == id_movil)
    assert movil == antes and movil["reservada_para"] is None      # la móvil no se tocó
    # reintento idéntico: guardar devuelve creado=False y se aplica por primera vez
    r = decidir(cliente, cuerpo)
    assert r.status_code == 200 and r.json()["creado"] is False
    est = r.json()["estado"]
    assert est["cola"] == [] and est["metricas"]["despachadas"] == 1
    movil = next(m for m in est["flota"] if m["id_movil"] == id_movil)
    assert movil["estado"] == "EN_RUTA" or movil["reservada_para"] == "T001"
    assert len(registro.listar()) == 1
    assert decidir(cliente, cuerpo).status_code == 200      # y ya es idempotente en memoria
    assert est["version"] == caso["version"] + 1


def test_error_al_planear_no_guarda_nada(cliente_sin_excepciones, almacen, ruta_registro,
                                         monkeypatch):
    cliente = cliente_sin_excepciones
    inyectar(almacen, "ESC-02", [ll("T001", 1)])
    avanzar(cliente, 5)
    caso = cliente.get(f"/api/turnos/{ID}/llamadas/T001").json()

    def sin_duracion(self, tipo_movil, codigo):
        raise KeyError("sin duración")
    monkeypatch.setattr(turno.EstimadorMediana, "duracion", sin_duracion)
    r = decidir(cliente, cuerpo_decision("d1", "T001", primera_alternativa(caso),
                                         version_vista=caso["version"]))
    assert r.status_code == 500
    assert registro.listar() == []          # nada que deshacer: falló antes de guardar
    assert [c["id_llamada"] for c in estado(cliente)["cola"]] == ["T001"]


# ------------------------------------------------------- concurrencia optimista

def test_turno_cambio_en_decision_y_reintento_identico_sigue_en_200(cliente, almacen, ruta_registro):
    inyectar(almacen, "ESC-02", [ll("T001", 1), ll("T002", 2)])
    avanzar(cliente, 5)
    caso = cliente.get(f"/api/turnos/{ID}/llamadas/T001").json()
    v = caso["version"]
    assert avanzar(cliente, 1).status_code == 200          # el turno cambia con la llamada abierta
    cuerpo = cuerpo_decision("d1", "T001", primera_alternativa(caso), version_vista=v)
    r = decidir(cliente, cuerpo)
    assert r.status_code == 409 and r.json()["codigo"] == "TURNO_CAMBIO"
    assert r.json()["detail"] == "El turno cambió desde que abrió la llamada; vuelva a abrirla."
    assert registro.listar() == []
    # se reabre (versión nueva) y se decide
    caso = cliente.get(f"/api/turnos/{ID}/llamadas/T001").json()
    assert caso["version"] == v + 1
    cuerpo = cuerpo_decision("d2", "T001", primera_alternativa(caso), version_vista=caso["version"])
    assert decidir(cliente, cuerpo).status_code == 201
    assert estado(cliente)["version"] == v + 2
    # reintento idéntico con la versión ya vencida: 200 (no se vuelve a aplicar)
    assert avanzar(cliente, 1).status_code == 200
    r = decidir(cliente, cuerpo)
    assert r.status_code == 200 and r.json()["creado"] is False


def test_turno_cambio_en_avanzar_evita_el_doble_avance(cliente, almacen):
    inyectar(almacen, "ESC-02", [ll("T001", 1)])
    v = estado(cliente)["version"]
    assert avanzar(cliente, 5, desde=v).status_code == 200
    r = avanzar(cliente, 5, desde=v)                       # reintento con la versión vieja
    assert r.status_code == 409 and r.json()["codigo"] == "TURNO_CAMBIO"
    est = estado(cliente)
    assert est["reloj"]["minuto"] == 5 and est["version"] == v + 1


def test_dos_hilos_deciden_la_misma_llamada(ruta_registro):
    def preparar():
        t = turno.Turno("ESC-02", 1, 1, "TUR-H", llamadas=[ll("T001", 1)])
        t.avanzar(5)
        caso = t.recomendar("T001", "ASISTIDA")
        return t, primera_alternativa(caso), caso["version"]

    def correr(t, args):
        barrera = threading.Barrier(2)

        def intentar(a):
            barrera.wait()
            try:
                return ("ok", t.decidir(*a)[1])
            except casos.ErrorEstado as e:
                return ("error", e.codigo)
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(intentar, args))

    # ids distintos: gana uno; el otro ve la llamada ya despachada
    t, moviles, v = preparar()
    res = correr(t, [(f"h{i}", f"s{i}", "T001", "ASISTIDA", 8.0, moviles, None, v)
                     for i in (1, 2)])
    assert sorted(res) == [("error", "LLAMADA_YA_DESPACHADA"), ("ok", True)]
    assert len(registro.listar()) == 1 and t.metricas()["despachadas"] == 1
    # mismo id y mismo contenido: ambos responden bien, una sola vez creado y una sola aplicación
    t, moviles, v = preparar()
    res = correr(t, [("m1", "s", "T001", "ASISTIDA", 8.0, moviles, None, v)] * 2)
    assert sorted(res) == [("ok", False), ("ok", True)]
    assert len(registro.listar()) == 2          # h1 (arriba) + m1
    assert t.metricas()["despachadas"] == 1 and t.metricas()["decisiones_guardadas"] == 1


# ------------------------------------------------------------------------ R06

def test_r06_en_el_turno_vuelta_a_cola_reasignacion_metricas_y_km(cliente, almacen, ruta_registro):
    t = inyectar(almacen, "ESC-02", [ll("T001", 1, "03"), ll("T002", 6, "01")])
    avanzar(cliente, 2)
    caso = cliente.get(f"/api/turnos/{ID}/llamadas/T001").json()
    amb = next(e for e in caso["elegibles"] if e["id_movil"] == "MOV-007")
    assert amb["estado"] == "DISPONIBLE"
    r = decidir(cliente, cuerpo_decision("d1", "T001", [("MOV-007", "ATENCION_Y_TRASLADO")],
                                         motivo="prueba"))
    assert r.status_code == 201
    km1, salida1, viaje1 = amb["distancia_km"], 2.0, amb["viaje_min"]
    m = r.json()["estado"]["metricas"]
    assert m["km_efectivos"] == pytest.approx(km1) == pytest.approx(m["km_comprometidos"])
    avanzar(cliente, 4)                                    # reloj 6: llega la 01
    caso2 = cliente.get(f"/api/turnos/{ID}/llamadas/T002").json()
    desviable = next(e for e in caso2["elegibles"] if e["id_movil"] == "MOV-007")
    assert desviable["estado"] == "EN_RUTA"
    assert any("R06" in a for a in desviable["advertencias"])
    r = decidir(cliente, cuerpo_decision("d2", "T002", [("MOV-007", "ATENCION_Y_TRASLADO")],
                                         motivo="R06: 01 prioritaria"))
    assert r.status_code == 201, r.text
    est = r.json()["estado"]
    # T001 vuelve a la cola, marcada como reasignada y con su observación
    assert [c["id_llamada"] for c in est["cola"]] == ["T001"]
    assert est["cola"][0]["reasignada"] is True and "R06" in est["cola"][0]["observacion"]
    assert est["metricas"]["despachadas"] == 1 and est["metricas"]["pendientes"] == 1
    assert est["metricas"]["decisiones_guardadas"] == 2
    movil = next(x for x in est["flota"] if x["id_movil"] == "MOV-007")
    assert movil["servicio_actual"]["id_llamada"] == "T002"
    # km: lo comprometido suma ambas decisiones; el efectivo prorratea el tramo recorrido de la 1ª
    km2 = desviable["distancia_km"]
    frac = (6.0 - salida1) / viaje1
    assert est["metricas"]["km_comprometidos"] == pytest.approx(km1 + km2)
    assert est["metricas"]["km_efectivos"] == pytest.approx(km1 * frac + km2, abs=1e-3)
    assert est["metricas"]["km_acumulados"] == est["metricas"]["km_efectivos"]
    assert est["metricas"]["costo_efectivo"] < est["metricas"]["costo_comprometido"]
    # la llamada desviada se reabre como REASIGNACION con orden 2
    reabierta = cliente.get(f"/api/turnos/{ID}/llamadas/T001").json()
    assert reabierta["tipo_punto"] == "REASIGNACION" and reabierta["orden"] == 2
    assert "MOV-007" not in {e["id_movil"] for e in reabierta["elegibles"]}
    r = decidir(cliente, cuerpo_decision("d3", "T001", primera_alternativa(reabierta)))
    assert r.status_code == 201 and r.json()["estado"]["cola"] == []
    ordenes = {d["id_decision"]: d["orden"] for d in registro.listar()}
    assert ordenes == {"d1": 1, "d2": 1, "d3": 2}
    assert t.version == 5     # 2 avances + 3 decisiones aplicadas
    assert r.json()["estado"]["rotulos"][-1].endswith("(aproximación)")


# --------------------------------------------------------------------- métricas

def test_metricas_suman_llegadas(cliente, almacen, ruta_registro):
    id_turno, est = crear(cliente, n_llamadas=60)
    for _ in range(2):
        est = avanzar(cliente, 30, id_turno).json()
        cola = est["cola"]
        for c in cola[:3]:
            caso = cliente.get(f"/api/turnos/{id_turno}/llamadas/{c['id_llamada']}").json()
            if not caso["recomendacion"]["alternativas"]:
                continue
            m = primera_alternativa(caso)
            r = decidir(cliente, cuerpo_decision(
                f"d-{c['id_llamada']}", c["id_llamada"], m, sesion="s", motivo="ok"), id_turno)
            assert r.status_code == 201, r.text
        est = estado(cliente, id_turno)
        m = est["metricas"]
        assert m["despachadas"] + m["pendientes"] + m["resueltas_telefono"] == m["llamadas_llegadas"]
        assert m["pendientes"] == len(est["cola"])
    assert m["despachadas"] > 0 and m["km_acumulados"] > 0 and m["costo_acumulado"] > 0
    assert sum(f["despachadas"] for f in m["por_codigo"].values()) == m["despachadas"]
    assert m["ocupacion"]["VMD"]["activas"] == 12


def test_metricas_incluyen_las_pendientes_vencidas_en_el_denominador(ruta_registro):
    t = turno.Turno("ESC-02", 4, 1, "TUR-M", llamadas=[
        ll("T001", 1, "07"), ll("T002", 2, "07"), ll("T003", 3, "01"), ll("T004", 4, "01")])
    t.avanzar(5)
    caso = t.recomendar("T001", "ASISTIDA")
    t.decidir("d1", "s", "T001", "ASISTIDA", 5.0, primera_alternativa(caso), None, caso["version"])
    caso = t.recomendar("T003", "ASISTIDA")
    t.decidir("d2", "s", "T003", "ASISTIDA", 5.0, primera_alternativa(caso), None, caso["version"])
    t.avanzar(60)                      # T002 (07) lleva ~63 min: supera los 45; T004 (01) supera 15
    m = t.metricas()
    c07, c01 = m["por_codigo"]["07"], m["por_codigo"]["01"]
    assert (c07["despachadas"], c07["pendientes"], c07["pendientes_vencidas"]) == (1, 1, 1)
    assert c07["cumplen_objetivo"] == 1 and c07["denominador_objetivo"] == 2
    assert c07["pct_cumple"] == 50.0 and c07["medidas"] == 1
    assert c07["espera_asignacion_media_min"] == pytest.approx(4.0)
    assert c07["espera_actual_media_min"] == pytest.approx(63.0)       # separada de la anterior
    # R02 (01/02): T003 se asignó con 2 min de espera; T004 sigue pendiente y ya pasó los 2 min
    assert c01["despachadas"] == 1 and c01["pendientes_vencidas"] == 1
    assert c01["denominador_objetivo"] == c01["medidas"] + 1
    assert c01["cumplen_r02"] == 1 and c01["denominador_r02"] == 2      # 5-3=2 min <= 2; T004 no
    assert m["rotulo_r02"].startswith("R02 medido con el reloj simulado (paso de 1–15 min)")


def test_metricas_sin_datos_no_inventan_porcentajes():
    m = turno.Turno("ESC-02", 1, 1, "TUR-M", llamadas=[ll("T001", 100)]).metricas()
    for fila in m["por_codigo"].values():
        assert fila["denominador_objetivo"] == 0 and fila["pct_cumple"] is None
        assert fila["espera_asignacion_media_min"] is None
        assert fila["espera_actual_media_min"] is None
    assert m["por_codigo"]["01"]["denominador_r02"] == 0


# ---------------------------------------------------------------------- almacén

def test_limite_de_turnos_y_404(cliente, almacen):
    ids = [crear(cliente, n_llamadas=1)[0] for _ in range(turno.MAX_TURNOS + 1)]
    assert len(almacen) == turno.MAX_TURNOS
    r = cliente.get(f"/api/turnos/{ids[0]}")  # el menos usado se descartó
    assert r.status_code == 404 and r.json()["codigo"] == "TURNO_NO_EXISTE"
    assert r.json()["detail"] == ("El turno se descartó (límite de 20 turnos en memoria) o el "
                                  "servidor se reinició.")
    assert cliente.get(f"/api/turnos/{ids[-1]}").status_code == 200
    r = cliente.post("/api/turnos/NO-EXISTE/avanzar", json={"minutos": 5, "desde_version": 0})
    assert r.status_code == 404 and r.json()["codigo"] == "TURNO_NO_EXISTE"
    assert cliente.get("/api/turnos/NO-EXISTE/llamadas/T001").status_code == 404


def test_lru_consultar_un_turno_lo_mueve_al_final():
    almacen = turno.AlmacenTurnos(maximo=2)
    t = {i: turno.Turno("ESC-02", 1, 1, i, llamadas=[ll("T001", 1)]) for i in "ABC"}
    almacen.agregar(t["A"])
    almacen.agregar(t["B"])
    assert almacen.obtener("A") is t["A"]            # A pasa a ser el más reciente
    almacen.agregar(t["C"])                           # se descarta B, el menos usado
    assert list(almacen._turnos) == ["A", "C"]
    with pytest.raises(casos.ErrorNoEncontrado) as e:
        almacen.obtener("B")
    assert e.value.codigo == "TURNO_NO_EXISTE"
    assert str(e.value) == ("El turno se descartó (límite de 2 turnos en memoria) o el servidor "
                            "se reinició.")


def test_estado_incluye_rotulos_y_flota(cliente, almacen):
    id_turno, est = crear(cliente, foto="ESC-04", n_llamadas=10, semilla=3)
    assert est["id_escenario"] == "TURNO-ESC-04-3" and est["reloj"]["minuto"] == 0
    assert est["version"] == 0
    assert est["reloj"]["instante"] == "2026-03-28T21:00:00"
    assert est["rotulos"][0].startswith("Simulación sintética: 10 llamadas muestreadas")
    assert "mediana histórica" in est["rotulos"][1]
    assert "la móvil desviada parte desde su zona de origen (aproximación)" in est["rotulos"][2]
    por_id = {m["id_movil"]: m for m in est["flota"]}
    assert len(por_id) == 26 and por_id["MOV-012"]["estado"] == "FUERA_SERVICIO"
    assert por_id["MOV-013"]["min_para_liberarse"] == 22.0 and por_id["MOV-013"]["lat"]
