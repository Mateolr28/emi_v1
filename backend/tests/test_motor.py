"""Pruebas del motor con un catálogo sintético pequeño."""
from datetime import datetime, timedelta

import pytest

from app.catalogo import Catalogo, InfoMovil, Participacion
from app.motor import EstadoMovil, fmt, recomendar
from app.reglas import Solicitud

INSTANTE = datetime(2026, 3, 17, 10, 0)  # martes
DESTINO = "Z-S"


def hacer_catalogo(viajes, tipos=None, costo_hora=None, factores=None, demanda=None,
                   participaciones=None, inactivas=(), extra_matriz=None):
    """viajes: id_movil -> tiempo valle hacia Z-S (None = sin ruta).
    Cada móvil `M` está en la zona `Z-M`. Costo por km = 0; costo = viaje/60 * costo_hora."""
    tipos = tipos or {}
    costo_hora = costo_hora or {}
    matriz = dict(extra_matriz or {})
    moviles = {}
    for m, v in viajes.items():
        if v is not None:
            matriz[(f"Z-{m}", DESTINO)] = (0.0, float(v))
        moviles[m] = InfoMovil(m, tipos.get(m, "TAB"), 0.0, costo_hora.get(m, 60.0),
                               m not in inactivas)
    fac = {(td, h): 1.0 for td in ("LUNES_A_VIERNES", "SABADO", "DOMINGO_FESTIVO")
           for h in range(24)}
    fac.update(factores or {})
    return Catalogo(matriz, fac, moviles, demanda or {DESTINO: "BAJA"}, participaciones or [])


def sol(codigo="02", antes_min=0.0, **kw):
    return Solicitud("S", INSTANTE - timedelta(minutes=antes_min), DESTINO, codigo, **kw)


def libre(m):
    return EstadoMovil(m, "DISPONIBLE", f"Z-{m}", 0.0)


def ids(rec):
    return [[a.id_movil for a in alt.asignaciones] for alt in rec.alternativas]


# ------------------------------------------------------------------ D02
def _caso_d02(diferencia):
    cat = hacer_catalogo({"A": 10.0, "B": 10.0 + diferencia}, costo_hora={"A": 60.0, "B": 30.0})
    return recomendar(sol("02"), [libre("A"), libre("B")], INSTANTE, cat)


def test_d02_diferencia_exacta_de_3_no_activa_costo():
    rec = _caso_d02(3.0)
    assert ids(rec) == [["A"], ["B"]]
    assert "D02" not in rec.alternativas[0].reglas


def test_d02_diferencia_menor_a_3_activa_costo():
    rec = _caso_d02(2.99)
    assert ids(rec) == [["B"], ["A"]]
    assert "D02" in rec.alternativas[0].reglas


def test_d04_empate_de_costo_usa_carga_conocida_antes_que_desconocida():
    parts = [Participacion("B", INSTANTE - timedelta(hours=h)) for h in (1, 2, 3)]
    parts.append(Participacion("B", INSTANTE + timedelta(hours=1)))  # posterior: no cuenta
    cat = hacer_catalogo({"A": 10.0, "B": 10.0}, participaciones=parts)
    rec = recomendar(sol("02"), [libre("A"), libre("B")], INSTANTE, cat)
    assert ids(rec)[0] == ["B"]  # B: carga 3 conocida; A: desconocida (no se trata como 0)
    assert rec.alternativas[0].asignaciones[0].carga == 3
    assert rec.alternativas[1].asignaciones[0].carga is None
    assert "D04" in rec.alternativas[0].reglas


def test_d04_carga_cero_conocida_gana_a_desconocida():
    parts = [Participacion("B", INSTANTE + timedelta(hours=1))]  # solo futuras => carga 0
    cat = hacer_catalogo({"A": 10.0, "B": 10.0}, participaciones=parts)
    rec = recomendar(sol("02"), [libre("A"), libre("B")], INSTANTE, cat)
    assert ids(rec)[0] == ["B"]
    assert rec.alternativas[0].asignaciones[0].carga == 0


