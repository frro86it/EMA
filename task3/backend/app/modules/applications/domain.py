"""Dominio del modulo applications: l'entità `Application` (candidatura) e gli errori di business.

REGOLA: qui dentro non si importa nulla di SQLModel, SQLAlchemy, FastAPI né del filesystem (né di altri moduli).
Una candidatura è l'invio, da parte di un candidato NON autenticato, dei suoi dati (nome, cognome, email) e di un
curriculum PDF per UN annuncio. Il curriculum non sta nella candidatura: la candidatura ne conserva la CHIAVE opaca
generata dal server (`cv_key`) e la dimensione. Dove e come il file è custodito lo decide la porta FileStorage.
Non si conserva il nome originale del file: è un dato del client, non serve e non va mai usato per costruire percorsi.
"""
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

NAME_MAX_LENGTH = 80
EMAIL_MAX_LENGTH = 254                     # lunghezza massima di un indirizzo secondo gli standard (RFC 5321)

# Forma di un indirizzo: qualcosa@dominio.estensione, senza spazi né altre chiocciole. Controllo di FORMA, non di esistenza.
_EMAIL = re.compile(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)+")

# Caratteri vietati nei dati del candidato (D5): di CONTROLLO (Cc: NUL, tabulazione, a capo, ESC, DEL, NEL...) e separatori di
# riga o paragrafo (Zl, Zp: U+2028/2029). Un nome o un'email non li contengono mai. NON si vietano i caratteri di formato (Cf):
# lo ZWNJ/ZWJ serve a scrivere correttamente nomi persiani, indiani e altri. Il controllo è sul valore GREZZO, prima di strip():
# str.strip() toglierebbe in silenzio alcuni controlli (es. 0x1F) e salverebbe un dato diverso da quello ricevuto.
_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Zl", "Zp"})

# Riconoscimento del PDF dal contenuto: intestazione "%PDF-<cifra>.<cifra>" all'inizio e marcatore "%%EOF" vicino alla fine.
PDF_HEAD_BYTES = 8
PDF_TAIL_BYTES = 1024                      # lo standard ammette qualche byte dopo %%EOF: se ne guarda l'ultimo kilobyte
_PDF_HEADER = re.compile(rb"%PDF-\d\.\d")


class InvalidApplication(ValueError):
    """I dati di una candidatura non rispettano le regole (il router risponde 422)."""


class JobNotFound(Exception):
    """L'annuncio a cui ci si candida non esiste, oppure (per l'azienda) non è suo: in entrambi i casi 404, senza distinguere."""


class ApplicationNotFound(Exception):
    """La candidatura non esiste oppure appartiene a un annuncio di un'altra azienda: 404 identico nei due casi,
    così non si può scoprire quali identificativi esistono."""


class UnsupportedFileType(Exception):
    """Il file ricevuto non è un PDF (giudicato dal contenuto). Il router risponde 415."""


class CvUnavailable(Exception):
    """La candidatura esiste ma il suo curriculum non si trova più nell'archivio (file perso o spostato).
    Non è un download riuscito: il router risponde 404 'Curriculum non disponibile' e il fatto va nel log."""


class DataInconsistency(Exception):
    """Dati incoerenti in modo imprevisto (es. riferimento a un annuncio che non esiste più al momento del salvataggio)."""


class OutcomeUncertain(DataInconsistency):
    """Il commit è fallito E non è stato possibile nemmeno annullare la transazione (rollback fallito): NON si sa se la
    candidatura sia stata registrata. È un DataInconsistency, quindi HTTP la rende già come un 500 generico. Il file del
    curriculum NON viene cancellato (meglio un file orfano che perdere il CV di una candidatura registrata); la causa originale
    resta in `__cause__`. Il messaggio non contiene mai dati personali."""


def looks_like_pdf(head: bytes, tail: bytes) -> bool:
    """True se `head` (i primi byte del file) comincia come un PDF e `tail` (gli ultimi) contiene il marcatore di fine.
    Controllo PROPORZIONATO: scarta HTML, eseguibili, archivi e file troncati, ma NON garantisce che il documento sia
    ben formato né privo di contenuti malevoli (non è una scansione antivirus). Il nome del file e il tipo dichiarato dal
    client non entrano: la funzione riceve solo byte."""
    return _PDF_HEADER.match(head) is not None and b"%%EOF" in tail


def clean_applicant(first_name: str, last_name: str, email: str) -> tuple[str, str, str]:
    """Ripulisce e valida i dati del candidato: (nome, cognome, email). Solleva InvalidApplication.
    Rifiuta (senza ripulirli) i caratteri di controllo, NUL compreso; i nomi internazionali (accenti, apostrofi, trattini,
    alfabeti non latini) restano intatti. Esiste separata da `Application.create` perché il Service deve poter rifiutare dati non validi PRIMA di salvare il
    curriculum (un 422 non deve lasciare un file da cancellare)."""
    for label, raw in (("nome", first_name), ("cognome", last_name), ("email", email)):
        if any(unicodedata.category(char) in _FORBIDDEN_CATEGORIES for char in raw):
            raise InvalidApplication(f"il campo {label} contiene caratteri di controllo non ammessi")   # senza ripetere il valore
    first_name, last_name, email = first_name.strip(), last_name.strip(), email.strip().lower()
    for label, value in (("nome", first_name), ("cognome", last_name)):
        if not value:
            raise InvalidApplication(f"il {label} non può essere vuoto")
        if len(value) > NAME_MAX_LENGTH:
            raise InvalidApplication(f"il {label} supera {NAME_MAX_LENGTH} caratteri")
    if not email or len(email) > EMAIL_MAX_LENGTH or _EMAIL.fullmatch(email) is None:
        raise InvalidApplication("l'email non è valida")
    return first_name, last_name, email


@dataclass
class Application:
    id: str
    job_id: str
    first_name: str
    last_name: str
    email: str
    cv_key: str
    cv_size: int
    created_at: datetime

    @staticmethod
    def create(job_id: str, first_name: str, last_name: str, email: str,
               cv_key: str, cv_size: int, created_at: datetime) -> "Application":
        """L'ID lo genera il dominio (UUID). L'istante lo decide chi chiama (il Service, con l'orologio iniettato)."""
        first_name, last_name, email = clean_applicant(first_name, last_name, email)
        if not job_id:
            raise InvalidApplication("la candidatura deve riferirsi a un annuncio")
        if not cv_key:
            raise InvalidApplication("la candidatura richiede un curriculum")
        if cv_size <= 0:
            raise InvalidApplication("il curriculum è vuoto")
        return Application(id=str(uuid4()), job_id=job_id, first_name=first_name, last_name=last_name,
                           email=email, cv_key=cv_key, cv_size=cv_size, created_at=created_at)
