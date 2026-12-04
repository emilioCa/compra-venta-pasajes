import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.config import config
from app.db import BaseDatos
from app.dependencias import errores
from app.errors import registrar_manejadores
from app.routers import pasajes, reservas, viajes

ESTATICOS = Path(__file__).parent / "static"
# En Windows el tipo de .js sale del registro y a veces es text/plain.
mimetypes.add_type("text/javascript", ".js")


def crear_app(database_url: str = config.database_url) -> FastAPI:
    bd = BaseDatos(database_url)

    @asynccontextmanager
    async def ciclo_de_vida(_: FastAPI):
        bd.crear_tablas()
        yield
        bd.engine.dispose()

    app = FastAPI(
        title="API de pasajes",
        description="Simulación de compra y venta de pasajes de buses interurbanos.",
        version="1.0.0",
        lifespan=ciclo_de_vida,
    )
    app.state.bd = bd
    registrar_manejadores(app)
    for modulo in (viajes, reservas, pasajes):
        app.include_router(modulo.router, prefix="/api/v1", responses=errores(422, 500, 503))

    @app.get("/", include_in_schema=False)
    def inicio() -> RedirectResponse:
        return RedirectResponse("/ui/")

    app.mount("/ui", StaticFiles(directory=ESTATICOS, html=True), name="ui")
    return app


app = crear_app()
