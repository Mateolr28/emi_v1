"""Despachador automático simulado del turno (actor simulado: elige la recomendación n.º 1)."""
import pytest

from app import api, casos, registro, turno
from app.linea_tiempo import MovilSim, Tramo
from app.turno_generador import Llamada

ID = "TUR-PRUEBA"


def ll(id_llamada, minuto, codigo="07", zona="Z-MED-10-03"):
    return Llamada(id_llamada, minuto, zona, "10 - La Candelaria", "Medellín", codigo,
                   "Dolor abdominal en adulto", "Dolor moderado", False)


@pytest.fixture
def almacen(monkeypatch):
    nuevo = turno.AlmacenTurnos()
    monkeypatch.setattr(api, "_turnos", nuevo)
    return nuevo


def inyectar(almacen, llamadas, id_turno=ID):
    t = turno.Turno("ESC-02", len(llamadas), 1, id_turno, llamadas=llamadas)
    almacen.agregar(t)
    return t


def crear(cliente, **cuerpo):
    r = cliente.post("/api/turnos", json={"foto": "ESC-02", "n_llamadas": 20, **cuerpo})
    assert r.status_code == 201, r.text
    return r.json()["id_turno"], r.json()["estado"]


def estado(cliente, id_turno=ID):
    return cliente.get(f"/api/turnos/{id_turno}").json()


def avanzar(cliente, minutos, id_turno=ID):
    return cliente.post(f"/api/turnos/{id_turno}/avanzar",
                        json={"minutos": minutos,
                              "desde_version": estado(cliente, id_turno)["version"]})


def auto(llamadas, segundos=60, id_turno="TUR-AUTO"):
    return turno.Turno("ESC-02", len(llamadas), 1, id_turno, llamadas=llamadas,
                       despachador="automatico", segundos_por_decision=segundos)


def resumen(feed):
    return [(d["id_llamada"], round(d["minuto"], 3), tuple(m["id_movil"] for m in d["moviles"]),
             d["pendiente"]) for d in feed]


def test_atiende_en_orden_r01_y_no_mas_de_una_por_intervalo(ruta_registro):
    # T001 se toma al llegar (0.5) y se aplica 120 s después; mientras el despachador está ocupado
    # llegan T002 (03) y T003 (01): el 01 que llega después se atiende antes que el 03.
    t = auto([ll("T001", 0.5, "03"), ll("T002", 0.6, "03"), ll("T003", 0.7, "01")], segundos=120)
    hechas = t.avanzar(30)
    assert [d["id_llamada"] for d in hechas] == ["T001", "T003", "T002"]
    minutos = [d["minuto"] for d in hechas]
    assert minutos == pytest.approx([2.5, 4.5, 6.5])   # el tiempo de decisión es de cada llamada
    assert all(b - a >= 2.0 - 1e-6 for a, b in zip(minutos, minutos[1:]))   # 120 s por decisión
    assert all(d["automatica"] and not d["pendiente"] for d in hechas)
    assert t.estado()["cola"] == []


def test_registra_como_simulacion_automatica(ruta_registro):
    t = auto([ll("T001", 1, "07"), ll("T002", 1.2, "07")], segundos=45)
    t.avanzar(10)
    filas = registro.listar({"modalidad": "AUTOMATICA"})
    assert len(filas) == 2 == len(registro.listar())
    for f in filas:
        assert (f["origen"], f["modalidad"], f["segundos_decision"]) == (
            "SIMULACION", "AUTOMATICA", 45.0)
        assert f["id_sesion"] == "AUTO-TUR-AUTO" and f["id_decision"].startswith("AUTO-TUR-AUTO-T00")
        assert f["fue_sugerida"] is True and f["posicion_sugerida"] == 1
        assert "decisión del despachador simulado" in f["advertencias"]
        assert f["motivo"].startswith("Decisión del despachador simulado")
        assert f["id_solicitud"].startswith("TUR-AUTO:")
    # el instante de la decisión es el reloj simulado en que se aplica (tras sus 45 s)
    assert filas[0]["minuto_decision"] == pytest.approx(1.75)
    assert filas[1]["minuto_decision"] == pytest.approx(2.5)