# ------------------------------------------------------------------ R04
def _caso_r04(viaje_vmd):
    cat = hacer_catalogo({"T": 30.0, "V": viaje_vmd}, tipos={"T": "TAM", "V": "VMD"})
    return recomendar(sol("01"), [libre("T"), libre("V")], INSTANTE, cat)


def test_r04_ventaja_exacta_de_12_aplica():
    rec = _caso_r04(18.0)
    alt = rec.alternativas[0]
    assert [(a.id_movil, a.rol) for a in alt.asignaciones] == [
        ("V", "PRIMER_RESPONDIENTE_ESTABILIZACION"), ("T", "ATENCION_Y_TRASLADO")]
    assert alt.llegada_primera_min == 18.0 and alt.llegada_ambulancia_min == 30.0
    assert alt.ventaja_r04_min == 12.0 and "R04" in alt.reglas
    assert "ventaja 12,0 min" in alt.explicacion
    assert len(rec.alternativas) == 2  # R04 + ambulancia sola


def test_r04_ventaja_de_11_99_no_aplica():
    rec = _caso_r04(18.01)
    assert ids(rec) == [["T"]]
    assert any(d.id_movil == "V" for d in rec.descartadas)


def test_r04_no_aplica_si_una_ambulancia_cumple():
    cat = hacer_catalogo({"T": 14.0, "V": 1.0}, tipos={"T": "TAM", "V": "VMD"})
    rec = recomendar(sol("01"), [libre("T"), libre("V")], INSTANTE, cat)
    assert ids(rec) == [["T"]]


def test_r04_sin_ambulancia_viable_propone_vmd_con_ambulancia_pendiente():
    cat = hacer_catalogo({"T": None, "U": 5.0, "V": 8.0}, tipos={"T": "TAM", "U": "TAM", "V": "VMD"})
    flota = [libre("T"), EstadoMovil("U", "EN_ATENCION", "Z-U", None), libre("V")]
    rec = recomendar(sol("01"), flota, INSTANTE, cat)
    alt = rec.alternativas[0]
    assert ids(rec) == [["V"]] and alt.ambulancia_pendiente
    assert "ambulancia pendiente de asignar" in alt.explicacion
    assert any("pendiente" in a for a in alt.advertencias)
    motivos = {d.id_movil: d.motivo for d in rec.descartadas}
    assert "ruta faltante" in motivos["T"] and "liberación desconocida" in motivos["U"]


def test_r04_solo_para_01_y_02():
    cat = hacer_catalogo({"T": 100.0, "V": 1.0}, tipos={"T": "TAM", "V": "VMD"})
    rec = recomendar(sol("07"), [libre("T"), libre("V")], INSTANTE, cat)
    assert ids(rec)[0] == ["V"] and "R04" not in rec.alternativas[0].reglas


# --------------------------------------------------- objetivo, reloj, factor
def test_llegada_igual_al_objetivo_cumple():
    cat = hacer_catalogo({"A": 20.0})
    alt = recomendar(sol("02"), [libre("A")], INSTANTE, cat).alternativas[0]
    assert alt.cumple and alt.margen_min == 0.0


def test_reloj_solicitud_previa_al_instante():
    cat = hacer_catalogo({"T": 11.0}, tipos={"T": "TAM"})
    alt = recomendar(sol("01", antes_min=6), [libre("T")], INSTANTE, cat).alternativas[0]
    assert alt.llegada_primera_min == 17.0
    assert not alt.cumple and alt.margen_min == -2.0
    assert "excede" in alt.explicacion


def test_minutos_decision_se_suma_una_vez():
    cat = hacer_catalogo({"A": 10.0})
    alt = recomendar(sol("02", antes_min=2), [libre("A")], INSTANTE, cat,
                     minutos_decision=3).alternativas[0]
    assert alt.llegada_primera_min == 15.0


