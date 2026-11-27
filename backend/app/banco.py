"""F3: banco de reproducción de los escenarios de referencia (fachada y CLI).

Un simulador secuencial por escenario (`app.simulador`) mantiene el estado de la flota minuto a
minuto sobre las líneas de tiempo de cada móvil (`app.linea_tiempo`), pide al motor una
recomendación en cada punto de decisión y la compara con la decisión del despachador. Las métricas
(`app.metricas`) son por solicitud y sin doble conteo de km/costo.

Dos políticas de propagación del estado (en ambas el motor recomienda en cada punto):
- "referencia": después de cada punto se aplica la móvil que eligió el despachador. Es el resumen
  principal de comparación.
- "motor": se aplica lo que recomienda el motor (efecto acumulado de sus decisiones); las columnas
  «ref» son la referencia evaluada en el estado del motor.

Supuesto rotulado: la duración operativa (llegada -> liberación) es la mediana histórica
de `participaciones.csv` por (tipo de móvil, clasificación), no un modelo (el modelo IA de duración, F7, solo alimenta la simulación de turno).
Demo académica con datos ficticios: el sistema recomienda, el despachador decide.

Uso (desde backend/): python -m app.banco [--politica referencia|motor] [--escenario ESC-04]
"""
import argparse
import sys
from pathlib import Path

from app.catalogo import RUTA_ENTRADA, cargar_catalogo
from app.escenarios import leer_csv
from app.linea_tiempo import (LIBRES, OCUPADOS, SUPUESTO_DURACION, Duraciones, MovilSim,  # noqa: F401
                              Tramo, calcular_duraciones)
from app.metricas import (APOYO_MEDICO, COLUMNAS, COLUMNAS_RESUMEN, PLAN_AMBULANCIA,  # noqa: F401
                          POLITICAS, PRINCIPAL, REASIGNACION, ROTULO_REF, RUTA_RESULTADOS,
                          TIPOS_SEGUNDA_MOVIL, TRASLADO, TRASLADO_ID, Llegada, Punto,
                          ResultadoBanco, ResultadoSolicitud, ResultadoTraslado, escribir_csv,
                          no_atendidas, resumir, tipo_punto, viaje_hoja_recalculado)
from app.motor import fmt

ROTULO_VIAJE = ("Viaje: fórmula valle × factor (siempre; reproducible y comparable con la hoja); "
                "el modelo IA de F7 no se usa en el banco")
from app.simulador import Decision, Necesidad, Simulador  # noqa: F401


def ids_escenarios(ruta: Path | str | None = None) -> list[str]:
    base = Path(ruta) if ruta else RUTA_ENTRADA
    return [r["id_escenario"] for r in leer_csv(base / "escenarios.csv")]


def ejecutar_banco(politica: str, escenarios: list[str] | None = None,
                   ruta: Path | str | None = None) -> ResultadoBanco:
    """Corre los escenarios pedidos (todos por defecto): puntos, solicitudes y traslados."""
    base = Path(ruta) if ruta else RUTA_ENTRADA
    cat, dur = cargar_catalogo(base, "formula"), calcular_duraciones(base)  # siempre fórmula (F7)
    total = ResultadoBanco(politica)
    for esc in escenarios or ids_escenarios(base):
        sim = Simulador(esc, politica, cat, base, dur)
        sim.ejecutar()
        parcial = sim.resultado()
        total.puntos += parcial.puntos
        total.solicitudes += parcial.solicitudes
        total.traslados += parcial.traslados
    return total


# ----------------------------------------------------------------------- CLI

def _num(v: float | None) -> str:
    return "-" if v is None else fmt(v)


