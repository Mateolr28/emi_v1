"""F3: banco de reproducción de los escenarios de referencia (datos reales de datos/entrada)."""
import csv
import shutil
import statistics
from datetime import datetime

import pytest

from app import banco, reglas, simulador
from app.banco import MovilSim, Simulador
from app.catalogo import RUTA_ENTRADA, cargar_catalogo
from app.escenarios import instante_de_escenario, leer_csv
from app.metricas import Llegada

# Filas de referencia cuyo viaje recalculado no coincide con la hoja (id_solicitud, orden).
# Vacío: las 64 filas coinciden (incluida ESC-02-S10 con 70,9: es real, no un error).
DISCREPANCIAS_CONOCIDAS: set[tuple[str, int]] = set()

# Las siete filas con orden > 1 y su tipo de punto (asociado a su fila, no a su posición)
TIPOS_SEGUNDA_FILA = {
    ("ESC-03-S03", 2): banco.APOYO_MEDICO,
    ("ESC-04-S01", 2): banco.PLAN_AMBULANCIA,
    ("ESC-05-S01", 2): banco.PLAN_AMBULANCIA,
    ("ESC-06-S01", 2): banco.TRASLADO,
    ("ESC-12-S02", 2): banco.PLAN_AMBULANCIA,
    ("ESC-12-S01", 2): banco.REASIGNACION,
    ("ESC-13-S02", 2): banco.PLAN_AMBULANCIA,
}


@pytest.fixture(scope="module")
def cat():
    return cargar_catalogo()


@pytest.fixture(scope="module")
def duraciones():
    return banco.calcular_duraciones()


@pytest.fixture(scope="module")
def sims(cat, duraciones):
    """Un simulador ya ejecutado por (política, escenario)."""
    out = {}
    for pol in banco.POLITICAS:
        for esc in banco.ids_escenarios():
            s = Simulador(esc, pol, cat, None, duraciones)
            s.ejecutar()
            out[(pol, esc)] = s
    return out


@pytest.fixture(scope="module")
def bancos(sims):
    res = {}
    for pol in banco.POLITICAS:
        r = banco.ResultadoBanco(pol)
        for esc in banco.ids_escenarios():
            parcial = sims[(pol, esc)].resultado()
            r.puntos += parcial.puntos
            r.solicitudes += parcial.solicitudes
            r.traslados += parcial.traslados
        res[pol] = r
    return res


def _puntos(bancos, politica, id_escenario):
    return [p for p in bancos[politica].puntos if p.id_escenario == id_escenario]


def _punto(bancos, politica, id_solicitud, orden=1):
    esc = id_solicitud.rsplit("-S", 1)[0]
    return next(p for p in _puntos(bancos, politica, esc)
                if p.id_solicitud == id_solicitud and p.orden == orden)


def _sim(esc, politica, cat, duraciones):
    return Simulador(esc, politica, cat, None, duraciones)


# ----------------------------------------------------------------- validación clave

def test_viaje_recalculado_coincide_con_la_hoja(cat):
    zonas = {r["id_solicitud"]: r["id_zona"] for r in leer_csv(RUTA_ENTRADA / "solicitudes.csv")}
    filas = leer_csv(RUTA_ENTRADA / "decision_despachador.csv")
    assert len(filas) == 64
    malas = []
    for f in filas:
        instante = instante_de_escenario(f["id_escenario"], float(f["minuto_asignacion"]))
        calc = banco.viaje_hoja_recalculado(f, zonas[f["id_solicitud"]], cat, instante)
        hoja = float(f["tiempo_estimado_llegada_min"])
        clave = (f["id_solicitud"], int(f["orden_movil"]))
        if calc is None or abs(calc - hoja) > 0.15:
            malas.append((clave, hoja, calc))
    nuevas = [m for m in malas if m[0] not in DISCREPANCIAS_CONOCIDAS]
    assert not nuevas, f"Discrepancias de viaje (solicitud, orden, hoja, recalculado): {nuevas}"


def test_esc02_s10_70_9_es_real(cat):
    # Norte -> Envigado en hora pico: valle × factor de las 18 h = 70,9 min.
    f = next(f for f in leer_csv(RUTA_ENTRADA / "decision_despachador.csv")
             if f["id_solicitud"] == "ESC-02-S10")
    instante = instante_de_escenario("ESC-02", float(f["minuto_asignacion"]))
    calc = banco.viaje_hoja_recalculado(f, "Z-ENV-03", cat, instante)
    assert calc == pytest.approx(70.9, abs=0.15)


# --------------------------------------------------------------------- duraciones

def test_duracion_es_mediana_sin_atipicas_ni_sin_liberacion(duraciones):
    vals = []
    for r in leer_csv(RUTA_ENTRADA / "participaciones.csv"):
        if (r["tipo_movil"] == "VMD" and r["clasificacion_final"] == "03"
                and r["llegada_atipica"] != "True" and r["fecha_hora_llegada"]
                and r["fecha_hora_liberacion"]):
            d = (datetime.fromisoformat(r["fecha_hora_liberacion"])
                 - datetime.fromisoformat(r["fecha_hora_llegada"])).total_seconds() / 60
            if d >= 0:
                vals.append(d)
    minutos, origen = duraciones.de("VMD", "03")
    assert minutos == pytest.approx(statistics.median(vals))
    assert "mediana histórica" in origen


