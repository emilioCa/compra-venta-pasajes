from zoneinfo import ZoneInfo

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    """Parámetros del servicio. Se sobrescriben con variables PASAJES_* o un archivo .env."""

    model_config = SettingsConfigDict(env_prefix="PASAJES_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./pasajes.db"
    moneda: str = "CLP"
    zona_horaria: str = "America/Santiago"
    minutos_reserva: int = Field(10, ge=1)
    max_asientos_reserva: int = Field(6, ge=1)
    horas_minimas_anulacion: int = Field(4, ge=0)
    porcentaje_reembolso: int = Field(85, ge=0, le=100)

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.zona_horaria)


config = Config()
