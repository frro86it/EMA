"""Adapter SQL del contratto pubblico `JobLookup` (jobs/public.py).

Una sola query mirata per domanda, con valori passati come parametri. Per l'appartenenza si confrontano insieme
l'id dell'annuncio E l'id dell'azienda nella stessa query (non si legge l'annuncio per controllare poi in Python).
Non fa commit.
"""
from sqlmodel import Session, select

from app.modules.jobs.sql_models import JobRow


class SQLJobLookup:
    def __init__(self, session: Session):
        self.session = session

    def exists(self, job_id: str) -> bool:
        return self.session.exec(select(JobRow.id).where(JobRow.id == job_id).limit(1)).first() is not None

    def belongs_to_company(self, job_id: str, company_id: str) -> bool:
        found = self.session.exec(
            select(JobRow.id).where(JobRow.id == job_id, JobRow.company_id == company_id).limit(1)
        ).first()
        return found is not None
