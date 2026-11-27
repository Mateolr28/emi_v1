"""F7: carga de los modelos de IA (Random Forest) y estimadores que los usan.

La IA SOLO estima dos cantidades: el tiempo de viaje y la duración operativa. Nunca clasifica,
nunca cambia el código clínico ni la elegibilidad por rol, y no decide: el despachador decide.
El estimador puede cambiar qué regla aplica (R04, D02, cumplimiento) y el costo; nunca sus
umbrales, la elegibilidad ni los roles. Demo académica con datos ficticios: modelos entrenados con
datos ficticios, métricas de validación temporal; no son resultados productivos.

- Carga perezosa y cacheada (por carpeta de modelos). Si falta un archivo, `metricas.json` no se
  puede leer, la huella sha256 o la versión de scikit-learn no coinciden, el nº de variables no
  coincide o el archivo está corrupto, el modelo queda INACTIVO con su motivo y la API sigue
  funcionando (se usa la fórmula / la mediana).
- CONFIANZA: `joblib` carga pickles (código arbitrario). La carpeta de modelos (`datos/modelos` o
  `EMI_MODELOS`) debe ser una carpeta de confianza, escribible solo por quien entrena. Para
  mitigarlo, `metricas.json` guarda el sha256 de cada `.joblib` y se verifica ANTES de
  deserializar (se deserializan exactamente los bytes verificados). No protege si quien altera el
  `.joblib` también puede alterar `metricas.json`.
- Viaje: variable `EMI_ESTIMADOR_VIAJE` = `formula` | `modelo` | `auto` (por defecto `auto`; un valor
  desconocido o vacío usa la fórmula y deja un aviso en el log). El modo explícito de un `Catalogo`
  manda sobre la variable. `auto` usa el modelo solo si está activo, y solo en los segmentos de
  código donde mejora a la fórmula (híbrido). `modelo` lo fuerza si está cargado (todos los
  códigos, aunque no supere a la fórmula; se rotula «forzado»).
- Fuera del dominio de entrenamiento (valle mayor que el máximo visto, factor fuera del rango
  visto, tipo de móvil, de día o código desconocidos) se usa la fórmula y el motivo queda en
  `estimador_viaje_motivo`. El cociente predicho se recorta al rango observado en entrenamiento.
- Si una predicción falla, el modelo queda INACTIVO en caché hasta reiniciar (interruptor): todo
  el caso usa el mismo estimador y `estado_modelos` lo refleja.
- Predicción en lote: `Catalogo.en_lote` recolecta las consultas de un punto (todas las móviles) y
  hace UNA sola llamada `predict` con N filas.
- Este módulo no depende de pandas; scikit-learn solo se importa al deserializar (joblib).
"""
import hashlib
import io
import json
import logging
import math
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from app.calendario import tipo_dia

_log = logging.getLogger(__name__)

RAIZ = Path(__file__).resolve().parents[2]
RUTA_MODELOS = RAIZ / "datos" / "modelos"
ARCHIVOS = {"viaje": "viaje.joblib", "duracion": "duracion.joblib"}
ARCHIVO_METRICAS = "metricas.json"
VERSION_ESQUEMA = 2

MODOS_VIAJE = ("formula", "modelo", "auto")
ROTULO_MODELOS = ("Entrenado con datos ficticios; métricas de validación temporal; "
                  "no son resultados productivos")
AVISO = "Demo académica con datos ficticios"
REFERENCIA_VIAJE = "fórmula valle × factor de tráfico"
REFERENCIA_DURACION = "mediana histórica por (tipo de móvil, código) del conjunto de entrenamiento"
EFECTOS = ("El estimador puede cambiar qué regla aplica (R04, D02, cumplimiento) y el costo; "
           "nunca sus umbrales, la elegibilidad ni los roles.")

TIPOS_DIA = ("LUNES_A_VIERNES", "SABADO", "DOMINGO_FESTIVO")
TIPOS_MOVIL = ("TAM", "TAB", "VMD")
CODIGOS = ("01", "02", "07", "03", "06")
# Segmentos de código para decidir dónde mejora el modelo a la fórmula (I2).
GRUPOS_CODIGO = {"urgente": ("01", "02"), "no_urgente": ("07", "03", "06")}

# Variables de entrada (solo lo conocido en el instante de asignación).
NUMERICAS_VIAJE = ("tiempo_valle_min", "distancia_km", "factor_trafico", "hora_salida",
                   "dia_semana")
