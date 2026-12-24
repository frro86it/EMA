from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.composition import build_api_router, ensure_auth_mode_supported
from app.core.config import settings
from app.core.db import create_db_and_tables
# importare i modelli PRIMA di create_all, altrimenti le tabelle non vengono create
from app.modules.applications import sql_models as _applications_tables  # noqa: F401
from app.modules.auth import sql_models as _auth_tables  # noqa: F401
from app.modules.jobs import sql_models as _jobs_tables  # noqa: F401


# Prima di costruire l'app: se la modalità di autenticazione non ha un adapter, il processo si ferma qui.
ensure_auth_mode_supported(settings)


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_db_and_tables()
    yield


app = FastAPI(title="Bacheca Annunci API", version="0.1.0", lifespan=lifespan)

app.include_router(build_api_router())
