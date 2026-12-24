"""Adapter di FileStorage su CARTELLA LOCALE (l'unico adapter di EMA).

Sicurezza dei file (ADR 0007):
- il nome fisico è una chiave generata QUI (uuid4 in esadecimale): il nome scelto dal candidato non arriva mai fin qui;
- una chiave che non ha esattamente quella forma non viene nemmeno cercata (niente `..`, separatori, percorsi assoluti);
- si crea con O_EXCL (mai sovrascrivere), O_NOFOLLOW (mai seguire un collegamento simbolico) e permessi 0600; la
  cartella si crea con permessi 0700; in lettura si accetta solo un file REGOLARE (non una cartella, non un collegamento);
- la CARTELLA RADICE è verificata a ogni operazione (D1): se è un collegamento simbolico (o un reparse point su Windows), non è una
  cartella, appartiene a un altro utente o ha permessi che lasciano accesso a gruppo/altri (POSIX), l'adapter RIFIUTA (fail-closed)
  con StorageUnavailable e scrive nel log, per l'amministratore, il motivo e il rimedio. EMA non modifica mai i permessi di una
  cartella che non ha creato: la crea con 0700 solo se non esiste;
- la cartella NON è montata come file statici da nessuna parte: i file escono solo dall'endpoint autenticato;
- lettura a blocchi con limite: si smette appena si superano i byte consentiti, e in caso di errore il file parziale è rimosso.
LIMITI: se il processo viene interrotto a metà scrittura può restare un file orfano; non c'è cifratura a riposo né antivirus.
LIMITI DI SICUREZZA DEL FILESYSTEM (dichiarati, non nascosti):
- TOCTOU: la radice è verificata con lstat PRIMA di ogni operazione; chi potesse sostituirla ESATTAMENTE tra il controllo e
  l'uso non è fermato (servirebbero operazioni relative a un descrittore di cartella). Per chi può farlo servono già i
  permessi sull'account che esegue il server, quindi per questo MVP il rischio è accettato e documentato (ADR 0007);
- si controlla la radice, non tutti i componenti padre (su macOS /tmp e /var sono collegamenti legittimi);
- WINDOWS (NON VERIFICATO su una macchina reale): O_NOFOLLOW non esiste, quindi il file singolo non ha la protezione dai
  collegamenti simbolici; i bit 0700/0600 non hanno significato e NON si finge di controllarli (le ACL non sono lette);
  si rifiutano la radice con reparse point e si apre sempre in modalità binaria (O_BINARY). La differenza resta confinata qui.
"""
import errno
import logging
import os
import re
import stat
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

from app.modules.applications.ports import FileTooLarge, StorageUnavailable, StoredFile, StoredFileNotFound

logger = logging.getLogger(__name__)

CHUNK_SIZE = 64 * 1024
_KEY = re.compile(r"[0-9a-f]{32}")
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)       # su Windows non esiste: vale 0 (limite dichiarato sopra)
_BINARY = getattr(os, "O_BINARY", 0)           # solo Windows: senza questo flag os.open traduce i fine riga e corrompe i PDF
_POSIX = hasattr(os, "geteuid")                # solo dove i permessi 0700/0600 e il proprietario hanno un significato
_MAX_KEY_ATTEMPTS = 5          # un uuid4 non collide mai in pratica: i tentativi servono solo a non sovrascrivere MAI


def _root_problem(info, *, posix: bool, euid: int | None) -> str | None:
    """Politica sulla cartella radice (D1). `info` è il risultato di lstat. Restituisce il MOTIVO del rifiuto o None.
    Funzione pura: si prova anche la semantica di Windows senza avere Windows."""
    if stat.S_ISLNK(info.st_mode):
        return "è un collegamento simbolico"
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return "è un reparse point (collegamento o junction)"
    if not stat.S_ISDIR(info.st_mode):
        return "non è una cartella"
    if posix:
        if info.st_uid != euid:
            return "appartiene a un altro utente"
        mode = stat.S_IMODE(info.st_mode)
        if mode & 0o077 or mode & 0o700 != 0o700:
            return f"ha permessi {mode:04o} invece di 0700 (accesso a gruppo o altri, o proprietario senza rwx)"
    return None


