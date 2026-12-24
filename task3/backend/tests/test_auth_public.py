"""Test del CONTRATTO PUBBLICO di auth (app/modules/auth/public.py): il DTO `AuthenticatedCompany`.

Che cosa prova: che ciò che gli altri moduli (jobs, applications) ricevono da auth sia minimo, immutabile e privo
di dati sensibili. `Company` (con email e password_hash) resta un'entità PRIVATA di auth: il contratto pubblico
è una classe diversa, con un'altra ragione di cambiare. Che public.py non importi nulla di privato o di
framework lo prova test_architecture.py (R-14); qui si prova la forma del contratto.
Livello: contratto (unit). Scenari: PUB-01..05 (AuthenticatedCompany), PUB-06..10 (CompanyInfo e CompanyLookup, Fase C). Decisione: ADR 0006 (comunicazione tra moduli).
Come eseguirlo:  pytest tests/test_auth_public.py -v
"""
import dataclasses

import pytest

from app.modules.auth import public
from app.modules.auth.public import AuthenticatedCompany, CompanyInfo, CompanyLookup


def test_authenticated_company_has_exactly_one_field():
    """PUB-01. Atteso: AuthenticatedCompany ha UN solo campo, `company_id` di tipo str. Aggiungerne (email,
    nome, password_hash...) allargherebbe ciò che ogni modulo consumatore conosce: va deciso di proposito,
    cambiando questo test, non per comodità."""
    fields = dataclasses.fields(AuthenticatedCompany)
    assert [f.name for f in fields] == ["company_id"]
    assert fields[0].type is str


def test_authenticated_company_is_immutable():
    """PUB-02. Input: tentativo di cambiare company_id dopo la creazione. Atteso: FrozenInstanceError.
    Un contesto di autenticazione modificabile permetterebbe a un modulo di "diventare" un'altra azienda
    a metà richiesta."""
    company = AuthenticatedCompany(company_id="c-1")
    with pytest.raises(dataclasses.FrozenInstanceError):
        company.company_id = "c-2"  # type: ignore[misc]


def test_authenticated_company_compares_by_value_and_is_hashable():
    """PUB-03. Atteso: due DTO con lo stesso company_id sono uguali e hanno lo stesso hash (è un valore, non
    un'entità con identità). Utile nei test dei moduli consumatori."""
    assert AuthenticatedCompany("c-1") == AuthenticatedCompany("c-1")
    assert AuthenticatedCompany("c-1") != AuthenticatedCompany("c-2")
    assert len({AuthenticatedCompany("c-1"), AuthenticatedCompany("c-1")}) == 1


def test_authenticated_company_exposes_no_sensitive_data():
    """PUB-04. Atteso: il DTO non ha alcun attributo sensibile o privato di auth (password_hash, email,
    credenziali, token). Non può averli nemmeno in modo dinamico: i dataclass senza __slots__ ammettono
    attributi nuovi, ma frozen=True li rifiuta."""
    company = AuthenticatedCompany(company_id="c-1")
    for forbidden in ("password_hash", "password", "email", "token", "refresh_token", "name"):
        assert not hasattr(company, forbidden), forbidden
    with pytest.raises(dataclasses.FrozenInstanceError):
        company.password_hash = "x"  # type: ignore[attr-defined]


def test_public_module_exposes_only_its_contract():
    """PUB-05. Atteso: public.py dichiara in __all__ solo i suoi contratti (AuthenticatedCompany, CompanyInfo,
    CompanyLookup), e ogni classe dell'applicazione
    presente nel suo namespace è definita lì (nessuna riesportazione di classi altrui come `Company`; le classi
    della libreria standard, come `Protocol`, sono ovviamente importabili). Il contratto pubblico è
    una superficie esplicita: se si aggiunge o si riesporta qualcosa, questo test lo mostra."""
    assert public.__all__ == ["AuthenticatedCompany", "CompanyInfo", "CompanyLookup"]
    foreign = [name for name, obj in vars(public).items()
               if isinstance(obj, type) and obj.__module__.startswith("app.") and obj.__module__ != public.__name__]
    assert foreign == [], f"classi non definite in public.py: {foreign}"


def test_company_info_has_exactly_id_and_name():
    """PUB-06. Atteso: CompanyInfo ha due soli campi, `company_id` e `name` (str). È ciò che Jobs può sapere di
    un'azienda per mostrarne il nome: niente email, hash o altro. Aggiungere un campo allarga ciò che ogni modulo
    consumatore conosce: va deciso di proposito, cambiando questo test."""
    fields = dataclasses.fields(CompanyInfo)
    assert [(f.name, f.type) for f in fields] == [("company_id", str), ("name", str)]


def test_company_info_is_an_immutable_value():
    """PUB-07. Input: modifica di un campo; confronto e hash di due istanze uguali. Atteso: FrozenInstanceError;
    uguaglianza per valore e hash coerente (è un valore, non un'entità)."""
    info = CompanyInfo(company_id="c-1", name="Acme")
    with pytest.raises(dataclasses.FrozenInstanceError):
        info.name = "Altro"  # type: ignore[misc]
    assert info == CompanyInfo("c-1", "Acme")
    assert len({info, CompanyInfo("c-1", "Acme")}) == 1


def test_company_info_exposes_no_sensitive_data():
    """PUB-08. Atteso: nessun attributo sensibile (email, password_hash, credenziali, token), né aggiungibile."""
    info = CompanyInfo(company_id="c-1", name="Acme")
    for forbidden in ("password_hash", "password", "email", "token", "refresh_token"):
        assert not hasattr(info, forbidden), forbidden
    with pytest.raises(dataclasses.FrozenInstanceError):
        info.email = "x@y.it"  # type: ignore[attr-defined]


def test_company_lookup_has_a_single_batch_method():
    """PUB-09. Atteso: il Protocol CompanyLookup espone il solo metodo `find_by_ids` (un insieme di id -> un
    dizionario). Un metodo per id singolo spingerebbe a una query per annuncio (problema N+1): il contratto
    resta un'unica operazione 'a lotto', sia per l'elenco sia per il dettaglio."""
    methods = sorted(n for n in vars(CompanyLookup) if not n.startswith("_"))
    assert methods == ["find_by_ids"]


def test_company_lookup_signature_takes_a_set_of_ids_and_returns_a_dict_of_company_info():
    """PUB-10. Atteso: find_by_ids riceve `company_ids` e dichiara come risultato dict[str, CompanyInfo]
    (le annotazioni sono la documentazione eseguibile del contratto)."""
    import inspect
    signature = inspect.signature(CompanyLookup.find_by_ids)
    assert list(signature.parameters) == ["self", "company_ids"]
    assert signature.parameters["company_ids"].annotation == set[str]
    assert signature.return_annotation == dict[str, CompanyInfo]
