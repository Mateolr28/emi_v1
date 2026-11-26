"""Calendario: clasifica una fecha en tipo de día para el factor de tráfico."""
from datetime import date, datetime

# Festivos de Colombia dentro del periodo de los datos (2026-03-16 a 2026-04-30),
# más el 1 de mayo por si acaso.
FESTIVOS = {
    date(2026, 3, 23),  # San José (trasladado)
    date(2026, 4, 2),   # Jueves Santo
    date(2026, 4, 3),   # Viernes Santo
    date(2026, 5, 1),   # Día del Trabajo
}


def tipo_dia(fecha: datetime | date) -> str:
    """Devuelve LUNES_A_VIERNES, SABADO o DOMINGO_FESTIVO (festivo = domingo)."""
    if isinstance(fecha, datetime):
        fecha = fecha.date()
    if fecha in FESTIVOS or fecha.weekday() == 6:
        return "DOMINGO_FESTIVO"
    if fecha.weekday() == 5:
        return "SABADO"
    return "LUNES_A_VIERNES"