def test_sin_alternativas_deja_pendiente_y_reintenta_sin_bucle(ruta_registro):
    t = auto([ll("T001", 1, "07")])
    todas = dict(t._moviles)
    t._moviles = {i: MovilSim.inicial(i, "FUERA_SERVICIO", "Z-MED-10-03", None) for i in todas}
    hechas = t.avanzar(30)
    assert [(d["id_llamada"], d["pendiente"]) for d in hechas] == [("T001", True)]
    assert hechas[0]["motivo"] == "Sin móviles elegibles en este momento (despachador simulado)"
    assert [c["id_llamada"] for c in t.estado()["cola"]] == ["T001"]
    assert registro.listar() == []              # las pendientes del despachador simulado no se guardan
    assert t.estado()["metricas"]["decisiones_automaticas"] == 0
    t._moviles = todas                          # la flota vuelve
    hechas = t.avanzar(10)
    assert [(d["id_llamada"], d["pendiente"]) for d in hechas] == [("T001", False)]
    filas = registro.listar()
    assert [(f["orden"], f["tipo_plan"]) for f in filas] == [(1, "SIMPLE")]
    assert t.estado()["cola"] == []


def test_determinista_e_idempotente_en_el_registro(ruta_registro):
    llamadas = [ll(f"T{i:03d}", i * 1.3, "07" if i % 3 else "03") for i in range(1, 9)]
    a, b = auto(llamadas), auto(llamadas)
    a.avanzar(20)
    n = len(registro.listar())
    assert n >= 5
    b.avanzar(20)
    assert resumen(a._feed) == resumen(b._feed)
    assert len(registro.listar()) == n            # mismo id_decision y contenido: sin filas nuevas
    a.avanzar(10)                                  # reavanzar sin llegadas nuevas no repite nada
    assert len(registro.listar()) == n


def test_no_depende_de_como_se_parta_el_avance(ruta_registro):
    llamadas = [ll(f"T{i:03d}", i * 1.7, "07") for i in range(1, 8)]
    a, b = auto(llamadas, id_turno="TUR-A"), auto(llamadas, id_turno="TUR-B")
    a.avanzar(30)
    for _ in range(30):
        b.avanzar(1)
    assert resumen(a._feed) == resumen(b._feed)


def test_respeta_las_llamadas_abiertas_por_la_persona(ruta_registro):
    t = auto([ll("T001", 1, "07"), ll("T002", 1.1, "07")])
    hechas = t.avanzar(10, llamadas_abiertas=["T001"])
    assert [d["id_llamada"] for d in hechas] == ["T002"]
    assert [c["id_llamada"] for c in t.estado()["cola"]] == ["T001"]
    hechas = t.avanzar(5)                          # la persona la cerró: ya se puede tomar
    assert [d["id_llamada"] for d in hechas] == ["T001"]


def test_modo_persona_no_decide_solo(cliente, almacen):
    inyectar(almacen, [ll("T001", 1, "07")])
    r = avanzar(cliente, 30).json()
    assert r["despachador"] == "persona" and r["decisiones_avance"] == []
    assert r["ultimas_decisiones"] == [] and r["despachador_libre_en"] is None
    assert [c["id_llamada"] for c in r["cola"]] == ["T001"]
    assert registro.listar() == []


def test_api_feed_y_decisiones_del_avance(cliente, almacen):
    id_turno, est0 = crear(cliente, despachador="automatico", segundos_por_decision=30, semilla=5)
    assert est0["despachador"] == "automatico" and est0["segundos_por_decision"] == 30
    assert turno.ROTULO_DESPACHADOR in est0["rotulos"]
    r = avanzar(cliente, 60, id_turno)
    assert r.status_code == 200, r.text
    est = r.json()
    hechas = est["decisiones_avance"]
    assert hechas and est["metricas"]["decisiones_automaticas"] == len(
        [x for x in hechas if not x["pendiente"]])
    ultimas = est["ultimas_decisiones"]
    assert ultimas == list(reversed(hechas))[:20] and len(ultimas) <= 20
    d = ultimas[0]
    assert {"minuto", "id_llamada", "codigo", "moviles", "llegada_min", "cumple", "tipo_plan",
            "automatica", "pendiente"} <= set(d)
    assert d["automatica"] is True and est["despachador_libre_en"] >= d["minuto"]
    asignadas = {m["id_movil"] for x in hechas for m in x["moviles"]}
    assert any(m["id_movil"] in asignadas and m["estado"] != "DISPONIBLE" for m in est["flota"])
    assert est["metricas"]["despachadas"] == len([x for x in hechas if not x["pendiente"]])


