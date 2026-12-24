"""Test di CONTRATTO di FileStorage: gli stessi scenari sul finto (tests/fakes.py) e sull'adapter su cartella locale.

Che cosa prova: salvare e rileggere un file; chiavi sempre nuove e mai sovrascritture; limite di dimensione inclusivo e
nessun file residuo quando lo si supera; lettura a blocchi (mai tutto in memoria); chiavi malformate rifiutate; cancellazione
idempotente; nessun file parziale se la sorgente si interrompe. Il finto deve comportarsi come l'archivio vero, altrimenti i
test del Service (che usano il finto) non sarebbero affidabili. Le prove di sicurezza specifiche della cartella locale
(permessi, collegamenti simbolici, percorsi) stanno in test_local_file_storage.py.
Livello: C (contratto). Scenari: R6 (FSC-01..11). Come eseguirlo:  pytest tests/test_file_storage_contract.py -v
"""
import io
import re

import pytest

from app.modules.applications.file_storage import LocalFileStorage
from app.modules.applications.ports import FileTooLarge, StoredFile, StoredFileNotFound
from tests.fakes import FakeFileStorage

MAX = 1000


class Env:
    def __init__(self, storage, count):
        self.storage, self.count = storage, count


@pytest.fixture(params=["fake", "local"])
def env(request, tmp_path):
    if request.param == "fake":
        fake = FakeFileStorage()
        yield Env(fake, lambda: len(fake.files))
    else:
        root = tmp_path / "uploads"
        yield Env(LocalFileStorage(root), lambda: len(list(root.iterdir())) if root.exists() else 0)


def test_saved_content_can_be_read_back_unchanged(env):
    """FSC-01. Input: save di alcuni byte, poi open. Atteso: StoredFile con chiave e dimensione esatta; i byte letti sono uguali."""
    stored = env.storage.save(io.BytesIO(b"%PDF-1.4 contenuto"), MAX)
    assert isinstance(stored, StoredFile) and stored.size == len(b"%PDF-1.4 contenuto")
    with env.storage.open(stored.key) as f:
        assert f.read() == b"%PDF-1.4 contenuto"


def test_every_save_gets_a_new_opaque_key_and_never_overwrites(env):
    """FSC-02. Input: due save dello STESSO contenuto e di contenuti diversi. Atteso: chiavi diverse, alfanumeriche (nessun
    separatore di percorso, nessun punto); il primo file resta intatto dopo il secondo."""
    a = env.storage.save(io.BytesIO(b"primo"), MAX)
    b = env.storage.save(io.BytesIO(b"primo"), MAX)
    c = env.storage.save(io.BytesIO(b"secondo"), MAX)
    assert len({a.key, b.key, c.key}) == 3
    assert all(re.fullmatch(r"[0-9a-f]{32}", k) for k in (a.key, b.key, c.key))
    with env.storage.open(a.key) as f:
        assert f.read() == b"primo"
    assert env.count() == 3


def test_the_size_limit_is_inclusive(env):
    """FSC-03. Input: contenuto di esattamente MAX byte (ok) e di MAX+1 (FileTooLarge)."""
    assert env.storage.save(io.BytesIO(b"x" * MAX), MAX).size == MAX
    with pytest.raises(FileTooLarge):
        env.storage.save(io.BytesIO(b"x" * (MAX + 1)), MAX)


def test_a_rejected_oversized_file_leaves_nothing_behind(env):
    """FSC-04. Input: un save rifiutato per dimensione, dopo uno riuscito. Atteso: nell'archivio c'è solo il file riuscito."""
    env.storage.save(io.BytesIO(b"ok"), MAX)
    with pytest.raises(FileTooLarge):
        env.storage.save(io.BytesIO(b"x" * (MAX * 5)), MAX)
    assert env.count() == 1


