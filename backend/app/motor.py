"""F2: motor de reglas. Recomienda qué móvil enviar; el despachador decide."""
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from app import reglas
from app.catalogo import Catalogo
from app.reglas import Solicitud  # noqa: F401  (se reexporta)

ESTADOS_ASIGNABLES = ("DISPONIBLE", "RETORNANDO")
ESTADOS_CON_ESPERA = ("EN_ATENCION", "EN_TRASLADO")


@dataclass
class EstadoMovil:
    id_movil: str
    estado: str  # DISPONIBLE, RETORNANDO, EN_ATENCION, EN_TRASLADO, EN_RUTA, FUERA_SERVICIO
    id_zona_actual: str
    min_para_liberarse: float | None = None  # None = desconocido (nunca 0)
    # Solo EN_RUTA: código EMI del servicio que lleva (para el desvío R06). None = se ignora.
    codigo_servicio_actual: str | None = None


@dataclass
class Asignacion:
    """Una móvil dentro de una alternativa, con el detalle de sus cálculos."""
    id_movil: str
    tipo_movil: str
    rol: str
    id_zona_origen: str
    estado: str
    preferencia: str
    espera_min: float
    salida: datetime
    viaje_min: float
    distancia_km: float
    llegada_min: float  # desde la solicitud, sin redondear
    costo: float        # costo de ida
    carga: int | None   # carga histórica (None = desconocida)
    advertencias: list[str] = field(default_factory=list)
    # Llegada medida siempre desde la solicitud (igual a llegada_min salvo que se pida
    # un instante de referencia, p. ej. la reclasificación en sitio).
    desde_solicitud_min: float | None = None
    # Estimador del viaje (F7): `viaje_min` es el usado; `viaje_formula_min` es siempre
    # valle × factor y `estimador_viaje` es "formula" o "modelo" (IA).
    viaje_formula_min: float | None = None
    estimador_viaje: str = "formula"
    # Por qué el modelo no se aplicó a esta móvil (segmento sin mejora, fuera de rango) o rótulo
    # «forzado»; None si no hay nada que decir.
    estimador_viaje_motivo: str | None = None


@dataclass
class Alternativa:
    posicion: int
    asignaciones: list[Asignacion]
    llegada_primera_min: float
    cumple: bool
    margen_min: float  # objetivo - llegada (negativo = exceso)
    costo_total: float
    reglas: list[str]
    advertencias: list[str]
    explicacion: str
    apoyo_sugerido: Asignacion | None = None  # D07, aparte de la alternativa
    ambulancia_pendiente: bool = False
    ventaja_r04_min: float | None = None
    llegada_ambulancia_min: float | None = None  # R04: llegada de la ambulancia


@dataclass
class Descarte:
    id_movil: str
    tipo_movil: str
    motivo: str


@dataclass
class Recomendacion:
    id_solicitud: str
    codigo_vigente: str
    objetivo_min: float
    instante: datetime
    posible_traslado: bool
    alternativas: list[Alternativa]
    descartadas: list[Descarte]
    mensajes: list[str] = field(default_factory=list)


def fmt(x: float) -> str:
    """Un decimal con coma (solo para presentar)."""
    return f"{x:.1f}".replace(".", ",")


# ---------------------------------------------------------------- candidatas

