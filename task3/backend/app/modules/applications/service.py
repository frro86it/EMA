"""Logica di business del modulo applications.

Dipende SOLO da: entità di dominio, contratti di persistenza (repository.py), la porta FileStorage (ports.py), il contratto
pubblico di jobs (`JobLookup`) e la porta Clock. Non conosce SQLModel, sessioni, FastAPI, UploadFile né il filesystem.
Le dipendenze arrivano dal costruttore (Dependency Injection).

CONSISTENZA TRA DATABASE E ARCHIVIO (ADR 0007). Il file e la riga SQL non stanno nella stessa transazione. Il flusso di
`submit` è quindi: (1) dati validi; (2) annuncio esistente; (3) formato PDF dal contenuto; (4) salvataggio del file;
(5) riga SQL + commit; (6) se (5) fallisce, COMPENSAZIONE: il file si cancella solo se è CERTO che la candidatura non sia
stata confermata. Se non lo si può stabilire il file si CONSERVA e la chiave finisce nel log: un file orfano è un difetto
di pulizia, un file cancellato che serve è una perdita di dati. Un'interruzione brusca del processo tra (4) e (5) può
lasciare un file orfano (limite accettato e documentato).
"""
import io
import logging
from typing import BinaryIO

from app.core.clock import Clock
from app.modules.applications.domain import (
    PDF_HEAD_BYTES, PDF_TAIL_BYTES, Application, ApplicationNotFound, CvUnavailable, DataInconsistency, JobNotFound,
    OutcomeUncertain, UnsupportedFileType, clean_applicant, looks_like_pdf,
)
from app.modules.applications.ports import FileStorage, StoredFileNotFound
from app.modules.applications.repository import ApplicationRepository, UnitOfWork
from app.modules.jobs.public import JobLookup

logger = logging.getLogger(__name__)