CATEGORICAS_VIAJE = {"tipo_dia": TIPOS_DIA, "tipo_movil": TIPOS_MOVIL,
                     "codigo_vigente_asignacion": CODIGOS}
NUMERICAS_DURACION = ("hora_llegada",)
# Las categorías de motivo/discriminador/municipio salen del conjunto de entrenamiento.
CATEGORICAS_DURACION_FIJAS = {"tipo_dia": TIPOS_DIA, "tipo_movil": TIPOS_MOVIL,
                              "codigo_vigente_asignacion": CODIGOS}
CATEGORICAS_DURACION_APRENDIDAS = ("motivo_consulta", "discriminador", "municipio")
CLAVES_RANGO = ("cociente_min", "cociente_max", "valle_max", "factor_min", "factor_max")


# ------------------------------------------------------------------ codificación

def nombres_variables(numericas, categoricas: dict[str, list | tuple]) -> list[str]:
    """Nombres de las columnas del vector (numéricas y una por categoría, 'var=valor')."""
    return list(numericas) + [f"{c}={v}" for c, vals in categoricas.items() for v in vals]


def codificar(registro: dict, numericas, categoricas: dict[str, list | tuple]) -> list[float]:
    """Vector de un registro: numéricas y one-hot de categorías conocidas (una categoría
    desconocida deja todas sus columnas en 0). Mismo código para entrenar y para estimar."""
    fila = [float(registro[c]) for c in numericas]
    for col, vals in categoricas.items():
        actual = str(registro[col])
        fila.extend(1.0 if actual == v else 0.0 for v in vals)
    return fila


def huella(origen: Path | bytes) -> str:
    """sha256 (hex) de un archivo o de unos bytes."""
    datos = origen if isinstance(origen, bytes) else Path(origen).read_bytes()
    return hashlib.sha256(datos).hexdigest()


# --------------------------------------------------------------------- estado

@dataclass
class EstadoModelo:
    nombre: str
    activo: bool
    motivo: str | None            # por qué está inactivo (None si está activo)
    metricas: dict = field(default_factory=dict)
    artefacto: dict | None = field(default=None, repr=False)

    @property
    def id_modelo(self) -> str | None:
        """Identificador corto del modelo: `entrenado_en` + sha256 corto del joblib."""
        sha = self.metricas.get("sha256")
        return f"{self.metricas.get('entrenado_en')}+{sha[:8]}" if sha else None

    def a_dict(self) -> dict:
        m = self.metricas
        return {"nombre": self.nombre, "activo": self.activo, "motivo": self.motivo,
                "corte": m.get("corte"), "n_entrenamiento": m.get("n_entrenamiento"),
                "n_validacion": m.get("n_validacion"), "mae_modelo": m.get("mae_modelo"),
                "mae_referencia": m.get("mae_referencia"), "mejora": m.get("mejora"),
                "mejora_pct": m.get("mejora_pct"), "referencia": m.get("referencia"),
                "objetivo": m.get("objetivo"), "variables": m.get("variables", []),
                "por_tipo_movil": m.get("por_tipo_movil", {}),
                "por_codigo": m.get("por_codigo", {}),
                "mae_mediana_linea_tiempo_actual": m.get("mae_mediana_linea_tiempo_actual"),
                "entrenado_en": m.get("entrenado_en"), "semilla": m.get("semilla"),
                "version_sklearn": m.get("version_sklearn"), "id_modelo": self.id_modelo,
                "sha256": m.get("sha256"),
                "mae_hibrido": m.get("mae_hibrido"), "mae_modelo_puro": m.get("mae_modelo_puro"),
                "mae_formula": m.get("mae_formula"),
                "mae_referencia_fuerte": m.get("mae_referencia_fuerte"),
                "segmentos_activos": m.get("segmentos_activos", []),
                "grupos_activos": m.get("grupos_activos", []),
                "seleccion_segmentos": m.get("seleccion_segmentos")}


def ruta_modelos() -> Path:
    env = os.environ.get("EMI_MODELOS")
    return Path(env) if env else RUTA_MODELOS


_avisados: set[str] = set()


def modo_viaje_pedido() -> str | None:
    """Valor crudo de `EMI_ESTIMADOR_VIAJE` (None si no está definida)."""
    valor = os.environ.get("EMI_ESTIMADOR_VIAJE")
    return None if valor is None else valor.strip().casefold()


