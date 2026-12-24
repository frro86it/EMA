"""Adapter SQL del contratto pubblico `CompanyLookup` (auth/public.py).

Legge SOLO id e nome (mai email né password_hash) con una sola query per tutte le aziende richieste.
Non fa commit: partecipa alla transazione di chi lo usa.
"""
from sqlmodel import Session, col, select

from app.modules.auth.public import CompanyInfo
from app.modules.auth.sql_models import CompanyRow


class SQLCompanyLookup:
    def __init__(self, session: Session):
        self.session = session

    def find_by_ids(self, company_ids: set[str]) -> dict[str, CompanyInfo]:
        ids = set(company_ids)
        if not ids:
            return {}
        rows = self.session.exec(
            select(CompanyRow.id, CompanyRow.name).where(col(CompanyRow.id).in_(ids))
        ).all()
        return {row_id: CompanyInfo(company_id=row_id, name=name) for row_id, name in rows}