def evaluar_movil(est: EstadoMovil, solicitud: Solicitud, codigo: str, traslado: bool,
                   instante: datetime, base_min: float, cat: Catalogo,
                   solo_traslado: bool = False) -> Asignacion | Descarte:
    info = cat.moviles.get(est.id_movil)
    if info is None:
        return Descarte(est.id_movil, "?", "móvil sin datos en el catálogo")
    tipo = info.tipo_movil
    if not info.activo:
        return Descarte(est.id_movil, tipo, "móvil inactiva (R05)")
    if est.estado == "FUERA_SERVICIO":
        return Descarte(est.id_movil, tipo, "fuera de servicio (R05)")
    if tipo not in reglas.TIPOS_CONOCIDOS:
        return Descarte(est.id_movil, tipo, "tipo de móvil desconocido")
    pref = reglas.compatibilidad(codigo, tipo, traslado)
    if solo_traslado and pref == reglas.NO_PERMITIDA and tipo in reglas.TIPOS_AMBULANCIA:
        # Una necesidad de traslado (paciente ya atendido en sitio) debe aceptar TAM/TAB aunque
        # la tabla de compatibilidad no los permita como primera respuesta (p. ej. TAM en 03,
        # TAB/TAM en 06): se degradan a NO_RECOMENDADA, nunca se descartan por tipo.
        pref = reglas.NO_RECOMENDADA
    if pref == reglas.NO_PERMITIDA:
        return Descarte(est.id_movil, tipo, f"tipo no permitido para el código {codigo}")

    advertencias: list[str] = []
    if est.estado in ESTADOS_ASIGNABLES:
        espera = 0.0
    elif est.estado in ESTADOS_CON_ESPERA:
        if est.min_para_liberarse is None:
            return Descarte(est.id_movil, tipo, "liberación desconocida: llegada indeterminada")
        espera = max(0.0, float(est.min_para_liberarse))  # negativa = ya liberada
        if est.estado == "EN_TRASLADO":
            advertencias.append("D08: la liberación es incierta por posible retención de camilla")
    elif est.estado == "EN_RUTA":
        if est.codigo_servicio_actual is None:
            return Descarte(est.id_movil, tipo,
                            "en ruta sin información del servicio que lleva (no se puede evaluar R06)")
        if codigo not in ("01", "02") or est.codigo_servicio_actual not in ("03", "06"):
            return Descarte(est.id_movil, tipo, "en ruta no desviable (R06 exige solicitud 01/02 "
                            "y servicio actual 03/06)")
        espera = 0.0
        advertencias.append(f"Desvío R06: el servicio {est.codigo_servicio_actual} que lleva "
                            "vuelve a la cola")
    else:
        return Descarte(est.id_movil, tipo, f"estado desconocido: {est.estado}")

    par = cat.matriz.get((est.id_zona_actual, solicitud.id_zona))
    if par is None:
        return Descarte(est.id_movil, tipo, "ruta faltante")
    distancia, valle = par
    salida = instante + timedelta(minutes=espera)
    try:
        # El factor se aplica una sola vez; con el modelo IA activo (F7) el viaje es su estimación
        viaje, viaje_formula, estimador, motivo = cat.estimar_viaje(valle, distancia, salida, tipo,
                                                                    codigo)
    except KeyError:
        return Descarte(est.id_movil, tipo, "sin factor de tráfico")
    costo = distancia * info.costo_km + (viaje / 60) * info.costo_hora
    rol = reglas.ROL_ATENCION_Y_TRASLADO if tipo in reglas.TIPOS_AMBULANCIA else reglas.ROL_ATENCION
    return Asignacion(est.id_movil, tipo, rol, est.id_zona_actual, est.estado, pref, espera,
                      salida, viaje, distancia, base_min + espera + viaje, costo,
                      cat.carga_historica(est.id_movil, instante), advertencias,
                      viaje_formula_min=viaje_formula, estimador_viaje=estimador,
                      estimador_viaje_motivo=motivo)


_evaluar_movil = evaluar_movil  # alias histórico (lo importan el simulador y las pruebas)


# ------------------------------------------------------------------ ordenar

def _clave_desempate(a: Asignacion) -> tuple:
    """Costo, luego D04 (carga conocida antes que desconocida), luego id."""
    return (round(a.costo, 6), a.carga is None, a.carga or 0, a.id_movil)


def _en_banda(a: Asignacion, rapida: Asignacion) -> bool:
    """D02: misma banda si la diferencia de llegada es estrictamente menor a 3 min."""
    return a.llegada_min - rapida.llegada_min < reglas.BANDA_D02_MIN - reglas.EPS


