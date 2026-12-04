from datetime import date
from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.config import config
from app.dependencias import BD, Ahora, errores
from app.schemas import ID_MAXIMO, AsientoOut, CiudadOut, ConfiguracionOut, ViajeOut
from app.services import viajes

router = APIRouter(tags=["Viajes"])

IdRuta = Annotated[int, Path(ge=1, le=ID_MAXIMO)]
IdConsulta = Annotated[int, Query(ge=1, le=ID_MAXIMO)]


@router.get("/configuracion", summary="Parámetros que necesita un cliente")
def obtener_configuracion() -> ConfiguracionOut:
    return ConfiguracionOut(
        zona_horaria=config.zona_horaria, max_asientos_reserva=config.max_asientos_reserva
    )


@router.get("/ciudades", summary="Listar ciudades")
def listar_ciudades(bd: BD) -> list[CiudadOut]:
    with bd.lectura() as s:
        return viajes.listar_ciudades(s)


@router.get("/viajes", summary="Buscar viajes por origen, destino y fecha")
def buscar_viajes(
    bd: BD,
    ahora: Ahora,
    origen_id: IdConsulta,
    destino_id: IdConsulta,
    fecha: Annotated[
        date,
        Query(
            ge=date(2000, 1, 1),
            le=date(2100, 12, 31),
            description=f"Fecha de salida (AAAA-MM-DD) en {config.zona_horaria}",
        ),
    ],
    pasajeros: Annotated[int, Query(ge=1, le=config.max_asientos_reserva)] = 1,
) -> list[ViajeOut]:
    with bd.lectura() as s:
        return viajes.buscar_viajes(s, ahora, origen_id, destino_id, fecha, pasajeros)


@router.get("/viajes/{viaje_id}", summary="Detalle de un viaje", responses=errores(404))
def obtener_viaje(bd: BD, ahora: Ahora, viaje_id: IdRuta) -> ViajeOut:
    with bd.lectura() as s:
        return viajes.obtener_viaje(s, ahora, viaje_id)


@router.get("/viajes/{viaje_id}/asientos", summary="Mapa de asientos", responses=errores(404))
def mapa_asientos(bd: BD, ahora: Ahora, viaje_id: IdRuta) -> list[AsientoOut]:
    with bd.lectura() as s:
        return viajes.mapa_asientos(s, ahora, viaje_id)