def test_duracion_sin_combinacion_usa_mediana_por_tipo(duraciones):
    minutos, origen = duraciones.de("VMD", "99")
    assert minutos == duraciones.por_tipo["VMD"]
    assert "sin datos" in origen
    with pytest.raises(KeyError):
        duraciones.de("XXX", "01")


# ---------------------------------------------------------------- línea de tiempo

def test_movil_asignada_pasa_por_ruta_atencion_y_libre():
    mov = MovilSim.inicial("MOV-X", "DISPONIBLE", "Z-A", 0.0)
    assert mov.asignar(5, 5, 15, 40, "Z-B", "S1", "03") == (None, [])
    e = mov.estado_en(10)
    assert (e.estado, e.id_zona_actual, e.codigo_servicio_actual) == ("EN_RUTA", "Z-A", "03")
    e = mov.estado_en(20)
    assert (e.estado, e.id_zona_actual, e.min_para_liberarse) == ("EN_ATENCION", "Z-B", 20)
    e = mov.estado_en(40)
    assert (e.estado, e.id_zona_actual) == ("DISPONIBLE", "Z-B")


def test_intervalos_semiabiertos_cambio_de_estado_exacto_en_el_minuto():
    mov = MovilSim.inicial("MOV-X", "DISPONIBLE", "Z-A", 0.0)
    mov.asignar(5, 5, 15, 40, "Z-B", "S1", "03")
    # llegada exactamente en el minuto: ya está en sitio (no EN_RUTA con 0 min restantes)
    assert mov.estado_en(15).estado == "EN_ATENCION"
    assert mov.en_sitio("S1", 15) and not mov.en_sitio("S1", 14.99)
    # liberación exactamente en el minuto: ya está libre; en_sitio y estado_en coinciden
    assert not mov.en_sitio("S1", 40)
    assert mov.estado_en(40).estado == "DISPONIBLE"
    assert mov.estado_en(39.99).estado == "EN_ATENCION"
    # una ocupada inicial que se libera justo en el minuto de decisión se ofrece como libre
    ocupada = MovilSim.inicial("MOV-Y", "EN_ATENCION", "Z-A", 10.0)
    assert ocupada.estado_en(10).estado == "DISPONIBLE"
    assert ocupada.estado_en(9.5).min_para_liberarse == pytest.approx(0.5)


def test_llegada_igual_al_objetivo_cumple():
    assert Llegada(15.0, 15.0).cumple
    assert not Llegada(15.01, 15.0).cumple


def test_movil_ocupada_asignada_queda_reservada_y_liberar_corre_la_reserva():
    mov = MovilSim.inicial("MOV-X", "EN_ATENCION", "Z-A", 22.0)
    mov.asignar(1, 22, 34, 80, "Z-B", "S1", "01")
    assert mov.reserva_en(5) == "S1"
    assert mov.reserva_en(30) is None  # ya está en ruta
    assert mov.liberar(20)[0] == "liberada"  # se libera 2 min antes: la salida se corre
    assert mov.estado_en(19).estado == "EN_ATENCION"
    assert mov.estado_en(20).estado == "EN_RUTA"
    assert mov.estado_en(32).estado == "EN_ATENCION"


def test_liberar_una_movil_ya_libre_segun_la_mediana_no_alarga():
    mov = MovilSim.inicial("MOV-X", "DISPONIBLE", "Z-A", 0.0)
    mov.asignar(0, 0, 10, 30, "Z-B", "S1", "03")
    resultado, desde = mov.liberar(50)  # la mediana la daba libre desde el min 30
    assert (resultado, desde) == ("ya_libre", 30)
    assert mov.estado_en(40).estado == "DISPONIBLE"  # no se alarga retroactivamente


def test_cancelar_deja_la_movil_disponible_en_la_zona_de_la_solicitud():
    mov = MovilSim.inicial("MOV-X", "DISPONIBLE", "Z-A", 0.0)
    mov.asignar(1, 1, 20, 50, "Z-B", "S1", "07")
    assert mov.cancelar("S1", 9, "Z-B")
    e = mov.estado_en(10)
    assert (e.estado, e.id_zona_actual) == ("DISPONIBLE", "Z-B")
    assert not mov.cancelar("S1", 11, "Z-B")


def test_cancelar_reserva_futura_vuelve_a_la_ocupacion_previa():
    mov = MovilSim.inicial("MOV-X", "EN_ATENCION", "Z-A", 22.0)
    mov.asignar(1, 22, 34, 80, "Z-B", "S1", "01")
    assert mov.cancelar("S1", 5, "Z-B")  # la salida (min 22) era futura
    e = mov.estado_en(10)
    assert (e.estado, e.min_para_liberarse) == ("EN_ATENCION", 12)
    e = mov.estado_en(23)
    assert (e.estado, e.id_zona_actual) == ("DISPONIBLE", "Z-A")  # no se mueve a Z-B


def test_cancelar_reserva_restaura_la_liberacion_desconocida():
    mov = MovilSim.inicial("MOV-X", "EN_ATENCION", "Z-A", None)
    mov.asignar(1, 5, 15, 40, "Z-B", "S1", "01")  # asume que sale en 5: fin deja de ser None
    assert mov.estado_en(3).min_para_liberarse == 2
    assert mov.cancelar("S1", 3, "Z-B")
    e = mov.estado_en(100)
    assert (e.estado, e.min_para_liberarse) == ("EN_ATENCION", None)  # vuelve a desconocida
    assert len(mov.tramos) == 1