def modo_viaje() -> str:
    """Modo efectivo según `EMI_ESTIMADOR_VIAJE`: sin definir = auto; un valor desconocido (o
    vacío) = fórmula, con un aviso en el log (M1)."""
    valor = modo_viaje_pedido()
    if valor is None:
        return "auto"
    if valor in MODOS_VIAJE:
        return valor
    if valor not in _avisados:
        _avisados.add(valor)
        _log.warning("EMI_ESTIMADOR_VIAJE=%r desconocido (use formula, modelo o auto): "
                     "se usa la fórmula", valor)
    return "formula"


_lock = threading.Lock()
_cache: dict[str, dict[str, EstadoModelo]] = {}
_cache_viaje: dict[tuple, float] = {}
_MAX_CACHE_VIAJE = 50000
_fallos = 0


def reiniciar() -> None:
    """Descarta lo cargado (pruebas, o tras volver a entrenar) y rearma el interruptor."""
    with _lock:
        _cache.clear()
        _cache_viaje.clear()
    _prediccion_duracion.cache_clear()


def fallos() -> int:
    """Contador de fallos de predicción desde el arranque (lo usa `Catalogo.en_lote`)."""
    return _fallos


def _averiar(nombre: str, exc: BaseException) -> None:
    """Interruptor (M5): un fallo de predicción deja el modelo inactivo hasta reiniciar."""
    global _fallos
    _log.warning("Fallo de predicción del modelo de %s; queda inactivo hasta reiniciar: %r",
                 nombre, exc)
    with _lock:
        _fallos += 1
        est = _cache.get(str(ruta_modelos()), {}).get(nombre)
        if est is not None:
            est.activo = False
            est.artefacto = None
            est.motivo = (f"fallo de predicción ({type(exc).__name__}): inactivo hasta "
                          "reiniciar la API")
        _cache_viaje.clear()
    _prediccion_duracion.cache_clear()


def _inactivo(nombre: str, motivo: str, metricas: dict | None = None) -> EstadoModelo:
    return EstadoModelo(nombre, False, motivo, metricas or {})


def _cargar_uno(base: Path, nombre: str, meta: dict, version: str) -> EstadoModelo:
    m = meta.get(nombre)
    if not isinstance(m, dict):
        return _inactivo(nombre, f"metricas.json no incluye el modelo de {nombre}")
    archivo = (meta.get("archivos") or {}).get(nombre) or {}
    m = {**m, "entrenado_en": meta.get("entrenado_en"), "semilla": meta.get("semilla"),
         "version_sklearn": meta.get("version_sklearn"), "sha256": archivo.get("sha256"),
         "n_variables": archivo.get("n_variables")}
    version_modelo = meta.get("version_sklearn")
    if version_modelo != version:
        return _inactivo(nombre, f"versión de scikit-learn distinta (modelo {version_modelo}, "
                         f"instalada {version}): vuelva a entrenar", m)
    if meta.get("version_esquema") != VERSION_ESQUEMA:
        return _inactivo(nombre, "esquema de artefactos distinto: vuelva a entrenar", m)
    ruta = base / ARCHIVOS[nombre]
    if not ruta.exists():
        return _inactivo(nombre, f"falta el archivo {ruta.name}", m)
    esperada = archivo.get("sha256")
    if not esperada:
        return _inactivo(nombre, "metricas.json no guarda la huella sha256 del archivo", m)
    try:
        datos = ruta.read_bytes()
    except OSError as exc:
        return _inactivo(nombre, f"archivo {ruta.name} ilegible ({type(exc).__name__})", m)
    if huella(datos) != esperada:       # ANTES de deserializar
        return _inactivo(nombre, f"la huella sha256 de {ruta.name} no coincide con metricas.json "
                         "(archivo alterado o de otro entrenamiento): vuelva a entrenar", m)
    try:
        import joblib
        artefacto = joblib.load(io.BytesIO(datos))
        if not isinstance(artefacto, dict) or "modelo" not in artefacto:
            raise ValueError("contenido inesperado")
    except Exception as exc:  # archivo corrupto, incompatible, etc.
        _log.warning("No se pudo cargar el modelo %s: %r", nombre, exc)
        return _inactivo(nombre, f"archivo {ruta.name} ilegible o corrupto ({type(exc).__name__})",
                         m)
    if artefacto.get("version_sklearn") not in (None, version):
        return _inactivo(nombre, "el artefacto se entrenó con otra versión de scikit-learn "
                         f"({artefacto.get('version_sklearn')}): vuelva a entrenar", m)
    try:
        esperadas = len(nombres_variables(artefacto["numericas"], artefacto["categoricas"]))
        vistas = getattr(artefacto["modelo"], "n_features_in_", None)
        if vistas != esperadas:
            return _inactivo(nombre, f"el modelo espera {vistas} variables y el esquema define "
                             f"{esperadas}: vuelva a entrenar", m)
        if nombre == "viaje":
            rango = artefacto["rango"]
            if not all(isinstance(rango.get(k), (int, float)) for k in CLAVES_RANGO):
                raise ValueError("rango de entrenamiento incompleto")
            artefacto["segmentos_activos"] = [str(c) for c in artefacto["segmentos_activos"]]
    except Exception as exc:
        return _inactivo(nombre, f"artefacto {ruta.name} incompleto ({type(exc).__name__})", m)
    if not m.get("activo"):
        return EstadoModelo(nombre, False, "no mejora la referencia en la validación temporal", m,
                            artefacto)
    return EstadoModelo(nombre, True, None, m, artefacto)