def test_api_validaciones_y_cambio_de_modo_en_caliente(cliente, almacen):
    base = {"foto": "ESC-02", "n_llamadas": 5}
    for malo in ({"despachador": "robot"}, {"segundos_por_decision": 5},
                 {"segundos_por_decision": 601}):
        assert cliente.post("/api/turnos", json={**base, **malo}).status_code == 422
    id_turno, est = crear(cliente)
    assert est["despachador"] == "persona" and est["segundos_por_decision"] == 60
    r = cliente.post(f"/api/turnos/{id_turno}/despachador",
                     json={"despachador": "automatico", "segundos_por_decision": 20,
                           "desde_version": est["version"]})
    assert r.status_code == 200 and r.json()["despachador"] == "automatico"
    assert r.json()["segundos_por_decision"] == 20
    viejo = cliente.post(f"/api/turnos/{id_turno}/despachador",
                         json={"despachador": "persona", "desde_version": est["version"]})
    assert viejo.status_code == 409 and viejo.json()["codigo"] == "TURNO_CAMBIO"
    ok = cliente.post(f"/api/turnos/{id_turno}/avanzar",
                      json={"minutos": 5, "desde_version": r.json()["version"],
                            "llamadas_abiertas": ["T001"]})
    assert ok.status_code == 200
    malo = cliente.post(f"/api/turnos/{id_turno}/avanzar",
                        json={"minutos": 5, "desde_version": 99, "llamadas_abiertas": ["a b"]})
    assert malo.status_code == 422


def test_persona_decide_en_turno_automatico_y_queda_como_humana(cliente, almacen, ruta_registro):
    t = inyectar(almacen, [ll("T001", 1, "07"), ll("T002", 1.1, "07")])
    t.configurar_despachador("automatico", 60)
    avanzar(cliente, 3)                # decide T001 (1.0-2.0) y toma T002 (2.0-3.0): sigue ocupado
    assert [c["id_llamada"] for c in estado(cliente)["cola"]] == ["T002"]
    caso = cliente.get(f"/api/turnos/{ID}/llamadas/T002").json()
    movs = [{"id_movil": m["id_movil"], "rol": m["rol"]}
            for m in caso["recomendacion"]["alternativas"][0]["moviles"]]
    r = cliente.post(f"/api/turnos/{ID}/decisiones", json={
        "id_decision": "hum-1", "id_sesion": "ses-1", "id_llamada": "T002",
        "modalidad": "ASISTIDA", "segundos_decision": 8.0, "moviles": movs,
        "version_vista": caso["version"]})
    assert r.status_code == 201, r.text
    ultimas = r.json()["estado"]["ultimas_decisiones"]
    assert [(d["id_llamada"], d["automatica"]) for d in ultimas] == [("T002", False),
                                                                      ("T001", True)]
    assert registro.obtener("hum-1")["modalidad"] == "ASISTIDA"
    assert [f["modalidad"] for f in registro.listar()] == ["AUTOMATICA", "ASISTIDA"]
    with pytest.raises(casos.ErrorValidacion):    # la modalidad automática no la elige una persona
        t.decidir("x", "s", "T002", "AUTOMATICA", 1.0, [], "m")


def test_elige_tambien_un_plan_r04_si_es_la_n1(ruta_registro):
    t = turno.Turno("ESC-04", 200, 2026, "TUR-R04", despachador="automatico")
    d = next(x for x in t.avanzar(20) if not x["pendiente"])
    assert d["tipo_plan"] == "R04" and len(d["moviles"]) == 2 and d["automatica"]
    fila = registro.listar({"modalidad": "AUTOMATICA"})[0]
    assert fila["tipo_plan"] == "R04" and len(fila["moviles"]) == 2


