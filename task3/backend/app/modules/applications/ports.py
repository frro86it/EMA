"""Porte (interfacce) del modulo applications verso l'esterno: l'archivio dei curriculum.

`FileStorage` nasconde DOVE e COME sono custoditi i file. Oggi c'è un adapter su cartella locale
(file_storage.py); un domani potrebbe essercene uno su un servizio di archiviazione in cloud senza toccare il Service.
La porta non conosce HTTP, né UploadFile, né percorsi: parla di flussi di byte e di CHIAVI opache generate dal server.

ATTENZIONE: salvare un file NON partecipa alla transazione SQL. Un rollback non cancella un file: se serve
annullare, lo fa il Service con `delete` (compensazione). Vedi ADR 0007.
"""
from dataclasses import dataclass
from typing import BinaryIO, Protocol


class FileTooLarge(Exception):
    """Il contenuto supera il limite richiesto. Nessun file resta nell'archivio."""


class StoredFileNotFound(Exception):
    """La chiave non corrisponde a nessun file (mai salvato, cancellato, oppure chiave non valida)."""


class StorageUnavailable(Exception):
    """L'archivio non è utilizzabile (disco pieno, permessi, cartella assente...). Non rivela percorsi: il dettaglio è nel log."""


@dataclass(frozen=True)
class StoredFile:
    key: str     # identificativo opaco generato dal server
    size: int    # byte effettivamente salvati


class FileStorage(Protocol):
    def save(self, content: BinaryIO, max_bytes: int) -> StoredFile:
        """Legge `content` dall'inizio a BLOCCHI e lo salva con una chiave NUOVA generata qui (mai dal client).
        Non sovrascrive mai un file esistente. Se i byte superano `max_bytes`: FileTooLarge. In caso di qualsiasi errore
        non lascia file parziali. Un contenuto vuoto è ammesso dalla porta (lo vieta il dominio)."""
        ...

    def open(self, key: str) -> BinaryIO:
        """Apre in lettura il file. StoredFileNotFound se non c'è o se la chiave non ha la forma di una chiave valida.
        Chi chiama deve chiudere il file."""
        ...

    def delete(self, key: str) -> None:
        """Cancella il file. È IDEMPOTENTE: una chiave assente non è un errore. StorageUnavailable se l'archivio non risponde."""
        ...
