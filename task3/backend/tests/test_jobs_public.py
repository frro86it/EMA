"""Test del CONTRATTO PUBBLICO di jobs (app/modules/jobs/public.py): `JobLookup`.

Che cosa prova: la forma del contratto che Applications (Fase D) userà per sapere se un annuncio esiste e di chi è.
Il comportamento è provato da test_job_lookup_contract.py (finto e SQL); che public.py non importi nulla di privato lo
prova test_architecture.py (R-14). Qui si prova la superficie: due sole domande, nessun dato di Jobs che esca.
Livello: contratto (unit). Scenari: JPB-01..03. Come eseguirlo:  pytest tests/test_jobs_public.py -v
"""
import inspect

from app.modules.jobs import public
from app.modules.jobs.public import JobLookup


def test_job_lookup_has_exactly_two_questions():
    """JPB-01. Atteso: il Protocol JobLookup espone `exists` e `belongs_to_company` e nient'altro. Nessun metodo che
    restituisca l'annuncio o le sue righe: chi consuma il contratto non conosce l'entità Job."""
    assert sorted(n for n in vars(JobLookup) if not n.startswith("_")) == ["belongs_to_company", "exists"]


def test_job_lookup_answers_are_booleans_taking_plain_ids():
    """JPB-02. Atteso: entrambi i metodi prendono identificatori semplici (str) e dichiarano di restituire bool."""
    exists = inspect.signature(JobLookup.exists)
    belongs = inspect.signature(JobLookup.belongs_to_company)
    assert list(exists.parameters) == ["self", "job_id"] and exists.return_annotation is bool
    assert list(belongs.parameters) == ["self", "job_id", "company_id"] and belongs.return_annotation is bool
    assert all(p.annotation is str for n, p in belongs.parameters.items() if n != "self")


def test_public_module_exposes_only_its_contract():
    """JPB-03. Atteso: __all__ contiene solo JobLookup e nessuna classe dell'applicazione è riesportata (niente `Job`)."""
    assert public.__all__ == ["JobLookup"]
    foreign = [n for n, o in vars(public).items()
               if isinstance(o, type) and o.__module__.startswith("app.") and o.__module__ != public.__name__]
    assert foreign == []