def _ordenar_banda(grupo: list[Asignacion]) -> list[tuple[Asignacion, list[str]]]:
    """D02/D04 dentro de un grupo de igual preferencia."""
    pendientes = sorted(grupo, key=lambda a: (a.llegada_min, a.id_movil))
    salida: list[tuple[Asignacion, list[str]]] = []
    while pendientes:
        rapida = pendientes[0]
        banda = [a for a in pendientes if _en_banda(a, rapida)]
        elegida = min(banda, key=_clave_desempate)
        marcas: list[str] = []
        if elegida.llegada_min > rapida.llegada_min:  # elegida por costo sobre una más rápida
            marcas.append("D02")
        empatadas = [a for a in banda if round(a.costo, 6) == round(elegida.costo, 6)]
        # D04 solo si alguna carga comparada es conocida y las cargas difieren (no si fue por id)
        if len(empatadas) > 1 and len({a.carga for a in empatadas}) > 1:
            marcas.append("D04")
        salida.append((elegida, marcas))
        pendientes.remove(elegida)
    return salida


def _ordenar(cands: list[Asignacion], objetivo: float) -> list[tuple[Asignacion, list[str]]]:
    cumplen = [a for a in cands if a.llegada_min <= objetivo + reglas.EPS]
    no_cumplen = [a for a in cands if a.llegada_min > objetivo + reglas.EPS]
    resultado: list[tuple[Asignacion, list[str]]] = []
    for pref in (reglas.PREFERIDA, reglas.PERMITIDA, reglas.NO_RECOMENDADA):
        resultado += _ordenar_banda([a for a in cumplen if a.preferencia == pref])
    # Las que no cumplen: dos niveles. Nivel 0 = PREFERIDA o PERMITIDA, nivel 1 = NO_RECOMENDADA
    # (nunca antes que el nivel 0). Dentro de cada nivel manda la llegada (minimizar el
    # exceso) con la misma banda D02 y desempates D04/id.
    for niveles in ((reglas.PREFERIDA, reglas.PERMITIDA), (reglas.NO_RECOMENDADA,)):
        resultado += _ordenar_banda([a for a in no_cumplen if a.preferencia in niveles])
    return resultado


# ------------------------------------------------------------ construcción

def _margen(llegada: float, objetivo: float) -> float:
    """objetivo - llegada; un margen despreciable (|m| < EPS) cuenta como 0."""
    m = objetivo - llegada
    return 0.0 if abs(m) < reglas.EPS else m


def _explicar_simple(a: Asignacion, objetivo: float, margen: float,
                     desde: str = "la solicitud") -> str:
    txt = f"{a.id_movil} ({a.tipo_movil}) puede salir desde {a.id_zona_origen}"
    if a.espera_min > 0:
        txt += f" tras liberarse en {fmt(a.espera_min)} min"
    if a.estimador_viaje == "modelo" and a.viaje_formula_min is not None:
        viaje = (f"viaje estimado por el modelo IA {fmt(a.viaje_min)} min "
                 f"(fórmula: {fmt(a.viaje_formula_min)} min)")
    else:
        viaje = f"viaje estimado {fmt(a.viaje_min)} min"
    txt += f"; {viaje} y llegada {fmt(a.llegada_min)} min desde {desde}"
    if margen >= 0:
        return txt + f"; cumple el objetivo de {fmt(objetivo)} min"
    return txt + f"; excede el objetivo de {fmt(objetivo)} min en {fmt(-margen)} min"