def test_factor_segun_hora_de_salida_tras_liberarse():
    cat = hacer_catalogo({"A": 10.0, "B": 10.0},
                         factores={("LUNES_A_VIERNES", 10): 2.0})
    instante = datetime(2026, 3, 17, 9, 45)
    flota = [EstadoMovil("A", "EN_ATENCION", "Z-A", 30.0), libre("B")]
    rec = recomendar(sol("07", antes_min=15), flota, instante, cat)
    por_id = {a.asignaciones[0].id_movil: a.asignaciones[0] for a in rec.alternativas}
    assert por_id["B"].viaje_min == 10.0   # sale 09:45, factor 1.0
    assert por_id["A"].viaje_min == 20.0   # sale 10:15, factor 2.0 (una sola vez)
    assert por_id["A"].espera_min == 30.0
    assert por_id["A"].salida == datetime(2026, 3, 17, 10, 15)


# --------------------------------------------------------- elegibilidad
def test_elegibilidad_y_motivos_de_descarte():
    cat = hacer_catalogo({"V1": 5.0, "V2": 5.0, "V3": 5.0, "V4": None, "V5": 5.0,
                          "V6": 9.0, "V7": 5.0},
                         tipos={m: "VMD" for m in ("V1", "V2", "V3", "V4", "V5", "V6", "V7")},
                         inactivas=("V2",))
    flota = [libre("V1"),
             EstadoMovil("V2", "DISPONIBLE", "Z-V2", 0.0),
             EstadoMovil("V3", "FUERA_SERVICIO", "Z-V3", None),
             libre("V4"),
             EstadoMovil("V5", "EN_ATENCION", "Z-V5", None),
             EstadoMovil("V6", "RETORNANDO", "Z-V6", 0.0)]
    rec = recomendar(sol("07"), flota + [EstadoMovil("V7", "EN_RUTA", "Z-V7", None)], INSTANTE, cat)
    motivos = {d.id_movil: d.motivo for d in rec.descartadas}
    assert "inactiva" in motivos["V2"]
    assert "fuera de servicio" in motivos["V3"]
    assert motivos["V4"] == "ruta faltante"
    assert "liberación desconocida" in motivos["V5"]
    assert "sin información" in motivos["V7"]
    assert ids(rec) == [["V1"], ["V6"]]
    # RETORNANDO usa su zona actual (viaje 9 desde Z-V6), sin espera
    v6 = rec.alternativas[1].asignaciones[0]
    assert v6.viaje_min == 9.0 and v6.espera_min == 0.0


def test_vmd_nunca_tiene_rol_de_traslado():
    cat = hacer_catalogo({"T": 30.0, "V": 5.0, "W": 5.0},
                         tipos={"T": "TAM", "V": "VMD", "W": "VMD"})
    for codigo in ("01", "02", "07", "03", "06"):
        rec = recomendar(sol(codigo), [libre("T"), libre("V"), libre("W")], INSTANTE, cat)
        for alt in rec.alternativas:
            for a in alt.asignaciones + ([alt.apoyo_sugerido] if alt.apoyo_sugerido else []):
                if a.tipo_movil == "VMD":
                    assert a.rol != "ATENCION_Y_TRASLADO"


def test_solo_estabilizacion_no_va_sola_sin_r04():
    cat = hacer_catalogo({"T": 14.0, "V": 1.0}, tipos={"T": "TAM", "V": "VMD"})
    rec = recomendar(sol("01"), [libre("T"), libre("V")], INSTANTE, cat)
    assert ids(rec) == [["T"]]
    motivos = {d.id_movil: d.motivo for d in rec.descartadas}
    assert "solo estabilización" in motivos["V"]


def test_cero_candidatos_lista_vacia_con_descartes():
    cat = hacer_catalogo({"V": 5.0, "T": 5.0}, tipos={"V": "VMD", "T": "TAM"})
    flota = [EstadoMovil("V", "FUERA_SERVICIO", "Z-V"), libre("T")]
    rec = recomendar(sol("06"), flota, INSTANTE, cat)  # TAM no permitida para 06
    assert rec.alternativas == [] and rec.mensajes
    assert {d.id_movil for d in rec.descartadas} == {"V", "T"}


