"""Contratti PUBBLICI di jobs verso gli altri moduli (oggi: applications, dalla Fase D).

Autosufficiente (R-14): solo libreria standard. Gli altri moduli non conoscono tabelle, repository né entità
di jobs: chiedono qui se un annuncio esiste e a chi appartiene.
"""
from typing import Protocol

__all__ = ["JobLookup"]


class JobLookup(Protocol):
    """Domande che un altro modulo può fare a Jobs su un annuncio. Non fa commit; non modifica nulla."""

    def exists(self, job_id: str) -> bool:
        """True se l'annuncio esiste (e quindi è pubblicato: in EMA non ci sono bozze)."""
        ...

    def belongs_to_company(self, job_id: str, company_id: str) -> bool:
        """True solo se l'annuncio esiste ED è di quell'azienda. Un annuncio altrui e uno inesistente danno lo
        stesso False: chi chiede non può distinguere i due casi."""
        ...
