from datetime import date, datetime, time, timedelta

from sqlalchemy import and_, func, not_, select
from sqlalchemy.orm import Session, joinedload

from app.config import config
from app.errors import ErrorDominio, no_encontrado
from app.models import (
    Asiento,
    Ciudad,
    EstadoReserva,
    Ocupacion,
    Pasaje,
    Reserva,
    Ruta,
    TipoAsiento,
    Viaje,
)
from app.schemas import AsientoOut, CiudadOut, ViajeOut


def listar_ciudades(s: Session) -> list[CiudadOut]:
    ciudades = s.scalars(select(Ciudad).order_by(Ciudad.nombre))
    return [CiudadOut(id=c.id, nombre=c.nombre) for c in ciudades]


def _ocupaciones_vigentes(ahora: datetime):
    """Ocupaciones reales: descarta las de reservas vencidas que aún no se han limpiado."""
    vencida = and_(Reserva.estado == EstadoReserva.PENDIENTE, Reserva.expira_en <= ahora)
    return (
        select(Ocupacion.viaje_id, Ocupacion.asiento_id)
        .join(Pasaje, Pasaje.id == Ocupacion.pasaje_id)
        .join(Reserva, Reserva.id == Pasaje.reserva_id)
        .where(not_(vencida))
    )


def _consulta_viajes(ahora: datetime):
    """Consulta de (viaje, asientos libres) y la expresión de asientos libres para filtrar."""
    ocupadas = _ocupaciones_vigentes(ahora).subquery()
    total = (
        select(func.count(Asiento.id))
        .where(Asiento.bus_id == Viaje.bus_id)
        .correlate(Viaje)
        .scalar_subquery()
    )
    tomados = (
        select(func.count(ocupadas.c.asiento_id))
        .where(ocupadas.c.viaje_id == Viaje.id)
        .correlate(Viaje)
        .scalar_subquery()
    )
    libres = total - tomados
    consulta = select(Viaje, libres).options(
        joinedload(Viaje.ruta).joinedload(Ruta.origen),
        joinedload(Viaje.ruta).joinedload(Ruta.destino),
    )
    return consulta, libres


def _viaje_out(v: Viaje, libres: int, ahora: datetime) -> ViajeOut:
    return ViajeOut(
        id=v.id,
        origen=CiudadOut(id=v.ruta.origen.id, nombre=v.ruta.origen.nombre),
        destino=CiudadOut(id=v.ruta.destino.id, nombre=v.ruta.destino.nombre),
        salida=v.salida,
        llegada=v.salida + timedelta(minutes=v.ruta.duracion_minutos),
        precios={tipo: v.precio(tipo) for tipo in TipoAsiento},
        moneda=config.moneda,
        asientos_libres=libres if v.salida > ahora else 0,
    )


def buscar_viajes(
    s: Session, ahora: datetime, origen_id: int, destino_id: int, fecha: date, pasajeros: int
) -> list[ViajeOut]:
    if origen_id == destino_id:
        raise ErrorDominio(422, "DATOS_INVALIDOS", "El origen y el destino deben ser distintos")
    desde = datetime.combine(fecha, time.min, config.tz)
    hasta = datetime.combine(fecha + timedelta(days=1), time.min, config.tz)
    consulta, libres = _consulta_viajes(ahora)
    filas = s.execute(
        consulta.join(Viaje.ruta)
        .where(
            Ruta.origen_id == origen_id,
            Ruta.destino_id == destino_id,
            Viaje.salida >= desde,
            Viaje.salida < hasta,
            Viaje.salida > ahora,
            libres >= pasajeros,
        )
        .order_by(Viaje.salida, Viaje.id)
    )
    return [_viaje_out(v, n, ahora) for v, n in filas]


def obtener_viaje(s: Session, ahora: datetime, viaje_id: int) -> ViajeOut:
    consulta, _ = _consulta_viajes(ahora)
    fila = s.execute(consulta.where(Viaje.id == viaje_id)).one_or_none()
    if fila is None:
        raise no_encontrado(f"viaje {viaje_id}")
    return _viaje_out(*fila, ahora)


def asientos_ocupados(s: Session, ahora: datetime, viaje_id: int) -> set[int]:
    filas = s.execute(_ocupaciones_vigentes(ahora).where(Ocupacion.viaje_id == viaje_id))
    return {f.asiento_id for f in filas}


def mapa_asientos(s: Session, ahora: datetime, viaje_id: int) -> list[AsientoOut]:
    viaje = s.get(Viaje, viaje_id)
    if viaje is None:
        raise no_encontrado(f"viaje {viaje_id}")
    ocupados = asientos_ocupados(s, ahora, viaje_id)
    return [
        AsientoOut(
            id=a.id,
            numero=a.numero,
            tipo=a.tipo,
            precio=viaje.precio(a.tipo),
            disponible=viaje.salida > ahora and a.id not in ocupados,
        )
        for a in viaje.bus.asientos
    ]