def test_asignar_devuelve_las_reservas_posteriores_eliminadas():
    mov = MovilSim.inicial("MOV-X", "EN_ATENCION", "Z-A", 22.0)
    mov.asignar(1, 22, 34, 80, "Z-B", "S1", "01")  # reserva para S1
    desviada, eliminadas = mov.asignar(5, 22, 40, 90, "Z-C", "S2", "01")
    assert desviada is None and eliminadas == ["S1"]
    assert all(t.id_solicitud != "S1" for t in mov.tramos)


def test_retener_devuelve_las_reservas_posteriores_eliminadas():
    mov = MovilSim.inicial("MOV-X", "DISPONIBLE", "Z-A", 0.0)
    mov.asignar(0, 0, 20, 40, "Z-B", "S1", "03")
    mov.asignar(30, 40, 50, 70, "Z-C", "S2", "03")  # S1 sigue en sitio hasta 40: S2 reservada
    assert mov.reserva_en(30) == "S2"
    assert mov.retener(30, "S1") == ["S2"]
    e = mov.estado_en(35)
    assert (e.estado, e.min_para_liberarse) == ("EN_ATENCION", None)
    assert all(t.id_solicitud != "S2" for t in mov.tramos)


def test_reabrir_atencion_terminada_si_sigue_libre_y_sin_compromisos():
    mov = MovilSim.inicial("MOV-X", "DISPONIBLE", "Z-A", 0.0)
    mov.asignar(0, 0, 10, 30, "Z-B", "S1", "03")
    assert mov.atendio_en_sitio("S1", 40) and not mov.en_sitio("S1", 40)
    assert mov.reabrir("S1", 40)
    assert mov.estado_en(45).estado == "EN_ATENCION" and mov.estado_en(45).min_para_liberarse is None
    assert mov.estado_en(35).estado == "DISPONIBLE"  # el pasado no cambia
    # comprometida con otra solicitud: no se puede reabrir
    otra = MovilSim.inicial("MOV-Z", "DISPONIBLE", "Z-A", 0.0)
    otra.asignar(0, 0, 10, 30, "Z-B", "S1", "03")
    otra.asignar(35, 35, 45, 60, "Z-C", "S2", "03")
    assert not otra.reabrir("S1", 40)


def test_aplicar_con_reserva_posterior_devuelve_la_solicitud_a_la_cola(cat, duraciones):
    sim = _sim("ESC-04", "referencia", cat, duraciones)
    s1, s2 = sim.solicitudes["ESC-04-S01"], sim.solicitudes["ESC-04-S02"]
    punto = banco.Punto("ESC-04", "ESC-04-S02", 1, 15, banco.PRINCIPAL, "03", "ATENCION", "MOV-013")
    a1, _ = sim._evaluar_referencia("MOV-013", s1, 14, "01", None)
    sim._aplicar(a1, s1, 14, punto)  # MOV-013 sigue ocupada hasta el min 22: queda reservada
    assert sim.moviles["MOV-013"].reserva_en(15) == "ESC-04-S01"
    a2, _ = sim._evaluar_referencia("MOV-013", s2, 15, "03", None)
    sim._aplicar(a2, s2, 15, punto)  # la asignación a S02 borraría la reserva de S01
    assert "ESC-04-S01" in sim.en_cola
    assert ("ESC-04-S01", "MOV-013") not in sim._asignadas
    assert any("ESC-04-S01 vuelve a la cola" in o for o in punto.observaciones)


# ------------------------------------------------------------------- escenarios

def test_esc04_motor_plan_r04_y_segunda_fila_ya_cubierta(bancos):
    p1, _p2, p3 = _puntos(bancos, "motor", "ESC-04")
    assert (p1.minuto, p1.orden) == (1, 1)
    assert p1.moviles_plan_motor == ["MOV-016", "MOV-013"]
    assert "R04" in p1.reglas_motor
    assert (p3.minuto, p3.orden, p3.movil_referencia) == (22, 2, "MOV-013")
    assert p3.ya_cubierto_por_plan and "ya cubierto por el plan" in p3.observaciones
    assert p3.movil_motor == "MOV-013" and p3.coincide


@pytest.mark.parametrize("politica", banco.POLITICAS)
def test_esc04_segunda_movil_ya_cubierta_no_cuenta_km_dos_veces(bancos, politica):
    p1 = _punto(bancos, politica, "ESC-04-S01", 1)
    p3 = _punto(bancos, politica, "ESC-04-S01", 2)
    assert p3.tipo_punto == banco.PLAN_AMBULANCIA
    assert p3.ya_cubierto_por_plan and p3.coincide and p3.movil_motor == "MOV-013"
    assert p3.km_motor is None and p3.costo_motor is None
    # el punto principal suma las dos móviles del plan R04 (VMD + ambulancia)
    plan = p1.recomendacion.alternativas[0]
    assert len(plan.asignaciones) == 2
    assert p1.km_motor == pytest.approx(sum(a.distancia_km for a in plan.asignaciones))
    assert p1.costo_motor == pytest.approx(plan.costo_total)
    # la referencia sí cuenta sus dos móviles, una en cada fila
    assert p1.km_ref is not None and p3.km_ref is not None


