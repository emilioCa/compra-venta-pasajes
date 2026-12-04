from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, FechaUTC


class TipoAsiento(StrEnum):
    SEMICAMA = "semicama"
    CAMA = "cama"


class EstadoReserva(StrEnum):
    PENDIENTE = "PENDIENTE"
    PAGADA = "PAGADA"
    EXPIRADA = "EXPIRADA"
    CANCELADA = "CANCELADA"


class EstadoPasaje(StrEnum):
    RESERVADO = "RESERVADO"
    EMITIDO = "EMITIDO"
    ANULADO = "ANULADO"


class EstadoPago(StrEnum):
    APROBADO = "APROBADO"
    RECHAZADO = "RECHAZADO"


def _enum(tipo):
    return Enum(tipo, native_enum=False, values_callable=lambda e: [m.value for m in e])


class Ciudad(Base):
    __tablename__ = "ciudades"
    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(unique=True)


class Bus(Base):
    __tablename__ = "buses"
    id: Mapped[int] = mapped_column(primary_key=True)
    patente: Mapped[str] = mapped_column(unique=True)
    asientos: Mapped[list["Asiento"]] = relationship(order_by="Asiento.numero")


class Asiento(Base):
    __tablename__ = "asientos"
    __table_args__ = (UniqueConstraint("bus_id", "numero"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    bus_id: Mapped[int] = mapped_column(ForeignKey("buses.id"))
    numero: Mapped[int]
    tipo: Mapped[TipoAsiento] = mapped_column(_enum(TipoAsiento))


class Ruta(Base):
    __tablename__ = "rutas"
    __table_args__ = (
        UniqueConstraint("origen_id", "destino_id"),
        CheckConstraint("origen_id <> destino_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    origen_id: Mapped[int] = mapped_column(ForeignKey("ciudades.id"))
    destino_id: Mapped[int] = mapped_column(ForeignKey("ciudades.id"))
    duracion_minutos: Mapped[int]
    origen: Mapped[Ciudad] = relationship(foreign_keys=origen_id)
    destino: Mapped[Ciudad] = relationship(foreign_keys=destino_id)


class Viaje(Base):
    __tablename__ = "viajes"
    __table_args__ = (
        UniqueConstraint("bus_id", "salida"),
        Index("ix_viajes_ruta_salida", "ruta_id", "salida"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    ruta_id: Mapped[int] = mapped_column(ForeignKey("rutas.id"))
    bus_id: Mapped[int] = mapped_column(ForeignKey("buses.id"))
    salida: Mapped[datetime] = mapped_column(FechaUTC)
    precio_semicama: Mapped[int]
    precio_cama: Mapped[int]
    ruta: Mapped[Ruta] = relationship()
    bus: Mapped[Bus] = relationship()

    def precio(self, tipo: TipoAsiento) -> int:
        return self.precio_cama if tipo is TipoAsiento.CAMA else self.precio_semicama


class Reserva(Base):
    __tablename__ = "reservas"
    __table_args__ = (Index("ix_reservas_estado_expira", "estado", "expira_en"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(unique=True)
    viaje_id: Mapped[int] = mapped_column(ForeignKey("viajes.id"))
    email: Mapped[str]
    estado: Mapped[EstadoReserva] = mapped_column(_enum(EstadoReserva))
    creada_en: Mapped[datetime] = mapped_column(FechaUTC)
    expira_en: Mapped[datetime] = mapped_column(FechaUTC)
    total: Mapped[int]
    viaje: Mapped[Viaje] = relationship()
    pasajes: Mapped[list["Pasaje"]] = relationship(
        back_populates="reserva", order_by="Pasaje.id"
    )


class ClaveReserva(Base):
    """Idempotency-Key de una reserva, con la huella de los datos que la crearon."""

    __tablename__ = "claves_reserva"
    clave: Mapped[str] = mapped_column(primary_key=True)
    huella: Mapped[str]
    reserva_id: Mapped[int] = mapped_column(ForeignKey("reservas.id"))
    reserva: Mapped[Reserva] = relationship()


class Pasaje(Base):
    __tablename__ = "pasajes"
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(unique=True)
    reserva_id: Mapped[int] = mapped_column(ForeignKey("reservas.id"), index=True)
    asiento_id: Mapped[int] = mapped_column(ForeignKey("asientos.id"))
    nombre: Mapped[str]
    documento: Mapped[str]
    precio: Mapped[int]
    estado: Mapped[EstadoPasaje] = mapped_column(_enum(EstadoPasaje))
    reserva: Mapped[Reserva] = relationship(back_populates="pasajes")
    asiento: Mapped[Asiento] = relationship()
    reembolso: Mapped["Reembolso | None"] = relationship()


class Ocupacion(Base):
    """Existe solo mientras el asiento está tomado. Su clave primaria impide la doble venta."""

    __tablename__ = "ocupaciones"
    viaje_id: Mapped[int] = mapped_column(ForeignKey("viajes.id"), primary_key=True)
    asiento_id: Mapped[int] = mapped_column(ForeignKey("asientos.id"), primary_key=True)
    pasaje_id: Mapped[int] = mapped_column(ForeignKey("pasajes.id"), unique=True)


class Pago(Base):
    __tablename__ = "pagos"
    __table_args__ = (UniqueConstraint("reserva_id", "clave_idempotencia"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    reserva_id: Mapped[int] = mapped_column(ForeignKey("reservas.id"))
    clave_idempotencia: Mapped[str]
    monto: Mapped[int]
    estado: Mapped[EstadoPago] = mapped_column(_enum(EstadoPago))
    creado_en: Mapped[datetime] = mapped_column(FechaUTC)
    reserva: Mapped[Reserva] = relationship()


class Reembolso(Base):
    __tablename__ = "reembolsos"
    id: Mapped[int] = mapped_column(primary_key=True)
    pasaje_id: Mapped[int] = mapped_column(ForeignKey("pasajes.id"), unique=True)
    monto: Mapped[int]
    creado_en: Mapped[datetime] = mapped_column(FechaUTC)
