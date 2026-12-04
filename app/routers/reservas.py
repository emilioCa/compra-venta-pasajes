from typing import Annotated

from fastapi import APIRouter, Header

from app.dependencias import BD, Ahora, Reloj, errores
from app.errors import ErrorDominio
from app.models import EstadoPago
from app.schemas import PagoIn, PagoOut, ReservaIn, ReservaOut
from app.services import pagos, reservas

router = APIRouter(prefix="/reservas", tags=["Reservas"])

CabeceraClave = Header(min_length=1, max_length=100)


@router.post("", status_code=201, summary="Reservar asientos", responses=errores(404, 409))
def crear_reserva(
    bd: BD,
    reloj: Reloj,
    datos: ReservaIn,
    idempotency_key: Annotated[str | None, CabeceraClave] = None,
) -> ReservaOut:
    with bd.transaccion(reloj) as (s, ahora):
        reserva = reservas.crear_reserva(s, ahora, datos, idempotency_key)
        return reservas.reserva_out(reserva, ahora)


@router.get("/{codigo}", summary="Consultar una reserva", responses=errores(404))
def obtener_reserva(bd: BD, ahora: Ahora, codigo: str) -> ReservaOut:
    with bd.lectura() as s:
        return reservas.reserva_out(reservas.buscar_reserva(s, codigo), ahora)


@router.delete(
    "/{codigo}",
    status_code=204,
    summary="Cancelar una reserva sin pagar",
    responses=errores(404, 409),
)
def cancelar_reserva(bd: BD, reloj: Reloj, codigo: str) -> None:
    with bd.transaccion(reloj) as (s, ahora):
        reservas.cancelar_reserva(s, ahora, codigo)


@router.post(
    "/{codigo}/pagos",
    status_code=201,
    summary="Pagar una reserva y emitir sus pasajes",
    responses=errores(402, 404, 409),
)
def pagar(
    bd: BD,
    reloj: Reloj,
    codigo: str,
    datos: PagoIn,
    idempotency_key: Annotated[str, CabeceraClave],
) -> PagoOut:
    with bd.transaccion(reloj) as (s, ahora):
        pago = pagos.pagar(s, ahora, codigo, datos.token_pago, idempotency_key)
        resultado = pagos.pago_out(pago)
    # Fuera de la transacción: el intento rechazado debe quedar guardado.
    if resultado.estado is EstadoPago.RECHAZADO:
        raise ErrorDominio(
            402, "PAGO_RECHAZADO", "Pago rechazado; reintenta con otra Idempotency-Key"
        )
    return resultado
