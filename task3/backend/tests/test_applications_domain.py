"""Dominio di Applications: la candidatura e il riconoscimento di un PDF.

Che cosa prova: una candidatura valida si crea con id e data; nome, cognome ed email vengono ripuliti e validati; i dati mancanti
o non validi sono rifiutati; un PDF si riconosce dal CONTENUTO (intestazione e fine), mai dal nome o dal tipo dichiarati.
Livello: U (unità, nessuna infrastruttura). Scenari: R6 (APD-01..13; D5 della revisione: APD-14..19, caratteri di controllo e nomi internazionali). Come eseguirlo:  pytest tests/test_applications_domain.py -v
"""
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.modules.applications.domain import (
    EMAIL_MAX_LENGTH, NAME_MAX_LENGTH, Application, InvalidApplication, clean_applicant, looks_like_pdf,
)

NOW = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)


def make(**overrides) -> Application:
    data = dict(job_id="j-1", first_name="Mario", last_name="Rossi", email="mario.rossi@example.com",
                cv_key="a" * 32, cv_size=1234, created_at=NOW)
    return Application.create(**{**data, **overrides})


def test_a_valid_application_gets_an_id_and_keeps_its_data():
    """APD-01. Input: dati validi. Atteso: id UUID generato dal dominio, dati uguali, data come passata."""
    a = make()
    assert len(a.id) == 36 and a.job_id == "j-1" and a.created_at == NOW
    assert (a.first_name, a.last_name, a.email, a.cv_key, a.cv_size) == ("Mario", "Rossi", "mario.rossi@example.com", "a" * 32, 1234)


def test_each_application_has_a_different_id():
    """APD-02. Atteso: due candidature identiche hanno id diversi."""
    assert make().id != make().id


def test_names_and_email_are_stripped_and_the_email_is_lowercased():
    """APD-03. Input: spazi ai bordi e maiuscole nell'email. Atteso: nomi ripuliti, email ripulita e in minuscolo
    (così lo stesso indirizzo scritto in modi diversi è lo stesso indirizzo)."""
    a = make(first_name="  Mario ", last_name=" Rossi  ", email="  Mario.Rossi@Example.COM ")
    assert (a.first_name, a.last_name, a.email) == ("Mario", "Rossi", "mario.rossi@example.com")


@pytest.mark.parametrize("field", ["first_name", "last_name", "email"])
@pytest.mark.parametrize("value", ["", "   ", "\t\n"])
def test_empty_or_blank_required_fields_are_rejected(field, value):
    """APD-04. Input: nome, cognome o email vuoti o fatti solo di spazi. Atteso: InvalidApplication."""
    with pytest.raises(InvalidApplication):
        make(**{field: value})


@pytest.mark.parametrize("field", ["first_name", "last_name"])
def test_names_longer_than_the_limit_are_rejected_and_the_limit_is_inclusive(field):
    """APD-05. Input: nome/cognome di 80 caratteri (ok) e di 81 (no)."""
    assert make(**{field: "a" * NAME_MAX_LENGTH})
    with pytest.raises(InvalidApplication):
        make(**{field: "a" * (NAME_MAX_LENGTH + 1)})


@pytest.mark.parametrize("email", ["senza-chiocciola", "@example.com", "mario@", "mario@@example.com", "mario@example",
                                    "ma rio@example.com", "mario@exa mple.com", "mario@.com", "a@b@c.it", "mario@example.com\nBcc: x@y.it"])
def test_malformed_emails_are_rejected(email):
    """APD-06. Input: indirizzi malformati, con spazi o con un 'a capo' (tentativo di iniezione di intestazioni).
    Atteso: InvalidApplication. Il controllo è di forma, non verifica che la casella esista."""
    with pytest.raises(InvalidApplication):
        make(email=email)


def test_email_length_limit():
    """APD-07. Input: email di esattamente EMAIL_MAX_LENGTH caratteri (ok) e di uno in più (no)."""
    ok = "a" * (EMAIL_MAX_LENGTH - len("@example.com")) + "@example.com"
    assert make(email=ok)
    with pytest.raises(InvalidApplication):
        make(email="a" + ok)