def _alternativa(asigs: list[Asignacion], objetivo: float, reglas_: list[str],
                 explicacion: str | None = None, desde: str = "la solicitud",
                 **extra) -> Alternativa:
    primera = asigs[0].llegada_min
    margen = _margen(primera, objetivo)
    reglas_ = list(reglas_)
    if any(a.estado == "EN_TRASLADO" for a in asigs):
        reglas_.append("D08")
    if any(a.estado == "EN_RUTA" for a in asigs):
        reglas_.append("R06")
    advertencias = [adv for a in asigs for adv in a.advertencias]
    return Alternativa(0, asigs, primera, primera <= objetivo + reglas.EPS, margen,
                       sum(a.costo for a in asigs), reglas_, advertencias,
                       explicacion or _explicar_simple(asigs[0], objetivo, margen, desde),
                       **extra)


def _plan_r04(vmd: Asignacion, ambulancias: list[Asignacion], objetivo: float) -> Alternativa:
    primer = replace(vmd, rol=reglas.ROL_PRIMER_RESPONDIENTE, advertencias=list(vmd.advertencias))
    margen_vmd = _margen(vmd.llegada_min, objetivo)
    if margen_vmd >= 0:
        estado_vmd = f"cumple el objetivo de {fmt(objetivo)} min"
    else:
        estado_vmd = f"excede el objetivo de {fmt(objetivo)} min en {fmt(-margen_vmd)} min"
    cabeza = (f"{vmd.id_movil} llega en {fmt(vmd.llegada_min)} min ({estado_vmd}) "
              "para estabilización")
    if not ambulancias:
        expl = f"{cabeza}; ambulancia pendiente de asignar (ninguna tiene llegada calculable)"
        alt = _alternativa([primer], objetivo, ["R04"], expl, ambulancia_pendiente=True)
        alt.advertencias.append("Ambulancia pendiente de asignar: ninguna ambulancia tiene "
                                "llegada calculable")
        return alt
    amb = min(ambulancias, key=lambda a: (a.llegada_min, *_clave_desempate(a)))
    amb = replace(amb, rol=reglas.ROL_ATENCION_Y_TRASLADO, advertencias=list(amb.advertencias))
    ventaja = amb.llegada_min - vmd.llegada_min
    tras = f", tras liberarse en {fmt(amb.espera_min)} min" if amb.espera_min > 0 else ""
    expl = (f"{cabeza}; {amb.id_movil} ({amb.tipo_movil}) llega en {fmt(amb.llegada_min)} min"
            f"{tras} para atención y traslado; ventaja {fmt(ventaja)} min")
    return _alternativa([primer, amb], objetivo, ["R04"], expl, ventaja_r04_min=ventaja,
                        llegada_ambulancia_min=amb.llegada_min)


def _cobertura_alta(flota: list[EstadoMovil], cat: Catalogo, instante: datetime
                    ) -> dict[str, set[str]]:
    """Zona ALTA -> ids de ambulancias DISPONIBLE/RETORNANDO que llegan en <= 20 min."""
    zonas = [z for z, d in cat.demanda_zonas.items() if d == "ALTA"]
    cobertura: dict[str, set[str]] = {z: set() for z in zonas}
    for est in flota:
        info = cat.moviles.get(est.id_movil)
        if (info is None or not info.activo or est.estado not in ESTADOS_ASIGNABLES
                or info.tipo_movil not in reglas.TIPOS_AMBULANCIA):
            continue
        try:
            factor = cat.factor(instante)
        except KeyError:
            continue  # sin factor de tráfico: esta ambulancia no cuenta para cobertura
        for z in zonas:
            par = cat.matriz.get((est.id_zona_actual, z))
            if par is not None and par[1] * factor <= reglas.COBERTURA_D03_MIN + reglas.EPS:
                cobertura[z].add(est.id_movil)
    return cobertura


def _aplicar_d03(alt: Alternativa, cobertura: dict[str, set[str]]) -> None:
    comprometidas = {a.id_movil for a in alt.asignaciones
                     if a.tipo_movil in reglas.TIPOS_AMBULANCIA}
    if not comprometidas:
        return
    sin_cobertura = sorted(z for z, ids in cobertura.items()
                           if ids and not (ids - comprometidas))
    if sin_cobertura:
        alt.reglas.append("D03")
        alt.advertencias.append(
            "D03: quedarían sin ambulancia disponible a ≤20 min las zonas de demanda ALTA: "
            + ", ".join(sin_cobertura) + " (cobertura calculada con la fórmula)")


