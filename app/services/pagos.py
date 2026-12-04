from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import config
from app.errors import conflicto
from app.models import EstadoPago, EstadoPasaje, EstadoReserva, Pago
from app.schemas import PagoOut, TokenPago
from app.services.reservas import buscar_reserva, expirar_vencidas


def _cobrar(token: TokenPago) -> EstadoPago:
    """Pasarela ficticia: el token decide el resultado."""
    return EstadoPago.APROBADO if token is TokenPago.APROBADO else EstadoPago.RECHAZADO


def pagar(s: Session, ahora: datetime, codigo: str, token: TokenPago, clave: str) -> Pago:
    """Registra el intento de pago. Un rechazo también se devuelve, para que quede guardado."""
    expirar_vencidas(s, ahora)
    reserva = buscar_reserva(s, codigo)

    previo = s.scalar(
        select(Pago).where(Pago.reserva_id == reserva.id, Pago.clave_idempotencia == clave)
    )
    if previo is not None:
        if previo.estado is not _cobrar(token):
            raise conflicto(
                "CLAVE_REUTILIZADA", "La Idempotency-Key ya se usó con otro token de pago"
            )
        return previo

    if reserva.estado is EstadoReserva.EXPIRADA:
        raise conflicto("RESERVA_EXPIRADA", "La reserva venció y sus asientos se liberaron")
    if reserva.estado is not EstadoReserva.PENDIENTE:
        raise conflicto(
            "RESERVA_NO_PENDIENTE", f"La reserva está {reserva.estado} y no se puede pagar"
        )

    pago = Pago(
        reserva=reserva,
        clave_idempotencia=clave,
        monto=reserva.total,
        estado=_cobrar(token),
        creado_en=ahora,
    )
    s.add(pago)
    if pago.estado is EstadoPago.APROBADO:
        reserva.estado = EstadoReserva.PAGADA
        for pasaje in reserva.pasajes:
            pasaje.estado = EstadoPasaje.EMITIDO
    s.flush()
    return pago


def pago_out(p: Pago) -> PagoOut:
    return PagoOut(
        id=p.id,
        estado=p.estado,
        reserva_codigo=p.reserva.codigo,
        monto=p.monto,
        moneda=config.moneda,
        creado_en=p.creado_en,
        pasajes=[x.codigo for x in p.reserva.pasajes],
    )
