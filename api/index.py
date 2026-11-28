"""Punto de entrada de la API en Vercel (función Python serverless).

Reutiliza la app FastAPI de `backend/app/api.py` sin cambiarla. En Vercel el sistema de
archivos es de solo lectura salvo `/tmp`, así que el registro de decisiones se escribe en
`/tmp/decisiones.csv`: es TEMPORAL (se pierde cuando Vercel recicla la instancia). Los turnos
de simulación viven en memoria y también pueden perderse si cambia la instancia.
"""
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))

os.environ.setdefault("EMI_REGISTRO", "/tmp/decisiones.csv")

from app.api import app  # noqa: E402

__all__ = ["app"]