@pytest.mark.parametrize("override", [{"job_id": ""}, {"cv_key": ""}, {"cv_size": 0}, {"cv_size": -1}])
def test_an_application_needs_a_job_and_a_stored_cv(override):
    """APD-08. Input: annuncio o chiave del curriculum mancanti, dimensione zero o negativa. Atteso: InvalidApplication
    (una candidatura senza curriculum non esiste: R6 lo richiede)."""
    with pytest.raises(InvalidApplication):
        make(**override)


PDF = b"%PDF-1.4\n1 0 obj\n<< >>\nendobj\ntrailer\n<< >>\n%%EOF\n"


def test_a_pdf_is_recognised_by_its_header_and_its_end_marker():
    """APD-09. Input: inizio e fine di un PDF minimo. Atteso: True."""
    assert looks_like_pdf(PDF[:8], PDF[-1024:])
    assert looks_like_pdf(b"%PDF-2.0\n", b"...\n%%EOF")                     # versione 2.0
    assert looks_like_pdf(b"%PDF-1.7\r", b"%%EOF\r\n" + b"\0" * 50)         # qualche byte dopo la fine è ammesso


@pytest.mark.parametrize("head,tail", [
    (b"", b""),
    (b"<html><body>", b"</body></html>"),
    (b"MZ\x90\x00", b"%%EOF"),                          # eseguibile Windows con un finto marcatore finale
    (b"PK\x03\x04", b"%%EOF"),                          # archivio zip
    (b"%PDF", b"%%EOF"),                                # intestazione troncata
    (b"%PDF-x.y", b"%%EOF"),                            # versione non numerica
    (b" %PDF-1.4", b"%%EOF"),                           # spazio prima dell'intestazione
    (b"%PDF-1.4\n", b"nessun marcatore finale"),        # PDF troncato
])
def test_non_pdf_content_is_not_recognised(head, tail):
    """APD-10. Input: HTML, eseguibili, zip, intestazione troncata o con versione errata, PDF senza marcatore finale. Atteso: False."""
    assert not looks_like_pdf(head, tail)


def test_the_check_ignores_names_and_declared_types():
    """APD-11. La funzione riceve SOLO byte: il nome del file e il tipo dichiarato dal client non esistono per lei.
    Un file chiamato 'cv.pdf' ma con contenuto non PDF non passa; basta il contenuto giusto, qualunque sia il nome."""
    assert not looks_like_pdf(b"just text", b"just text")
    assert looks_like_pdf(PDF[:8], PDF[-1024:])


def test_the_domain_does_not_depend_on_infrastructure():
    """APD-12. Il dominio importa solo la libreria standard (verifica rapida; la regola completa è nello scanner R-01).
    Elenco aggiornato in D5 con `unicodedata` (standard) per riconoscere i caratteri di controllo."""
    import app.modules.applications.domain as domain
    import ast
    tree = ast.parse(Path(domain.__file__).read_text())
    names = {n.module if isinstance(n, ast.ImportFrom) else a.name
             for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in getattr(n, "names", [None])}
    assert all(n.split(".")[0] in {"dataclasses", "datetime", "uuid", "re", "unicodedata", "__future__"} for n in names if n)


def test_applicant_data_can_be_validated_before_anything_is_stored():
    """APD-13. Il Service valida nome, cognome ed email PRIMA di salvare il curriculum (altrimenti un 422 lascerebbe un file da
    cancellare). `clean_applicant` restituisce i dati ripuliti oppure solleva InvalidApplication, con le stesse regole di Application.create."""
    assert clean_applicant(" Mario ", " Rossi ", " M@R.it ") == ("Mario", "Rossi", "m@r.it")
    with pytest.raises(InvalidApplication):
        clean_applicant("Mario", "", "m@r.it")
    with pytest.raises(InvalidApplication):
        clean_applicant("Mario", "Rossi", "non-una-email")