# --------------------------------------------------------------- en ruta
def test_en_ruta_desvio_r06_solo_01_02_con_servicio_03_06():
    cat = hacer_catalogo({"T": 6.0}, tipos={"T": "TAM"})
    ruta = lambda cod: [EstadoMovil("T", "EN_RUTA", "Z-T", None, cod)]
    rec = recomendar(sol("01"), ruta("03"), INSTANTE, cat)
    alt = rec.alternativas[0]
    assert ids(rec) == [["T"]] and "R06" in alt.reglas
    assert any("vuelve a la cola" in a for a in alt.advertencias)
    rec = recomendar(sol("01"), ruta("07"), INSTANTE, cat)
    assert rec.alternativas == [] and "no desviable" in rec.descartadas[0].motivo
    rec = recomendar(sol("07"), ruta("03"), INSTANTE, cat)
    assert rec.alternativas == [] and "no desviable" in rec.descartadas[0].motivo


def test_en_ruta_r06_solicitud_02_servicio_06_desviable_y_01_02_no():
    cat = hacer_catalogo({"T": 6.0}, tipos={"T": "TAM"})
    ruta = lambda cod: [EstadoMovil("T", "EN_RUTA", "Z-T", None, cod)]
    rec = recomendar(sol("02"), ruta("06"), INSTANTE, cat)
    assert ids(rec) == [["T"]] and "R06" in rec.alternativas[0].reglas
    for servicio in ("01", "02"):
        rec = recomendar(sol("02"), ruta(servicio), INSTANTE, cat)
        assert rec.alternativas == []
        assert "no desviable" in {d.id_movil: d.motivo for d in rec.descartadas}["T"]


def test_en_traslado_agrega_advertencia_d08():
    cat = hacer_catalogo({"T": 6.0}, tipos={"T": "TAM"})
    flota = [EstadoMovil("T", "EN_TRASLADO", "Z-T", 5.0)]
    alt = recomendar(sol("01"), flota, INSTANTE, cat).alternativas[0]
    assert "D08" in alt.reglas and any("D08" in a for a in alt.advertencias)
    assert alt.asignaciones[0].llegada_min == 11.0


# ------------------------------------------------------------------ D07, D03
def test_d07_apoyo_vmd_aparte_si_principal_01_es_tab():
    cat = hacer_catalogo({"B": 10.0, "V": 8.0}, tipos={"B": "TAB", "V": "VMD"})
    alt = recomendar(sol("01"), [libre("B"), libre("V")], INSTANTE, cat).alternativas[0]
    assert [a.id_movil for a in alt.asignaciones] == ["B"]
    assert alt.apoyo_sugerido.id_movil == "V" and alt.apoyo_sugerido.rol == "APOYO_MEDICO"
    assert "D07" in alt.reglas
    rec = recomendar(sol("01"), [libre("B"), libre("V")], INSTANTE, cat)
    assert "V" not in {d.id_movil for d in rec.descartadas}  # usada como apoyo


def test_d03_comprometer_unica_ambulancia_cercana_deja_zona_alta_descubierta():
    matriz = {("Z-A1", "Z-ALTA"): (1.0, 10.0), ("Z-A2", "Z-ALTA"): (1.0, 40.0)}
    cat = hacer_catalogo({"A1": 5.0, "A2": 25.0}, extra_matriz=matriz,
                         demanda={DESTINO: "BAJA", "Z-ALTA": "ALTA"})
    rec = recomendar(sol("02"), [libre("A1"), libre("A2")], INSTANTE, cat)
    principal, segunda = rec.alternativas
    assert principal.asignaciones[0].id_movil == "A1"
    assert "D03" in principal.reglas
    assert any("Z-ALTA" in a for a in principal.advertencias)
    assert "D03" not in segunda.reglas  # A1 sigue cubriendo Z-ALTA


def test_d03_no_avisa_si_la_zona_ya_estaba_descubierta():
    matriz = {("Z-A1", "Z-ALTA"): (1.0, 30.0)}
    cat = hacer_catalogo({"A1": 5.0}, extra_matriz=matriz,
                         demanda={DESTINO: "BAJA", "Z-ALTA": "ALTA"})
    alt = recomendar(sol("02"), [libre("A1")], INSTANTE, cat).alternativas[0]
    assert "D03" not in alt.reglas


def test_maximo_tres_alternativas_y_formato():
    cat = hacer_catalogo({m: 5.0 + i * 10 for i, m in enumerate("ABCDE")})
    rec = recomendar(sol("02"), [libre(m) for m in "ABCDE"], INSTANTE, cat)
    assert len(rec.alternativas) == 3
    assert fmt(24.48) == "24,5"