def _cargar() -> dict[str, EstadoModelo]:
    base = ruta_modelos()
    try:
        import sklearn
        version = sklearn.__version__
    except Exception:  # scikit-learn no instalado
        version = "no instalada"
    ruta_meta = base / ARCHIVO_METRICAS
    if not ruta_meta.exists():
        motivo = "sin entrenar (falta metricas.json)"
        return {n: _inactivo(n, motivo) for n in ARCHIVOS}
    try:
        meta = json.loads(ruta_meta.read_text(encoding="utf-8"))
        if not isinstance(meta, dict):
            raise ValueError("no es un objeto")
    except (OSError, ValueError) as exc:
        motivo = f"metricas.json ilegible ({type(exc).__name__})"
        return {n: _inactivo(n, motivo) for n in ARCHIVOS}
    return {n: _cargar_uno(base, n, meta, version) for n in ARCHIVOS}


def cargar_modelos() -> dict[str, EstadoModelo]:
    """Estado de ambos modelos (carga perezosa, cacheada por carpeta de modelos)."""
    clave = str(ruta_modelos())
    with _lock:
        if clave not in _cache:
            _cache[clave] = _cargar()
        return _cache[clave]


def precalentar() -> dict:
    """Carga los modelos y hace una predicción de prueba (importa scikit-learn, abre sus hilos).
    Para el arranque de la API: nunca lanza; devuelve el estado de carga."""
    try:
        for nombre, est in cargar_modelos().items():
            art = est.artefacto
            if art is not None:
                n = len(nombres_variables(art["numericas"], art["categoricas"]))
                art["modelo"].predict([[0.0] * n])
        return {n: e.activo for n, e in cargar_modelos().items()}
    except Exception as exc:  # noqa: BLE001 - el arranque no debe fallar por la IA
        _log.warning("No se pudo precalentar los modelos: %r", exc)
        return {}


# ------------------------------------------------------------- uso del viaje

def _uso_viaje(modo: str) -> tuple[bool, bool]:
    """(usar el modelo, forzado) según el modo y el estado del modelo de viaje."""
    if modo == "formula":
        return False, False
    est = cargar_modelos()["viaje"]
    if modo == "modelo":
        return est.artefacto is not None, True
    return est.activo and est.artefacto is not None, False


def viaje_usa_modelo(modo: str | None = None) -> bool:
    """True si el modo (por defecto el de la variable de entorno) y el estado del modelo piden
    estimar el viaje con la IA (en `auto`, solo en los segmentos activos)."""
    return _uso_viaje(modo or modo_viaje())[0]


def segmentos_en_uso(modo: str | None = None) -> list[str]:
    """Códigos cuyo viaje se estima con la IA con el modo dado (el resto usa la fórmula)."""
    usar, forzado = _uso_viaje(modo or modo_viaje())
    if not usar:
        return []
    if forzado:
        return list(CODIGOS)
    return [c for c in CODIGOS if c in cargar_modelos()["viaje"].artefacto["segmentos_activos"]]


def id_modelo(nombre: str) -> str | None:
    return cargar_modelos()[nombre].id_modelo


