"""F4: registro persistente de decisiones (CSV UTF-8, códigos como texto).

- Ruta: `datos/registro/decisiones.csv` o la variable de entorno EMI_REGISTRO (se lee en cada
  llamada, para poder cambiarla en pruebas). Sin precarga: el primer `guardar` lo crea.
- `guardar_lote` (avance automático del turno) guarda varias filas con UNA sola escritura por
  ANEXADO (abre en «a», fsync) bajo los mismos candados, con un índice en memoria de los ids y
  puntos de sesión ya guardados (se carga una vez por proceso y se mantiene; se descarta si el
  archivo cambia por fuera: cambia su fecha de modificación o su tamaño). Es todo o nada: si
  falla, el archivo vuelve a su tamaño anterior y se puede reintentar con los mismos ids.
  `preparar` consulta ese índice sin escribir (idempotencia y conflictos) para quien acumula
  filas antes de guardarlas.
- `guardar` es idempotente por `id_decision` y atómico (archivo temporal en la misma carpeta +
  os.replace). Exclusión mutua en dos niveles: un Lock del proceso y un candado entre procesos
  (`<registro>.lock`, creado con O_CREAT|O_EXCL, con reintentos y detección de candado viejo).
  Si la escritura falla no queda nada a medias y se puede reintentar con el mismo id.
- Las lecturas (`listar`, `obtener`) nunca escriben ni crean archivos: sin archivo = lista vacía.
- El encabezado se valida contra COLUMNAS y cada fila se convierte al leer: un archivo de otro
  esquema o con valores corruptos lanza `RegistroInvalido` (con el número de fila).
- Inyección de fórmulas (hojas de cálculo): los textos libres del cliente se neutralizan SOLO al
  escribir (antepone «'» si empiezan por = + - @ tab o retorno de carro, o por «'») y se
  desneutralizan al leer con la regla inversa, que es inequívoca: se quita un «'» inicial solo si
  el carácter siguiente es peligroso o es otro «'». Así `texto -> celda -> texto` es idéntico.

Demo académica con datos ficticios.
"""
import csv
import io
import json
import os
import random
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from app.catalogo import RAIZ

VERSION_ESQUEMA = "2"
COLUMNAS = [
    "id_decision", "id_sesion", "fecha_hora_registro", "origen", "id_escenario", "id_solicitud",
    "orden", "minuto_decision", "instante_decision", "codigo_emi", "objetivo_min", "modalidad",
    "segundos_decision", "posicion_sugerida", "fue_sugerida", "tipo_plan", "r04_en_condiciones",
    "moviles", "roles", "detalle_json", "primera_llegada_min", "llegada_ambulancia_min", "cumple",
    "margen_min", "km_total", "costo_total", "reglas", "advertencias", "motivo",
    "version_esquema", "revision_vista_en",
]
SEP = "|"
RUTA_POR_DEFECTO = RAIZ / "datos" / "registro" / "decisiones.csv"
_CANDADO = threading.Lock()
TIMEOUT_CANDADO_S = 5.0     # espera máxima por el candado entre procesos
CANDADO_VIEJO_S = 30.0      # un candado más viejo se considera abandonado y se elimina

# Defensa: filas largas (detalle_json, motivos) no deben romper la lectura.
csv.field_size_limit(1 << 24)

_ENTEROS = ("orden", "posicion_sugerida")
_FLOTANTES = ("minuto_decision", "objetivo_min", "segundos_decision", "primera_llegada_min",
              "llegada_ambulancia_min", "margen_min", "km_total", "costo_total")
_BOOLEANOS = ("fue_sugerida", "cumple", "r04_en_condiciones")
_LISTAS = ("moviles", "roles", "reglas", "advertencias")
_TEXTO_LIBRE = ("id_decision", "id_sesion", "motivo")  # provienen del cliente: se neutralizan
_PELIGROSOS = ("=", "+", "-", "@", "\t", "\r")


class ErrorConflicto(Exception):
    """Mismo id_decision con contenido distinto."""


class ErrorDuplicadoSesion(ErrorConflicto):
    """Otra decisión (otro id) para el mismo punto en la misma sesión de ensayo."""


class ErrorEscritura(Exception):
    """No se pudo escribir el archivo; se puede reintentar con el mismo id."""


class ErrorCandado(ErrorEscritura):
    """No se obtuvo el candado entre procesos a tiempo; reintentable."""