# ------------------------------------------------- fronteras con factor real (C1/C2)
def test_d02_diferencia_3_con_factor_1_2_no_activa_costo():
    # 1,3*1,2 y 3,8*1,2 -> diferencia 2.9999999999999996 en float
    cat = hacer_catalogo({"A": 1.3, "B": 3.8}, costo_hora={"A": 60.0, "B": 30.0},
                         factores={("LUNES_A_VIERNES", 10): 1.2})
    rec = recomendar(sol("02"), [libre("A"), libre("B")], INSTANTE, cat)
    assert ids(rec) == [["A"], ["B"]]
    assert "D02" not in rec.alternativas[0].reglas


def test_llegada_igual_al_objetivo_con_factor_1_1_cumple_sin_exceso():
    # 12*1,1 + 1,8 = 15.000000000000002 en float
    cat = hacer_catalogo({"T": 12.0}, tipos={"T": "TAM"}, factores={("LUNES_A_VIERNES", 10): 1.1})
    alt = recomendar(sol("01"), [libre("T")], INSTANTE, cat, minutos_decision=1.8).alternativas[0]
    assert alt.llegada_primera_min == pytest.approx(15.0)
    assert alt.cumple and alt.margen_min == 0.0
    assert "excede" not in alt.explicacion and "cumple el objetivo" in alt.explicacion


@pytest.mark.parametrize("valle_tam, valle_vmd", [(20.0, 10.0), (13.7, 3.7)])
def test_r04_ventaja_exactamente_12_con_factor_1_2_aplica(valle_tam, valle_vmd):
    # (13,7 - 3,7) * 1,2 da 11.999999999999996 en float
    cat = hacer_catalogo({"T": valle_tam, "V": valle_vmd}, tipos={"T": "TAM", "V": "VMD"},
                         factores={("LUNES_A_VIERNES", 10): 1.2})
    alt = recomendar(sol("01"), [libre("T"), libre("V")], INSTANTE, cat).alternativas[0]
    assert "R04" in alt.reglas and alt.ventaja_r04_min == pytest.approx(12.0)


# --------------------------------------------------------------- I1, I2, I4
def test_vmd_apoyo_d07_no_aparece_en_descartadas_y_otra_vmd_si():
    cat = hacer_catalogo({"B": 10.0, "V": 8.0, "W": 9.0},
                         tipos={"B": "TAB", "V": "VMD", "W": "VMD"})
    rec = recomendar(sol("01"), [libre("B"), libre("V"), libre("W")], INSTANTE, cat)
    assert rec.alternativas[0].apoyo_sugerido.id_movil == "V"
    motivos = {d.id_movil: d.motivo for d in rec.descartadas}
    assert "V" not in motivos and "solo estabilización" in motivos["W"]


def test_vmd_no_elegida_r04_motivo_no_seleccionada():
    cat = hacer_catalogo({"T": 30.0, "V": 5.0, "W": 9.0}, tipos={"T": "TAM", "V": "VMD", "W": "VMD"})
    rec = recomendar(sol("01"), [libre("T"), libre("V"), libre("W")], INSTANTE, cat)
    motivos = {d.id_movil: d.motivo for d in rec.descartadas}
    assert "V" not in motivos and motivos["W"] == "no seleccionada para R04"


def test_no_cumplen_no_recomendada_nunca_antes_que_preferida():
    cat = hacer_catalogo({"B": 91.0, "V": 95.0}, tipos={"B": "TAB", "V": "VMD"})
    rec = recomendar(sol("03"), [libre("B"), libre("V")], INSTANTE, cat)
    assert ids(rec) == [["V"], ["B"]]
    assert not rec.alternativas[0].cumple and not rec.alternativas[1].cumple


