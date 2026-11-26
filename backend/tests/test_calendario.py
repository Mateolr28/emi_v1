from datetime import date, datetime

from app.calendario import tipo_dia


def test_martes_es_lunes_a_viernes():
    assert tipo_dia(date(2026, 3, 17)) == "LUNES_A_VIERNES"


def test_sabado():
    assert tipo_dia(date(2026, 3, 28)) == "SABADO"


def test_domingo():
    assert tipo_dia(date(2026, 3, 29)) == "DOMINGO_FESTIVO"


def test_lunes_festivo_es_domingo():
    assert tipo_dia(date(2026, 3, 23)) == "DOMINGO_FESTIVO"


def test_jueves_santo_con_datetime():
    assert tipo_dia(datetime(2026, 4, 2, 10, 30)) == "DOMINGO_FESTIVO"