def test_esc04_motor_no_duplica_la_asignacion_de_la_ambulancia(sims):
    sim = sims[("motor", "ESC-04")]
    tramos_ruta = [t for t in sim.moviles["MOV-013"].tramos
                   if t.estado == "EN_RUTA" and t.id_solicitud == "ESC-04-S01"]
    assert len(tramos_ruta) == 1


@pytest.mark.parametrize("politica", banco.POLITICAS)
def test_esc12_segunda_fila_con_principal_ambulancia_no_cuenta_ni_coincide(bancos, politica):
    # El motor recomienda solo MOV-013 (ambulancia): la fila PLAN_AMBULANCIA de la referencia
    # (MOV-013) no es una segunda móvil que el motor haya mandado.
    p1 = _punto(bancos, politica, "ESC-12-S02", 1)
    p2 = _punto(bancos, politica, "ESC-12-S02", 2)
    assert p2.tipo_punto == banco.PLAN_AMBULANCIA and p2.movil_referencia == "MOV-013"
    assert p1.moviles_plan_motor == ["MOV-013"]
    assert p2.km_motor is None and p2.costo_motor is None
    assert not p2.coincide and p2.movil_motor is None
    assert p1.km_motor == pytest.approx(p1.parte_motor.distancia_km)


@pytest.mark.parametrize("politica", banco.POLITICAS)
def test_esc12_s01_cuenta_una_vez_con_la_llegada_del_reemplazo(bancos, politica):
    entradas = [s for s in bancos[politica].solicitudes if s.id_solicitud == "ESC-12-S01"]
    assert len(entradas) == 1
    assert sum(s.id_escenario == "ESC-12" for s in bancos[politica].solicitudes) == 2
    s = entradas[0]
    p_prin = _punto(bancos, politica, "ESC-12-S01", 1)
    p_rea = _punto(bancos, politica, "ESC-12-S01", 2)
    assert p_rea.tipo_punto == banco.REASIGNACION
    # referencia: la llegada es la del reemplazo (MOV-005), no la de MOV-004 desviada
    assert s.ref.minuto == pytest.approx(p_rea.llegada_ref_recalculada_min)
    assert s.ref.minuto != pytest.approx(p_prin.llegada_ref_recalculada_min)
    if politica == "referencia":
        assert s.motor.minuto == pytest.approx(p_rea.llegada_motor_min)
    else:
        # el motor no desvió: la REASIGNACION se ignora («conserva») y no repite la llegada
        assert p_rea.llegada_motor_min is None and p_rea.cumple_motor is None
        assert p_rea.km_motor is None
        assert "conserva su móvil" in " ".join(p_rea.observaciones)
        assert s.motor.minuto == pytest.approx(p_prin.llegada_motor_min)


def test_esc12_estado_en_ruta_con_codigo_de_servicio(cat, duraciones):
    ref = _sim("ESC-12", "referencia", cat, duraciones)
    ref.ejecutar(hasta=6)
    e = ref.estado_movil("MOV-004", 6)
    assert (e.estado, e.codigo_servicio_actual) == ("EN_RUTA", "03")
    assert e.id_zona_actual == "Z-MED-10-02"  # zona de origen
    motor = _sim("ESC-12", "motor", cat, duraciones)
    motor.ejecutar(hasta=6)
    en_ruta = [e for e in motor.flota(6) if e.estado == "EN_RUTA"]
    assert len(en_ruta) == 1 and en_ruta[0].codigo_servicio_actual == "03"


def test_esc12_referencia_aplica_el_desvio(cat, duraciones):
    sim = _sim("ESC-12", "referencia", cat, duraciones)
    sim.ejecutar(hasta=7)
    assert "ESC-12-S01" in sim.en_cola
    e = sim.estado_movil("MOV-004", 7)
    assert e.estado == "EN_RUTA" and e.codigo_servicio_actual == "02"
    sim.ejecutar(hasta=8)
    assert "ESC-12-S01" not in sim.en_cola  # la reasignó a MOV-005


def test_esc13_motor_cuenta_los_km_de_la_ambulancia_del_plan_r04(bancos, sims):
    p = _punto(bancos, "motor", "ESC-13-S01", 1)
    assert p.moviles_plan_motor == ["MOV-009", "MOV-019"] and "R04" in p.reglas_motor
    plan = p.recomendacion.alternativas[0]
    d_vmd, d_amb = (a.distancia_km for a in plan.asignaciones)
    assert d_amb > 0 and p.km_motor == pytest.approx(d_vmd + d_amb)  # MOV-019 sí cuenta
    assert p.costo_motor == pytest.approx(plan.costo_total)
    aplicadas = {(s, a.id_movil) for s, a in sims[("motor", "ESC-13")].aplicaciones}
    assert ("ESC-13-S01", "MOV-019") in aplicadas


def test_esc14_cancelacion_libera_a_mov011(cat, duraciones):
    sim = _sim("ESC-14", "referencia", cat, duraciones)
    sim.ejecutar(hasta=8)
    assert sim.estado_movil("MOV-011", 8).estado == "EN_RUTA"
    sim.ejecutar(hasta=9)
    e = sim.estado_movil("MOV-011", 9)
    assert (e.estado, e.id_zona_actual) == ("DISPONIBLE", "Z-MED-16-03")  # «queda libre en Belén»
    assert "ESC-14-S01" in sim.cerradas


