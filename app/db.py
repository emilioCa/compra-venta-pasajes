from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import DateTime, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator


class Base(DeclarativeBase):
    pass


class FechaUTC(TypeDecorator):
    """SQLite no guarda la zona horaria: se almacena en UTC y se repone al leer."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Se requiere una fecha con zona horaria")
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect):
        return None if value is None else value.replace(tzinfo=timezone.utc)


class BaseDatos:
    """Sesiones separadas: `lectura` usa BEGIN y `escritura` usa BEGIN IMMEDIATE.

    BEGIN IMMEDIATE toma el bloqueo de escritura antes de leer, de modo que nadie
    puede ocupar un asiento entre que se comprueba y se reserva.
    """

    def __init__(self, url: str, segundos_espera: float = 10):
        self.engine = create_engine(url, connect_args={"timeout": segundos_espera})

        @event.listens_for(self.engine, "connect")
        def configurar(conexion, _):
            conexion.isolation_level = None  # SQLAlchemy emite el BEGIN, no sqlite3
            conexion.execute("PRAGMA foreign_keys=ON")
            conexion.execute("PRAGMA journal_mode=WAL")

        @event.listens_for(self.engine, "begin")
        def iniciar(conexion):
            escritura = conexion.get_execution_options().get("escritura", False)
            conexion.exec_driver_sql("BEGIN IMMEDIATE" if escritura else "BEGIN")

        self.lectura = sessionmaker(self.engine)
        self.escritura = sessionmaker(self.engine.execution_options(escritura=True))

    @contextmanager
    def transaccion(self, reloj: Callable[[], datetime]) -> Iterator[tuple[Session, datetime]]:
        """Abre una escritura y lee la hora con el bloqueo ya tomado.

        Si se leyera antes, la espera por el bloqueo permitiría operar fuera de plazo.
        """
        with self.escritura.begin() as s:
            s.connection()  # emite el BEGIN IMMEDIATE, que SQLAlchemy posterga
            yield s, reloj()

    def crear_tablas(self) -> None:
        from app import models  # noqa: F401  (registra las tablas)

        Base.metadata.create_all(self.engine)
