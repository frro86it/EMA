"""Logica di business del modulo jobs.

Dipende SOLO da: entità di dominio, contratti di persistenza (repository.py), il contratto pubblico di auth
(`CompanyLookup`, per il nome dell'azienda) e la porta Clock. Non conosce SQLModel, sessioni, schemi HTTP né FastAPI.
Le dipendenze arrivano dal costruttore (Dependency Injection).

Il nome dell'azienda è OBBLIGATORIO in ogni risposta e non si inventa mai: se per un annuncio l'azienda non si trova,
è un'incoerenza dei dati (DataInconsistency), non un caso da nascondere con un nome di ripiego.
"""
from dataclasses import dataclass

from app.core.clock import Clock
from app.modules.auth.public import CompanyLookup
from app.modules.jobs.domain import DataInconsistency, Job, JobNotFound
from app.modules.jobs.repository import JobRepository, UnitOfWork


@dataclass(frozen=True)
class JobView:
    """Un annuncio insieme al nome dell'azienda che lo ha pubblicato (il nome arriva da auth, non da jobs)."""
    job: Job
    company_name: str


class JobService:
    def __init__(self, jobs: JobRepository, companies: CompanyLookup, uow: UnitOfWork, clock: Clock):
        self.jobs = jobs
        self.companies = companies
        self.uow = uow
        self.clock = clock

    # ---------- casi d'uso ----------
    def publish(self, company_id: str, title: str, description: str) -> JobView:
        """R4. `company_id` viene SEMPRE dal contesto autenticato (la guardia), mai dal corpo della richiesta."""
        job = Job.create(company_id, title, description, self.clock.now())    # InvalidJob se i dati non vanno
        name = self._names_of({company_id})[company_id]
        try:
            self.jobs.add(job)
            self.uow.commit()
        except DataInconsistency:
            self.uow.rollback()
            raise
        return JobView(job, name)

    def get(self, job_id: str) -> JobView:
        """R5, dettaglio pubblico."""
        job = self.jobs.get_by_id(job_id)
        if job is None:
            raise JobNotFound(job_id)
        return self._with_names([job])[0]

    def list_public(self, limit: int, offset: int) -> list[JobView]:
        """R5, elenco pubblico dal più recente."""
        return self._with_names(self.jobs.list_all(limit, offset))

    def list_for_company(self, company_id: str, limit: int, offset: int) -> list[JobView]:
        """Elenco privato: SOLO gli annunci dell'azienda indicata (il filtro lo fa il database)."""
        return self._with_names(self.jobs.list_by_company(company_id, limit, offset))

    # ---------- interni ----------
    def _names_of(self, company_ids: set[str]) -> dict[str, str]:
        """Nomi di tutte le aziende richieste con UNA chiamata. Se ne manca una: incoerenza, mai un nome inventato."""
        found = self.companies.find_by_ids(company_ids)
        missing = company_ids - set(found)
        if missing:
            raise DataInconsistency(f"azienda/e inesistente/i: {sorted(missing)}")
        return {company_id: info.name for company_id, info in found.items()}

    def _with_names(self, jobs: list[Job]) -> list[JobView]:
        if not jobs:
            return []
        names = self._names_of({j.company_id for j in jobs})
        return [JobView(j, names[j.company_id]) for j in jobs]
