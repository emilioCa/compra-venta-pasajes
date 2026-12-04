from datetime import date

import pytest

from app.models import Viaje
from app.seed import cargar
from tests.conftest import codigo_error


def buscar(api, fecha, **extra):
    params = {"origen_id": 1, "destino_id": 2, "fecha": fecha, **extra}
    return api.http.get("/viajes", params=params)


def test_configuracion(api):
    esperada = {"zona_horaria": "America/Santiago", "max_asientos_reserva": 6}
    assert api.http.get("/configuracion").json() == esperada


def test_ciudades(api):
    assert [c["nombre"] for c in api.http.get("/ciudades").json()] == ["Santiago", "Temuco"]


def test_busqueda_usa_la_fecha_local_cerca_de_medianoche(api):
    # El viaje 2 sale a las 02:30 UTC del día 11, que en Chile es el día 10 a las 23:30.
    dia_10 = buscar(api, "2027-01-10").json()
    assert [v["id"] for v in dia_10] == [2]
    assert dia_10[0]["salida"] == "2027-01-10T23:30:00-03:00"
    assert [v["id"] for v in buscar(api, "2027-01-11").json()] == [1]


def test_busqueda_filtra_por_cantidad_de_asientos(api):
    api.reservar(1, 2)
    assert len(buscar(api, "2027-01-11", pasajeros=2).json()) == 1
    assert buscar(api, "2027-01-11", pasajeros=3).json() == []


def test_busqueda_omite_viajes_que_ya_salieron(api, reloj):
    reloj.avanzar(hours=24)
    assert buscar(api, "2027-01-11").json() == []
    assert api.libres() == set()


@pytest.mark.parametrize(
    "cambios", [{"fecha": "ayer"}, {"fecha": "9999-12-31"}, {"destino_id": 1}, {"pasajeros": 0}]
)
def test_busqueda_invalida(api, cambios):
    params = {"origen_id": 1, "destino_id": 2, "fecha": "2027-01-11", **cambios}
    r = api.http.get("/viajes", params=params)
    assert r.status_code == 422
    assert codigo_error(r) == "DATOS_INVALIDOS"


def test_mapa_de_asientos(api):
    mapa = api.http.get("/viajes/1/asientos").json()
    assert [a["precio"] for a in mapa] == [10_001, 10_001, 10_001, 20_000]
    assert all(a["disponible"] for a in mapa)


@pytest.mark.parametrize("ruta", ["/viajes/99", "/viajes/99/asientos", "/no-existe"])
def test_no_encontrado_usa_el_formato_comun(api, ruta):
    r = api.http.get(ruta)
    assert r.status_code == 404
    assert codigo_error(r)


def test_seed_se_puede_repetir(api):
    with api.bd.escritura.begin() as s:
        assert cargar(s, date(2027, 2, 1)) == 4 * 2 * 2 * 14
    with api.bd.escritura.begin() as s:
        assert cargar(s, date(2027, 2, 1)) == 0
    with api.bd.escritura.begin() as s:
        assert cargar(s, date(2027, 2, 2)) == 4 * 2 * 2
    assert len(api.filas(Viaje)) == 2 + 4 * 2 * 2 * 15