def test_esc07_codigo_vigente_cambia_en_el_minuto_25(cat, duraciones):
    sim = _sim("ESC-07", "referencia", cat, duraciones)
    sim.ejecutar(hasta=24)
    assert sim.codigo_vigente("ESC-07-S01", 24) == "07"
    sim.ejecutar(hasta=25)
    assert sim.codigo_vigente("ESC-07-S01", 25) == "02"
    assert sim.codigo_vigente("ESC-07-S01", 40) == "02"
    sim.ejecutar()
    p = next(p for p in sim.resultados if p.id_solicitud == "ESC-07-S01" and p.minuto == 26)
    assert p.codigo_vigente == "02"  # el punto de S01 al minuto 26 ya usa 02


@pytest.mark.parametrize("politica", banco.POLITICAS)
def test_esc06_traslado_medido_desde_la_reclasificacion(bancos, sims, politica):
    sim = sims[(politica, "ESC-06")]
    assert len(sim.necesidades) == 1
    nec = sim.necesidades[0]
    assert (nec.id_solicitud, nec.rol, nec.minuto) == ("ESC-06-S01", reglas.ROL_TRASLADO, 32)
    assert nec.cubierta and nec.retenida
    p = _punto(bancos, politica, "ESC-06-S01", 2)
    assert p.tipo_punto == banco.TRASLADO and p.minuto == 33
    # llegada medida desde la reclasificación (min 32), no desde la solicitud
    assert p.llegada_ref_recalculada_min == pytest.approx(1 + p.viaje_ref_estado_min)
    assert p.asig_ref.desde_solicitud_min == pytest.approx(p.llegada_ref_recalculada_min + 32)
    assert [t.id_solicitud for t in bancos[politica].traslados] == ["ESC-06-S01"]
    tr = bancos[politica].traslados[0]
    assert tr.minuto_reclasificacion == 32
    assert tr.ref.minuto == pytest.approx(p.llegada_ref_recalculada_min) and tr.ref.objetivo == 15
    # el TRASLADO no cuenta como solicitud de la media general
    assert sum(s.id_escenario == "ESC-06" for s in bancos[politica].solicitudes) == 2


def test_esc06_necesidad_traslado_solo_con_ambulancias(cat, duraciones):
    sim = _sim("ESC-06", "referencia", cat, duraciones)
    sim.ejecutar(hasta=31)
    assert not sim.necesidades
    sim.ejecutar(hasta=32)
    assert len(sim.necesidades) == 1
    nec = sim.necesidades[0]
    assert (nec.id_solicitud, nec.rol, nec.minuto, nec.id_movil_vmd) == (
        "ESC-06-S01", reglas.ROL_TRASLADO, 32, "MOV-011")
    rec = sim.recomendar_traslado(nec, 32)
    assert rec.alternativas
    for alt in rec.alternativas:
        for a in alt.asignaciones:
            assert a.tipo_movil in reglas.TIPOS_AMBULANCIA and a.rol == reglas.ROL_TRASLADO
            # medida desde la reclasificación: 32 min menos que desde la solicitud
            assert a.desde_solicitud_min == pytest.approx(a.llegada_min + 32)
    assert all(d.motivo for d in rec.descartadas)
    assert any(d.id_movil == "MOV-011" for d in rec.descartadas)  # la VMD no es candidata
    # la VMD sigue en sitio hasta que llegue la ambulancia
    assert sim.estado_movil("MOV-011", 32).estado == "EN_ATENCION"
    assert sim.estado_movil("MOV-011", 32).min_para_liberarse is None


def test_esc06_vmd_se_libera_cuando_llega_la_ambulancia(sims):
    sim = sims[("referencia", "ESC-06")]
    traslado = next(p for p in sim.resultados if p.tipo_punto == banco.TRASLADO)
    assert (traslado.minuto, traslado.movil_referencia) == (33, "MOV-010")
    llegada = 33 + traslado.viaje_ref_estado_min
    assert sim.estado_movil("MOV-011", llegada - 0.1).estado == "EN_ATENCION"
    assert sim.estado_movil("MOV-011", llegada + 0.1).estado == "DISPONIBLE"
    assert sim.necesidades[0].cubierta


def test_traslado_sin_necesidad_abierta_se_observa_y_no_se_mide(cat, duraciones):
    sim = _sim("ESC-06", "referencia", cat, duraciones)
    sim.ejecutar(hasta=31)
    fila = next(f for f in leer_csv(RUTA_ENTRADA / "decision_despachador.csv")
                if f["id_solicitud"] == "ESC-06-S01" and f["orden_movil"] == "2")
    p = sim._decidir(fila, 31)  # antes de la reclasificación: no hay VMD retenida
    assert any("sin necesidad de traslado" in o for o in p.observaciones)
    assert p.cumple_ref is None and p.cumple_motor is None
    assert not sim.traslados


def test_esc08_a_la_baja_no_crea_necesidad_y_mov006_se_libera_en_28(cat, duraciones):
    sim = _sim("ESC-08", "referencia", cat, duraciones)
    sim.ejecutar(hasta=20)
    assert not sim.necesidades
    assert sim.codigo_vigente("ESC-08-S01", 20) == "07"
    assert sim.estado_movil("MOV-006", 27).estado == "EN_ATENCION"
    sim.ejecutar(hasta=28)
    e = sim.estado_movil("MOV-006", 28)
    assert (e.estado, e.id_zona_actual) == ("DISPONIBLE", "Z-MED-14-03")