# ---------------------------------------------------------------------------------------------------------------------
# D5 (revisione indipendente): caratteri di controllo. Prima della correzione il dominio accettava NUL, tabulazioni, a capo, DEL
# e separatori di riga, e str.strip() toglieva IN SILENZIO alcuni controlli (es. 0x1F) a inizio nome: un dato diverso da quello
# inviato veniva salvato come se fosse valido. Ora si rifiuta il dato GREZZO, prima di qualsiasi normalizzazione.
# ---------------------------------------------------------------------------------------------------------------------
INTERNATIONAL_NAMES = [
    "Jean-Luc", "D'Angelo", "O\u2019Brien", "Çelik", "José María", "Zoë", "Nguyễn Thị Lan", "Müller-Lüdenscheidt",
    "Мария", "Μαρία", "李", "山田", "محمد", "Søren", "Łukasz", "Ana Paula de Souza e Silva",
    "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645",          # lettere persiane con ZWNJ (U+200C, categoria Cf): legittimo
]
CONTROL_CHARS = {
    "NUL": "\x00", "tabulazione": "\t", "a capo": "\n", "ritorno a capo": "\r", "DEL": "\x7f", "ESC": "\x1b",
    "0x1F (per Python è uno spazio: strip() lo toglierebbe)": "\x1f", "NEL": "\x85", "separatore di riga U+2028": "\u2028",
    "separatore di paragrafo U+2029": "\u2029",
}


@pytest.mark.parametrize("name", INTERNATIONAL_NAMES)
def test_legitimate_international_names_are_kept_exactly(name):
    """APD-14. Input: nomi con accenti, apostrofi (dritto e tipografico), trattini, spazi, alfabeti non latini e lettere con
    ZWNJ. Atteso: accettati e restituiti IDENTICI (nessuna rimozione né normalizzazione dei caratteri legittimi)."""
    assert clean_applicant(name, name, "mario@example.com")[:2] == (name, name)


@pytest.mark.parametrize("where", ["start", "middle", "end"])
@pytest.mark.parametrize("label,char", CONTROL_CHARS.items())
@pytest.mark.parametrize("field", ["first_name", "last_name", "email"])
def test_control_characters_are_rejected_wherever_they_are(field, label, char, where):
    """APD-15. Input: un carattere di controllo (NUL, tabulazione, a capo, DEL, ESC, 0x1F, NEL, U+2028/2029) all'inizio, in
    mezzo o in fondo a nome, cognome o email. Atteso: InvalidApplication SEMPRE; nessun valore 'ripulito' restituito. In
    particolare 0x1F a inizio campo NON deve essere tolto in silenzio da strip()."""
    base = {"first_name": "Mario", "last_name": "Rossi", "email": "mario@example.com"}
    value = base[field]
    if where == "start":
        value = char + value
    elif where == "middle":
        value = value[:2] + char + value[2:]
    else:
        value = value + char
    with pytest.raises(InvalidApplication):
        clean_applicant(**{**base, field: value})


def test_the_error_message_never_repeats_the_rejected_value():
    """APD-16. Input: nome con NUL ed email con a capo. Atteso: il messaggio dell'errore (che arriva al client come 422)
    dice quale campo è sbagliato ma non ripete il valore ricevuto."""
    for kwargs in ({"first_name": "Ma\x00rio"}, {"email": "mario\n@example.com"}):
        base = {"first_name": "Mario", "last_name": "Rossi", "email": "mario@example.com"}
        with pytest.raises(InvalidApplication) as error:
            clean_applicant(**{**base, **kwargs})
        assert "Ma" not in str(error.value) and "example" not in str(error.value)


def test_ordinary_spaces_around_the_values_are_still_trimmed():
    """APD-17. Regressione: gli spazi normali a inizio e fine campo si tolgono ancora, l'email si porta in minuscolo e gli
    spazi interni dei nomi restano."""
    assert clean_applicant("  Anna Maria ", " De Luca ", " Anna@Example.COM ") == ("Anna Maria", "De Luca", "anna@example.com")


@pytest.mark.parametrize("email", ["mario@example.com", "mario.rossi+cv@example.co.uk", "m_r-1@sub.example.org", "MARIO@EXAMPLE.COM"])
def test_valid_emails_are_still_accepted(email):
    """APD-18. Regressione: gli indirizzi validi di prima restano validi (forma qualcosa@dominio.estensione)."""
    assert clean_applicant("Mario", "Rossi", email)[2] == email.lower()


@pytest.mark.parametrize("email", ["", "senza-chiocciola", "a@b", "a@@b.it", "a b@example.com", "@example.com", "a@.com", "a@example..com"])
def test_invalid_emails_are_still_rejected(email):
    """APD-19. Regressione: vuota, senza chiocciola, senza estensione, doppia chiocciola, spazi, senza parte locale, dominio
    che comincia con un punto o con punti doppi restano rifiutate."""
    with pytest.raises(InvalidApplication):
        clean_applicant("Mario", "Rossi", email)