class ApplicationService:
    def __init__(self, applications: ApplicationRepository, jobs: JobLookup, storage: FileStorage,
                 uow: UnitOfWork, clock: Clock, max_cv_bytes: int):
        self.applications = applications
        self.jobs = jobs
        self.storage = storage
        self.uow = uow
        self.clock = clock
        self.max_cv_bytes = max_cv_bytes

    # ---------- candidato (pubblico) ----------
    def submit(self, job_id: str, first_name: str, last_name: str, email: str, cv: BinaryIO) -> Application:
        """R6. `cv` deve essere un flusso che si può riavvolgere (seek). Errori: InvalidApplication, JobNotFound,
        UnsupportedFileType, FileTooLarge, StorageUnavailable (nessun effetto), DataInconsistency (imprevisto)."""
        first_name, last_name, email = clean_applicant(first_name, last_name, email)   # prima: un 422 non deve lasciare file
        if not self.jobs.exists(job_id):
            raise JobNotFound(job_id)
        self._require_pdf(cv)
        stored = self.storage.save(cv, self.max_cv_bytes)
        try:
            application = Application.create(job_id, first_name, last_name, email, stored.key, stored.size, self.clock.now())
            self.applications.add(application)
        except DataInconsistency:
            self._abort(stored.key)
            if not self.jobs.exists(job_id):          # l'annuncio è sparito tra il controllo e il salvataggio: è un 404
                raise JobNotFound(job_id) from None
            raise
        except Exception:
            self._abort(stored.key)
            raise
        try:
            self.uow.commit()
        except Exception as error:
            self._after_failed_commit(application, error)
        return application

    # ---------- azienda (autenticata) ----------
    def list_for_job(self, company_id: str, job_id: str, limit: int, offset: int) -> list[Application]:
        """R7. Solo le candidature di un annuncio DELL'AZIENDA. Annuncio altrui e inesistente: lo stesso JobNotFound."""
        if not self.jobs.belongs_to_company(job_id, company_id):
            raise JobNotFound(job_id)
        return self.applications.list_by_job(job_id, limit, offset)

    def get(self, company_id: str, application_id: str) -> Application:
        """R7. L'annuncio si ricava dalla candidatura MEMORIZZATA, mai da un dato fornito dal client."""
        application = self.applications.get_by_id(application_id)
        if application is None or not self.jobs.belongs_to_company(application.job_id, company_id):
            raise ApplicationNotFound(application_id)
        return application

    def open_cv(self, company_id: str, application_id: str) -> tuple[Application, BinaryIO]:
        """R7. Prima si autorizza, poi si apre il file. Chi chiama deve chiudere il flusso restituito."""
        application = self.get(company_id, application_id)
        try:
            return application, self.storage.open(application.cv_key)
        except StoredFileNotFound:
            logger.error("Curriculum mancante nell'archivio: candidatura %s, chiave %s", application.id, application.cv_key)
            raise CvUnavailable(application.id) from None

    # ---------- interni ----------
    @staticmethod
    def _require_pdf(cv: BinaryIO) -> None:
        """Legge solo i primi e gli ultimi byte (il file non si carica in memoria) e lo riavvolge. Il giudizio è sul contenuto."""
        try:
            cv.seek(0)
            head = cv.read(PDF_HEAD_BYTES)
            cv.seek(0, io.SEEK_END)
            size = cv.tell()        # tell() e non il valore di seek(): non tutte le versioni di Python lo restituiscono
            cv.seek(max(0, size - PDF_TAIL_BYTES))
            tail = cv.read(PDF_TAIL_BYTES)
            cv.seek(0)
        except (OSError, ValueError):
            raise UnsupportedFileType("flusso non leggibile") from None
        if not looks_like_pdf(head, tail):
            raise UnsupportedFileType("il file non è un PDF")

    def _abort(self, key: str) -> None:
        """La riga NON è stata confermata (nessun commit tentato): si annulla la transazione e si toglie il file."""
        try:
            self.uow.rollback()
        except Exception as rollback_error:
            # nessun commit è stato tentato: la riga non può essere confermata, quindi il file è certamente orfano
            logger.error("Rollback fallito durante l'annullamento della candidatura (file %s, errore %s)",
                         key, type(rollback_error).__name__)
        self._remove_file(key)

    def _after_failed_commit(self, application: Application, error: Exception) -> None:
        """Il commit ha sollevato un errore: l'esito può essere 'non salvato' oppure 'salvato ma risposta persa'.
        1. Il rollback FALLISCE: la sessione è in uno stato incerto, NON si interroga e NON si cancella il file ->
           OutcomeUncertain (causa originale in __cause__). Meglio un file orfano che perdere il CV di una candidatura salvata.
        2. Il rollback riesce: il rollback NON prova che il commit non sia avvenuto, quindi si VERIFICA con una lettura.
           Salvata -> successo (il file serve). Non salvata -> file cancellato e errore originale.
           Verifica impossibile -> il file NON si tocca, errore originale, chiave nel log.
        Nei log solo il NOME delle classi di errore: i messaggi dei driver SQL riportano i parametri (dati personali)."""
        key = application.cv_key
        try:
            self.uow.rollback()
        except Exception as rollback_error:
            logger.error("Esito INDETERMINATO per la candidatura %s: commit fallito (%s) e rollback fallito (%s). "
                         "Il file %s NON è stato cancellato: controllare a mano se la candidatura esiste.",
                         application.id, type(error).__name__, type(rollback_error).__name__, key)
            raise OutcomeUncertain("esito del salvataggio indeterminato (commit e rollback falliti)") from error
        try:
            persisted = self.applications.get_by_id(application.id) is not None
        except Exception as verify_error:
            logger.error("Esito del commit non determinabile (%s): il file %s NON è stato cancellato. "
                         "Controllare a mano se la candidatura %s esiste.", type(verify_error).__name__, key, application.id)
            raise error
        if persisted:
            logger.warning("Il commit ha segnalato un errore ma la candidatura %s risulta salvata (esito del commit incerto): "
                           "file %s conservato.", application.id, key)
            return
        self._remove_file(key)
        raise error

    def _remove_file(self, key: str) -> None:
        """Compensazione: un errore qui NON deve nascondere quello originale. Il file rimasto si segnala nel log."""
        try:
            self.storage.delete(key)
        except Exception:
            logger.error("File orfano da rimuovere a mano: %s", key, exc_info=True)
