from collections.abc import Callable
from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, Request

from app.db import BaseDatos
from app.schemas import ErrorOut


def obtener_bd(request: Request) -> BaseDatos:
    return request.app.state.bd


def obtener_reloj() -> Callable[[], datetime]:
    return lambda: datetime.now(timezone.utc)


BD = Annotated[BaseDatos, Depends(obtener_bd)]
Reloj = Annotated[Callable[[], datetime], Depends(obtener_reloj)]


def obtener_ahora(reloj: Reloj) -> datetime:
    return reloj()


# Solo para lecturas: las escrituras toman la hora con BaseDatos.transaccion.
Ahora = Annotated[datetime, Depends(obtener_ahora)]


def errores(*codigos: int) -> dict:
    """Documenta en OpenAPI las respuestas de error de un endpoint."""
    return {c: {"model": ErrorOut} for c in codigos}
