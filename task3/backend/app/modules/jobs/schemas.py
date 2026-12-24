"""DTO HTTP di jobs: la forma dei JSON in ingresso e in uscita. Nessuna logica di business."""
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.modules.jobs.domain import DESCRIPTION_MAX_LENGTH, TITLE_MAX_LENGTH

# Gli spazi ai bordi si tolgono PRIMA di controllare la lunghezza: "   " non è un titolo
JobTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=TITLE_MAX_LENGTH)]
JobDescription = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=DESCRIPTION_MAX_LENGTH)]


class JobIn(BaseModel):
    """Solo titolo e descrizione. L'azienda NON è un campo: la decide il token.
    I campi in più (company_id, company_name, id...) vengono RIFIUTATI con 422 (`extra="forbid"`): chi prova a
    decidere il proprietario riceve un errore esplicito, non un silenzio."""
    model_config = ConfigDict(extra="forbid")

    title: JobTitle
    description: JobDescription


class JobOut(BaseModel):
    """Un annuncio come lo vede chiunque. Il nome dell'azienda c'è sempre; il suo id non esce."""
    id: str
    title: str
    description: str
    company_name: str
    created_at: datetime
