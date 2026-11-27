"""Fixtures compartidas de F4: registro aislado en una carpeta temporal por prueba."""
import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from app import casos, modelos
from app.api import app

# F7: también para las fixtures de alcance módulo/sesión (que se crean antes que las autouse):
# viaje por fórmula y sin modelos entrenados en disco.
os.environ["EMI_ESTIMADOR_VIAJE"] = "formula"
os.environ["EMI_MODELOS"] = os.path.join(tempfile.gettempdir(), "emi_modelos_inexistentes_pruebas")


@pytest.fixture
def ruta_registro(tmp_path, monkeypatch):
    ruta = tmp_path / "registro" / "decisiones.csv"
    monkeypatch.setenv("EMI_REGISTRO", str(ruta))
    return ruta


@pytest.fixture
def cliente(ruta_registro):
    return TestClient(app)


@pytest.fixture
def cliente_sin_excepciones(ruta_registro):
    """Devuelve la respuesta 500 en vez de relanzar la excepción (para el manejador genérico)."""
    return TestClient(app, raise_server_exceptions=False)


def _limpiar_caches() -> None:
    """Casos abiertos y catálogos cacheados dependen del estimador configurado (M10)."""
    for f in (casos.abrir_caso, casos._catalogo, casos._catalogo_estado):
        limpiar = getattr(f, "cache_clear", None)    # una prueba puede haberla sustituido
        if limpiar:
            limpiar()


@pytest.fixture(autouse=True)
def ia_aislada(tmp_path, monkeypatch):
    """F7: las pruebas no dependen de los modelos entrenados del disco. El viaje usa la fórmula
    (conserva los casos de referencia de F2) y la carpeta de modelos está vacía (el turno usa la
    mediana). Las pruebas de IA fijan su propia carpeta y modo."""
    monkeypatch.setenv("EMI_ESTIMADOR_VIAJE", "formula")
    monkeypatch.setenv("EMI_MODELOS", str(tmp_path / "modelos_vacios"))
    modelos.reiniciar()
    _limpiar_caches()
    yield
    modelos.reiniciar()
    _limpiar_caches()
