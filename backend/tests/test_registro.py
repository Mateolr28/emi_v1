"""F4: registro persistente de decisiones (idempotencia, atomicidad, concurrencia, esquema)."""
import csv
import multiprocessing
import os
import time

import pytest

from app import casos, registro


def _reg(id_decision="d1", movil="MOV-011", segundos=12.5, solicitud="ESC-01-S01", sesion=None):
    caso = casos.abrir_caso(solicitud, 1)
    return casos.construir_registro(caso, id_decision, sesion or f"s-{id_decision}", "ASISTIDA",
                                    segundos, [(movil, "ATENCION")], "porque sí")


def test_lecturas_no_crean_el_archivo_y_guardar_lo_inicializa(ruta_registro):
    assert not ruta_registro.exists()
    assert registro.listar() == [] and registro.obtener("x") is None
    assert registro.expandir_participaciones() == []
    assert not ruta_registro.exists() and not ruta_registro.parent.exists()
    registro.inicializar()
    with open(ruta_registro, encoding="utf-8", newline="") as f:
        lector = csv.reader(f)
        assert next(lector) == registro.COLUMNAS
        assert list(lector) == []
    assert registro.listar() == []


def test_guardar_idempotente_y_conflicto(ruta_registro):
    r1, creado = registro.guardar(_reg())
    assert creado
    r2, creado2 = registro.guardar(_reg())
    assert not creado2 and r2["id_decision"] == r1["id_decision"]
    assert len(registro.listar()) == 1
    with pytest.raises(registro.ErrorConflicto):
        registro.guardar(_reg(movil="MOV-003"))
    with pytest.raises(registro.ErrorConflicto):  # otra duración también es contenido distinto
        registro.guardar(_reg(segundos=99.0))
    assert len(registro.listar()) == 1


def test_una_decision_por_punto_y_sesion(ruta_registro):
    registro.guardar(_reg("a", sesion="S1"))
    with pytest.raises(registro.ErrorDuplicadoSesion):
        registro.guardar(_reg("b", "MOV-003", sesion="S1"))
    registro.guardar(_reg("c", sesion="S2"))                      # otra sesión
    registro.guardar(_reg("d", solicitud="ESC-01-S02", movil="MOV-005", sesion="S1"))  # otro punto
    assert [d["id_decision"] for d in registro.listar()] == ["a", "c", "d"]


def test_fallo_de_escritura_permite_reintento(ruta_registro, monkeypatch):
    original = registro._escribir_atomico
    llamadas = {"n": 0}

    def falla_una_vez(ruta, filas):
        llamadas["n"] += 1
        if llamadas["n"] == 1:
            raise OSError("disco lleno")
        original(ruta, filas)
    monkeypatch.setattr(registro, "_escribir_atomico", falla_una_vez)
    with pytest.raises(registro.ErrorEscritura):
        registro.guardar(_reg(segundos=7.25))
    assert registro.listar() == []
    r, creado = registro.guardar(_reg(segundos=7.25))
    assert creado and r["segundos_decision"] == 7.25
    assert len(registro.listar()) == 1
    assert not list(ruta_registro.parent.glob("*.tmp"))
    assert not list(ruta_registro.parent.glob("*.lock"))  # el candado se libera siempre


def test_escritura_atomica_no_deja_temporales_si_falla(ruta_registro, monkeypatch):
    registro.guardar(_reg())
    antes = ruta_registro.read_text(encoding="utf-8")

    def replace_falla(*_a, **_k):
        raise PermissionError("archivo en uso")
    monkeypatch.setattr(registro.os, "replace", replace_falla)
    with pytest.raises(registro.ErrorEscritura):
        registro.guardar(_reg("d2", "MOV-003"))
    assert ruta_registro.read_text(encoding="utf-8") == antes
    assert not list(ruta_registro.parent.glob("*.tmp"))
    assert not list(ruta_registro.parent.glob("*.lock"))


def test_csv_conserva_codigos_como_texto(ruta_registro):
    registro.guardar(_reg())
    with open(ruta_registro, encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f))
    assert filas[0]["codigo_emi"] == "03"
    assert registro.listar()[0]["codigo_emi"] == "03"
    pd = pytest.importorskip("pandas")
    assert pd.read_csv(ruta_registro, dtype=str, keep_default_na=False)["codigo_emi"][0] == "03"


