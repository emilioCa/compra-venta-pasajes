from fastapi.testclient import TestClient

from app.db import BaseDatos
from app.dependencias import obtener_reloj
from tests.conftest import codigo_error


def test_base_bloqueada_responde_503(api):
    app = api.http.app
    app.state.bd = BaseDatos(str(api.bd.engine.url), segundos_espera=0.1)
    try:
        with api.bd.escritura.begin() as s:
            s.connection()
            r = api.reservar(1)
    finally:
        app.state.bd.engine.dispose()
    assert r.status_code == 503
    assert codigo_error(r) == "SERVICIO_OCUPADO"
    assert r.headers["Retry-After"]


def test_error_inesperado_usa_el_formato_comun_sin_detalles(api):
    def fallar():
        raise RuntimeError("dato interno")

    app = api.http.app
    app.dependency_overrides[obtener_reloj] = fallar
    r = TestClient(app, raise_server_exceptions=False).get("/api/v1/viajes/1")
    assert r.status_code == 500
    assert codigo_error(r) == "ERROR_INTERNO"
    assert "dato interno" not in r.text
