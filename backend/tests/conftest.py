"""Fixtures compartidas de F4: registro aislado en una carpeta temporal por prueba."""
import pytest
from fastapi.testclient import TestClient

from app.api import app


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