def test_filtros_y_participaciones_r04(ruta_registro):
    registro.guardar(_reg())
    caso = casos.abrir_caso("ESC-04-S01", 1)
    r04 = casos.construir_registro(
        caso, "d2", "s-d2", "MANUAL", 3.0,
        [("MOV-013", "ATENCION_Y_TRASLADO"), ("MOV-016", "PRIMER_RESPONDIENTE_ESTABILIZACION")])
    registro.guardar(r04)
    assert [d["id_decision"] for d in registro.listar({"escenario": "ESC-04"})] == ["d2"]
    assert [d["id_decision"] for d in registro.listar({"codigo": "03"})] == ["d1"]
    assert len(registro.listar({"modalidad": "MANUAL"})) == 1
    assert registro.listar({"origen": "SIMULACION"}) == []
    parts = registro.expandir_participaciones()
    assert len(parts) == 3
    p04 = [p for p in parts if p["id_decision"] == "d2"]
    assert [p["rol"] for p in p04] == ["PRIMER_RESPONDIENTE_ESTABILIZACION", "ATENCION_Y_TRASLADO"]
    dec = registro.listar({"escenario": "ESC-04"})[0]
    assert sum(p["costo"] for p in p04) == pytest.approx(dec["costo_total"])
    assert "costo_total" not in p04[0]


def test_pendiente_no_produce_participaciones(ruta_registro):
    caso = casos.abrir_caso("ESC-01-S01", 1)
    registro.guardar(casos.construir_registro(caso, "p1", "s-p1", "ASISTIDA", 5.0, [],
                                              "sin móviles"))
    reg = registro.listar()[0]
    assert reg["tipo_plan"] == "PENDIENTE" and reg["fue_sugerida"] is None
    assert registro.expandir_participaciones() == []


# ------------------------------------------------------------- I1: fórmulas

@pytest.mark.parametrize("texto", [
    '=HYPERLINK("http://x","clic")', "+1", "-1", "@SUM(A1)", "\tx", "\rx", "'=x", "''", "'", "'a",
    "normal", "", "a=b", " =x"])
def test_neutralizacion_es_biyectiva(texto):
    celda = registro._neutralizar(texto)
    assert registro._desneutralizar(celda) == texto
    if texto[:1] in ("=", "+", "-", "@", "\t", "\r"):
        assert celda == "'" + texto  # ninguna celda peligrosa llega al CSV


def test_csv_guarda_celda_neutralizada_y_lectura_devuelve_el_original(ruta_registro):
    formula = '=HYPERLINK("http://x","clic")'
    reg = _reg()
    reg["motivo"] = formula
    registro.guardar(reg)
    with open(ruta_registro, encoding="utf-8", newline="") as f:
        assert next(csv.DictReader(f))["motivo"] == "'" + formula
    assert registro.listar()[0]["motivo"] == formula
    assert registro.obtener("d1")["motivo"] == formula


# --------------------------------------------------- I5: esquema y corrupción

def test_encabezado_distinto_lanza_registro_invalido(ruta_registro):
    ruta_registro.parent.mkdir(parents=True)
    ruta_registro.write_text("id_decision,otra\n", encoding="utf-8")
    for llamada in (registro.listar, lambda: registro.obtener("x"),
                    lambda: registro.guardar(_reg())):
        with pytest.raises(registro.RegistroInvalido, match="formato distinto al esperado"):
            llamada()
    ruta_registro.write_text("", encoding="utf-8")  # vacío: tampoco es un registro válido
    with pytest.raises(registro.RegistroInvalido):
        registro.listar()


def test_esquema_anterior_se_detecta(ruta_registro):
    ruta_registro.parent.mkdir(parents=True)
    anterior = [c for c in registro.COLUMNAS
                if c not in ("id_sesion", "r04_en_condiciones", "revision_vista_en")]
    ruta_registro.write_text(",".join(anterior) + "\n", encoding="utf-8")
    with pytest.raises(registro.RegistroInvalido, match="versión de esquema 2"):
        registro.listar()


def test_valor_no_convertible_indica_la_fila(ruta_registro):
    registro.guardar(_reg("a"))
    registro.guardar(_reg("b", solicitud="ESC-01-S02", movil="MOV-005"))
    lineas = ruta_registro.read_text(encoding="utf-8").splitlines()
    for columna, malo in (("orden", "uno"), ("segundos_decision", "nan?"), ("cumple", "quizá"),
                          ("detalle_json", "{roto")):
        cab = lineas[0].split(",")
        fila = next(csv.reader([lineas[2]]))
        fila[cab.index(columna)] = malo
        copia = [lineas[0], lineas[1], ",".join(f'"{v}"' for v in fila)]
        ruta_registro.write_text("\n".join(copia) + "\n", encoding="utf-8")
        with pytest.raises(registro.RegistroInvalido, match="fila 3"):
            registro.listar()