def test_esc09_cancelacion_sin_movil_cierra_la_solicitud(cat, duraciones):
    sim = _sim("ESC-09", "referencia", cat, duraciones)
    sim.ejecutar(hasta=70)
    assert "ESC-09-S11" in sim.cerradas
    assert any("sin móvil asignada" in r for r in sim.registro)


def test_referencia_movil_elegida_no_esta_disponible_mientras_este_ocupada(bancos, cat, duraciones):
    # ESC-03: MOV-013 la elige el despachador en el minuto 1; en el minuto 2 sigue ocupada.
    sim = _sim("ESC-03", "referencia", cat, duraciones)
    sim.ejecutar(hasta=1)
    assert sim.estado_movil("MOV-013", 2).estado == "EN_RUTA"
    p2 = _punto(bancos, "referencia", "ESC-03-S02")
    assert (p2.id_solicitud, p2.minuto) == ("ESC-03-S02", 2)
    ofrecidas = {a.id_movil for alt in p2.recomendacion.alternativas for a in alt.asignaciones}
    assert "MOV-013" not in ofrecidas
    assert any(d.id_movil == "MOV-013" for d in p2.recomendacion.descartadas)


def test_ninguna_alternativa_ofrece_en_ruta_sin_r06(bancos):
    # Una móvil EN_RUTA solo puede aparecer en una alternativa si es un desvío R06.
    for pol in banco.POLITICAS:
        for p in bancos[pol].puntos:
            if p.recomendacion is None:
                continue
            for alt in p.recomendacion.alternativas:
                for a in alt.asignaciones:
                    assert a.estado != "EN_RUTA" or "R06" in alt.reglas


# ------------------------------------------------------- segunda móvil (ambas políticas)

@pytest.mark.parametrize("politica", banco.POLITICAS)
def test_tipo_de_punto_asociado_a_su_fila(bancos, politica):
    for (sid, orden), tipo in TIPOS_SEGUNDA_FILA.items():
        assert _punto(bancos, politica, sid, orden).tipo_punto == tipo
    otros = [p for p in bancos[politica].puntos if p.orden == 1]
    assert all(p.tipo_punto == banco.PRINCIPAL for p in otros)
    assert len(bancos[politica].puntos) == 64


def test_apoyo_d07_referencia_cuenta_en_su_fila_y_motor_en_el_principal(bancos):
    # ESC-03-S03: el motor sugiere el apoyo MOV-018 (D07)
    ref_ppal = _punto(bancos, "referencia", "ESC-03-S03", 1)
    ref_apoyo = _punto(bancos, "referencia", "ESC-03-S03", 2)
    apoyo = ref_ppal.recomendacion.alternativas[0].apoyo_sugerido
    assert apoyo is not None and apoyo.id_movil == "MOV-018"
    assert not ref_apoyo.ya_cubierto_por_plan
    assert ref_apoyo.km_motor == pytest.approx(apoyo.distancia_km)
    assert ref_ppal.km_motor == pytest.approx(ref_ppal.parte_motor.distancia_km)
    mot_ppal = _punto(bancos, "motor", "ESC-03-S03", 1)
    mot_apoyo = _punto(bancos, "motor", "ESC-03-S03", 2)
    apoyo_m = mot_ppal.recomendacion.alternativas[0].apoyo_sugerido
    assert apoyo_m is not None and apoyo_m.id_movil == "MOV-018"
    assert mot_ppal.km_motor == pytest.approx(mot_ppal.parte_motor.distancia_km
                                              + apoyo_m.distancia_km)
    assert mot_apoyo.ya_cubierto_por_plan and mot_apoyo.km_motor is None and mot_apoyo.coincide


@pytest.mark.parametrize("politica", banco.POLITICAS)
def test_filas_de_segunda_movil_no_cuentan_para_cumplimiento(bancos, politica):
    for p in bancos[politica].puntos:
        if p.tipo_punto in (banco.PLAN_AMBULANCIA, banco.APOYO_MEDICO):
            assert p.cumple_ref is None and p.cumple_motor is None


# ------------------------------------------------------------ métricas sin doble conteo

@pytest.mark.parametrize("politica", banco.POLITICAS)
def test_km_y_costo_del_resumen_son_la_suma_de_las_moviles_aplicadas(bancos, sims, politica):
    filas = {f["id_escenario"]: f for f in banco.resumir(bancos[politica])}
    lado = "km_ref" if politica == "referencia" else "km_motor"
    costo = "costo_ref" if politica == "referencia" else "costo_motor"
    total_km = total_costo = 0.0
    for esc in banco.ids_escenarios():
        sim = sims[(politica, esc)]
        pares = [(s, a.id_movil) for s, a in sim.aplicaciones]
        assert len(pares) == len(set(pares))  # cada móvil de cada solicitud, una vez
        km = sum(a.distancia_km for _s, a in sim.aplicaciones)
        cos = sum(a.costo for _s, a in sim.aplicaciones)
        assert filas[esc][lado] == pytest.approx(km), esc
        assert filas[esc][costo] == pytest.approx(cos), esc
        total_km, total_costo = total_km + km, total_costo + cos
    assert filas["TOTAL"][lado] == pytest.approx(total_km)
    assert filas["TOTAL"][costo] == pytest.approx(total_costo)


