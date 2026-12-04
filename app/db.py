from datetime import datetime, timezone

from sqlalchemy import DateTime, create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker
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

    def __init__(self, url: str):
        self.engine = create_engine(url, connect_args={"timeout": 10})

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

    def crear_tablas(self) -> None:
        from app import models  # noqa: F401  (registra las tablas)

        Base.metadata.create_all(self.engine)