def test_lee_utf8_con_bom(ruta_registro):
    registro.guardar(_reg())
    ruta_registro.write_text(ruta_registro.read_text(encoding="utf-8"), encoding="utf-8-sig")
    assert registro.listar()[0]["id_decision"] == "d1"
    registro.guardar(_reg("d2", solicitud="ESC-01-S02", movil="MOV-005"))  # y se puede seguir
    assert len(registro.listar()) == 2


def test_oserror_de_lectura_es_error_de_lectura(ruta_registro, monkeypatch):
    registro.guardar(_reg())

    def falla(*_a, **_k):
        raise PermissionError("bloqueado")
    monkeypatch.setattr(registro.time, "sleep", lambda _s: None)
    monkeypatch.setattr("builtins.open", falla)
    with pytest.raises(registro.ErrorLectura):
        registro.listar()
    with pytest.raises(registro.ErrorLectura):
        registro.obtener("d1")


def test_campo_muy_largo_sigue_legible(ruta_registro):
    reg = _reg()
    reg["motivo"] = "ñ" * 300_000  # más que el límite por defecto del módulo csv (131072)
    registro.guardar(reg)
    assert len(registro.listar()[0]["motivo"]) == 300_000


# ----------------------------------------------------------- I4: concurrencia

def _escritor(args):
    """Proceso hijo: escribe `n` decisiones sintéticas con ids y sesiones distintos."""
    from app import registro as reg_hijo
    proceso, n = args
    resultados = []
    for i in range(n):
        ident = f"mp-{proceso}-{i}"
        fila = {"id_decision": ident, "id_sesion": ident, "origen": "CASO",
                "id_escenario": "ESC-01", "id_solicitud": "ESC-01-S01", "orden": 1,
                "modalidad": "MANUAL", "segundos_decision": 1.0, "tipo_plan": "SIMPLE",
                "moviles": ["MOV-011"], "roles": ["ATENCION"], "detalle_json": [],
                "motivo": "=1+1", "version_esquema": reg_hijo.VERSION_ESQUEMA}
        guardado, creado = reg_hijo.guardar(fila)
        resultados.append((ident, creado, guardado["id_decision"]))
    return resultados


def test_tres_procesos_escriben_sin_perder_filas(ruta_registro):
    ctx = multiprocessing.get_context("spawn")
    with ctx.Pool(3) as pool:
        salidas = pool.map(_escritor, [(p, 15) for p in range(3)])
    todas = [r for s in salidas for r in s]
    assert len(todas) == 45 and all(creado and a == b for a, creado, b in todas)
    filas = registro.listar()
    assert len(filas) == 45
    assert {f["id_decision"] for f in filas} == {f"mp-{p}-{i}" for p in range(3) for i in range(15)}
    assert all(f["motivo"] == "=1+1" for f in filas)
    assert not list(ruta_registro.parent.glob("*.lock"))
    assert not list(ruta_registro.parent.glob("*.tmp"))


def test_candado_ocupado_agota_el_tiempo_y_viejo_se_elimina(ruta_registro, monkeypatch):
    candado = ruta_registro.with_name(ruta_registro.name + ".lock")
    candado.parent.mkdir(parents=True)
    candado.write_text("otro")
    monkeypatch.setattr(registro, "TIMEOUT_CANDADO_S", 0.15)
    inicio = time.monotonic()
    with pytest.raises(registro.ErrorCandado):
        registro.guardar(_reg())
    assert time.monotonic() - inicio >= 0.15 and candado.exists()
    viejo = time.time() - registro.CANDADO_VIEJO_S - 5
    os.utime(candado, (viejo, viejo))
    registro.guardar(_reg())
    assert len(registro.listar()) == 1 and not candado.exists()


# ----------------------------------------------------------- guardar_lote (anexado e índice)

def test_guardar_lote_anexa_una_vez_y_es_idempotente(ruta_registro):
    lote = [_reg("a", sesion="S1"), _reg("b", "MOV-003", solicitud="ESC-01-S02", sesion="S1")]
    salida = registro.guardar_lote(lote)
    assert [c for _r, c in salida] == [True, True]
    assert [d["id_decision"] for d in registro.listar()] == ["a", "b"]
    otra = registro.guardar_lote(lote + [_reg("c", sesion="S2")])        # a y b ya existen
    assert [c for _r, c in otra] == [False, False, True]
    assert [d["id_decision"] for d in registro.listar()] == ["a", "b", "c"]
    assert registro.guardar_lote([]) == []
    assert not list(ruta_registro.parent.glob("*.tmp"))
    assert not list(ruta_registro.parent.glob("*.lock"))