def test_no_cumplen_ordenan_por_llegada_con_banda_d02():
    cat = hacer_catalogo({"A": 30.0, "B": 30.5}, costo_hora={"A": 60.0, "B": 30.0})
    rec = recomendar(sol("02"), [libre("A"), libre("B")], INSTANTE, cat)
    assert ids(rec) == [["B"], ["A"]] and "D02" in rec.alternativas[0].reglas
    cat = hacer_catalogo({"A": 30.0, "B": 33.0}, costo_hora={"A": 60.0, "B": 30.0})
    rec = recomendar(sol("02"), [libre("A"), libre("B")], INSTANTE, cat)
    assert ids(rec) == [["A"], ["B"]]  # 3 min exactos: fuera de la banda


def test_explicacion_r04_cumple_y_excede():
    # VMD cumple el objetivo de 15; TAM libre tras 21 min de espera
    cat = hacer_catalogo({"T": 10.0, "V": 7.8}, tipos={"T": "TAM", "V": "VMD"})
    flota = [EstadoMovil("T", "EN_ATENCION", "Z-T", 21.0), libre("V")]
    alt = recomendar(sol("01"), flota, INSTANTE, cat).alternativas[0]
    assert alt.explicacion == (
        "V llega en 7,8 min (cumple el objetivo de 15,0 min) para estabilización; "
        "T (TAM) llega en 31,0 min, tras liberarse en 21,0 min para atención y traslado; "
        "ventaja 23,2 min")
    # VMD que no cumple (objetivo 15, llega en 16)
    cat = hacer_catalogo({"T": 40.0, "V": 16.0}, tipos={"T": "TAM", "V": "VMD"})
    alt = recomendar(sol("01"), [libre("T"), libre("V")], INSTANTE, cat).alternativas[0]
    assert "V llega en 16,0 min (excede el objetivo de 15,0 min en 1,0 min)" in alt.explicacion
    assert "tras liberarse" not in alt.explicacion


def test_explicacion_r04_ambulancia_pendiente():
    cat = hacer_catalogo({"T": None, "V": 8.0}, tipos={"T": "TAM", "V": "VMD"})
    alt = recomendar(sol("01"), [libre("T"), libre("V")], INSTANTE, cat).alternativas[0]
    assert "ambulancia pendiente de asignar" in alt.explicacion
    assert "V llega en 8,0 min (cumple el objetivo de 15,0 min)" in alt.explicacion


# ---------------------------------------------------------------- M1-M5
def test_factor_faltante_descarta_y_cobertura_no_rompe():
    cat = hacer_catalogo({"A": 10.0, "B": 10.0}, demanda={DESTINO: "ALTA"})
    del cat.factores[("LUNES_A_VIERNES", 10)]
    rec = recomendar(sol("02"), [libre("A"), libre("B")], INSTANTE, cat)
    assert rec.alternativas == []
    assert {d.motivo for d in rec.descartadas} == {"sin factor de tráfico"}


def test_factor_faltante_solo_en_la_hora_de_salida_de_una_movil():
    cat = hacer_catalogo({"A": 10.0, "B": 10.0}, demanda={DESTINO: "ALTA"})
    del cat.factores[("LUNES_A_VIERNES", 10)]
    instante = datetime(2026, 3, 17, 9, 45)
    flota = [EstadoMovil("A", "EN_ATENCION", "Z-A", 30.0), libre("B")]
    rec = recomendar(sol("02", antes_min=15), flota, instante, cat)
    assert ids(rec) == [["B"]]
    assert {d.id_movil: d.motivo for d in rec.descartadas}["A"] == "sin factor de tráfico"


def test_tipo_movil_desconocido_se_descarta():
    cat = hacer_catalogo({"X": 5.0, "A": 10.0}, tipos={"X": "HELI"})
    rec = recomendar(sol("02"), [libre("X"), libre("A")], INSTANTE, cat)
    assert ids(rec) == [["A"]]
    assert {d.id_movil: d.motivo for d in rec.descartadas}["X"] == "tipo de móvil desconocido"


def test_validaciones_instante_y_minutos_decision():
    cat = hacer_catalogo({"A": 10.0})
    futura = Solicitud("S", INSTANTE + timedelta(minutes=1), DESTINO, "02")
    with pytest.raises(ValueError, match="anterior a la hora de solicitud"):
        recomendar(futura, [libre("A")], INSTANTE, cat)
    with pytest.raises(ValueError, match="minutos_decision"):
        recomendar(sol("02"), [libre("A")], INSTANTE, cat, minutos_decision=-1)


