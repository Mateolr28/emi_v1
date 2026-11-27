"""F3: simulador secuencial de un escenario (hitos = eventos + una decisión por fila de referencia).

Mantiene el estado de la flota minuto a minuto, pide al motor una recomendación en cada punto de
decisión y la compara con la decisión del despachador. Dos políticas de propagación del estado
(en ambas el motor recomienda en cada punto):
- "referencia": después de cada punto se aplica la móvil que eligió el despachador.
- "motor": se aplica lo que recomienda el motor (alternativa #1, plan R04 y apoyo D07 completos).
  Las columnas «ref» son la referencia evaluada en el estado del motor.

Sin fuga de información futura: la línea de tiempo prevista de una móvil usa siempre
llegada + mediana histórica; los eventos MOVIL_LIBERADA y las reclasificaciones solo actúan en su
minuto (si la realidad difiere de lo previsto, se registra como observación).

Demo académica con datos ficticios: el sistema recomienda, el despachador decide.
"""
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path

from app import reglas
from app.catalogo import RUTA_ENTRADA, cargar_catalogo, Catalogo
from app.escenarios import inicio_escenario, leer_csv, solicitud_de_escenario
from app.linea_tiempo import (LIBERADA, OCUPADOS, YA_LIBRE, Duraciones, MovilSim,
                              calcular_duraciones, flota_para_motor)
from app.metricas import (APOYO_MEDICO, PLAN_AMBULANCIA, POLITICAS, PRINCIPAL, REASIGNACION,
                          TRASLADO, Llegada, Punto, ResultadoBanco, ResultadoSolicitud,
                          ResultadoTraslado, tipo_punto, viaje_hoja_recalculado)
from app.motor import (Asignacion, Descarte, EstadoMovil, Recomendacion, _evaluar_movil, fmt,
                       recomendar)
from app.reglas import EPS, Solicitud


@dataclass
class Necesidad:
    """Necesidad de una ambulancia con rol TRASLADO (reclasificación en sitio al alza)."""
    id_solicitud: str
    rol: str
    minuto: float          # instante de la reclasificación
    id_movil_vmd: str      # la VMD que permanece en sitio hasta que llegue la ambulancia
    cubierta: bool = False
    retenida: bool = True  # False si la VMD ya estaba comprometida con otra solicitud


@dataclass
class Decision:
    """Lo que el motor decide en un punto (antes de compararlo con la referencia)."""
    rec: Recomendacion | None = None
    parte: Asignacion | None = None      # la parte del motor que se compara con la referencia
    propuesta: list[Asignacion] = field(default_factory=list)  # móviles que se contarían/aplicarían
    conserva: bool = False               # REASIGNACION ignorada: ya tenía móvil
    nec: Necesidad | None = None
    instante_ref: datetime | None = None


