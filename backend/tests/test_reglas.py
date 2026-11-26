from datetime import datetime

from app import reglas
from app.reglas import Solicitud, codigo_vigente, ordenar_cola

T0 = datetime(2026, 3, 17, 10, 0)


def _sol(id_, minuto, codigo, recl=None):
    return Solicitud(id_, datetime(2026, 3, 17, 10, minuto), "Z-S", codigo,
                     clasificaciones=recl or [])


def test_codigo_vigente_ignora_reclasificaciones_posteriores():
    s = _sol("S1", 0, "03", [(datetime(2026, 3, 17, 10, 20), "01")])
    assert codigo_vigente(s, datetime(2026, 3, 17, 10, 19)) == "03"
    assert codigo_vigente(s, datetime(2026, 3, 17, 10, 20)) == "01"


def test_ordenar_cola_respeta_r01_y_orden_de_llegada():
    cola = [_sol("A", 1, "06"), _sol("B", 2, "03"), _sol("C", 3, "02"),
            _sol("D", 4, "01"), _sol("E", 5, "07"), _sol("F", 6, "01")]
    assert [s.id_solicitud for s in ordenar_cola(cola, T0)] == ["D", "F", "C", "E", "B", "A"]


def test_ordenar_cola_usa_codigo_vigente_al_instante():
    recl = [(datetime(2026, 3, 17, 10, 30), "01")]
    cola = [_sol("A", 1, "03", recl), _sol("B", 2, "02")]
    assert [s.id_solicitud for s in ordenar_cola(cola, datetime(2026, 3, 17, 10, 10))] == ["B", "A"]
    assert [s.id_solicitud for s in ordenar_cola(cola, datetime(2026, 3, 17, 10, 40))] == ["A", "B"]


def test_evaluar_r02():
    assert reglas.evaluar_r02(120)
    assert not reglas.evaluar_r02(121)


def test_posible_traslado_d06():
    assert reglas.posible_traslado("Caídas", "Deformidad o dolor moderado en extremidad")
    assert reglas.posible_traslado("Diarrea y vómitos", "Signos de deshidratación")
    assert reglas.posible_traslado("Trauma craneal", "Cualquiera")
    assert not reglas.posible_traslado("Cefalea", "Dolor leve a moderado")


def test_compatibilidad_07_tab_depende_del_traslado():
    assert reglas.compatibilidad("07", "TAB", True) == reglas.PERMITIDA
    assert reglas.compatibilidad("07", "TAB", False) == reglas.NO_RECOMENDADA
    assert reglas.compatibilidad("03", "TAB", False) == reglas.NO_RECOMENDADA
    assert reglas.compatibilidad("03", "TAM", False) == reglas.NO_PERMITIDA


def test_posible_traslado_normaliza_espacios_y_mayusculas():
    assert reglas.posible_traslado("  caídas ", "")
    assert reglas.posible_traslado("", "SIGNOS  DE   DESHIDRATACIÓN")
    assert not reglas.posible_traslado("Cefalea", "")