def test_guardar_lote_mismas_reglas_que_guardar(ruta_registro):
    registro.guardar_lote([_reg("a", sesion="S1")])
    antes = ruta_registro.read_text(encoding="utf-8")
    with pytest.raises(registro.ErrorConflicto):                          # mismo id, otro contenido
        registro.guardar_lote([_reg("z", sesion="S9"), _reg("a", "MOV-003", sesion="S1")])
    with pytest.raises(registro.ErrorDuplicadoSesion):                    # mismo punto y sesión
        registro.guardar_lote([_reg("q", "MOV-003", sesion="S1")])
    with pytest.raises(registro.ErrorDuplicadoSesion):                    # dentro del propio lote
        registro.guardar_lote([_reg("m", sesion="S5"), _reg("n", "MOV-003", sesion="S5")])
    assert ruta_registro.read_text(encoding="utf-8") == antes             # todo o nada


def test_guardar_lote_neutraliza_formulas_y_conserva_ids_como_texto(ruta_registro):
    reg = _reg("=cmd", sesion="@s")
    reg["motivo"] = "+SUMA(1;2)"
    registro.guardar_lote([reg])
    with open(ruta_registro, encoding="utf-8", newline="") as f:
        fila = list(csv.DictReader(f))[0]
    assert fila["id_decision"] == "'=cmd" and fila["motivo"] == "'+SUMA(1;2)"
    d = registro.listar()[0]
    assert (d["id_decision"], d["id_sesion"], d["motivo"]) == ("=cmd", "@s", "+SUMA(1;2)")
    assert d["codigo_emi"] == "03"


def test_guardar_lote_fallo_deja_el_archivo_intacto_y_permite_reintentar(ruta_registro,
                                                                          monkeypatch):
    registro.guardar_lote([_reg("a", sesion="S1")])
    antes = ruta_registro.read_bytes()
    abierto = open
    llamadas = {"n": 0}

    def falla_al_escribir(ruta, modo="r", *a, **k):
        f = abierto(ruta, modo, *a, **k)
        if modo == "ab" and llamadas["n"] == 0:
            llamadas["n"] += 1
            real = f.write

            def escribe_y_rompe(datos):
                real(datos[: len(datos) // 2])
                raise OSError("corte")
            f.write = escribe_y_rompe
        return f
    monkeypatch.setattr("builtins.open", falla_al_escribir)
    with pytest.raises(registro.ErrorEscritura):
        registro.guardar_lote([_reg("b", "MOV-003", sesion="S2")])
    monkeypatch.setattr("builtins.open", abierto)
    assert ruta_registro.read_bytes() == antes
    assert [c for _r, c in registro.guardar_lote([_reg("b", "MOV-003", sesion="S2")])] == [True]
    assert [d["id_decision"] for d in registro.listar()] == ["a", "b"]


def test_el_indice_se_invalida_si_el_archivo_cambia_por_fuera(ruta_registro):
    registro.guardar_lote([_reg("a", sesion="S1")])
    registro.preparar(_reg("a", sesion="S1"))                              # índice cargado
    # otro proceso reescribe el archivo (aquí: vaciarlo a solo el encabezado)
    ruta_registro.write_text(",".join(registro.COLUMNAS) + "\n", encoding="utf-8")
    assert registro.preparar(_reg("a", sesion="S1"))[1] is True            # ya no existe
    # y añade una fila por fuera con `guardar` (reescribe el archivo)
    registro.guardar(_reg("b", "MOV-003", sesion="S2"))
    with pytest.raises(registro.ErrorConflicto):
        registro.preparar(_reg("b", sesion="S2"))
    assert [c for _r, c in registro.guardar_lote([_reg("b", "MOV-003", sesion="S2")])] == [False]


def test_preparar_no_escribe_nada(ruta_registro):
    r, creado = registro.preparar(_reg("a"))
    assert creado and r["id_decision"] == "a"
    assert registro.listar() == [] and not ruta_registro.exists()


def test_guardar_lote_rapido_con_un_registro_grande(ruta_registro):
    base = _reg("x0")
    lote = [{**base, "id_decision": f"x{i}", "id_sesion": f"s{i}"} for i in range(1000)]
    registro.guardar_lote(lote)
    inicio = time.perf_counter()
    for i in range(20):
        registro.guardar_lote([{**base, "id_decision": f"y{i}", "id_sesion": f"t{i}"}])
    assert time.perf_counter() - inicio < 3.0     # sin releer ni reescribir las 1000 filas
    assert len(registro.listar()) == 1020
