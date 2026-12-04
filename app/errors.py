import sqlite3

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException


class ErrorDominio(Exception):
    def __init__(self, status: int, codigo: str, mensaje: str):
        super().__init__(mensaje)
        self.status = status
        self.codigo = codigo
        self.mensaje = mensaje


def no_encontrado(recurso: str) -> ErrorDominio:
    return ErrorDominio(404, "NO_ENCONTRADO", f"No existe: {recurso}")


def conflicto(codigo: str, mensaje: str) -> ErrorDominio:
    return ErrorDominio(409, codigo, mensaje)


def _respuesta(status: int, codigo: str, mensaje: str, headers=None, **extra) -> JSONResponse:
    cuerpo = {"error": {"codigo": codigo, "mensaje": mensaje, **extra}}
    return JSONResponse(cuerpo, status_code=status, headers=headers)


def _base_ocupada(e: OperationalError) -> bool:
    codigo = getattr(e.orig, "sqlite_errorcode", 0) & 0xFF  # descarta el código extendido
    return codigo in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def registrar_manejadores(app: FastAPI) -> None:
    @app.exception_handler(ErrorDominio)
    async def dominio(_: Request, e: ErrorDominio):
        return _respuesta(e.status, e.codigo, e.mensaje)

    @app.exception_handler(RequestValidationError)
    async def validacion(_: Request, e: RequestValidationError):
        detalles = [
            {"campo": ".".join(str(p) for p in err["loc"]), "mensaje": err["msg"]}
            for err in e.errors()
        ]
        return _respuesta(422, "DATOS_INVALIDOS", "La solicitud no es válida", detalles=detalles)

    @app.exception_handler(HTTPException)
    async def http(_: Request, e: HTTPException):
        return _respuesta(e.status_code, f"HTTP_{e.status_code}", str(e.detail), e.headers)

    @app.exception_handler(OperationalError)
    async def base_de_datos(_: Request, e: OperationalError):
        if not _base_ocupada(e):
            raise e
        mensaje = "La base de datos está ocupada; reintenta en unos segundos"
        return _respuesta(503, "SERVICIO_OCUPADO", mensaje, {"Retry-After": "5"})

    # El detalle no se envía al cliente; Starlette relanza el error y queda en el log.
    @app.exception_handler(Exception)
    async def inesperado(_: Request, e: Exception):
        return _respuesta(500, "ERROR_INTERNO", "Ocurrió un error inesperado")
