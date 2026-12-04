from concurrent.futures import ThreadPoolExecutor
from time import sleep

from app.models import EstadoPago, Pago
from tests.conftest import codigo_error


def test_pago_aprobado_emite_los_pasajes(api, reloj):
    reserva = api.reservar(1, 2).json()
    r = api.pagar(reserva["codigo"])
    assert r.status_code == 201
    assert r.json()["monto"] == 20_002
    assert r.json()["pasajes"] == [p["codigo"] for p in reserva["pasajes"]]

    reloj.avanzar(hours=1)  # una reserva pagada no vence
    assert api.http.get(f"/reservas/{reserva['codigo']}").json()["estado"] == "PAGADA"
    assert api.http.get(f"/pasajes/{r.json()['pasajes'][0]}").json()["estado"] == "EMITIDO"
    assert api.libres() == {3, 4}


def test_repetir_la_clave_no_cobra_dos_veces(api, reloj):
    codigo = api.reservar(1).json()["codigo"]
    primero = api.pagar(codigo)
    reloj.avanzar(hours=1)
    segundo = api.pagar(codigo)
    assert (segundo.status_code, segundo.json()) == (201, primero.json())
    assert len(api.filas(Pago)) == 1


def test_clave_nueva_sobre_reserva_pagada(api):
    codigo = api.reservar(1).json()["codigo"]
    api.pagar(codigo)
    assert codigo_error(api.pagar(codigo, clave="otra")) == "RESERVA_NO_PENDIENTE"
    assert len(api.filas(Pago)) == 1


def test_pago_rechazado_se_registra_y_se_puede_reintentar(api):
    codigo = api.reservar(1).json()["codigo"]
    for _ in range(2):  # repetir la clave devuelve el mismo rechazo
        r = api.pagar(codigo, token="tok_rechazado")
        assert r.status_code == 402
        assert codigo_error(r) == "PAGO_RECHAZADO"
    assert codigo_error(api.pagar(codigo, token="tok_aprobado")) == "CLAVE_REUTILIZADA"
    assert api.http.get(f"/reservas/{codigo}").json()["estado"] == "PENDIENTE"

    assert api.pagar(codigo, clave="clave-2").status_code == 201
    estados = [p.estado for p in api.filas(Pago)]
    assert estados == [EstadoPago.RECHAZADO, EstadoPago.APROBADO]


def test_no_se_paga_una_reserva_vencida(api, reloj):
    codigo = api.reservar(1).json()["codigo"]
    reloj.avanzar(minutes=10)
    r = api.pagar(codigo)
    assert r.status_code == 409
    assert codigo_error(r) == "RESERVA_EXPIRADA"
    assert api.filas(Pago) == []


def test_solicitud_de_pago_invalida(api):
    codigo = api.reservar(1).json()["codigo"]
    assert api.pagar(codigo, token="4111111111111111").status_code == 422
    sin_clave = api.http.post(f"/reservas/{codigo}/pagos", json={"token_pago": "tok_aprobado"})
    assert sin_clave.status_code == 422
    assert api.pagar("NOEXISTE").status_code == 404


def test_el_plazo_se_mide_despues_de_esperar_el_bloqueo(api, reloj):
    codigo = api.reservar(1).json()["codigo"]
    with ThreadPoolExecutor(1) as hilo:
        with api.bd.transaccion(lambda: reloj.ahora):
            pago = hilo.submit(api.pagar, codigo)
            sleep(0.5)  # el pago ya llegó y espera el bloqueo
            assert not pago.done()
            reloj.avanzar(minutes=10)
        assert codigo_error(pago.result()) == "RESERVA_EXPIRADA"