class ErrorLectura(Exception):
    """No se pudo leer el archivo (permisos, disco...); reintentable."""


class RegistroInvalido(Exception):
    """El archivo del registro no tiene el esquema esperado o tiene valores corruptos."""


def _mensaje_formato(detalle: str = "") -> str:
    return ("El registro de decisiones tiene un formato distinto al esperado (versión de esquema "
            f"{VERSION_ESQUEMA}){detalle}; respáldelo y revíselo.")


def ruta_registro() -> Path:
    return Path(os.environ.get("EMI_REGISTRO") or RUTA_POR_DEFECTO)


# ------------------------------------------------------------------ serialización

def _neutralizar(texto: str) -> str:
    return "'" + texto if texto and (texto[0] in _PELIGROSOS or texto[0] == "'") else texto


def _desneutralizar(celda: str) -> str:
    if len(celda) > 1 and celda[0] == "'" and (celda[1] in _PELIGROSOS or celda[1] == "'"):
        return celda[1:]
    return celda


def _celda(clave: str, v: object) -> str:
    if v is None:
        return ""
    if clave == "detalle_json":
        return json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    if isinstance(v, bool):
        return "True" if v else "False"
    if isinstance(v, float):
        return repr(v)  # sin redondeo
    if isinstance(v, (list, tuple)):
        return SEP.join(str(x) for x in v)
    return str(v)


def _a_fila(registro: dict) -> dict[str, str]:
    return {c: _celda(c, registro.get(c)) for c in COLUMNAS}


def a_tipos(fila: dict[str, str]) -> dict:
    """Fila del CSV (todo texto) -> valores tipados para la API (vacío = None; listas; floats).
    Lanza ValueError si un valor no es convertible."""
    out: dict = {}
    for c in COLUMNAS:
        v = fila.get(c) or ""
        if c == "detalle_json":
            detalle = json.loads(v) if v else []
            if not isinstance(detalle, list):
                raise ValueError("detalle_json no es una lista")
            out["detalle"] = detalle
        elif c in _LISTAS:
            out[c] = [x for x in v.split(SEP) if x] if v else []
        elif v == "" and c not in ("motivo",):
            out[c] = None
        elif c in _ENTEROS:
            out[c] = int(float(v))
        elif c in _FLOTANTES:
            out[c] = float(v)
        elif c in _BOOLEANOS:
            if v not in ("True", "False"):
                raise ValueError(f"booleano no válido en {c}")
            out[c] = v == "True"
        else:
            out[c] = v
    return out


# ---------------------------------------------------------------------- archivo

def _leer(ruta: Path) -> list[dict[str, str]]:
    """Filas (texto, ya desneutralizado) validadas. RegistroInvalido si el esquema o un valor
    no es el esperado; OSError si no se puede abrir (se reintenta si el archivo se está
    reemplazando justo ahora, algo que Windows reporta como PermissionError)."""
    for intento in range(5):
        try:
            with open(ruta, encoding="utf-8-sig", newline="") as f:
                return _filas_validas(csv.DictReader(f))
        except PermissionError:
            if intento == 4:
                raise
            time.sleep(0.05)
    return []  # inalcanzable


def _filas_validas(lector: csv.DictReader) -> list[dict[str, str]]:
    try:
        if lector.fieldnames != COLUMNAS:
            raise RegistroInvalido(_mensaje_formato())
        filas = []
        for i, fila in enumerate(lector, start=2):  # la fila 1 es el encabezado
            if None in fila or any(v is None for v in fila.values()):
                raise RegistroInvalido(_mensaje_formato(
                    f": columnas de más o de menos en la fila {i}"))
            try:
                a_tipos(fila)
            except (ValueError, TypeError) as exc:
                raise RegistroInvalido(_mensaje_formato(
                    f": valor no válido en la fila {i}")) from exc
            for c in _TEXTO_LIBRE:
                fila[c] = _desneutralizar(fila[c])
            filas.append(fila)
        return filas
    except csv.Error as exc:
        raise RegistroInvalido(_mensaje_formato(f": {exc}")) from exc


