"""Pruebas con los datos reales de los escenarios (datos/entrada)."""
import pytest

from app.catalogo import cargar_catalogo
from app.escenarios import foto_flota, instante_de_escenario, solicitud_de_escenario
from app.motor import recomendar


@pytest.fixture(scope="module")
def cat():
    return cargar_catalogo()


def _recomendar(cat, id_solicitud, minuto):
    s = solicitud_de_escenario(id_solicitud)
    esc = s.id_escenario
    return recomendar(s, foto_flota(esc, minuto), instante_de_escenario(esc, minuto), cat)


def test_esc01_s01_codigo_03_vmd_preferida(cat):
    rec = _recomendar(cat, "ESC-01-S01", 2)
    assert rec.codigo_vigente == "03" and rec.objetivo_min == 90
    motivos = {d.id_movil: d.motivo for d in rec.descartadas}
    assert "no permitido" in motivos["MOV-001"]  # TAM
    assert "inactiva" in motivos["MOV-012"]
    por_id = {a.asignaciones[0].id_movil: a for a in rec.alternativas}
    mov11 = por_id["MOV-011"].asignaciones[0]
    assert mov11.viaje_min == pytest.approx(12.5) and mov11.llegada_min == pytest.approx(12.5)
    # MOV-011 no sale primera: MOV-003/MOV-005 (base Centro) llegan 0,375 min antes y
    # son más baratas; la banda D02 solo cambia el orden si la elegida es más barata.
    assert all(a.tipo_movil == "VMD" for alt in rec.alternativas for a in alt.asignaciones)
    top3 = [(alt.asignaciones[0].id_movil, alt.asignaciones[0].viaje_min)
            for alt in rec.alternativas]
    assert [m for m, _ in top3] == ["MOV-005", "MOV-003", "MOV-011"]
    assert top3[2][1] == pytest.approx(12.5)


def test_esc02_s01_mov025_desde_zona_actual(cat):
    rec = _recomendar(cat, "ESC-02-S01", 0)
    assert rec.codigo_vigente == "02"
    primera = rec.alternativas[0]
    a = primera.asignaciones[0]
    assert a.id_movil == "MOV-025" and a.id_zona_origen == "Z-MED-07-01"
    assert a.viaje_min == pytest.approx(15.3 * 1.6) and "24,5" in primera.explicacion
    assert not primera.cumple
    assert len(primera.asignaciones) == 1 and "R04" not in primera.reglas  # sin R04


def test_esc04_s01_r04_con_vmd_y_tam_liberada(cat):
    rec = _recomendar(cat, "ESC-04-S01", 1)
    alt = rec.alternativas[0]
    vmd, tam = alt.asignaciones
    assert (vmd.id_movil, vmd.rol) == ("MOV-016", "PRIMER_RESPONDIENTE_ESTABILIZACION")
    assert vmd.llegada_min == pytest.approx(1 + 6.82, abs=0.01)
    assert (tam.id_movil, tam.tipo_movil, tam.rol) == ("MOV-013", "TAM", "ATENCION_Y_TRASLADO")
    assert tam.espera_min == 21 and tam.viaje_min == pytest.approx(11.4 * 1.1)
    assert tam.llegada_min == pytest.approx(34.5, abs=0.05)
    assert alt.reglas[0] == "R04" and alt.cumple
    assert sum(1 for x in rec.alternativas if len(x.asignaciones) == 2) == 1


def test_foto_flota_resta_tiempo_y_aplica_eventos():
    f = {m.id_movil: m for m in foto_flota("ESC-04", 1)}
    assert f["MOV-013"].min_para_liberarse == 21 and f["MOV-013"].estado == "EN_ATENCION"
    f = {m.id_movil: m for m in foto_flota("ESC-04", 22)}
    assert f["MOV-013"].estado == "DISPONIBLE"


def test_foto_flota_ignora_evento_futuro():
    f = {m.id_movil: m for m in foto_flota("ESC-04", 21)}
    assert f["MOV-013"].estado == "EN_ATENCION" and f["MOV-013"].min_para_liberarse == 1


def _csv(ruta, encabezado, filas):
    ruta.write_text("\n".join([encabezado] + filas) + "\n", encoding="utf-8")


def test_evento_movil_liberada_antes_de_la_liberacion_calculada(tmp_path):
    _csv(tmp_path / "estado_inicial_moviles.csv",
         "id_escenario,id_movil,tipo_movil,id_base,estado,id_zona_actual,min_para_liberarse,nota",
         ["ESC-X,M1,TAM,B,EN_ATENCION,Z-1,30.0,"])
    _csv(tmp_path / "eventos.csv",
         "id_escenario,minuto,tipo_evento,id_solicitud,id_movil,detalle,nueva_clasificacion,"
         "escala_manchester_nueva",
         ["ESC-X,10,MOVIL_LIBERADA,,M1,,,"])
    antes = foto_flota("ESC-X", 5, tmp_path)[0]
    assert antes.estado == "EN_ATENCION" and antes.min_para_liberarse == 25
    despues = foto_flota("ESC-X", 12, tmp_path)[0]  # liberada por evento, no por el cálculo (18)
    assert despues.estado == "DISPONIBLE" and despues.min_para_liberarse == 0.0