@pytest.mark.parametrize("politica", banco.POLITICAS)
def test_lado_referencia_cuenta_cada_fila_una_vez(bancos, politica):
    # cada móvil del despachador una vez: km_ref de cada fila es el de su asignación evaluada
    for p in bancos[politica].puntos:
        if p.asig_ref is None:
            assert p.km_ref is None
        else:
            assert p.km_ref == pytest.approx(p.asig_ref.distancia_km)
    assert sum(p.km_ref or 0 for p in bancos[politica].puntos) == pytest.approx(
        sum(p.asig_ref.distancia_km for p in bancos[politica].puntos if p.asig_ref))


@pytest.mark.parametrize("politica", banco.POLITICAS)
def test_cumplimiento_por_solicitud_denominador_58_sin_traslado(bancos, politica):
    res = bancos[politica]
    filas = {f["id_escenario"]: f for f in banco.resumir(res)}
    assert len(res.solicitudes) == 58 == filas["TOTAL"]["n_solicitudes"]
    assert len({s.id_solicitud for s in res.solicitudes}) == 58  # una entrada por solicitud
    assert filas["TOTAL"]["n_solicitudes"] == sum(
        f["n_solicitudes"] for k, f in filas.items() if k not in ("TOTAL", "TRASLADO"))
    # el apartado TRASLADO es propio y no entra en la media general
    assert filas["TRASLADO"]["n_solicitudes"] == 1 == len(res.traslados)
    assert filas["TRASLADO"]["cumple_ref"] == 1 and filas["TRASLADO"]["cumple_motor"] == 1
    llegadas = [s.ref.minuto for s in res.solicitudes if s.ref]
    assert filas["TOTAL"]["llegada_media_ref_min"] == pytest.approx(statistics.fmean(llegadas))
    sin = banco.no_atendidas(res)
    assert sin["ref"] == ["ESC-09-S11"] == sin["motor"]  # cancelada antes de que le asignaran móvil
    assert filas["TOTAL"]["no_atendidas_ref"] == 1 == filas["TOTAL"]["no_atendidas_motor"]


def test_resumen_principal_es_la_referencia_y_la_motor_rotula_sus_columnas_ref(bancos):
    assert banco.ROTULO_REF["motor"] == "referencia evaluada en el estado del motor"
    for p in bancos["motor"].puntos:
        assert p.rotulo_ref == "referencia evaluada en el estado del motor"
    assert all(f["rotulo_ref"] == banco.ROTULO_REF["referencia"]
               for f in banco.resumir(bancos["referencia"]))


# ------------------------------------------------------------- sin fuga de futuro

