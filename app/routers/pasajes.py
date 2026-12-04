from fastapi import APIRouter

from app.dependencias import BD, Ahora, Reloj, errores
from app.schemas import PasajeOut
from app.services import anulaciones
from app.services.reservas import pasaje_out

router = APIRouter(prefix="/pasajes", tags=["Pasajes"])


@router.get("/{codigo}", summary="Consultar un pasaje", responses=errores(404))
def obtener_pasaje(bd: BD, ahora: Ahora, codigo: str) -> PasajeOut:
    with bd.lectura() as s:
        return pasaje_out(anulaciones.buscar_pasaje(s, codigo), ahora)


@router.post(
    "/{codigo}/anulacion", summary="Anular un pasaje con reembolso", responses=errores(404, 409)
)
def anular_pasaje(bd: BD, reloj: Reloj, codigo: str) -> PasajeOut:
    with bd.transaccion(reloj) as (s, ahora):
        return pasaje_out(anulaciones.anular_pasaje(s, ahora, codigo), ahora)
