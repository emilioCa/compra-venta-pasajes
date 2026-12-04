"""Carga datos de ejemplo: python -m app.seed

Se puede repetir: solo agrega lo que falte para los próximos 14 días.
"""

from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import config
from app.db import BaseDatos
from app.models import Asiento, Bus, Ciudad, Ruta, TipoAsiento, Viaje

DIAS = 14
BASE = "Santiago"
# ciudad: (duración en minutos, precio semicama, precio cama)
DESTINOS = {
    "Valparaíso": (110, 5000, 8000),
    "La Serena": (390, 16000, 25000),
    "Concepción": (360, 14000, 22000),
    "Temuco": (480, 19000, 30000),
}


def _ciudad(s: Session, nombre: str) -> Ciudad:
    ciudad = s.scalar(select(Ciudad).filter_by(nombre=nombre))
    if ciudad is None:
        ciudad = Ciudad(nombre=nombre)
        s.add(ciudad)
        s.flush()
    return ciudad


def _bus(s: Session, patente: str) -> Bus:
    bus = s.scalar(select(Bus).filter_by(patente=patente))
    if bus is None:
        asientos = [
            Asiento(numero=n, tipo=TipoAsiento.SEMICAMA if n <= 28 else TipoAsiento.CAMA)
            for n in range(1, 41)
        ]
        bus = Bus(patente=patente, asientos=asientos)
        s.add(bus)
        s.flush()
    return bus


def _ruta(s: Session, origen: Ciudad, destino: Ciudad, duracion: int) -> Ruta:
    ruta = s.scalar(select(Ruta).filter_by(origen_id=origen.id, destino_id=destino.id))
    if ruta is None:
        ruta = Ruta(origen=origen, destino=destino, duracion_minutos=duracion)
        s.add(ruta)
        s.flush()
    return ruta


def cargar(s: Session, hoy: date) -> int:
    """Devuelve la cantidad de viajes creados."""
    base = _ciudad(s, BASE)
    creados = 0
    for i, (nombre, (duracion, semicama, cama)) in enumerate(DESTINOS.items(), start=1):
        ciudad = _ciudad(s, nombre)
        ida = _ruta(s, base, ciudad, duracion)
        vuelta = _ruta(s, ciudad, base, duracion)
        # Cada bus sale a las 08:00 y regresa a las 20:00; el segundo hace el recorrido inverso.
        turnos = [(_bus(s, f"BUS-{i}A"), ida, vuelta), (_bus(s, f"BUS-{i}B"), vuelta, ida)]
        for bus, manana, noche in turnos:
            for dia in range(DIAS):
                for hora, ruta in ((8, manana), (20, noche)):
                    salida = datetime.combine(hoy + timedelta(days=dia), time(hora), config.tz)
                    if s.scalar(select(Viaje.id).filter_by(bus_id=bus.id, salida=salida)):
                        continue
                    s.add(
                        Viaje(
                            ruta=ruta,
                            bus=bus,
                            salida=salida,
                            precio_semicama=semicama,
                            precio_cama=cama,
                        )
                    )
                    creados += 1
    return creados


def main() -> None:
    bd = BaseDatos(config.database_url)
    bd.crear_tablas()
    with bd.escritura.begin() as s:
        creados = cargar(s, datetime.now(config.tz).date())
    bd.engine.dispose()
    print(f"Viajes creados: {creados}")


if __name__ == "__main__":
    main()