# ------------------------------------------------------------------ público

def evaluar_plan(asignaciones: list[Asignacion], objetivo: float, flota: list[EstadoMovil],
                 catalogo: Catalogo, instante: datetime, desde: str = "la solicitud"
                 ) -> Alternativa:
    """Evalúa con la fórmula del motor un plan elegido por la persona (ya evaluadas sus móviles
    con `evaluar_movil`). Dos móviles = plan R04 (VMD primero, con rol PRIMER_RESPONDIENTE, y la
    ambulancia); una VMD con ese rol sola = R04 con ambulancia pendiente; si no, una sola móvil.
    Aplica D03, D08 y R06 igual que `recomendar`. La posición queda en 0."""
    if len(asignaciones) == 2:
        alt = _plan_r04(asignaciones[0], [asignaciones[1]], objetivo)
    elif asignaciones and asignaciones[0].rol == reglas.ROL_PRIMER_RESPONDIENTE:
        alt = _plan_r04(asignaciones[0], [], objetivo)
    else:
        alt = _alternativa(list(asignaciones), objetivo, [], desde=desde)
    _aplicar_d03(alt, _cobertura_alta(flota, catalogo, instante))
    return alt


def recomendar(solicitud: Solicitud, flota: list[EstadoMovil], instante: datetime,
               catalogo: Catalogo, minutos_decision: float = 0.0,
               forzar_traslado: bool = False, solo_traslado: bool = False,
               instante_referencia: datetime | None = None) -> Recomendacion:
    """Genera hasta 3 alternativas ordenadas y la lista de móviles descartadas.

    Todos los cálculos usan un único `instante`. `minutos_decision` (tiempo de
    decisión del despachador) se suma una sola vez a la llegada.

    Opcionales (F3, compatibles hacia atrás):
    - `solo_traslado`: la necesidad es solo una ambulancia con rol TRASLADO (p. ej. tras una
      reclasificación en sitio al alza): se descartan las no ambulancias y no hay R04 ni D07.
      Implica posible traslado (D06) y TAM/TAB nunca quedan NO_PERMITIDA: en los códigos 03 y 06,
      donde la tabla no los permite, pasan a NO_RECOMENDADA.
    - `instante_referencia`: la llegada (`llegada_min`, objetivo y orden) se mide desde ese
      instante (p. ej. la reclasificación) en vez de desde la solicitud; la llegada desde la
      solicitud queda en `Asignacion.desde_solicitud_min`. Exige `solo_traslado` (ValueError).
    """
    codigo = reglas.codigo_vigente(solicitud, instante)
    objetivo = float(reglas.OBJETIVO_MIN[codigo])
    traslado = forzar_traslado or solo_traslado or reglas.posible_traslado(
        solicitud.motivo_consulta, solicitud.discriminador)
    if instante_referencia is not None and not solo_traslado:
        raise ValueError("instante_referencia solo se admite con solo_traslado=True")
    if instante < solicitud.hora_solicitud:
        raise ValueError("El instante de cálculo es anterior a la hora de solicitud "
                         f"({instante} < {solicitud.hora_solicitud})")
    if minutos_decision < 0:
        raise ValueError(f"minutos_decision no puede ser negativo ({minutos_decision})")
    origen_medida = instante_referencia or solicitud.hora_solicitud
    if instante_referencia is not None and not (
            solicitud.hora_solicitud <= instante_referencia <= instante):
        raise ValueError("instante_referencia debe estar entre la solicitud y el instante de cálculo")
    base_min = (instante - origen_medida).total_seconds() / 60 + minutos_decision
    desfase_min = (origen_medida - solicitud.hora_solicitud).total_seconds() / 60
    desde = "la reclasificación" if instante_referencia is not None else "la solicitud"

    candidatas: list[Asignacion] = []
    estabilizacion: list[Asignacion] = []  # VMD en 01/02: solo dentro de R04 o como apoyo D07
    descartadas: list[Descarte] = []
    # Una sola predicción del modelo (N filas) para todas las móviles del punto.
    resultados = catalogo.en_lote(lambda: [
        evaluar_movil(est, solicitud, codigo, traslado, instante, base_min, catalogo,
                      solo_traslado) for est in flota])
    for r in resultados:
        if isinstance(r, Descarte):
            descartadas.append(r)
            continue
        r.desde_solicitud_min = r.llegada_min + desfase_min
        if solo_traslado and r.tipo_movil not in reglas.TIPOS_AMBULANCIA:
            descartadas.append(Descarte(r.id_movil, r.tipo_movil,
                                        "necesidad de traslado: solo ambulancias (R03)"))
        elif r.preferencia == reglas.SOLO_ESTABILIZACION:
            estabilizacion.append(r)
        else:
            candidatas.append(r)

    ordenadas = _ordenar(candidatas, objetivo)
    rol_unica = reglas.ROL_TRASLADO if solo_traslado else None
    alternativas = [_alternativa([replace(a, rol=rol_unica) if rol_unica else a], objetivo, marcas,
                                 desde=desde)
                    for a, marcas in ordenadas]

    # R04 (solo 01/02)
    mejor_vmd = min(estabilizacion, key=lambda a: (a.llegada_min, *_clave_desempate(a)),
                    default=None)
    vmd_usada = None
    if codigo in ("01", "02") and mejor_vmd is not None:
        ambulancias = [a for a in candidatas if a.tipo_movil in reglas.TIPOS_AMBULANCIA]
        if not any(a.llegada_min <= objetivo + reglas.EPS for a in ambulancias):
            primera_amb = min((a.llegada_min for a in ambulancias), default=None)
            if primera_amb is None or \
                    primera_amb - mejor_vmd.llegada_min >= reglas.VENTAJA_R04_MIN - reglas.EPS:
                alternativas.insert(0, _plan_r04(mejor_vmd, ambulancias, objetivo))
                vmd_usada = mejor_vmd

    alternativas = alternativas[:3]

    # D07: apoyo médico (campo aparte) si la principal de un 01 es una TAB
    if codigo == "01" and alternativas and mejor_vmd is not None:
        principal = alternativas[0]
        if len(principal.asignaciones) == 1 and principal.asignaciones[0].tipo_movil == "TAB" \
                and mejor_vmd.llegada_min <= objetivo + reglas.EPS:
            principal.apoyo_sugerido = replace(mejor_vmd, rol=reglas.ROL_APOYO_MEDICO,
                                               advertencias=list(mejor_vmd.advertencias))
            principal.reglas.append("D07")
            vmd_usada = mejor_vmd

    # D03
    cobertura = _cobertura_alta(flota, catalogo, instante)
    for i, alt in enumerate(alternativas, start=1):
        alt.posicion = i
        _aplicar_d03(alt, cobertura)

    # Las VMD usadas (R04 o apoyo D07) no se descartan.
    hubo_r04 = any("R04" in alt.reglas for alt in alternativas)
    motivo_vmd = ("no seleccionada para R04" if hubo_r04
                  else "solo estabilización: sin plan R04 no participa sola")
    for v in estabilizacion:
        if v is not vmd_usada:
            descartadas.append(Descarte(v.id_movil, v.tipo_movil, motivo_vmd))

    mensajes = [] if alternativas else ["Sin alternativas viables: revise las móviles descartadas"]
    return Recomendacion(solicitud.id_solicitud, codigo, objetivo, instante, traslado,
                         alternativas, descartadas, mensajes)
