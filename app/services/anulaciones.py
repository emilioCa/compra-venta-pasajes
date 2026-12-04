from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import config
from app.errors import conflicto, no_encontrado
from app.models import EstadoPasaje, Ocupacion, Pasaje, Reembolso
from app.services.reservas import expirar_vencidas


def buscar_pasaje(s: Session, codigo: str) -> Pasaje:
    pasaje = s.scalar(select(Pasaje).where(Pasaje.codigo == codigo.upper()))
    if pasaje is None:
        raise no_encontrado(f"pasaje {codigo}")
    return pasaje


def anular_pasaje(s: Session, ahora: datetime, codigo: str) -> Pasaje:
    expirar_vencidas(s, ahora)
    pasaje = buscar_pasaje(s, codigo)
    if pasaje.estado is EstadoPasaje.ANULADO:
        raise conflicto("PASAJE_YA_ANULADO", "El pasaje ya está anulado")
    if pasaje.estado is EstadoPasaje.RESERVADO:
        raise conflicto("PASAJE_NO_EMITIDO", "El pasaje no está pagado; cancela la reserva")
    horas = config.horas_minimas_anulacion
    if pasaje.reserva.viaje.salida - ahora < timedelta(hours=horas):
        raise conflicto(
            "FUERA_DE_PLAZO", f"Solo se puede anular hasta {horas} horas antes de la salida"
        )

    s.execute(delete(Ocupacion).where(Ocupacion.pasaje_id == pasaje.id))
    pasaje.estado = EstadoPasaje.ANULADO
    pasaje.reembolso = Reembolso(
        monto=pasaje.precio * config.porcentaje_reembolso // 100, creado_en=ahora
    )
    s.flush()
    return pasaje