def imprimir_resumen(resultado: ResultadoBanco) -> None:
    politica = resultado.politica
    print(f"Banco de reproducción - política «{politica}» (demo académica con datos ficticios)")
    print(f"Duración operativa: {SUPUESTO_DURACION}.")
    print(f"{ROTULO_VIAJE}.")
    print(f"Columnas «ref»: {ROTULO_REF[politica]}."
          + ("" if politica == "referencia" else
             " El resumen principal de comparación es el de la política referencia."))
    print("Cumplimiento y llegada media POR SOLICITUD (primera móvil que llega; un reemplazo "
          "sustituye a la móvil desviada). Cumple/Solic. = cumple de las solicitudes del "
          "escenario; las no atendidas cuentan como no cumple. Km y costo: cada móvil aplicada, "
          "una vez (plan R04 y apoyo D07 incluidos).\n")
    cab = (f"{'Escenario':<9}{'Pts':>4}{'Coinc.':>7}{'Cumpl.ref':>10}{'Cumpl.mot':>10}"
           f"{'NoAt.ref':>9}{'NoAt.mot':>9}{'Km ref':>9}{'Km mot':>9}{'Costo ref':>12}"
           f"{'Costo mot':>12}{'Lleg.ref':>9}{'Lleg.mot':>9}")
    print(cab)
    print("-" * len(cab))
    filas = resumir(resultado)
    for f in filas:
        if f["id_escenario"] == TRASLADO_ID:
            continue
        cumpl = lambda k: f"{f[k]}/{f['n_solicitudes']}"  # noqa: E731
        print(f"{f['id_escenario']:<9}{f['n_puntos']:>4}{f['coincidencias']:>7}"
              f"{cumpl('cumple_ref'):>10}{cumpl('cumple_motor'):>10}"
              f"{f['no_atendidas_ref']:>9}{f['no_atendidas_motor']:>9}"
              f"{fmt(f['km_ref']):>9}{fmt(f['km_motor']):>9}"
              f"{f['costo_ref']:>12,.0f}{f['costo_motor']:>12,.0f}"
              f"{_num(f['llegada_media_ref_min']):>9}{_num(f['llegada_media_motor_min']):>9}")
    t = filas[-1]
    print(f"\nApartado TRASLADO (medido desde la reclasificación en sitio; excluido de la media "
          f"general): {t['n_solicitudes']} necesidad(es)")
    print(f"  referencia: cumple {t['cumple_ref']}/{t['n_solicitudes']}, llegada media "
          f"{_num(t['llegada_media_ref_min'])} min | motor: cumple {t['cumple_motor']}/"
          f"{t['n_solicitudes']}, llegada media {_num(t['llegada_media_motor_min'])} min")
    sin = no_atendidas(resultado)
    print("\nSolicitudes no atendidas (sin móvil al terminar el escenario):")
    print(f"  referencia ({len(sin['ref'])}): {', '.join(sin['ref']) or '-'}")
    print(f"  motor ({len(sin['motor'])}): {', '.join(sin['motor']) or '-'}")


def imprimir_detalle(puntos: list[Punto]) -> None:
    for p in puntos:
        llegada_ref, llegada_mot = _num(p.llegada_ref_recalculada_min), _num(p.llegada_motor_min)
        print(f"min {p.minuto:g} {p.id_solicitud} #{p.orden} [{p.tipo_punto}, código {p.codigo_vigente}] "
              f"ref {p.movil_referencia} ({llegada_ref} min) | motor {p.movil_motor or '-'} "
              f"({llegada_mot} min) {'COINCIDE' if p.coincide else 'difiere'}"
              + (f" | plan {'+'.join(p.moviles_plan_motor)}" if len(p.moviles_plan_motor) > 1 else "")
              + (f" | reglas {','.join(p.reglas_motor)}" if p.reglas_motor else "")
              + (f" | {' / '.join(p.observaciones)}" if p.observaciones else ""))
        if p.ref_en_alternativas is False:
            print(f"      la referencia no estaba entre las alternativas: {p.motivo_descarte_ref}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m app.banco",
                                 description="Banco de reproducción de los escenarios de referencia.")
    ap.add_argument("--politica", choices=POLITICAS, default="referencia",
                    help="qué se aplica al estado tras cada punto (por defecto: referencia)")
    ap.add_argument("--escenario", help="un solo escenario, p. ej. ESC-04 (no escribe CSV)")
    args = ap.parse_args(argv)
    resultado = ejecutar_banco(args.politica, [args.escenario] if args.escenario else None)
    if args.escenario:
        imprimir_detalle(resultado.puntos)
        print()
    imprimir_resumen(resultado)
    if not args.escenario:
        detalle, resumen = escribir_csv(resultado)
        print(f"\nGuardado: {detalle}\n          {resumen}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