# ------------------------------------------------------------ revisión: hallazgos corregidos

def _movil_de_tipo(tipo):
    return next(i for i, m in casos._catalogo().moviles.items() if m.tipo_movil == tipo)


def sin_flota(t):
    """Deja a todas las móviles fuera de servicio; devuelve las originales."""
    todas = dict(t._moviles)
    t._moviles = {i: MovilSim.inicial(i, "FUERA_SERVICIO", "Z-MED-10-03", None) for i in todas}
    return todas


def test_c1_sin_inversion_de_prioridad_con_una_movil_que_se_libera(ruta_registro):
    # T001 (03) llega sin móviles libres y queda pendiente (despertar a los 3 min); la única móvil
    # (fuera de servicio) vuelve en el minuto 3.0; T002 (06) llega a las 3.5, antes del reintento: la 03 va primero.
    t = auto([ll("T001", 1.0, "03"), ll("T002", 3.5, "06")], segundos=30)
    movil = _movil_de_tipo("TAB")
    t._moviles = {movil: MovilSim(movil, [Tramo(0.0, 3.0, "FUERA_SERVICIO", "Z-MED-10-03"),
                                          Tramo(3.0, None, "DISPONIBLE", "Z-MED-10-03")])}
    hechas = t.avanzar(20)
    asignadas = [d for d in hechas if not d["pendiente"]]
    assert asignadas and asignadas[0]["id_llamada"] == "T001"
    assert [m["id_movil"] for m in asignadas[0]["moviles"]] == [movil]
    pendientes = [d["id_llamada"] for d in hechas if d["pendiente"]]
    assert pendientes[0] == "T001" and "T002" in pendientes
    assert [c["id_llamada"] for c in t.estado()["cola"]] == ["T002"]


@pytest.mark.parametrize("foto,semilla", [("ESC-02", 2026), ("ESC-04", 7)])
def test_c1_la_llamada_tomada_es_la_primera_con_alternativas(ruta_registro, foto, semilla,
                                                             monkeypatch):
    inversiones = []
    original = turno.Turno._elegir_llamada

    def espia(self, t, excluidas):
        orden = [s.id_solicitud for s in self._cola_ordenada()]
        elegida = original(self, t, excluidas)
        if elegida is not None:
            antes = orden[:orden.index(elegida)]
            inversiones.extend(s for s in antes if s not in excluidas
                               and self._caso(s).recomendacion.alternativas)
        return elegida
    monkeypatch.setattr(turno.Turno, "_elegir_llamada", espia)
    a = turno.Turno(foto, 60, semilla, "TUR-C1", despachador="automatico")
    while not a.terminado:
        a.avanzar(60)
    assert inversiones == []


def test_la_particion_del_avance_no_cambia_nada_con_pendientes_reales(ruta_registro):
    a = turno.Turno("ESC-04", 120, 7, "TUR-PA", despachador="automatico")
    b = turno.Turno("ESC-04", 120, 7, "TUR-PB", despachador="automatico")
    pasos = [1, 7, 13, 2, 60, 3, 5]
    a.avanzar(60)
    a.avanzar(60)
    suma = 0
    for i in range(1000):
        if suma >= 120:
            break
        p = min(pasos[i % len(pasos)], 120 - suma)
        b.avanzar(p)
        suma += p
    assert a.reloj == b.reloj == 120
    assert any(d["pendiente"] for d in a._feed)           # hay pendientes de verdad
    assert resumen(a._feed) == resumen(b._feed)
    assert [c["id_llamada"] for c in a.estado()["cola"]] == [
        c["id_llamada"] for c in b.estado()["cola"]]


def test_i1_guarda_un_lote_y_no_persiste_las_pendientes_automaticas(ruta_registro, monkeypatch):
    lotes = []
    original = registro.guardar_lote
    monkeypatch.setattr(registro, "guardar_lote", lambda r: (lotes.append(len(r)), original(r))[1])
    t = auto([ll(f"T{i:03d}", i * 0.5, "07") for i in range(1, 7)], segundos=15)
    todas = sin_flota(t)
    t.avanzar(5)
    assert lotes == [] and registro.listar() == []        # solo pendientes: nada que guardar
    t._moviles = todas
    hechas = t.avanzar(30)
    n = len([d for d in hechas if not d["pendiente"]])
    assert n == 6 and lotes == [6]                         # un solo lote por avance
    assert len(registro.listar()) == 6
    assert all(f["tipo_plan"] != "PENDIENTE" for f in registro.listar())


