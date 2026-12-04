import hashlib
import secrets
from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.config import config
from app.errors import conflicto, no_encontrado
from app.models import (
    ClaveReserva,
    EstadoPasaje,
    EstadoReserva,
    Ocupacion,
    Pasaje,
    Reserva,
    Viaje,
)
from app.schemas import PasajeOut, ReembolsoOut, ReservaIn, ReservaOut
from app.services.viajes import asientos_ocupados

_ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sin I, O, 0 ni 1


def generar_codigo() -> str:
    return "".join(secrets.choice(_ALFABETO) for _ in range(10))


def expirar_vencidas(s: Session, ahora: datetime) -> None:
    ids = s.scalars(
        select(Reserva.id).where(
            Reserva.estado == EstadoReserva.PENDIENTE, Reserva.expira_en <= ahora
        )
    ).all()
    for reserva_id in ids:
        _liberar(s, reserva_id, EstadoReserva.EXPIRADA)


def _liberar(s: Session, reserva_id: int, estado: EstadoReserva) -> None:
    pasajes = select(Pasaje.id).where(Pasaje.reserva_id == reserva_id)
    s.execute(delete(Ocupacion).where(Ocupacion.pasaje_id.in_(pasajes)))
    s.execute(
        update(Pasaje).where(Pasaje.reserva_id == reserva_id).values(estado=EstadoPasaje.ANULADO)
    )
    s.execute(update(Reserva).where(Reserva.id == reserva_id).values(estado=estado))


def buscar_reserva(s: Session, codigo: str) -> Reserva:
    reserva = s.scalar(select(Reserva).where(Reserva.codigo == codigo.upper()))
    if reserva is None:
        raise no_encontrado(f"reserva {codigo}")
    return reserva


def crear_reserva(
    s: Session, ahora: datetime, datos: ReservaIn, clave: str | None = None
) -> Reserva:
    """Con una clave ya usada devuelve la reserva que creó, en su estado actual."""
    expirar_vencidas(s, ahora)
    if clave is None:
        return _reservar(s, ahora, datos)

    huella = hashlib.sha256(datos.model_dump_json().encode()).hexdigest()
    previa = s.get(ClaveReserva, clave)
    if previa is not None:
        if previa.huella != huella:
            raise conflicto("CLAVE_REUTILIZADA", "La Idempotency-Key ya se usó con otros datos")
        return previa.reserva
    reserva = _reservar(s, ahora, datos)
    s.add(ClaveReserva(clave=clave, huella=huella, reserva=reserva))
    return reserva


def _reservar(s: Session, ahora: datetime, datos: ReservaIn) -> Reserva:
    viaje = s.get(Viaje, datos.viaje_id)
    if viaje is None:
        raise no_encontrado(f"viaje {datos.viaje_id}")
    if viaje.salida <= ahora:
        raise conflicto("VIAJE_YA_SALIO", "El viaje ya salió")

    asientos = {a.id: a for a in viaje.bus.asientos}
    for p in datos.pasajeros:
        if p.asiento_id not in asientos:
            raise no_encontrado(f"asiento {p.asiento_id} en el viaje {viaje.id}")
    ocupados = asientos_ocupados(s, ahora, viaje.id)
    tomados = [asientos[p.asiento_id].numero for p in datos.pasajeros if p.asiento_id in ocupados]
    if tomados:
        numeros = ", ".join(str(n) for n in sorted(tomados))
        raise conflicto("ASIENTO_NO_DISPONIBLE", f"Asientos no disponibles: {numeros}")

    pasajes = [
        Pasaje(
            codigo=generar_codigo(),
            asiento=asientos[p.asiento_id],
            nombre=p.nombre,
            documento=p.documento,
            precio=viaje.precio(asientos[p.asiento_id].tipo),
            estado=EstadoPasaje.RESERVADO,
        )
        for p in datos.pasajeros
    ]
    reserva = Reserva(
        codigo=generar_codigo(),
        viaje=viaje,
        email=datos.email,
        estado=EstadoReserva.PENDIENTE,
        creada_en=ahora,
        # Nunca se puede pagar un viaje que ya salió.
        expira_en=min(ahora + timedelta(minutes=config.minutos_reserva), viaje.salida),
        total=sum(p.precio for p in pasajes),
        pasajes=pasajes,
    )
    s.add(reserva)
    s.flush()
    s.add_all(
        Ocupacion(viaje_id=viaje.id, asiento_id=p.asiento_id, pasaje_id=p.id) for p in pasajes
    )
    s.flush()
    return reserva


def cancelar_reserva(s: Session, ahora: datetime, codigo: str) -> None:
    expirar_vencidas(s, ahora)
    reserva = buscar_reserva(s, codigo)
    if reserva.estado is not EstadoReserva.PENDIENTE:
        raise conflicto(
            "RESERVA_NO_PENDIENTE", f"La reserva está {reserva.estado} y no se puede cancelar"
        )
    _liberar(s, reserva.id, EstadoReserva.CANCELADA)


def _vencida(r: Reserva, ahora: datetime) -> bool:
    return r.estado is EstadoReserva.PENDIENTE and r.expira_en <= ahora


def pasaje_out(p: Pasaje, ahora: datetime) -> PasajeOut:
    viaje = p.reserva.viaje
    reembolso = None
    if p.reembolso is not None:
        reembolso = ReembolsoOut(monto=p.reembolso.monto, creado_en=p.reembolso.creado_en)
    return PasajeOut(
        codigo=p.codigo,
        estado=EstadoPasaje.ANULADO if _vencida(p.reserva, ahora) else p.estado,
        viaje_id=viaje.id,
        origen=viaje.ruta.origen.nombre,
        destino=viaje.ruta.destino.nombre,
        salida=viaje.salida,
        asiento=p.asiento.numero,
        tipo_asiento=p.asiento.tipo,
        nombre=p.nombre,
        documento=p.documento,
        precio=p.precio,
        moneda=config.moneda,
        reembolso=reembolso,
    )


def reserva_out(r: Reserva, ahora: datetime) -> ReservaOut:
    return ReservaOut(
        codigo=r.codigo,
        estado=EstadoReserva.EXPIRADA if _vencida(r, ahora) else r.estado,
        viaje_id=r.viaje_id,
        email=r.email,
        creada_en=r.creada_en,
        expira_en=r.expira_en,
        total=r.total,
        moneda=config.moneda,
        pasajes=[pasaje_out(p, ahora) for p in r.pasajes],
    )