def _copiar_datos(tmp_path, cambios_evento):
    """Copia datos/entrada y cambia el minuto de eventos: {(escenario, tipo, id_movil): minuto}."""
    destino = tmp_path / "entrada"
    shutil.copytree(RUTA_ENTRADA, destino)
    with open(destino / "eventos.csv", encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f))
    for fila in filas:
        clave = (fila["id_escenario"], fila["tipo_evento"], fila["id_movil"])
        if clave in cambios_evento:
            fila["minuto"] = str(cambios_evento[clave])
    with open(destino / "eventos.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(filas[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(filas)
    return destino


def test_no_hay_fuga_el_motor_no_ve_la_liberacion_de_un_evento_futuro(tmp_path, monkeypatch):
    # MOV-006 se asigna a ESC-08-S01 en el min 1; su MOVIL_LIBERADA real se mueve al min 200.
    # En el punto intermedio (min 29) el motor debe ver la mediana, nunca el evento.
    datos = _copiar_datos(tmp_path, {("ESC-08", "MOVIL_LIBERADA", "MOV-006"): 200})
    vistos = {}
    real = simulador.recomendar

    def espia(solicitud, flota, instante, cat, **kw):
        vistos[solicitud.id_solicitud] = {e.id_movil: e for e in flota}
        return real(solicitud, flota, instante, cat, **kw)

    monkeypatch.setattr(simulador, "recomendar", espia)
    sim = Simulador("ESC-08", "referencia", None, datos)
    sim.ejecutar(hasta=29)
    tramo = next(t for t in sim.moviles["MOV-006"].tramos if t.estado == "EN_ATENCION"
                 and t.id_solicitud == "ESC-08-S01")
    mediana, _ = sim.duraciones.de("TAM", "02")
    assert tramo.fin == pytest.approx(tramo.inicio + mediana)  # llegada + mediana, siempre
    visto = vistos["ESC-08-S02"]["MOV-006"]
    assert visto.estado == "EN_ATENCION"
    assert visto.min_para_liberarse == pytest.approx(tramo.fin - 29)
    assert visto.min_para_liberarse != pytest.approx(200 - 29)
    # al llegar el evento (ya libre según la mediana) solo queda una observación
    sim.ejecutar()
    assert any("liberación real posterior a la prevista" in o for o in sim.observaciones)


def test_movil_liberada_acorta_si_sigue_ocupada(tmp_path):
    # liberación real al min 15, antes de la mediana: se aplica en su minuto
    datos = _copiar_datos(tmp_path, {("ESC-08", "MOVIL_LIBERADA", "MOV-006"): 15})
    sim = Simulador("ESC-08", "referencia", None, datos)
    sim.ejecutar(hasta=14)
    assert sim.estado_movil("MOV-006", 14).estado == "EN_ATENCION"
    sim.ejecutar(hasta=15)
    assert sim.estado_movil("MOV-006", 15).estado == "DISPONIBLE"
    assert not sim.observaciones


def test_sin_pistas_futuras_en_el_simulador(cat, duraciones):
    sim = _sim("ESC-06", "referencia", cat, duraciones)
    assert not hasattr(sim, "_liberaciones") and not hasattr(sim, "_en_sitio")


# ------------------------------------------------------------ política motor: cola (I3)

def test_motor_redecide_la_cola_y_cuenta_lo_aplicado(cat, duraciones, monkeypatch):
    real = simulador.recomendar
    llamadas = []

    def espia(solicitud, flota, instante, cat_, **kw):
        rec = real(solicitud, flota, instante, cat_, **kw)
        if solicitud.id_solicitud == "ESC-01-S01":
            llamadas.append(1)
            if len(llamadas) == 1:  # el primer intento no encuentra móvil: queda pendiente
                rec.alternativas = []
        return rec

    monkeypatch.setattr(simulador, "recomendar", espia)
    sim = _sim("ESC-01", "motor", cat, duraciones)
    sim.ejecutar()
    p = next(p for p in sim.resultados if p.id_solicitud == "ESC-01-S01")
    assert any("no tiene alternativa" in o for o in p.observaciones)
    assert any("re-decidida por R01" in o for o in p.observaciones)
    assert "ESC-01-S01" not in sim.pendientes
    aplicadas = [a for s, a in sim.aplicaciones if s == "ESC-01-S01"]
    assert aplicadas and p.km_motor == pytest.approx(sum(a.distancia_km for a in aplicadas))
    res = sim.resultados_solicitudes()
    assert next(s for s in res if s.id_solicitud == "ESC-01-S01").motor is not None


def test_motor_solicitud_que_sigue_sin_movil_es_no_atendida(cat, duraciones, monkeypatch):
    real = simulador.recomendar

    def espia(solicitud, flota, instante, cat_, **kw):
        rec = real(solicitud, flota, instante, cat_, **kw)
        if solicitud.id_solicitud == "ESC-01-S01":
            rec.alternativas = []
        return rec

    monkeypatch.setattr(simulador, "recomendar", espia)
    sim = _sim("ESC-01", "motor", cat, duraciones)
    sim.ejecutar()
    assert "ESC-01-S01" in sim.pendientes
    s = next(s for s in sim.resultados_solicitudes() if s.id_solicitud == "ESC-01-S01")
    assert s.motor is None and s.ref is not None  # la referencia sí la atendió


# --------------------------------------------------------------- estructura y CSV

def test_hay_un_punto_por_fila_de_referencia(bancos):
    for pol in banco.POLITICAS:
        assert len(bancos[pol].puntos) == 64
    claves = [(p.id_solicitud, p.orden) for p in bancos["referencia"].puntos]
    assert len(set(claves)) == 64


def test_puntos_ordenados_por_minuto_dentro_de_cada_escenario(bancos):
    for pol in banco.POLITICAS:
        for esc in banco.ids_escenarios():
            minutos = [p.minuto for p in _puntos(bancos, pol, esc)]
            assert minutos == sorted(minutos)


def test_esc09_r01_a_igual_minuto_primero_el_02(bancos):
    ps = [p for p in _puntos(bancos, "referencia", "ESC-09") if p.minuto == 22]
    assert [p.id_solicitud for p in ps] == ["ESC-09-S06", "ESC-09-S05"]


def test_columnas_y_resumen(bancos, tmp_path):
    detalle, resumen = banco.escribir_csv(bancos["motor"], tmp_path / "res")
    filas = list(leer_csv(detalle))
    assert len(filas) == 64 and list(filas[0].keys()) == banco.COLUMNAS
    assert {f["rotulo_ref"] for f in filas} == {"referencia evaluada en el estado del motor"}
    resumen_filas = list(leer_csv(resumen))
    assert [f["id_escenario"] for f in resumen_filas][-2:] == ["TOTAL", "TRASLADO"]
    total = resumen_filas[-2]
    assert int(total["n_puntos"]) == 64 and int(total["n_solicitudes"]) == 58
    assert len(resumen_filas) == 16  # 14 escenarios + TOTAL + apartado TRASLADO
    assert list(resumen_filas[0].keys()) == banco.COLUMNAS_RESUMEN


def test_determinismo_dos_ejecuciones_dan_el_mismo_csv(tmp_path):
    for pol in banco.POLITICAS:
        a = banco.escribir_csv(banco.ejecutar_banco(pol), tmp_path / "a")
        b = banco.escribir_csv(banco.ejecutar_banco(pol), tmp_path / "b")
        for x, y in zip(a, b):
            assert x.read_bytes() == y.read_bytes()


def test_politica_desconocida():
    with pytest.raises(ValueError):
        Simulador("ESC-01", "otra")


def test_cli_un_escenario_no_escribe_csv(capsys):
    assert banco.main(["--politica", "motor", "--escenario", "ESC-04"]) == 0
    salida = capsys.readouterr().out
    assert "ESC-04" in salida and "ya cubierto por el plan" in salida
    assert "mediana histórica, no modelo" in salida
    assert "referencia evaluada en el estado del motor" in salida
    assert "TRASLADO" in salida and "no atendidas" in salida