def test_espera_negativa_se_trata_como_ya_liberada():
    cat = hacer_catalogo({"A": 10.0})
    flota = [EstadoMovil("A", "EN_ATENCION", "Z-A", -4.0)]
    a = recomendar(sol("02"), flota, INSTANTE, cat).alternativas[0].asignaciones[0]
    assert a.espera_min == 0.0 and a.llegada_min == 10.0


def test_d04_cargas_conocidas_1_vs_3_gana_la_menor_con_marca():
    parts = ([Participacion("A", INSTANTE - timedelta(hours=h)) for h in (1, 2, 3)]
             + [Participacion("B", INSTANTE - timedelta(hours=1))])
    cat = hacer_catalogo({"A": 10.0, "B": 10.0}, participaciones=parts)
    rec = recomendar(sol("02"), [libre("A"), libre("B")], INSTANTE, cat)
    assert ids(rec)[0] == ["B"] and "D04" in rec.alternativas[0].reglas


def test_d04_no_se_marca_si_ambas_cargas_desconocidas_o_iguales():
    cat = hacer_catalogo({"A": 10.0, "B": 10.0})
    rec = recomendar(sol("02"), [libre("B"), libre("A")], INSTANTE, cat)
    assert ids(rec)[0] == ["A"] and "D04" not in rec.alternativas[0].reglas
    parts = [Participacion("A", INSTANTE - timedelta(hours=1)),
             Participacion("B", INSTANTE - timedelta(hours=2))]
    cat = hacer_catalogo({"A": 10.0, "B": 10.0}, participaciones=parts)
    rec = recomendar(sol("02"), [libre("B"), libre("A")], INSTANTE, cat)
    assert "D04" not in rec.alternativas[0].reglas


# --------------------------------------------------- calendario y R04 adicionales
def test_cruce_de_medianoche_usa_factor_del_dia_siguiente():
    cat = hacer_catalogo({"A": 10.0}, factores={("SABADO", 0): 2.0})
    instante = datetime(2026, 3, 20, 23, 50)  # viernes
    flota = [EstadoMovil("A", "EN_ATENCION", "Z-A", 15.0)]
    s = Solicitud("S", instante, DESTINO, "07")
    a = recomendar(s, flota, instante, cat).alternativas[0].asignaciones[0]
    assert a.salida == datetime(2026, 3, 21, 0, 5) and a.viaje_min == 20.0


def test_festivo_usa_factor_domingo_festivo():
    cat = hacer_catalogo({"A": 10.0}, factores={("DOMINGO_FESTIVO", 10): 3.0})
    instante = datetime(2026, 3, 23, 10, 0)  # lunes festivo
    s = Solicitud("S", instante, DESTINO, "07")
    a = recomendar(s, [libre("A")], instante, cat).alternativas[0].asignaciones[0]
    assert a.viaje_min == 30.0


def test_r04_mejor_vmd_ocupada_gana_vmd_libre_mas_rapida():
    cat = hacer_catalogo({"T": 40.0, "V1": 2.0, "V2": 8.0},
                         tipos={"T": "TAM", "V1": "VMD", "V2": "VMD"})
    flota = [libre("T"), EstadoMovil("V1", "EN_ATENCION", "Z-V1", 10.0), libre("V2")]
    rec = recomendar(sol("01"), flota, INSTANTE, cat)
    alt = rec.alternativas[0]
    assert [a.id_movil for a in alt.asignaciones] == ["V2", "T"]
    assert {d.id_movil: d.motivo for d in rec.descartadas}["V1"] == "no seleccionada para R04"


def test_r04_ambulancia_mas_rapida_es_tab_en_un_01():
    cat = hacer_catalogo({"M": 35.0, "B": 28.0, "V": 5.0},
                         tipos={"M": "TAM", "B": "TAB", "V": "VMD"})
    alt = recomendar(sol("01"), [libre("M"), libre("B"), libre("V")], INSTANTE, cat).alternativas[0]
    assert [(a.id_movil, a.tipo_movil) for a in alt.asignaciones] == [("V", "VMD"), ("B", "TAB")]
    assert "B (TAB) llega en 28,0 min" in alt.explicacion


