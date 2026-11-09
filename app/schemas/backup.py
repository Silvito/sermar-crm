from pydantic import BaseModel, ConfigDict, Field


class ConfigBackupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    backup_dir_externo: str | None = None          # "" desactiva la copia externa
    backup_auto_activo: bool | None = None
    backup_auto_cada_horas: int | None = Field(None, ge=1, le=720)
    backup_retencion_auto: int | None = Field(None, ge=1, le=365)