def estado_modelos() -> dict:
    modelos = cargar_modelos()
    modo = modo_viaje()
    usar, forzado = _uso_viaje(modo)
    segmentos = segmentos_en_uso(modo)
    duracion = modelos["duracion"]
    return {"modo_viaje": modo, "modo_viaje_valor_invalido":
            (modo_viaje_pedido() if modo_viaje_pedido() not in (None, *MODOS_VIAJE) else None),
            "viaje_en_uso": "modelo" if usar and segmentos else "formula",
            "viaje_forzado": bool(usar and forzado and not modelos["viaje"].activo),
            "viaje_segmentos_ia": segmentos,
            "viaje_segmentos_formula": [c for c in CODIGOS if c not in segmentos],
            "viaje": modelos["viaje"].a_dict(), "duracion": duracion.a_dict(),
            "duracion_en_uso": "modelo" if duracion.activo else "mediana",
            "rotulo": ROTULO_MODELOS, "aviso": AVISO, "efectos": EFECTOS,
            "alcance": ("La IA solo estima el tiempo de viaje y la duración operativa; no "
                        "clasifica ni decide.")}


# ---------------------------------------------------------------------- viaje

def _registro_viaje(clave: tuple) -> dict:
    _, valle, distancia, factor, hora, dia_semana, tipo_dia_, tipo_movil, codigo = clave
    return {"tiempo_valle_min": valle, "distancia_km": distancia, "factor_trafico": factor,
            "hora_salida": hora, "dia_semana": dia_semana, "tipo_dia": tipo_dia_,
            "tipo_movil": tipo_movil, "codigo_vigente_asignacion": codigo}


def predecir_lote(claves: list[tuple]) -> None:
    """UNA llamada `predict` con las filas que aún no están en caché (cociente recortado al rango
    de entrenamiento). Un fallo activa el interruptor del modelo."""
    est = cargar_modelos()["viaje"]
    art = est.artefacto
    if art is None:
        return
    faltan = list(dict.fromkeys(k for k in claves if k not in _cache_viaje))
    if not faltan:
        return
    try:
        filas = [codificar(_registro_viaje(k), art["numericas"], art["categoricas"])
                 for k in faltan]
        pred = art["modelo"].predict(filas)
        if len(pred) != len(faltan):
            raise ValueError("el nº de predicciones no coincide con el de filas")
        r = art["rango"]
        valores = []
        for p in pred:
            p = float(p)
            if not math.isfinite(p):
                raise ValueError("predicción no finita")
            valores.append(max(min(max(p, r["cociente_min"]), r["cociente_max"]), 0.05))
    except Exception as exc:  # nunca romper una recomendación por la IA
        _averiar("viaje", exc)
        return
    with _lock:
        if len(_cache_viaje) + len(faltan) > _MAX_CACHE_VIAJE:
            _cache_viaje.clear()
        _cache_viaje.update(zip(faltan, valores))


_local = threading.local()


@contextmanager
def recolectando() -> Iterator[list[tuple]]:
    """Dentro del bloque, `estimar_viaje` solo anota las consultas (no predice): ver
    `Catalogo.en_lote`."""
    previo = getattr(_local, "claves", None)
    _local.claves = []
    try:
        yield _local.claves
    finally:
        _local.claves = previo


def _fuera_de_dominio(art: dict, valle: float, factor: float, tipo_dia_: str, tipo_movil: str,
                      codigo: str) -> str | None:
    cat = art["categoricas"]
    if codigo not in cat["codigo_vigente_asignacion"]:
        return f"código {codigo} desconocido para el modelo: se usa la fórmula"
    if tipo_movil not in cat["tipo_movil"]:
        return f"tipo de móvil {tipo_movil} desconocido para el modelo: se usa la fórmula"
    if tipo_dia_ not in cat["tipo_dia"]:
        return f"tipo de día {tipo_dia_} desconocido para el modelo: se usa la fórmula"
    r = art["rango"]
    if valle > r["valle_max"]:
        return (f"tiempo valle {valle:g} min fuera del rango de entrenamiento (máximo "
                f"{r['valle_max']:g}): se usa la fórmula")
    if not (r["factor_min"] <= factor <= r["factor_max"]):
        return (f"factor de tráfico {factor:g} fuera del rango de entrenamiento "
                f"({r['factor_min']:g} a {r['factor_max']:g}): se usa la fórmula")
    return None


