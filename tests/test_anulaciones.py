from app.models import Reembolso
from tests.conftest import codigo_error


def anular(api, codigo):
    return api.http.post(f"/pasajes/{codigo}/anulacion")


def test_anular_reembolsa_y_libera_solo_ese_asiento(api):
    uno, dos = api.comprar(1, 2)["pasajes"]
    r = anular(api, uno["codigo"])
    assert r.status_code == 200
    assert r.json()["estado"] == "ANULADO"
    assert r.json()["reembolso"]["monto"] == 8_500  # 85 % de 10.001, sin decimales
    assert api.libres() == {1, 3, 4}
    assert api.http.get(f"/pasajes/{dos['codigo']}").json()["estado"] == "EMITIDO"
    assert api.comprar(1)["estado"] == "PAGADA"  # el asiento se puede revender


def test_no_se_anula_dos_veces(api):
    codigo = api.comprar(1)["pasajes"][0]["codigo"]
    anular(api, codigo)
    r = anular(api, codigo)
    assert r.status_code == 409
    assert codigo_error(r) == "PASAJE_YA_ANULADO"
    assert len(api.filas(Reembolso)) == 1


def test_plazo_de_anulacion(api, reloj):
    uno, dos = api.comprar(1, 2)["pasajes"]
    reloj.avanzar(hours=20)  # faltan exactamente 4 horas
    assert anular(api, uno["codigo"]).status_code == 200
    reloj.avanzar(seconds=1)
    r = anular(api, dos["codigo"])
    assert r.status_code == 409
    assert codigo_error(r) == "FUERA_DE_PLAZO"
    assert 2 not in api.libres()


def test_no_se_anula_un_pasaje_sin_pagar(api):
    codigo = api.reservar(1).json()["pasajes"][0]["codigo"]
    assert codigo_error(anular(api, codigo)) == "PASAJE_NO_EMITIDO"


def test_pasaje_inexistente(api):
    assert anular(api, "NOEXISTE").status_code == 404
    assert api.http.get("/pasajes/NOEXISTE").status_code == 404


def test_un_pasaje_no_da_acceso_a_su_reserva(api):
    reserva = api.comprar(1, 2)
    uno, dos = reserva["pasajes"]
    respuestas = api.http.get(f"/pasajes/{uno['codigo']}").text + anular(api, uno["codigo"]).text
    for ajeno in (reserva["codigo"], reserva["email"], dos["codigo"], dos["documento"]):
        assert ajeno not in respuestas
    assert api.http.get(f"/reservas/{uno['codigo']}").status_code == 404
