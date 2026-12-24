"""Contratti PUBBLICI di auth verso gli altri moduli (jobs, applications).

Solo ciò che gli altri moduli possono sapere di auth, e niente altro. Questo file è autosufficiente (R-14):
libreria standard e basta, nessun import dal resto di auth, nemmeno `domain`. `Company` (con email e
password_hash) resta un'entità PRIVATA: da qui escono soltanto dati minimi, in classi DEFINITE in questo file,
così un'entità privata non può essere riesportata per errore. Due classi simili hanno motivi di cambiare diversi.
L'autenticazione dice CHI è l'azienda; se può fare una certa operazione su una risorsa lo decide il modulo
che possiede la risorsa (autorizzazione).

- `AuthenticatedCompany`: l'azienda autenticata della richiesta (la restituisce la guardia `require_company`).
- `CompanyInfo` / `CompanyLookup`: il nome di una o più aziende, per mostrarlo negli annunci (Fase C, ADR 0006).
"""
from dataclasses import dataclass
from typing import Protocol

__all__ = ["AuthenticatedCompany", "CompanyInfo", "CompanyLookup"]


@dataclass(frozen=True)
class AuthenticatedCompany:
    """Chi sta facendo la richiesta, già autenticato. Un solo campo, di proposito."""
    company_id: str


@dataclass(frozen=True)
class CompanyInfo:
    """Dati pubblici minimi di un'azienda: l'id (per abbinare) e il nome (da mostrare).
    Il nome è dichiarato dall'azienda in registrazione e NON è verificato."""
    company_id: str
    name: str


class CompanyLookup(Protocol):
    """Recupero 'a lotto' dei dati pubblici delle aziende. Un solo metodo, valido per elenco e dettaglio.

    Insieme vuoto -> dizionario vuoto. Gli id inesistenti sono ASSENTI dal risultato (nessun errore, nessun nome
    inventato): sta al chiamante decidere cosa significa. Non fa commit."""

    def find_by_ids(self, company_ids: set[str]) -> dict[str, CompanyInfo]: ...