def estimar_viaje(modo: str, valle: float, distancia: float, factor: float, salida: datetime,
                  tipo_movil: str, codigo: str) -> tuple[float | None, str | None]:
    """(minutos por el modelo | None, motivo). None = usar la fórmula; el motivo explica por qué
    el modelo no se aplicó a ESTA consulta (segmento sin mejora o fuera de rango) o rotula el
    modo forzado. Sin motivo y sin minutos: el modelo no está en uso (modo o estado global)."""
    usar, forzado = _uso_viaje(modo)
    if not usar or valle * factor <= 0:
        return None, None
    est = cargar_modelos()["viaje"]
    art = est.artefacto
    td = tipo_dia(salida)
    motivo = _fuera_de_dominio(art, valle, factor, td, tipo_movil, codigo)
    if motivo:
        return None, motivo
    rotulo = None
    if forzado and (not est.activo or codigo not in art["segmentos_activos"]):
        rotulo = "modelo forzado (modo «modelo»): no supera a la fórmula en este segmento"
    elif not forzado and codigo not in art["segmentos_activos"]:
        return None, (f"código {codigo}: el modelo no mejora la fórmula en este segmento; "
                      "se usa la fórmula")
    clave = (str(ruta_modelos()), float(valle), float(distancia), float(factor), salida.hour,
             salida.weekday(), td, tipo_movil, codigo)
    recolector = getattr(_local, "claves", None)
    if recolector is not None:
        recolector.append(clave)
        return None, None
    if clave not in _cache_viaje:
        predecir_lote([clave])
    cociente = _cache_viaje.get(clave)
    if cociente is None:        # falló la predicción (interruptor activado)
        return None, None
    return cociente * valle * factor, rotulo


class EstimadorViajeModelo:
    """Viaje estimado por el modelo IA: cociente observado/fórmula × fórmula (valle × factor)."""

    def __init__(self, modo: str | None = None) -> None:
        self.modo = modo

    def disponible(self) -> bool:
        return viaje_usa_modelo(self.modo)

    def estimar(self, valle: float, distancia: float, factor: float, salida: datetime,
                tipo_movil: str, codigo: str) -> tuple[float | None, str | None]:
        return estimar_viaje(self.modo or modo_viaje(), valle, distancia, factor, salida,
                             tipo_movil, codigo)


# ------------------------------------------------------------------- duración

@lru_cache(maxsize=20000)
def _prediccion_duracion(ruta: str, tipo_movil: str, codigo: str, motivo: str, discriminador: str,
                         municipio: str, hora: int, tipo_dia_: str) -> float:
    art = cargar_modelos()["duracion"].artefacto
    if art is None:
        raise RuntimeError("modelo de duración inactivo")
    reg = {"tipo_movil": tipo_movil, "codigo_vigente_asignacion": codigo, "motivo_consulta": motivo,
           "discriminador": discriminador, "municipio": municipio, "hora_llegada": hora,
           "tipo_dia": tipo_dia_}
    p = float(art["modelo"].predict([codificar(reg, art["numericas"], art["categoricas"])])[0])
    if not math.isfinite(p):
        raise ValueError("predicción no finita")
    return max(p, 1.0)


class EstimadorDuracionModelo:
    """Duración operativa (llegada -> liberación) estimada por el modelo IA.

    Misma interfaz que `turno.EstimadorDuracion`. Solo alimenta la disponibilidad de la
    simulación de turno (cuándo queda libre cada móvil). Si la predicción falla, el modelo queda
    inactivo (interruptor) y se usa la mediana con el origen «mediana (fallo del modelo)»."""

    def __init__(self) -> None:
        self.estado = cargar_modelos()["duracion"]
        m = self.estado.metricas
        self.rotulo = (f"modelo IA (MAE {_f(m.get('mae_modelo'))} vs mediana "
                       f"{_f(m.get('mae_referencia'))} min)")

    def disponible(self) -> bool:
        return self.estado.activo

    def duracion(self, tipo_movil: str, codigo: str, solicitud=None, llegada: datetime | None = None,
                 municipio: str = "") -> tuple[float, str]:
        """(minutos, origen del dato). `solicitud` aporta motivo y discriminador; `llegada` es la
        llegada estimada de la móvil (hora y tipo de día)."""
        if llegada is None:
            raise ValueError("El modelo de duración necesita la hora de llegada estimada")
        if self.estado.activo:
            try:
                minutos = _prediccion_duracion(
                    str(ruta_modelos()), tipo_movil, codigo,
                    getattr(solicitud, "motivo_consulta", "") or "",
                    getattr(solicitud, "discriminador", "") or "", municipio, llegada.hour,
                    tipo_dia(llegada))
                return minutos, f"modelo IA ({tipo_movil}, {codigo})"
            except Exception as exc:  # nunca romper el turno por la IA
                _averiar("duracion", exc)
                self.estado.activo = False
        from app import casos  # import tardío: casos importa este módulo
        minutos, _ = casos._duraciones().de(tipo_movil, codigo)
        return minutos, "mediana (fallo del modelo)"


def _f(x) -> str:
    return "?" if x is None else f"{x:.1f}".replace(".", ",")
