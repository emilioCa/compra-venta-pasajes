from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.dependencias import obtener_reloj
from app.main import crear_app
from app.models import Asiento, Bus, Ciudad, Ruta, TipoAsiento, Viaje

INICIO = datetime(2027, 1, 10, 12, 0, tzinfo=timezone.utc)


class Reloj:
    def __init__(self):
        self.ahora = INICIO

    def avanzar(self, **delta):
        self.ahora += timedelta(**delta)


class Api:
    """Atajos para los pasos que repiten casi todas las pruebas."""

    def __init__(self, http: TestClient, bd):
        self.http = http
        self.bd = bd

    def reservar(self, *asientos: int, viaje: int = 1, clave: str | None = None):
        pasajeros = [
            {"asiento_id": a, "nombre": f"Pasajero {a}", "documento": f"DOC-{a}"} for a in asientos
        ]
        cuerpo = {"viaje_id": viaje, "email": "ana@example.com", "pasajeros": pasajeros}
        cabeceras = {"Idempotency-Key": clave} if clave else {}
        return self.http.post("/reservas", json=cuerpo, headers=cabeceras)

    def pagar(self, codigo: str, clave: str = "clave-1", token: str = "tok_aprobado"):
        return self.http.post(
            f"/reservas/{codigo}/pagos",
            json={"token_pago": token},
            headers={"Idempotency-Key": clave},
        )

    def comprar(self, *asientos: int, viaje: int = 1) -> dict:
        codigo = self.reservar(*asientos, viaje=viaje).json()["codigo"]
        assert self.pagar(codigo).status_code == 201
        return self.http.get(f"/reservas/{codigo}").json()

    def libres(self, viaje: int = 1) -> set[int]:
        mapa = self.http.get(f"/viajes/{viaje}/asientos").json()
        libres = {a["id"] for a in mapa if a["disponible"]}
        # El contador del viaje y el mapa deben coincidir siempre.
        assert self.http.get(f"/viajes/{viaje}").json()["asientos_libres"] == len(libres)
        return libres

    def filas(self, modelo) -> list:
        with self.bd.lectura() as s:
            return list(s.scalars(select(modelo)))


def codigo_error(respuesta) -> str:
    return respuesta.json()["error"]["codigo"]


@pytest.fixture
def reloj():
    return Reloj()


@pytest.fixture
def api(tmp_path, reloj):
    """Ciudades 1 y 2. Viaje 1: sale en 24 h. Viaje 2: 23:30 locales del 10 de enero.

    Bus 1: asientos 1-3 semicama (10.001) y 4 cama (20.000). Bus 2: asiento 5.
    """
    app = crear_app(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    app.dependency_overrides[obtener_reloj] = lambda: lambda: reloj.ahora
    with TestClient(app, base_url="http://testserver/api/v1") as http:
        bd = app.state.bd
        with bd.escritura.begin() as s:
            s.add_all([Ciudad(id=1, nombre="Santiago"), Ciudad(id=2, nombre="Temuco")])
            s.add_all([Bus(id=1, patente="A"), Bus(id=2, patente="B")])
            s.flush()
            for n in range(1, 5):
                tipo = TipoAsiento.CAMA if n == 4 else TipoAsiento.SEMICAMA
                s.add(Asiento(id=n, bus_id=1, numero=n, tipo=tipo))
            s.add(Asiento(id=5, bus_id=2, numero=1, tipo=TipoAsiento.SEMICAMA))
            s.add(Ruta(id=1, origen_id=1, destino_id=2, duracion_minutos=480))
            s.flush()
            salidas = [(1, 1, INICIO + timedelta(hours=24))]
            salidas.append((2, 2, datetime(2027, 1, 11, 2, 30, tzinfo=timezone.utc)))
            for id_, bus_id, salida in salidas:
                s.add(
                    Viaje(
                        id=id_,
                        ruta_id=1,
                        bus_id=bus_id,
                        salida=salida,
                        precio_semicama=10_001,
                        precio_cama=20_000,
                    )
                )
        yield Api(http, bd)