class LocalFileStorage:
    def __init__(self, root: str | Path):
        # percorso assoluto e senza '..': da qui in poi tutti i file stanno direttamente dentro questa cartella
        self.root = Path(os.path.abspath(os.path.expanduser(str(root))))

    # ---------- porta ----------
    def save(self, content: BinaryIO, max_bytes: int) -> StoredFile:
        self._ensure_root()
        for _ in range(_MAX_KEY_ATTEMPTS):
            key = uuid4().hex
            try:
                fd = os.open(self.root / key, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | _BINARY, 0o600)
            except FileExistsError:
                continue                                  # chiave già usata: se ne genera un'altra, il file esistente è intatto
            except OSError as error:
                raise self._unavailable("creazione del file", error) from None
            return self._write(fd, key, content, max_bytes)
        raise StorageUnavailable("nessuna chiave libera")  # praticamente impossibile

    def open(self, key: str) -> BinaryIO:
        path = self._path_of(key)
        if self._inspect_root() is None:
            raise StoredFileNotFound(key)                 # cartella mai creata: nessun file
        try:
            fd = os.open(path, os.O_RDONLY | _NOFOLLOW | _BINARY)
        except FileNotFoundError:
            raise StoredFileNotFound(key) from None
        except OSError as error:
            if error.errno in (errno.ELOOP, errno.EISDIR, errno.ENOTDIR):   # collegamento simbolico o non-file: non si legge
                raise StoredFileNotFound(key) from None
            raise self._unavailable("apertura del file", error) from None
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise StoredFileNotFound(key)
            return os.fdopen(fd, "rb")
        except BaseException:
            os.close(fd)
            raise

    def delete(self, key: str) -> None:
        try:
            path = self._path_of(key)
        except StoredFileNotFound:
            return                                        # chiave malformata = nessun file: idempotente
        if self._inspect_root() is None:
            return                                        # cartella mai creata: niente da cancellare
        try:
            os.unlink(path)                               # unlink toglie il nome, non segue i collegamenti simbolici
        except FileNotFoundError:
            return
        except OSError as error:
            raise self._unavailable("cancellazione del file", error) from None

    # ---------- interni ----------
    def _path_of(self, key: str) -> Path:
        if not isinstance(key, str) or _KEY.fullmatch(key) is None:
            raise StoredFileNotFound("chiave non valida")
        return self.root / key

    def _inspect_root(self) -> os.stat_result | None:
        """Controlla la radice SENZA seguirla (lstat). None se non esiste; StorageUnavailable se non è sicura (fail-closed)."""
        try:
            info = os.lstat(self.root)
        except FileNotFoundError:
            return None
        except OSError as error:
            raise self._unavailable("controllo della cartella dei curriculum", error) from None
        problem = _root_problem(info, posix=_POSIX, euid=os.geteuid() if _POSIX else None)
        if problem is not None:
            # il dettaglio (con il percorso) è per l'amministratore; chi chiama riceve un errore senza percorsi
            logger.error(
                "Cartella dei curriculum NON sicura, rifiutata: %s %s. EMA non modifica i permessi di cartelle esistenti: "
                "correggi a mano (es. chmod 700 '%s', o un percorso che non sia un collegamento) oppure scegli un altro UPLOAD_DIR.",
                self.root, problem, self.root,
            )
            raise StorageUnavailable("cartella dei curriculum non sicura")
        return info

    def _ensure_root(self) -> None:
        if self._inspect_root() is None:
            try:
                self.root.mkdir(parents=True, exist_ok=True, mode=0o700)   # la crea privata solo se NON esiste
            except OSError as error:
                raise self._unavailable("cartella dei curriculum", error) from None
            if self._inspect_root() is None:                               # ricontrollo: creata davvero e sicura
                raise self._unavailable("cartella dei curriculum", OSError("non creata"))

    def _write(self, fd: int, key: str, content: BinaryIO, max_bytes: int) -> StoredFile:
        path, total, done = self.root / key, 0, False
        try:
            with os.fdopen(fd, "wb") as out:
                while chunk := content.read(CHUNK_SIZE):
                    total += len(chunk)
                    if total > max_bytes:
                        raise FileTooLarge(max_bytes)
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())                    # i byte sono sul disco PRIMA che il database dica "candidatura salvata"
            done = True
            return StoredFile(key=key, size=total)
        except OSError as error:
            raise self._unavailable("scrittura del file", error) from None
        finally:
            if not done:                                  # errore o limite superato: nessun file parziale
                try:
                    os.unlink(path)
                except OSError:
                    logger.error("Impossibile rimuovere il file parziale %s", key)

    @staticmethod
    def _unavailable(action: str, error: OSError) -> StorageUnavailable:
        """Il dettaglio (anche il percorso) va nel log del server; chi chiama riceve un errore senza percorsi."""
        logger.error("Archivio curricula non disponibile durante: %s (%s)", action, error)
        return StorageUnavailable(action)