def test_i2_conflicto_de_id_usa_el_siguiente_sufijo(ruta_registro, caplog):
    otro = casos.construir_registro(casos.abrir_caso("ESC-01-S01", 1), "AUTO-TUR-AUTO-T001-1",
                                    "otra-sesion", "ASISTIDA", 3.0, [], "ajena")
    registro.guardar(otro)
    t = auto([ll("T001", 1, "07")])
    with caplog.at_level("WARNING"):
        hechas = t.avanzar(10)
    assert [(d["id_llamada"], d["pendiente"]) for d in hechas] == [("T001", False)]
    assert hechas[0]["id_decision"] == "AUTO-TUR-AUTO-T001-2"
    assert registro.obtener("AUTO-TUR-AUTO-T001-2")["modalidad"] == "AUTOMATICA"
    assert "Conflicto de identificador" in caplog.text
    assert t.estado()["cola"] == []


def test_i2_ids_agotados_no_atascan_el_turno(ruta_registro):
    for k in range(1, 8):
        registro.guardar(casos.construir_registro(
            casos.abrir_caso("ESC-01-S01", 1), f"AUTO-TUR-AUTO-T001-{k}", f"ajena-{k}",
            "ASISTIDA", 3.0, [], "ajena"))
    t = auto([ll("T001", 1, "07"), ll("T002", 1.1, "07")])
    hechas = t.avanzar(15)
    assert [d["id_llamada"] for d in hechas if not d["pendiente"]] == ["T002"]
    cola = t.estado()["cola"]
    assert [c["id_llamada"] for c in cola] == ["T001"]
    assert "conflicto de identificadores" in cola[0]["observacion"]
    t.avanzar(15)                                          # y el turno sigue avanzando
    assert t.reloj == 30


def test_i2_la_api_rechaza_ids_reservados(cliente, almacen):
    inyectar(almacen, [ll("T001", 1, "07")])
    base = {"id_solicitud": "ESC-01-S01", "orden": 1, "modalidad": "ASISTIDA",
            "segundos_decision": 5, "moviles": [], "motivo": "x"}
    for campo, valor in (("id_decision", "AUTO-algo"), ("id_sesion", "auto-sesion")):
        cuerpo = {"id_decision": "d-1", "id_sesion": "s-1", **base, campo: valor}
        r = cliente.post("/api/decisiones", json=cuerpo)
        assert r.status_code == 422, r.text
        assert "reservados al despachador simulado" in r.json()["detail"]
    avanzar(cliente, 2)
    caso = cliente.get(f"/api/turnos/{ID}/llamadas/T001").json()
    r = cliente.post(f"/api/turnos/{ID}/decisiones", json={
        "id_decision": "AUTO-TUR-PRUEBA-T001-1", "id_sesion": "s", "id_llamada": "T001",
        "modalidad": "ASISTIDA", "segundos_decision": 5, "moviles": [], "motivo": "x",
        "version_vista": caso["version"]})
    assert r.status_code == 422 and "reservados" in r.json()["detail"]
    assert registro.listar() == []