class Recording(io.RawIOBase):
    """Sorgente che ricorda quanti byte vengono chiesti a ogni read: serve a provare la lettura a blocchi."""

    def __init__(self, size):
        self.left, self.requests = size, []

    def readable(self):
        return True

    def read(self, n=-1):
        self.requests.append(n)
        n = self.left if n is None or n < 0 else min(n, self.left)
        self.left -= n
        return b"x" * n


def test_content_is_read_in_bounded_chunks_never_all_at_once(env):
    """FSC-05. Input: 900 KB (sotto il limite) letti da una sorgente che registra le richieste. Atteso: ogni read chiede un
    numero POSITIVO e LIMITATO di byte (mai -1, None o la dimensione intera): il file non viene mai caricato tutto in memoria."""
    source = Recording(900_000)
    assert env.storage.save(source, 2_000_000).size == 900_000
    assert source.requests and all(isinstance(n, int) and 0 < n <= 1_048_576 for n in source.requests)
    assert len(source.requests) > 1


def test_an_oversized_file_is_stopped_early_without_reading_everything(env):
    """FSC-06. Input: una sorgente da 50 MB con limite di 1000 byte. Atteso: FileTooLarge e la sorgente NON è stata letta
    per intero (ci si ferma appena si supera il limite)."""
    source = Recording(50_000_000)
    with pytest.raises(FileTooLarge):
        env.storage.save(source, MAX)
    assert source.left > 40_000_000


def test_a_source_that_breaks_midway_leaves_no_partial_file(env):
    """FSC-07. Input: sorgente che solleva un errore dopo il primo blocco. Atteso: l'errore si propaga e nell'archivio non resta nulla."""
    class Breaking(io.RawIOBase):
        calls = 0

        def readable(self):
            return True

        def read(self, n=-1):
            Breaking.calls += 1
            if Breaking.calls == 1:
                return b"x" * 100
            raise RuntimeError("sorgente interrotta")

    with pytest.raises(RuntimeError):
        env.storage.save(Breaking(), MAX)
    assert env.count() == 0


@pytest.mark.parametrize("key", ["", "..", "../x", "a/b", "/etc/passwd", "x" * 1000, "a\0b", "A" * 32, "g" * 32, "0" * 31, "0" * 33, " " + "0" * 31])
def test_malformed_keys_are_never_found(env, key):
    """FSC-08. Input: chiavi vuote, con '..', con separatori, assolute, troppo lunghe, con byte nullo, con lettere maiuscole o
    non esadecimali, di lunghezza sbagliata. Atteso: StoredFileNotFound (mai un'eccezione diversa, mai un file letto)."""
    with pytest.raises(StoredFileNotFound):
        env.storage.open(key)


def test_unknown_key_is_not_found_and_delete_is_idempotent(env):
    """FSC-09. Input: open e delete di una chiave ben formata ma mai salvata. Atteso: open -> StoredFileNotFound; delete -> nessun errore."""
    unknown = "0" * 32
    with pytest.raises(StoredFileNotFound):
        env.storage.open(unknown)
    env.storage.delete(unknown)


def test_delete_removes_only_that_file(env):
    """FSC-10. Input: due file salvati, uno cancellato (due volte). Atteso: il cancellato non si apre più, l'altro sì."""
    a, b = env.storage.save(io.BytesIO(b"a"), MAX), env.storage.save(io.BytesIO(b"b"), MAX)
    env.storage.delete(a.key)
    env.storage.delete(a.key)
    with pytest.raises(StoredFileNotFound):
        env.storage.open(a.key)
    with env.storage.open(b.key) as f:
        assert f.read() == b"b"
    assert env.count() == 1


def test_empty_content_is_accepted_by_the_port(env):
    """FSC-11. Input: contenuto vuoto. Atteso: salvato con dimensione 0 (è il DOMINIO a vietare un curriculum vuoto, non l'archivio)."""
    assert env.storage.save(io.BytesIO(b""), MAX).size == 0
