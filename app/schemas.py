from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import AfterValidator, BaseModel, EmailStr, Field, StringConstraints, field_validator

from app.config import config
from app.models import EstadoPago, EstadoPasaje, EstadoReserva, TipoAsiento

ID_MAXIMO = 2**63 - 1  # entero más grande que admite SQLite
Id = Annotated[int, Field(ge=1, le=ID_MAXIMO)]
Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
FechaLocal = Annotated[datetime, AfterValidator(lambda f: f.astimezone(config.tz))]


# --- Entrada ---


class PasajeroIn(BaseModel):
    asiento_id: Id
    nombre: Texto
    documento: Texto


class ReservaIn(BaseModel):
    viaje_id: Id
    email: EmailStr
    pasajeros: list[PasajeroIn] = Field(min_length=1, max_length=config.max_asientos_reserva)

    @field_validator("pasajeros")
    @classmethod
    def asientos_distintos(cls, pasajeros: list[PasajeroIn]):
        if len({p.asiento_id for p in pasajeros}) != len(pasajeros):
            raise ValueError("Hay asientos repetidos")
        return pasajeros


class TokenPago(StrEnum):
    APROBADO = "tok_aprobado"
    RECHAZADO = "tok_rechazado"


class PagoIn(BaseModel):
    token_pago: TokenPago


# --- Salida ---


class ConfiguracionOut(BaseModel):
    zona_horaria: str
    max_asientos_reserva: int


class CiudadOut(BaseModel):
    id: int
    nombre: str


class ViajeOut(BaseModel):
    id: int
    origen: CiudadOut
    destino: CiudadOut
    salida: FechaLocal
    llegada: FechaLocal
    precios: dict[TipoAsiento, int]
    moneda: str
    asientos_libres: int


class AsientoOut(BaseModel):
    id: int
    numero: int
    tipo: TipoAsiento
    precio: int
    disponible: bool


class ReembolsoOut(BaseModel):
    monto: int
    creado_en: FechaLocal


class PasajeOut(BaseModel):
    """No incluye el código de la reserva: un pasaje solo da acceso a sí mismo."""

    codigo: str
    estado: EstadoPasaje
    viaje_id: int
    origen: str
    destino: str
    salida: FechaLocal
    asiento: int
    tipo_asiento: TipoAsiento
    nombre: str
    documento: str
    precio: int
    moneda: str
    reembolso: ReembolsoOut | None


class ReservaOut(BaseModel):
    codigo: str
    estado: EstadoReserva
    viaje_id: int
    email: str
    creada_en: FechaLocal
    expira_en: FechaLocal
    total: int
    moneda: str
    pasajes: list[PasajeOut]


class PagoOut(BaseModel):
    id: int
    estado: EstadoPago
    reserva_codigo: str
    monto: int
    moneda: str
    creado_en: FechaLocal
    pasajes: list[str] = Field(description="Códigos de los pasajes de la reserva")


class DetalleError(BaseModel):
    campo: str
    mensaje: str


class CuerpoError(BaseModel):
    codigo: str
    mensaje: str
    detalles: list[DetalleError] | None = None


class ErrorOut(BaseModel):
    error: CuerpoError