def test_i3_fallo_del_registro_en_el_avance_503_y_reintento(cliente, almacen, monkeypatch):
    llamadas = [ll("T001", 1, "07"), ll("T002", 1.5, "03"), ll("T003", 2, "01")]
    control = auto(llamadas, id_turno="TUR-CONTROL")
    control.avanzar(20)
    esperado = resumen(control._feed)
    t = turno.Turno("ESC-02", 3, 1, ID, llamadas=llamadas, despachador="automatico")
    almacen.agregar(t)
    original = registro._anexar
    intentos = {"n": 0}

    def falla_una_vez(ruta, filas):
        intentos["n"] += 1
        if intentos["n"] == 1:
            raise OSError("disco lleno")
        original(ruta, filas)
    monkeypatch.setattr(registro, "_anexar", falla_una_vez)
    antes = estado(cliente)
    r = avanzar(cliente, 20)
    assert r.status_code == 503 and r.json()["codigo"] == "ERROR_ESCRITURA"
    despues = estado(cliente)
    assert despues["reloj"]["minuto"] == antes["reloj"]["minuto"] == 0
    assert despues["version"] == antes["version"] + 1       # la versión sube aunque se deshaga
    assert [c["id_llamada"] for c in despues["cola"]] == [c["id_llamada"] for c in antes["cola"]]
    assert despues["ultimas_decisiones"] == [] and despues["metricas"]["despachadas"] == 0
    assert registro.listar({"id_sesion": f"AUTO-{ID}"}) == []
    r = avanzar(cliente, 20)
    assert r.status_code == 200, r.text
    assert resumen(list(reversed(r.json()["ultimas_decisiones"]))) == esperado
    assert len(registro.listar({"id_sesion": f"AUTO-{ID}"})) == len(esperado)


def test_i3_registro_ocupado_503_con_retry_after(cliente, almacen, monkeypatch):
    inyectar(almacen, [ll("T001", 1, "07")]).configurar_despachador("automatico", 30)

    def ocupado(_filas):
        raise registro.ErrorCandado("ocupado")
    monkeypatch.setattr(registro, "guardar_lote", ocupado)
    r = avanzar(cliente, 10)
    assert r.status_code == 503 and r.json()["codigo"] == "REGISTRO_OCUPADO"
    assert r.headers["Retry-After"] == "1"


def test_i4_la_espera_incluye_el_tiempo_de_decision(ruta_registro):
    t = auto([ll("T001", 1.0, "01")], segundos=90)
    t.avanzar(10)
    e = t.estado()
    assert e["metricas"]["por_codigo"]["01"]["espera_asignacion_media_min"] == pytest.approx(1.5)
    d = e["ultimas_decisiones"][0]
    assert d["minuto"] == pytest.approx(2.5) and d["espera_min"] == pytest.approx(1.5)
    # con 150 s de decisión la asignación llega a los 2.5 min de espera: excede la meta R02 de 2 min
    lento = auto([ll("T001", 1.0, "01")], segundos=150, id_turno="TUR-LENTO")
    lento.avanzar(10)
    fila = lento.estado()["metricas"]["por_codigo"]["01"]
    assert fila["cumplen_r02"] == 0 and fila["denominador_r02"] == 1


def test_prorroga_y_fin_de_turno_con_el_despachador_automatico(ruta_registro):
    t = auto([ll("T001", 238, "07"), ll("T002", 239.5, "03")], segundos=60)
    todas = sin_flota(t)
    while t.reloj < 240 - 1e-9:
        t.avanzar(60)
    e = t.estado()
    assert e["reloj"]["prorroga"] and not e["terminado"] and e["reloj"]["limite_min"] == 300
    t._moviles = todas                                     # la flota vuelve en la prórroga
    t.avanzar(30)
    hechas = [d for d in t._feed if not d["pendiente"]]
    assert {d["id_llamada"] for d in hechas} == {"T001", "T002"}
    e = t.estado()
    assert e["terminado"] and e["cola"] == [] and e["reloj"]["minuto"] < 300
    with pytest.raises(casos.ErrorEstado):
        t.avanzar(5)
    # y si no hay móviles, la prórroga termina en el minuto 300
    s = auto([ll("T001", 238, "07")], segundos=60, id_turno="TUR-SIN")
    sin_flota(s)
    while not s.terminado:
        s.avanzar(60)
    assert s.reloj == 300 and [c["id_llamada"] for c in s.estado()["cola"]] == ["T001"]