class Simulador:
    """Reproduce un escenario hito a hito con una política de propagación de estado."""

    def __init__(self, id_escenario: str, politica: str = "referencia",
                 catalogo: Catalogo | None = None, ruta: Path | str | None = None,
                 duraciones: Duraciones | None = None):
        if politica not in POLITICAS:
            raise ValueError(f"Política desconocida: {politica} (use {', '.join(POLITICAS)})")
        self.id_escenario = id_escenario
        self.politica = politica
        self._lado = "ref" if politica == "referencia" else "motor"  # lado que se aplica al estado
        base = Path(ruta) if ruta else RUTA_ENTRADA
        self.cat = catalogo or cargar_catalogo(base, "formula")  # F7: sin IA por defecto
        self.duraciones = duraciones or calcular_duraciones(base)
        self.inicio = inicio_escenario(id_escenario, base)

        self.moviles: dict[str, MovilSim] = {
            r["id_movil"]: MovilSim.inicial(
                r["id_movil"], r["estado"], r["id_zona_actual"],
                float(r["min_para_liberarse"]) if r["min_para_liberarse"] != "" else None)
            for r in leer_csv(base / "estado_inicial_moviles.csv")
            if r["id_escenario"] == id_escenario}
        # Las clasificaciones posteriores se van añadiendo con los eventos (R07).
        self.solicitudes: dict[str, Solicitud] = {}
        for r in leer_csv(base / "solicitudes.csv"):
            if r["id_escenario"] == id_escenario:
                s = solicitud_de_escenario(r["id_solicitud"], base)
                s.clasificaciones = []
                self.solicitudes[s.id_solicitud] = s
        self.cerradas: set[str] = set()      # canceladas
        self.en_cola: set[str] = set()       # móvil desviada o reserva eliminada: vuelve a la cola
        self.pendientes: set[str] = set()    # política motor: sin alternativa en su punto
        self.necesidades: list[Necesidad] = []
        self.registro: list[str] = []        # bitácora legible
        self.observaciones: list[str] = []   # observaciones de eventos (no ligadas a un punto)
        self.resultados: list[Punto] = []
        self.traslados: list = []            # ResultadoTraslado medidos
        self.aplicaciones: list[tuple[str, Asignacion]] = []  # cada móvil aplicada, una vez
        self._planes: dict[str, Recomendacion] = {}
        self._asignadas: dict[tuple[str, str], Asignacion] = {}
        # Llegada de la primera móvil que llega, por lado y solicitud (ausente = no atendida)
        self._primera: dict[str, dict[str, Llegada]] = {"ref": {}, "motor": {}}
        self._ultimo_punto: dict[str, Punto] = {}

        eventos = [e for e in leer_csv(base / "eventos.csv") if e["id_escenario"] == id_escenario]
        decisiones = [d for d in leer_csv(base / "decision_despachador.csv")
                      if d["id_escenario"] == id_escenario]
        self._eventos: dict[float, list[dict[str, str]]] = {}
        self._decisiones: dict[float, list[dict[str, str]]] = {}
        for e in eventos:
            self._eventos.setdefault(float(e["minuto"]), []).append(e)
        for d in decisiones:
            self._decisiones.setdefault(float(d["minuto_asignacion"]), []).append(d)
        self._minutos = sorted(set(self._eventos) | set(self._decisiones))
        self._pos = 0

    # ------------------------------------------------------------ utilidades
    def _instante(self, m: float) -> datetime:
        return self.inicio + timedelta(minutes=m)

    def _minuto(self, instante: datetime) -> float:
        return (instante - self.inicio).total_seconds() / 60

    def _log(self, m: float, texto: str, observacion: bool = False) -> None:
        if observacion:
            self.observaciones.append(f"min {m:g}: {texto}")
            texto = f"OBSERVACIÓN: {texto}"
        self.registro.append(f"min {m:g}: {texto}")

    def estado_movil(self, id_movil: str, m: float) -> EstadoMovil:
        return self.moviles[id_movil].estado_en(m)

    def flota(self, m: float) -> list[EstadoMovil]:
        return [mov.estado_en(m) for mov in self.moviles.values()]

    def codigo_vigente(self, id_solicitud: str, m: float) -> str:
        return reglas.codigo_vigente(self.solicitudes[id_solicitud], self._instante(m))

    def _tipo(self, id_movil: str) -> str:
        info = self.cat.moviles.get(id_movil)
        return info.tipo_movil if info else "?"

    def _flota_para_motor(self, m: float) -> tuple[list[EstadoMovil], list[Descarte]]:
        """Las móviles reservadas (salida futura ya comprometida) no se ofrecen al motor."""
        return flota_para_motor(self.moviles.values(), m, self._tipo)

    def flota_para_motor(self, m: float) -> tuple[list[EstadoMovil], list[Descarte]]:
        """Versión pública de `_flota_para_motor` (flota ofrecida y reservadas descartadas)."""
        return self._flota_para_motor(m)

    def recomendar_en(self, id_solicitud: str, m: float, catalogo: Catalogo | None = None,
                      **kw) -> Recomendacion:
        """Versión pública de `_recomendar` para una solicitud del escenario. `catalogo` (F7)
        evalúa el punto con otro catálogo (p. ej. con el estimador configurado) sin tocar el
        estado reconstruido, que usa el del simulador."""
        return self._recomendar(self.solicitudes[id_solicitud], m, catalogo, **kw)

    def plan_de(self, id_solicitud: str) -> Recomendacion | None:
        """Última recomendación completa hecha para la solicitud en un punto principal (su plan)."""
        return self._planes.get(id_solicitud)

    def _recomendar(self, sol: Solicitud, m: float, catalogo: Catalogo | None = None,
                    **kw) -> Recomendacion:
        flota, extra = self._flota_para_motor(m)
        rec = recomendar(sol, flota, self._instante(m), catalogo or self.cat, **kw)
        rec.descartadas.extend(extra)
        return rec

    def necesidad_abierta(self, id_solicitud: str) -> Necesidad | None:
        return next((n for n in self.necesidades
                     if n.id_solicitud == id_solicitud and not n.cubierta), None)

    def recomendar_traslado(self, nec: Necesidad, m: float) -> Recomendacion:
        """Recomendación solo con ambulancias (rol TRASLADO), medida desde la reclasificación."""
        return self._recomendar(self.solicitudes[nec.id_solicitud], m, solo_traslado=True,
                                instante_referencia=self._instante(nec.minuto))

    # --------------------------------------------------------------- eventos
    def _aplicar_evento(self, e: dict[str, str], m: float) -> None:
        manejadores = {
            "MOVIL_LIBERADA": self._evento_movil_liberada,
            "RECLASIFICACION_TELEFONICA": self._evento_reclasificacion_telefonica,
            "RECLASIFICACION_EN_SITIO": self._evento_reclasificacion_en_sitio,
            "CANCELACION": self._evento_cancelacion,
            "REASIGNACION": self._evento_reasignacion,
        }
        manejador = manejadores.get(e["tipo_evento"])
        if manejador is None:
            self._log(m, f"evento desconocido {e['tipo_evento']}: ignorado")
        else:
            manejador(e, m)

    def _evento_movil_liberada(self, e: dict[str, str], m: float) -> None:
        id_movil = e["id_movil"]
        mov = self.moviles.get(id_movil)
        if mov is None:
            return
        resultado, desde = mov.liberar(m)
        if resultado == LIBERADA:
            self._log(m, f"{id_movil} liberada: queda DISPONIBLE")
        elif resultado == YA_LIBRE:
            if desde is not None and desde < m - EPS:
                self._log(m, f"{id_movil}: liberación real posterior a la prevista (según la "
                             f"mediana ya estaba libre desde el min {fmt(desde)}); no se alarga "
                             "retroactivamente", observacion=True)
            else:
                self._log(m, f"{id_movil}: ya figuraba libre")
        else:
            self._log(m, f"{id_movil}: MOVIL_LIBERADA ignorada (no está ocupada: en ruta o fuera "
                         "de servicio)")

    def _reclasificar(self, sid: str, m: float, nuevo: str) -> str:
        sol = self.solicitudes[sid]
        anterior = reglas.codigo_vigente(sol, self._instante(m))
        sol.clasificaciones.append((self._instante(m), nuevo))
        return anterior

    def _evento_reclasificacion_telefonica(self, e: dict[str, str], m: float) -> None:
        sid = e["id_solicitud"]
        anterior = self._reclasificar(sid, m, e["nueva_clasificacion"])
        self._log(m, f"{sid} reclasificada por teléfono {anterior} -> {e['nueva_clasificacion']}")

    def _evento_reclasificacion_en_sitio(self, e: dict[str, str], m: float) -> None:
        sid, nuevo = e["id_solicitud"], e["nueva_clasificacion"]
        anterior = self._reclasificar(sid, m, nuevo)
        al_alza = reglas.PRIORIDAD[nuevo] < reglas.PRIORIDAD[anterior]
        self._log(m, f"{sid} reclasificada en sitio {anterior} -> {nuevo} "
                     f"({'al alza' if al_alza else 'a la baja'})")
        if not al_alza:
            return  # a la baja: sin necesidad nueva; la liberación la trae MOVIL_LIBERADA
        en_sitio = [mov for mov in self.moviles.values() if mov.atendio_en_sitio(sid, m)]
        if not en_sitio:
            self._log(m, f"{sid}: no hay móvil en sitio; no se crea necesidad de traslado")
            return
        mov = next((x for x in en_sitio if x.en_sitio(sid, m)), en_sitio[0])
        if self._tipo(mov.id_movil) != "VMD":
            self._log(m, f"{sid}: la móvil en sitio ({mov.id_movil}) ya es ambulancia")
            return
        retenida = True
        if mov.en_sitio(sid, m):
            eliminadas = mov.retener(m, sid) or []  # la VMD permanece hasta que llegue la ambulancia
        elif mov.reabrir(sid, m):
            eliminadas = []
            self._log(m, f"{mov.id_movil} ya estaba libre según la mediana y sin compromisos: "
                         "se reabre su atención en sitio en este minuto", observacion=True)
        else:
            eliminadas, retenida = [], False
            self._log(m, f"discrepancia: según la mediana {mov.id_movil} ya había terminado en "
                         f"{sid} y está comprometida con otra solicitud: no se retiene; la "
                         "necesidad de ambulancia se registra igual", observacion=True)
        for otra in eliminadas:
            self._devolver_a_cola(otra, mov.id_movil, m, None, "reserva eliminada al retener")
        self.necesidades.append(Necesidad(sid, reglas.ROL_TRASLADO, m, mov.id_movil, retenida=retenida))
        self._log(m, f"{sid}: necesidad de ambulancia TRASLADO; {mov.id_movil} (VMD) "
                     + ("permanece en sitio hasta su llegada" if retenida else "ya no está en sitio"))

    def _evento_cancelacion(self, e: dict[str, str], m: float) -> None:
        sid = e["id_solicitud"]
        sol = self.solicitudes[sid]
        self.cerradas.add(sid)
        self.en_cola.discard(sid)
        self.pendientes.discard(sid)
        liberadas = [mov.id_movil for mov in self.moviles.values()
                     if mov.cancelar(sid, m, sol.id_zona)]
        for id_movil in liberadas:
            self._asignadas.pop((sid, id_movil), None)
        detalle = (f"; queda DISPONIBLE en {sol.id_zona} (aproximación: su destino): "
                   + ", ".join(liberadas)) if liberadas else "; sin móvil asignada"
        self._log(m, f"{sid} cancelada{detalle}")

    def _evento_reasignacion(self, e: dict[str, str], m: float) -> None:
        sid, id_movil = e["id_solicitud"], e["id_movil"]
        if self.politica == "referencia":
            self._log(m, f"desvío de {id_movil} desde {sid} anunciado: se aplica en la decisión "
                         "de la solicitud nueva (la original vuelve a la cola)")
        else:
            self._log(m, f"REASIGNACION de {id_movil} ignorada en política motor (decide R06)")

    # ------------------------------------------------------------- aplicación
    def _devolver_a_cola(self, sid: str, id_movil: str, m: float, punto: Punto | None,
                         motivo: str) -> None:
        """La solicitud pierde su móvil (desvío R06 o reserva eliminada): vuelve a la cola."""
        self._asignadas.pop((sid, id_movil), None)
        restantes = [a for (s, _i), a in self._asignadas.items() if s == sid]
        previa = self._primera[self._lado].get(sid)
        if restantes:  # aún le queda otra móvil: la primera en llegar pasa a ser la suya
            primera = min(restantes, key=lambda a: a.llegada_min)
            if previa is not None:
                self._primera[self._lado][sid] = Llegada(primera.llegada_min, previa.objetivo)
        else:
            self.en_cola.add(sid)
            self._primera[self._lado].pop(sid, None)
        texto = f"{motivo}: {sid} vuelve a la cola"
        if punto is not None:
            punto.observaciones.append(texto)
        self._log(m, f"{id_movil}: {texto}")

    def _aplicar(self, asig: Asignacion, sol: Solicitud, m: float, punto: Punto) -> float:
        """Compromete la móvil en el estado. Devuelve el minuto (del escenario) de llegada."""
        codigo = reglas.codigo_vigente(sol, self._instante(m))
        salida = self._minuto(asig.salida)
        llegada = salida + asig.viaje_min
        duracion, _origen = self.duraciones.de(asig.tipo_movil, codigo)
        libera = llegada + duracion  # siempre la mediana: no se usan eventos futuros
        desviada, eliminadas = self.moviles[asig.id_movil].asignar(
            m, salida, llegada, libera, sol.id_zona, sol.id_solicitud, codigo)
        if desviada and desviada != sol.id_solicitud:
            self._devolver_a_cola(desviada, asig.id_movil, m, punto, "desvío R06")
        for otra in eliminadas:
            self._devolver_a_cola(otra, asig.id_movil, m, punto,
                                  "reserva posterior eliminada al asignar")
        self.en_cola.discard(sol.id_solicitud)
        self.pendientes.discard(sol.id_solicitud)
        self._asignadas[(sol.id_solicitud, asig.id_movil)] = asig
        self.aplicaciones.append((sol.id_solicitud, asig))
        self._log(m, f"{asig.id_movil} asignada a {sol.id_solicitud}: sale {fmt(salida)}, llega "
                     f"{fmt(llegada)}, libre {fmt(libera)}")
        return llegada

    # ---------------------------------------------------------------- bucle
    def ejecutar(self, hasta: float | None = None) -> list[Punto]:
        """Procesa los hitos con minuto <= `hasta` (todos si None). Se puede llamar por tramos."""
        while self._pos < len(self._minutos) and (
                hasta is None or self._minutos[self._pos] <= hasta + EPS):
            m = self._minutos[self._pos]
            self._pos += 1
            for e in self._eventos.get(m, []):
                self._aplicar_evento(e, m)
            filas = self._ordenar_decisiones(m)
            for fila in filas:
                self.resultados.append(self._decidir(fila, m))
            if filas and self.politica == "motor":
                self._redecidir_cola(m)
        return self.resultados

    def avanzar_hasta_punto(self, id_solicitud: str, orden: int) -> tuple[dict[str, str], float]:
        """Deja el estado justo ANTES del punto de decisión (id_solicitud, orden) de la fila de
        referencia: hitos anteriores completos; en su minuto, los eventos y las decisiones previas
        (orden R01) ya aplicadas, pero no ésta. Devuelve (fila de referencia, minuto). Después de
        llamarlo no se debe seguir avanzando el simulador. KeyError si el punto no existe."""
        objetivo = next(((m, f) for m, filas in self._decisiones.items() for f in filas
                         if f["id_solicitud"] == id_solicitud and int(f["orden_movil"]) == orden),
                        None)
        if objetivo is None:
            raise KeyError(f"Punto de decisión desconocido: {id_solicitud} orden {orden}")
        m, fila = objetivo
        self.ejecutar(hasta=m - 1e-6)  # solo los hitos estrictamente anteriores
        # `if` y no `while`: tras ejecutar(hasta=m-1e-6) solo puede quedar el hito de este minuto
        # (los minutos del escenario son distintos y distan más que 1e-6).
        if self._pos < len(self._minutos) and self._minutos[self._pos] <= m + EPS:
            self._pos += 1  # el hito de este minuto se consume aquí, a medias
            for e in self._eventos.get(m, []):
                self._aplicar_evento(e, m)
            for previa in self._ordenar_decisiones(m):
                if previa is fila:
                    break
                self.resultados.append(self._decidir(previa, m))
        return fila, m

    def _ordenar_decisiones(self, m: float) -> list[dict[str, str]]:
        """R01 entre solicitudes distintas del mismo minuto; luego orden de la móvil."""
        filas = self._decisiones.get(m, [])
        if not filas:
            return []
        vistas: dict[str, Solicitud] = {}
        for f in filas:
            vistas.setdefault(f["id_solicitud"], self.solicitudes[f["id_solicitud"]])
        cola = reglas.ordenar_cola(list(vistas.values()), self._instante(m))
        rango = {s.id_solicitud: i for i, s in enumerate(cola)}
        return sorted(filas, key=lambda f: (rango[f["id_solicitud"]], int(f["orden_movil"])))

    def _redecidir_cola(self, m: float) -> None:
        """Política motor, al final de un minuto con decisiones: la cola (desviadas, reservas
        eliminadas) y las pendientes se vuelven a decidir por R01 con el estado resultante."""
        ids = [s for s in sorted(self.en_cola | self.pendientes) if s not in self.cerradas]
        if not ids:
            return
        for sol in reglas.ordenar_cola([self.solicitudes[s] for s in ids], self._instante(m)):
            sid = sol.id_solicitud
            punto = self._ultimo_punto.get(sid)
            rec = self._recomendar(sol, m)
            if punto is None or not rec.alternativas:
                continue
            self._planes[sid] = rec
            alt = rec.alternativas[0]
            propuesta = self._con_apoyo(alt, punto)
            aplicadas = [a for a in propuesta if (sid, a.id_movil) not in self._asignadas]
            for a in aplicadas:
                self._aplicar(a, sol, m, punto)
            if alt.asignaciones[0] in aplicadas:
                codigo = reglas.codigo_vigente(sol, self._instante(m))
                self._primera["motor"][sid] = Llegada(alt.asignaciones[0].llegada_min,
                                                      reglas.OBJETIVO_MIN[codigo])
            punto.contado_motor += aplicadas
            punto.km_motor = (punto.km_motor or 0.0) + sum(a.distancia_km for a in aplicadas)
            punto.costo_motor = (punto.costo_motor or 0.0) + sum(a.costo for a in aplicadas)
            punto.observaciones.append(
                f"re-decidida por R01 al final del min {m:g}: "
                + "+".join(a.id_movil for a in aplicadas))
            self._log(m, f"{sid} re-decidida por R01: " + "+".join(a.id_movil for a in aplicadas))

    def _con_apoyo(self, alt, punto: Punto) -> list[Asignacion]:
        """En política motor el apoyo D07 sugerido se aplica en el punto principal."""
        propuesta = list(alt.asignaciones)
        if self.politica == "motor" and alt.apoyo_sugerido is not None:
            propuesta.append(alt.apoyo_sugerido)
            punto.observaciones.append(f"apoyo D07 {alt.apoyo_sugerido.id_movil} aplicado en el "
                                       "punto principal")
        return propuesta

    # --------------------------------------------------------- referencia (despachador)
    def _evaluar_referencia(self, id_movil: str, sol: Solicitud, m: float, codigo: str,
                            instante_ref: datetime | None, solo_traslado: bool = False,
                            catalogo: Catalogo | None = None
                            ) -> tuple[Asignacion | None, str | None]:
        """La móvil de referencia con el mismo motor y el mismo estado. `catalogo` (F7) fija el
        estimador del viaje de esta evaluación (por defecto el del simulador: la fórmula).
        Devuelve (asignación, None) o (None, motivo) si no se puede evaluar (nunca inventa 0)."""
        cat = catalogo or self.cat
        est = self.moviles[id_movil].estado_en(m)
        instante = self._instante(m)
        origen = instante_ref or sol.hora_solicitud
        base_min = (instante - origen).total_seconds() / 60
        traslado = solo_traslado or reglas.posible_traslado(sol.motivo_consulta, sol.discriminador)
        try:
            r = _evaluar_movil(est, sol, codigo, traslado, instante, base_min, cat,
                               solo_traslado)
        except KeyError as exc:
            return None, f"dato faltante ({exc})"
        desfase = (origen - sol.hora_solicitud).total_seconds() / 60
        if isinstance(r, Asignacion):
            r.desde_solicitud_min = r.llegada_min + desfase
            return r, None
        # El motor la descartaría: se calcula igual con la fórmula (sin sus reglas) y se advierte.
        info = cat.moviles.get(id_movil)
        par = cat.matriz.get((est.id_zona_actual, sol.id_zona))
        if info is None or par is None:
            return None, f"ruta o móvil sin datos ({r.motivo})"
        espera = 0.0
        if est.estado in OCUPADOS:
            if est.min_para_liberarse is None:
                return None, f"liberación desconocida: llegada indeterminada ({r.motivo})"
            espera = max(0.0, est.min_para_liberarse)
        salida = instante + timedelta(minutes=espera)
        try:
            viaje, viaje_formula, estimador, motivo_est = cat.estimar_viaje(
                par[1], par[0], salida, info.tipo_movil, codigo)
        except KeyError:
            return None, "sin factor de tráfico"
        rol = (reglas.ROL_ATENCION_Y_TRASLADO if info.tipo_movil in reglas.TIPOS_AMBULANCIA
               else reglas.ROL_ATENCION)
        return Asignacion(id_movil, info.tipo_movil, rol, est.id_zona_actual, est.estado,
                          "NO_EVALUADA", espera, salida, viaje, par[0],
                          base_min + espera + viaje,
                          par[0] * info.costo_km + viaje / 60 * info.costo_hora,
                          cat.carga_historica(id_movil, instante),
                          [f"calculada fuera de las reglas del motor: {r.motivo}"],
                          base_min + espera + viaje + desfase, viaje_formula, estimador,
                          motivo_est), None

    evaluar_referencia = _evaluar_referencia  # nombre público (usado por la API en la revisión)

    def _reevaluar(self, parte: Asignacion, sol: Solicitud, m: float, codigo: str
                   ) -> Asignacion | None:
        """Vuelve a evaluar una móvil sugerida antes (plan R04, apoyo D07) con el estado actual."""
        mov = self.moviles[parte.id_movil]
        if mov.reserva_en(m):
            return None
        instante = self._instante(m)
        r = _evaluar_movil(mov.estado_en(m), sol, codigo,
                           reglas.posible_traslado(sol.motivo_consulta, sol.discriminador),
                           instante, (instante - sol.hora_solicitud).total_seconds() / 60, self.cat)
        return replace(r, rol=parte.rol) if isinstance(r, Asignacion) else None

    # ------------------------------------------------------ puntos de decisión
    def _decidir(self, fila: dict[str, str], m: float) -> Punto:
        sid, orden, rol = fila["id_solicitud"], int(fila["orden_movil"]), fila["rol"]
        sol = self.solicitudes[sid]
        instante = self._instante(m)
        codigo = reglas.codigo_vigente(sol, instante)
        tipo = tipo_punto(rol, orden)
        punto = Punto(self.id_escenario, sid, orden, m, tipo, codigo, rol, fila["id_movil"],
                      fila["comentario_coordinador"], politica=self.politica)
        punto.tiempo_hoja_min = float(fila["tiempo_estimado_llegada_min"])
        punto.viaje_hoja_recalculado_min = viaje_hoja_recalculado(fila, sol.id_zona, self.cat,
                                                                  instante)
        self._ultimo_punto[sid] = punto
        if sid in self.cerradas:
            punto.observaciones.append("solicitud cancelada antes de este punto: no se decide")
            return punto
        manejador = {
            PRINCIPAL: self._punto_principal,
            REASIGNACION: self._punto_reasignacion,
            PLAN_AMBULANCIA: self._punto_plan_ambulancia,
            APOYO_MEDICO: self._punto_apoyo_medico,
            TRASLADO: self._punto_traslado,
        }[tipo]
        decision = manejador(punto, sol, m, codigo)
        self._cerrar_punto(punto, decision, sol, m, codigo)
        return punto

    def _decision_estandar(self, punto: Punto, sol: Solicitud, m: float) -> Decision:
        """Recomendación completa del motor para una solicitud (alternativa #1 con su plan)."""
        rec = self._recomendar(sol, m)
        self._planes[sol.id_solicitud] = rec
        if not rec.alternativas:
            punto.observaciones.append("el motor no tiene alternativa: la solicitud queda pendiente")
            self._log(m, f"{sol.id_solicitud}: el motor no tiene alternativa; queda pendiente")
            if self.politica == "motor":
                self.pendientes.add(sol.id_solicitud)
            return Decision(rec)
        alt = rec.alternativas[0]
        return Decision(rec, alt.asignaciones[0], self._con_apoyo(alt, punto))

    def _punto_principal(self, punto: Punto, sol: Solicitud, m: float, codigo: str) -> Decision:
        return self._decision_estandar(punto, sol, m)

    def _punto_reasignacion(self, punto: Punto, sol: Solicitud, m: float, codigo: str) -> Decision:
        sid = sol.id_solicitud
        actuales = [a for (s, _i), a in self._asignadas.items() if s == sid]
        if self.politica == "motor" and sid not in self.en_cola and actuales:
            punto.observaciones.append("la solicitud conserva su móvil: el motor no desvió la "
                                       "anterior (REASIGNACION ignorada); su costo ya se contó")
            return Decision(parte=actuales[0], conserva=True)
        return self._decision_estandar(punto, sol, m)

    def _punto_plan_ambulancia(self, punto: Punto, sol: Solicitud, m: float, codigo: str
                               ) -> Decision:
        sid = sol.id_solicitud
        rec = self._planes.get(sid)
        alt = rec.alternativas[0] if rec and rec.alternativas else None
        # La ambulancia del plan R04 es una segunda móvil: solo se busca en asignaciones[1:]
        parte = None
        if alt is not None and "R04" in alt.reglas:
            parte = next((a for a in alt.asignaciones[1:]
                          if a.tipo_movil in reglas.TIPOS_AMBULANCIA), None)
        if parte is not None:
            if self.politica == "motor" and (sid, parte.id_movil) not in self._asignadas:
                nueva = self._reevaluar(parte, sol, m, codigo)
                if nueva is None:
                    punto.observaciones.append(f"{parte.id_movil} ya no está disponible: "
                                               "no se aplica")
                    return Decision(rec, parte)
                return Decision(rec, parte, [nueva])
            punto.ya_cubierto_por_plan = True
            punto.observaciones.append("ya cubierto por el plan")
            return Decision(rec, parte)
        if alt is not None and alt.asignaciones[0].tipo_movil in reglas.TIPOS_AMBULANCIA:
            punto.observaciones.append("el motor no mandó segunda móvil: su principal ya es una "
                                       "ambulancia (km y costo ya contados en el punto principal)")
            return Decision(rec)
        rec2 = self._recomendar(sol, m, solo_traslado=True)
        punto.observaciones.append("el plan previo no incluía ambulancia: se recomienda de nuevo "
                                   "en este punto")
        if not rec2.alternativas:
            return Decision(rec2)
        parte = rec2.alternativas[0].asignaciones[0]
        return Decision(rec2, parte, [replace(parte, rol=reglas.ROL_ATENCION_Y_TRASLADO)])

    def _punto_apoyo_medico(self, punto: Punto, sol: Solicitud, m: float, codigo: str) -> Decision:
        sid = sol.id_solicitud
        rec = self._planes.get(sid)
        alt = rec.alternativas[0] if rec and rec.alternativas else None
        parte = alt.apoyo_sugerido if alt is not None else None
        if parte is None:
            punto.observaciones.append("el motor no sugirió apoyo médico en el punto previo")
            return Decision(rec)
        if self.politica == "referencia":
            return Decision(rec, parte, [parte])  # el apoyo se cuenta aquí (no en el principal)
        if (sid, parte.id_movil) in self._asignadas:  # ya aplicado en el punto principal
            punto.ya_cubierto_por_plan = True
            punto.observaciones.append("ya cubierto por el plan")
            return Decision(rec, parte)
        nueva = self._reevaluar(parte, sol, m, codigo)
        if nueva is None:
            punto.observaciones.append(f"{parte.id_movil} ya no está disponible: no se aplica")
            return Decision(rec, parte)
        return Decision(rec, parte, [nueva])

    def _punto_traslado(self, punto: Punto, sol: Solicitud, m: float, codigo: str) -> Decision:
        nec = self.necesidad_abierta(sol.id_solicitud)
        instante_ref = self._instante(nec.minuto) if nec else None
        rec = self._recomendar(sol, m, solo_traslado=True, instante_referencia=instante_ref)
        if nec is None:
            punto.observaciones.append(
                "sin necesidad de traslado abierta en el estado simulado (no hay VMD en sitio): "
                "no se mide contra el objetivo original")
        parte = rec.alternativas[0].asignaciones[0] if rec.alternativas else None
        propuesta = [parte] if parte is not None and (nec or self.politica == "referencia") else []
        return Decision(rec, parte, propuesta, nec=nec, instante_ref=instante_ref)

    # ------------------------------------------------------- cierre de un punto
    def _cerrar_punto(self, punto: Punto, dec: Decision, sol: Solicitud, m: float, codigo: str
                      ) -> None:
        sid, ref_id, tipo = sol.id_solicitud, punto.movil_referencia, punto.tipo_punto
        objetivo = reglas.OBJETIVO_MIN[codigo]
        medible = tipo in (PRINCIPAL, REASIGNACION) or (tipo == TRASLADO and dec.nec is not None)

        # referencia evaluada con el estado actual (o su compromiso previo con el motor)
        previa = self._asignadas.get((sid, ref_id)) if self.politica == "motor" else None
        if previa is not None:
            asig_ref, nota = previa, None
        else:
            asig_ref, nota = self._evaluar_referencia(ref_id, sol, m, codigo, dec.instante_ref,
                                                      solo_traslado=tipo == TRASLADO)
        punto.asig_ref = asig_ref
        if asig_ref is not None:
            punto.viaje_ref_estado_min = asig_ref.viaje_min
            punto.llegada_ref_recalculada_min = asig_ref.llegada_min
            punto.km_ref, punto.costo_ref = asig_ref.distancia_km, asig_ref.costo
            punto.observaciones += [a for a in asig_ref.advertencias if "fuera de las reglas" in a]
        else:
            punto.observaciones.append(f"no se pudo evaluar la móvil de referencia: {nota}")

        # parte del motor
        punto.recomendacion, punto.parte_motor = dec.rec, dec.parte
        if dec.parte is not None:
            punto.movil_motor = dec.parte.id_movil
            if not dec.conserva:
                punto.llegada_motor_min = dec.parte.llegada_min
        if dec.rec is not None and dec.rec.alternativas:
            alt1 = dec.rec.alternativas[0]
            punto.moviles_plan_motor = [a.id_movil for a in alt1.asignaciones]
            punto.reglas_motor = list(alt1.reglas)
            punto.advertencias_d03 = [a for a in alt1.advertencias if a.startswith("D03")]
        punto.coincide = dec.parte is not None and dec.parte.id_movil == ref_id
        if medible:
            if punto.llegada_ref_recalculada_min is not None:
                punto.cumple_ref = punto.llegada_ref_recalculada_min <= objetivo + EPS
            if not dec.conserva:  # sin respuesta del motor cuenta como no cumple
                punto.cumple_motor = dec.parte is not None and dec.parte.llegada_min <= objetivo + EPS
        self._comparar_alternativas(punto, dec.rec, ref_id)

        # propagación del estado según la política
        if self.politica == "referencia":
            a_aplicar = [asig_ref] if asig_ref is not None else []
            contado = dec.propuesta  # el motor no se aplica: se cuenta lo que recomienda
        else:
            a_aplicar = [a for a in dec.propuesta if (sid, a.id_movil) not in self._asignadas]
            contado = a_aplicar
        llegadas = {a.id_movil: self._aplicar(a, sol, m, punto) for a in a_aplicar}
        punto.contado_motor = list(contado)
        if contado:  # km y costo: cada móvil una vez; sin nada aplicado/recomendado = None
            punto.km_motor = sum(a.distancia_km for a in contado)
            punto.costo_motor = sum(a.costo for a in contado)

        # llegada de la primera móvil por solicitud (una sola entrada por solicitud)
        if tipo in (PRINCIPAL, REASIGNACION):
            self._registrar_primera(punto, dec, asig_ref, a_aplicar, objetivo)
        elif tipo == TRASLADO and dec.nec is not None:
            self._registrar_traslado(punto, dec, asig_ref, a_aplicar, objetivo, llegadas)

    def _registrar_primera(self, punto: Punto, dec: Decision, asig_ref: Asignacion | None,
                           a_aplicar: list[Asignacion], objetivo: float) -> None:
        sid, reasigna = punto.id_solicitud, punto.tipo_punto == REASIGNACION
        # referencia: la última fila de primera atención manda (el reemplazo anula al desviado)
        if asig_ref is not None:
            self._primera["ref"][sid] = Llegada(asig_ref.llegada_min, objetivo)
        elif reasigna:
            self._primera["ref"].pop(sid, None)
        # motor
        if dec.conserva:
            return
        if self.politica == "referencia":
            aplicada = dec.parte
        else:
            aplicada = dec.parte if any(a is dec.parte for a in a_aplicar) else None
        if aplicada is not None:
            self._primera["motor"][sid] = Llegada(aplicada.llegada_min, objetivo)
        elif reasigna:
            self._primera["motor"].pop(sid, None)

    def _registrar_traslado(self, punto: Punto, dec: Decision, asig_ref: Asignacion | None,
                            a_aplicar: list[Asignacion], objetivo: float,
                            llegadas: dict[str, float]) -> None:
        nec = dec.nec
        ref = Llegada(asig_ref.llegada_min, objetivo) if asig_ref is not None else None
        if self.politica == "referencia":
            motor = Llegada(dec.parte.llegada_min, objetivo) if dec.parte is not None else None
        else:
            aplicada = dec.parte is not None and any(a is dec.parte for a in a_aplicar)
            motor = Llegada(dec.parte.llegada_min, objetivo) if aplicada else None
        self.traslados.append(ResultadoTraslado(self.id_escenario, punto.id_solicitud,
                                                nec.minuto, ref, motor))
        if llegadas:  # la ambulancia aplicada llega: la VMD queda libre en ese momento
            nec.cubierta = True
            if nec.retenida:
                self.moviles[nec.id_movil_vmd].fijar_liberacion(min(llegadas.values()))

    def _comparar_alternativas(self, punto: Punto, rec: Recomendacion | None, ref_id: str) -> None:
        """¿La móvil de referencia estaba entre las alternativas? Si no, motivo de descarte."""
        if rec is None:
            return
        posicion = next((alt.posicion for alt in rec.alternativas
                         if any(a.id_movil == ref_id for a in alt.asignaciones)), None)
        apoyo = any(alt.apoyo_sugerido and alt.apoyo_sugerido.id_movil == ref_id
                    for alt in rec.alternativas)
        punto.posicion_ref = posicion
        punto.ref_en_alternativas = posicion is not None or apoyo
        if not punto.ref_en_alternativas:
            motivo = next((d.motivo for d in rec.descartadas if d.id_movil == ref_id), None)
            punto.motivo_descarte_ref = motivo or "no figura entre las 3 primeras alternativas"

    # ------------------------------------------------------------- resultados
    def resultados_solicitudes(self) -> list[ResultadoSolicitud]:
        """Una entrada por solicitud del escenario (atendida o no, cancelada o no)."""
        return [ResultadoSolicitud(self.id_escenario, sid, self._primera["ref"].get(sid),
                                   self._primera["motor"].get(sid), sid in self.cerradas)
                for sid in self.solicitudes]

    def resultado(self) -> ResultadoBanco:
        return ResultadoBanco(self.politica, list(self.resultados), self.resultados_solicitudes(),
                              list(self.traslados))
