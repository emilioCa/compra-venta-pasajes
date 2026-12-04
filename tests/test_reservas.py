from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app.models import Ocupacion, Reserva
from tests.conftest import codigo_error


def test_reservar_bloquea_los_asientos_y_calcula_el_total(api):
    r = api.reservar(1, 4)
    assert r.status_code == 201
    reserva = r.json()
    assert reserva["estado"] == "PENDIENTE"
    assert reserva["total"] == 30_001
    assert [p["estado"] for p in reserva["pasajes"]] == ["RESERVADO", "RESERVADO"]
    assert api.libres() == {2, 3}
    assert api.http.get(f"/reservas/{reserva['codigo']}").json() == reserva


def test_dos_compradores_simultaneos_no_obtienen_el_mismo_asiento(api):
    n = 8
    barrera = Barrier(n)

    def intentar(_):
        barrera.wait()
        return api.reservar(1).status_code

    with ThreadPoolExecutor(n) as hilos:
        estados = sorted(hilos.map(intentar, range(n)))
    assert estados == [201] + [409] * (n - 1)
    assert len(api.filas(Ocupacion)) == 1


def test_reserva_de_varios_asientos_es_todo_o_nada(api):
    api.reservar(2)
    r = api.reservar(1, 2, 3)
    assert r.status_code == 409
    assert codigo_error(r) == "ASIENTO_NO_DISPONIBLE"
    assert api.libres() == {1, 3, 4}
    assert len(api.filas(Reserva)) == 1


def test_reserva_vencida_libera_el_asiento(api, reloj):
    codigo = api.reservar(1).json()["codigo"]
    reloj.avanzar(minutes=9, seconds=59)
    assert 1 not in api.libres()
    reloj.avanzar(seconds=1)
    assert 1 in api.libres()

    # Se ve igual antes y después de la limpieza que hace la siguiente escritura.
    antes = api.http.get(f"/reservas/{codigo}").json()
    assert antes["estado"] == "EXPIRADA"
    assert antes["pasajes"][0]["estado"] == "ANULADO"
    assert api.reservar(1).status_code == 201
    assert api.http.get(f"/reservas/{codigo}").json() == antes


def test_cancelar_libera_el_asiento(api):
    codigo = api.reservar(1).json()["codigo"]
    assert api.http.delete(f"/reservas/{codigo}").status_code == 204
    assert 1 in api.libres()
    assert api.http.get(f"/reservas/{codigo}").json()["estado"] == "CANCELADA"
    assert api.http.delete(f"/reservas/{codigo}").status_code == 409


def test_no_se_cancela_una_reserva_pagada(api):
    codigo = api.comprar(1)["codigo"]
    r = api.http.delete(f"/reservas/{codigo}")
    assert r.status_code == 409
    assert codigo_error(r) == "RESERVA_NO_PENDIENTE"
    assert 1 not in api.libres()


def test_no_se_reserva_un_viaje_que_ya_salio(api, reloj):
    reloj.avanzar(hours=24)
    assert codigo_error(api.reservar(1)) == "VIAJE_YA_SALIO"


def test_la_reserva_vence_a_mas_tardar_con_la_salida(api, reloj):
    reloj.avanzar(hours=23, minutes=55)
    reserva = api.reservar(1).json()
    assert reserva["expira_en"] == reserva["pasajes"][0]["salida"]


def test_viaje_o_asiento_inexistente(api):
    assert api.reservar(1, viaje=99).status_code == 404
    assert api.reservar(5).status_code == 404  # pertenece a otro bus
    assert api.http.get("/reservas/NOEXISTE").status_code == 404


@pytest.mark.parametrize("asientos", [(), (1, 1), (1, 2, 3, 4, 5, 6, 7)])
def test_lista_de_asientos_invalida(api, asientos):
    assert api.reservar(*asientos).status_code == 422


def test_datos_de_pasajero_invalidos(api):
    cuerpo = {
        "viaje_id": 1,
        "email": "no-es-un-email",
        "pasajeros": [{"asiento_id": 1, "nombre": "   ", "documento": "1"}],
    }
    r = api.http.post("/reservas", json=cuerpo)
    assert r.status_code == 422
    campos = {d["campo"] for d in r.json()["error"]["detalles"]}
    assert campos == {"body.email", "body.pasajeros.0.nombre"}


def test_repetir_la_clave_devuelve_la_misma_reserva(api, reloj):
    primera = api.reservar(1, clave="k")
    segunda = api.reservar(1, clave="k")
    assert (segunda.status_code, segunda.json()) == (201, primera.json())
    assert len(api.filas(Reserva)) == 1

    reloj.avanzar(minutes=10)  # repetirla no revive una reserva vencida
    assert api.reservar(1, clave="k").json()["estado"] == "EXPIRADA"
    assert 1 in api.libres()


def test_clave_de_reserva_con_otros_datos(api):
    api.reservar(1, clave="k")
    assert codigo_error(api.reservar(2, clave="k")) == "CLAVE_REUTILIZADA"
    assert api.libres() == {2, 3, 4}


def test_una_reserva_fallida_no_consume_la_clave(api):
    codigo = api.reservar(1).json()["codigo"]
    assert api.reservar(1, clave="k").status_code == 409
    api.http.delete(f"/reservas/{codigo}")
    assert api.reservar(1, clave="k").status_code == 201
