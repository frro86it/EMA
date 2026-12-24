"""Configurazione: legge i valori da variabili d'ambiente o dal file .env."""
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./bacheca.db"
    # Modalità di autenticazione: ESPLICITA, senza valore di riserva. `local` = provider proprietario
    # (JWT + Argon2), `oidc` = provider esterno (Microsoft Entra External ID, futuro).
    auth_mode: Literal["local", "oidc"]
    # Nessun valore di riserva: in modalità `local` senza JWT_SECRET (almeno 32 caratteri) il server non parte.
    # Un segreto scritto nel codice finirebbe su GitHub e chiunque potrebbe creare token falsi.
    # In modalità `oidc` il segreto locale non serve e può mancare; se c'è, deve comunque essere valido.
    jwt_secret: str | None = Field(default=None, min_length=32)
    jwt_algorithm: str = "HS256"
    access_ttl_seconds: int = 3600          # 1 ora
    refresh_ttl_seconds: int = 7 * 24 * 3600  # 7 giorni
    # Curriculum dei candidati (Fase D). La cartella NON è pubblica e NON va mai pubblicata nel repository.
    upload_dir: str = Field(default="./uploads", min_length=1)
    max_cv_bytes: int = Field(default=2 * 1024 * 1024, gt=0)         # massimo per UN curriculum: 2 MiB
    # Massimo per l'INTERA richiesta multipart (file + campi + separatori): sempre più grande del curriculum
    max_request_bytes: int = Field(default=2_621_440, gt=0)           # 2,5 MiB

    @model_validator(mode="after")
    def _local_mode_needs_the_secret(self) -> "Settings":
        if self.auth_mode == "local" and self.jwt_secret is None:
            raise ValueError("AUTH_MODE=local richiede JWT_SECRET (almeno 32 caratteri)")
        if self.max_request_bytes <= self.max_cv_bytes:
            raise ValueError("MAX_REQUEST_BYTES deve essere maggiore di MAX_CV_BYTES (la richiesta contiene anche i campi di testo)")
        return self


settings = Settings()