def test_cambio_de_modo_con_el_despachador_ocupado(ruta_registro):
    t = auto([ll("T001", 1, "07")], segundos=120)
    t.avanzar(2)                                           # tomó T001 en 1.0: ocupado hasta 3.0
    assert t.estado()["despachador_libre_en"] == pytest.approx(3.0)
    v = t.version
    t.configurar_despachador("automatico", 120)            # mismo modo: no hace nada
    assert t.version == v
    t.configurar_despachador("persona")
    t.configurar_despachador("automatico", 120)            # no queda libre antes de tiempo
    assert t.estado()["despachador_libre_en"] == pytest.approx(3.0)
    assert t.avanzar(2) == []                              # a las 3.0 la toma de nuevo (hasta 5.0)
    hechas = t.avanzar(2)
    assert [(d["id_llamada"], round(d["minuto"], 3)) for d in hechas] == [("T001", 5.0)]
    assert registro.listar()[0]["minuto_decision"] == pytest.approx(5.0)


def test_configurar_sobre_turno_terminado_es_409(cliente, almacen):
    t = inyectar(almacen, [])
    while not t.terminado:
        t.avanzar(60)
    r = cliente.post(f"/api/turnos/{ID}/despachador", json={
        "despachador": "automatico", "desde_version": t.version})
    assert r.status_code == 409 and r.json()["codigo"] == "TURNO_TERMINADO"


def test_llamadas_abiertas_por_la_api_y_su_limite(cliente, almacen):
    t = inyectar(almacen, [ll("T001", 1, "07")])
    t.configurar_despachador("automatico", 30)

    def avance(abiertas):
        return cliente.post(f"/api/turnos/{ID}/avanzar", json={
            "minutos": 10, "desde_version": estado(cliente)["version"],
            "llamadas_abiertas": abiertas})
    r = avance(["T001"])
    assert r.status_code == 200 and r.json()["decisiones_avance"] == []
    assert [c["id_llamada"] for c in r.json()["cola"]] == ["T001"]
    r = avance([])
    assert [d["id_llamada"] for d in r.json()["decisiones_avance"]] == ["T001"]
    r = avance([f"T{i:03d}" for i in range(turno.MAX_ABIERTAS + 1)])
    assert r.status_code == 422


def test_la_persona_abre_la_llamada_mientras_el_despachador_decide(ruta_registro):
    t = auto([ll("T001", 1, "07"), ll("T002", 1.1, "07")], segundos=120)
    t.avanzar(2)                                           # decide T001 hasta 3.0
    hechas = t.avanzar(5, llamadas_abiertas=["T001"])      # la persona la abrió: la suelta
    assert [d["id_llamada"] for d in hechas] == ["T002"]
    assert [c["id_llamada"] for c in t.estado()["cola"]] == ["T001"]


def test_segundos_por_decision_estricto_en_la_api(cliente, almacen):
    r = cliente.post("/api/turnos", json={"foto": "ESC-02", "n_llamadas": 5,
                                          "segundos_por_decision": "30"})
    assert r.status_code == 422
    id_turno, est = crear(cliente)
    r = cliente.post(f"/api/turnos/{id_turno}/despachador", json={
        "despachador": "automatico", "segundos_por_decision": "30",
        "desde_version": est["version"]})
    assert r.status_code == 422


def test_m2_si_la_n1_no_aplica_prueba_la_siguiente_o_queda_pendiente(ruta_registro, monkeypatch):
    t = auto([ll("T001", 1, "07")])
    original = casos.evaluar_eleccion
    visto = []

    def evalua(caso, elegidas):
        visto.append(elegidas)
        if elegidas == visto[0]:   # la n.º 1 falla; la siguiente aplica
            raise casos.ErrorValidacion("no aplicable")
        return original(caso, elegidas)
    monkeypatch.setattr(casos, "evaluar_eleccion", evalua)
    hechas = t.avanzar(10)
    d = next(x for x in hechas if not x["pendiente"])
    assert "n.º 2" in d["motivo"] and d["moviles"]
    # ninguna aplica: pendiente con el motivo nuevo
    n = auto([ll("T001", 1, "07")], id_turno="TUR-NINGUNA")

    def nunca(_caso, _elegidas):
        raise casos.ErrorValidacion("no")
    monkeypatch.setattr(casos, "evaluar_eleccion", nunca)
    hechas = n.avanzar(5)
    assert [(d["pendiente"], d["motivo"]) for d in hechas] == [
        (True, "Ninguna recomendación aplicable en este momento (despachador simulado)")]