def _escribir_atomico(ruta: Path, filas: list[dict[str, str]]) -> None:
    """Escribe todo a un temporal en la misma carpeta y lo reemplaza (os.replace).
    Neutraliza los textos libres (las filas llegan en texto plano)."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ruta.parent, prefix=ruta.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, COLUMNAS, lineterminator="\n")
            w.writeheader()
            w.writerows({c: _neutralizar(v) if c in _TEXTO_LIBRE else v for c, v in fila.items()}
                        for fila in filas)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ruta)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _retirar_si_viejo(candado: Path) -> None:
    try:
        if time.time() - candado.stat().st_mtime > CANDADO_VIEJO_S:
            candado.unlink()  # abandonado por un proceso caído (carrera residual improbable)
    except OSError:
        pass


@contextmanager
def _candado_archivo(ruta: Path):
    """Candado entre procesos: `<registro>.lock` creado con O_CREAT|O_EXCL."""
    candado = ruta.with_name(ruta.name + ".lock")
    candado.parent.mkdir(parents=True, exist_ok=True)
    limite = time.monotonic() + TIMEOUT_CANDADO_S
    while True:
        try:
            fd = os.open(candado, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except (FileExistsError, PermissionError):  # PermissionError: Windows, borrado en curso
            _retirar_si_viejo(candado)
            if time.monotonic() >= limite:
                raise ErrorCandado("El registro está ocupado por otro proceso") from None
            time.sleep(0.005 + random.random() * 0.015)
    try:
        os.write(fd, str(os.getpid()).encode())
        yield
    finally:
        os.close(fd)
        for _ in range(20):
            try:
                os.unlink(candado)
                break
            except FileNotFoundError:
                break
            except OSError:
                time.sleep(0.01)


def inicializar() -> Path:
    """Crea el archivo vacío (solo encabezado) si no existe. Solo lo usan las escrituras."""
    ruta = ruta_registro()
    with _CANDADO, _candado_archivo(ruta):
        if not ruta.exists():
            _escribir_atomico(ruta, [])
    return ruta


def _leer_o_crear(ruta: Path) -> list[dict[str, str]]:
    if not ruta.exists():
        _escribir_atomico(ruta, [])
    return _leer(ruta)


def _clave(fila_texto: dict[str, str]) -> tuple:
    """Contenido relevante para decidir si dos envíos con el mismo id son «el mismo»."""
    pares = sorted(zip((fila_texto.get("moviles") or "").split(SEP),
                       (fila_texto.get("roles") or "").split(SEP)))
    return (fila_texto.get("id_solicitud"), int(float(fila_texto.get("orden") or 0)),
            fila_texto.get("modalidad"), tuple(pares), (fila_texto.get("motivo") or "").strip(),
            float(fila_texto.get("segundos_decision") or 0.0), fila_texto.get("id_sesion"))


def guardar(registro: dict) -> tuple[dict, bool]:
    """Añade la decisión. Devuelve (registro tipado, creado).

    Mismo id y mismo contenido -> el existente (creado=False). Mismo id y contenido distinto ->
    ErrorConflicto. Otro id para el mismo (sesión, solicitud, orden) -> ErrorDuplicadoSesion.
    Fallo de escritura -> ErrorEscritura (sin cambios en el archivo); candado no obtenido ->
    ErrorCandado. Archivo ajeno o corrupto -> RegistroInvalido."""
    ruta = ruta_registro()
    nueva = _a_fila(registro)
    try:
        with _CANDADO, _candado_archivo(ruta):
            filas = _leer_o_crear(ruta)
            previa = next((f for f in filas if f["id_decision"] == nueva["id_decision"]), None)
            if previa is not None:
                if _clave(previa) == _clave(nueva):
                    return a_tipos(previa), False
                raise ErrorConflicto(f"Ya existe una decisión con el identificador "
                                     f"{nueva['id_decision']} y contenido distinto.")
            if nueva["id_sesion"] and any(
                    f["id_sesion"] == nueva["id_sesion"]
                    and f["id_solicitud"] == nueva["id_solicitud"]
                    and int(float(f["orden"])) == int(float(nueva["orden"])) for f in filas):
                raise ErrorDuplicadoSesion("Ya registró una decisión para este punto en esta "
                                           "sesión.")
            try:
                _escribir_atomico(ruta, filas + [nueva])
            except Exception as exc:  # noqa: BLE001 - cualquier fallo permite reintentar
                raise ErrorEscritura(str(exc)) from exc
    except OSError as exc:
        raise ErrorEscritura(str(exc)) from exc
    return a_tipos(nueva), True


# ------------------------------------------------------- índice en memoria y anexado

_INDICE: dict = {"ruta": None, "firma": None, "ids": {}, "puntos": set()}


def _firma(ruta: Path):
    """(fecha de modificación, tamaño) del archivo; None si no existe."""
    try:
        st = ruta.stat()
    except FileNotFoundError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _indice_vigente(ruta: Path) -> bool:
    return _INDICE["ruta"] == str(ruta) and _INDICE["firma"] == _firma(ruta)


def _cargar_indice(ruta: Path) -> None:
    """Lee y valida el archivo completo y rehace el índice (con el candado de archivo tomado)."""
    firma = _firma(ruta)
    filas = _leer(ruta) if firma is not None else []
    _INDICE.update(
        ruta=str(ruta), firma=firma, ids={f["id_decision"]: f for f in filas},
        puntos={(f["id_sesion"], f["id_solicitud"], int(float(f["orden"])))
                for f in filas if f["id_sesion"]})


def _punto(fila: dict[str, str]) -> tuple:
    return (fila["id_sesion"], fila["id_solicitud"], int(float(fila["orden"])))


def _clasificar(nueva: dict[str, str], ids: dict, puntos: set, ids_lote: dict | None = None,
                puntos_lote: set | None = None) -> dict | None:
    """La fila existente con ese id y el mismo contenido (idempotente), None si es nueva.
    ErrorConflicto / ErrorDuplicadoSesion como `guardar`."""
    previa = ids.get(nueva["id_decision"]) or (ids_lote or {}).get(nueva["id_decision"])
    if previa is not None:
        if _clave(previa) == _clave(nueva):
            return previa
        raise ErrorConflicto(f"Ya existe una decisión con el identificador "
                             f"{nueva['id_decision']} y contenido distinto.")
    if nueva["id_sesion"] and (_punto(nueva) in puntos or _punto(nueva) in (puntos_lote or ())):
        raise ErrorDuplicadoSesion("Ya registró una decisión para este punto en esta sesión.")
    return None


def preparar(registro: dict) -> tuple[dict, bool]:
    """Como `guardar` pero SIN escribir: (registro tipado, creado) según el índice. Sirve para
    acumular filas y guardarlas juntas con `guardar_lote`."""
    ruta = ruta_registro()
    nueva = _a_fila(registro)
    try:
        with _CANDADO:
            if not _indice_vigente(ruta):
                with _candado_archivo(ruta):
                    _cargar_indice(ruta)
            previa = _clasificar(nueva, _INDICE["ids"], _INDICE["puntos"])
    except OSError as exc:
        raise ErrorLectura(str(exc)) from exc
    return (a_tipos(previa), False) if previa is not None else (a_tipos(nueva), True)


def _anexar(ruta: Path, filas: list[dict[str, str]]) -> None:
    """Añade las filas al final con una sola escritura y fsync. Si falla, restaura el tamaño."""
    tam = ruta.stat().st_size
    buf = io.StringIO()
    csv.DictWriter(buf, COLUMNAS, lineterminator="\n").writerows(
        {c: _neutralizar(v) if c in _TEXTO_LIBRE else v for c, v in fila.items()}
        for fila in filas)
    datos = buf.getvalue().encode("utf-8")
    with open(ruta, "rb") as f:
        f.seek(max(tam - 1, 0))
        if tam and f.read(1) != b"\n":
            datos = b"\n" + datos
    try:
        with open(ruta, "ab") as f:
            f.write(datos)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        try:
            with open(ruta, "r+b") as f:
                f.truncate(tam)
        except OSError:
            pass
        raise


def guardar_lote(registros: list[dict]) -> list[tuple[dict, bool]]:
    """Guarda varias decisiones con una sola escritura. Devuelve (registro tipado, creado) por
    cada una, en orden. Mismas reglas que `guardar` (idempotencia por id, conflicto de contenido,
    duplicado de sesión), incluso entre las filas del propio lote; si alguna falla no se escribe
    nada del lote."""
    if not registros:
        return []
    ruta = ruta_registro()
    nuevas = [_a_fila(r) for r in registros]
    try:
        with _CANDADO, _candado_archivo(ruta):
            if not ruta.exists():
                _escribir_atomico(ruta, [])
            if not _indice_vigente(ruta):
                _cargar_indice(ruta)
            ids, puntos = _INDICE["ids"], _INDICE["puntos"]
            lote_ids: dict[str, dict] = {}
            lote_puntos: set = set()
            salida: list[tuple[dict, bool]] = []
            por_escribir: list[dict[str, str]] = []
            for nueva in nuevas:
                previa = _clasificar(nueva, ids, puntos, lote_ids, lote_puntos)
                if previa is not None:
                    salida.append((a_tipos(previa), False))
                    continue
                lote_ids[nueva["id_decision"]] = nueva
                if nueva["id_sesion"]:
                    lote_puntos.add(_punto(nueva))
                por_escribir.append(nueva)
                salida.append((a_tipos(nueva), True))
            if por_escribir:
                try:
                    _anexar(ruta, por_escribir)
                except Exception as exc:  # noqa: BLE001 - cualquier fallo permite reintentar
                    raise ErrorEscritura(str(exc)) from exc
                ids.update(lote_ids)
                puntos |= lote_puntos
                _INDICE["firma"] = _firma(ruta)
    except OSError as exc:
        raise ErrorEscritura(str(exc)) from exc
    return salida


def _filas_guardadas() -> list[dict[str, str]]:
    """Lectura sin efectos: sin archivo, lista vacía. No escribe ni crea nada."""
    ruta = ruta_registro()
    try:
        if not ruta.exists():
            return []
        return _leer(ruta)
    except OSError as exc:
        raise ErrorLectura(str(exc)) from exc


def obtener(id_decision: str) -> dict | None:
    fila = next((f for f in _filas_guardadas() if f["id_decision"] == id_decision), None)
    return a_tipos(fila) if fila else None


def listar(filtros: dict | None = None) -> list[dict]:
    """Decisiones tipadas, en orden de registro. Filtros por igualdad de texto: id_escenario
    (o «escenario»), codigo_emi (o «codigo»), modalidad, origen, id_solicitud."""
    alias = {"escenario": "id_escenario", "codigo": "codigo_emi"}
    criterios = {alias.get(k, k): v for k, v in (filtros or {}).items() if v not in (None, "")}
    filas = _filas_guardadas()
    return [a_tipos(f) for f in filas if all(f.get(k) == str(v) for k, v in criterios.items())]


def expandir_participaciones(decisiones: list[dict] | None = None) -> list[dict]:
    """Una fila por móvil de cada decisión (un R04 da 2 filas, cada una con su rol).

    Decisión de diseño: las columnas km/costo de cada fila son SOLO de esa móvil, así que sumar
    la columna entre filas da el total sin duplicar el costo de la decisión (el costo_total y
    km_total de la decisión no se repiten por fila). Las columnas de la decisión que no se suman
    (cumple, margen, primera llegada, tipo de plan, sugerida...) sí se repiten. Una decisión
    PENDIENTE no tiene móviles y no produce filas."""
    decisiones = listar() if decisiones is None else decisiones
    filas = []
    for d in decisiones:
        for i, m in enumerate(d["detalle"], start=1):
            filas.append({
                "id_decision": d["id_decision"], "id_sesion": d["id_sesion"],
                "origen": d["origen"],
                "id_escenario": d["id_escenario"], "id_solicitud": d["id_solicitud"],
                "orden": d["orden"], "codigo_emi": d["codigo_emi"], "modalidad": d["modalidad"],
                "segundos_decision": d["segundos_decision"], "tipo_plan": d["tipo_plan"],
                "fue_sugerida": d["fue_sugerida"], "posicion_sugerida": d["posicion_sugerida"],
                "cumple": d["cumple"], "margen_min": d["margen_min"],
                "primera_llegada_min": d["primera_llegada_min"],
                "n_movil_en_decision": i, "n_moviles_decision": len(d["detalle"]),
                "id_movil": m["id_movil"], "tipo_movil": m["tipo"], "rol": m["rol"],
                "zona_origen": m["zona_origen"], "estado": m["estado"],
                "espera_min": m["espera_min"], "viaje_min": m["viaje_min"],
                # F7: quién estimó el viaje (None en registros anteriores a F7)
                "estimador_viaje": m.get("estimador_viaje"),
                "viaje_formula_min": m.get("viaje_formula_min"),
                "modelo_viaje_id": m.get("modelo_viaje_id"),
                "llegada_min": m["llegada_min"], "distancia_km": m["distancia_km"],
                "costo_km": m["costo_km"], "costo_hora": m["costo_hora"], "costo": m["costo"],
            })
    return filas