def test_catalogo_activo_se_normaliza():
    from app.catalogo import _a_bool
    assert all(_a_bool(v) for v in ("True", "true", " 1 ", "Sí", "si", "SI"))
    assert not any(_a_bool(v) for v in ("False", "0", "no", ""))


# ------------------------------------------------- F3: solo_traslado e instante_referencia
def _cat_tipos():
    return hacer_catalogo({"V": 8.0, "T": 12.0, "M": 15.0},
                          tipos={"V": "VMD", "T": "TAB", "M": "TAM"})


def test_solo_traslado_descarta_vmd_con_motivo_y_asigna_rol_traslado():
    rec = recomendar(sol("01"), [libre("V"), libre("T"), libre("M")], INSTANTE, _cat_tipos(),
                     solo_traslado=True)
    assert sorted(i[0] for i in ids(rec)) == ["M", "T"]
    assert all(len(alt.asignaciones) == 1 for alt in rec.alternativas)  # sin R04 ni D07
    assert all(a.rol == "TRASLADO" for alt in rec.alternativas for a in alt.asignaciones)
    assert all(alt.apoyo_sugerido is None for alt in rec.alternativas)
    vmd = next(d for d in rec.descartadas if d.id_movil == "V")
    assert "solo ambulancias" in vmd.motivo
    assert rec.posible_traslado


def test_solo_traslado_codigo_07_tab_queda_permitida():
    # sin solo_traslado y sin indicio de traslado, TAB en un 07 es NO_RECOMENDADA
    normal = recomendar(sol("07"), [libre("T")], INSTANTE, _cat_tipos())
    assert normal.alternativas[0].asignaciones[0].preferencia == "NO_RECOMENDADA"
    rec = recomendar(sol("07"), [libre("T")], INSTANTE, _cat_tipos(), solo_traslado=True)
    assert rec.alternativas[0].asignaciones[0].preferencia == "PERMITIDA"


@pytest.mark.parametrize("codigo,id_amb", [("03", "M"), ("06", "M"), ("06", "T")])
def test_solo_traslado_tam_y_tab_nunca_son_no_permitidas(codigo, id_amb):
    # En 03 la TAM y en 06 las ambulancias no se permiten como primera respuesta, pero una
    # necesidad de traslado debe aceptarlas (quedan NO_RECOMENDADA).
    flota = [libre(id_amb)]
    normal = recomendar(sol(codigo), flota, INSTANTE, _cat_tipos())
    assert not normal.alternativas and "no permitido" in normal.descartadas[0].motivo
    rec = recomendar(sol(codigo), flota, INSTANTE, _cat_tipos(), solo_traslado=True)
    asig = rec.alternativas[0].asignaciones[0]
    assert asig.id_movil == id_amb and asig.preferencia == "NO_RECOMENDADA"


def test_instante_referencia_mide_la_llegada_desde_la_reclasificacion():
    referencia = INSTANTE - timedelta(minutes=10)
    rec = recomendar(sol("01", antes_min=30), [libre("T")], INSTANTE, _cat_tipos(),
                     solo_traslado=True, instante_referencia=referencia)
    a = rec.alternativas[0].asignaciones[0]
    assert a.llegada_min == pytest.approx(10 + 12.0)          # desde la reclasificación
    assert a.desde_solicitud_min == pytest.approx(30 + 12.0)  # desde la solicitud
    assert rec.alternativas[0].llegada_primera_min == pytest.approx(22.0)
    sin_ref = recomendar(sol("01", antes_min=30), [libre("T")], INSTANTE, _cat_tipos(),
                         solo_traslado=True)
    b = sin_ref.alternativas[0].asignaciones[0]
    assert b.llegada_min == b.desde_solicitud_min == pytest.approx(42.0)


def test_instante_referencia_sin_solo_traslado_es_error():
    with pytest.raises(ValueError, match="solo_traslado"):
        recomendar(sol("01", antes_min=30), [libre("T")], INSTANTE, _cat_tipos(),
                   instante_referencia=INSTANTE - timedelta(minutes=10))
