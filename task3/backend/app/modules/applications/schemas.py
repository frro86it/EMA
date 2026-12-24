"""DTO HTTP di applications: la forma dei JSON in uscita. Nessuna logica di business.

L'ingresso (invio di una candidatura) è un multipart/form-data e si dichiara nel router con Form/File.
Due forme di uscita, di proposito diverse:
- `ApplicationReceipt`: la conferma pubblica al candidato. Solo id, annuncio e data: NON rimanda i dati personali.
- `ApplicationOut`: la vista riservata all'azienda. Ha nome, cognome ed email; NON ha la chiave interna del file né percorsi.
"""
from datetime import datetime

from pydantic import BaseModel


class ApplicationReceipt(BaseModel):
    id: str
    job_id: str
    created_at: datetime


class ApplicationOut(BaseModel):
    id: str
    job_id: str
    first_name: str
    last_name: str
    email: str
    cv_size_bytes: int
    created_at: datetime
