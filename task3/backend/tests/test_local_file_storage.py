"""Sicurezza dell'adapter su cartella locale (LocalFileStorage): percorsi, permessi, collegamenti simbolici, errori.

Che cosa prova: il file sta SOLO dentro la cartella dei curriculum con un nome generato dal server; nessuna chiave (anche
se il database fosse manomesso) porta fuori dalla cartella; i collegamenti simbolici non si seguono; un file esistente non
viene mai sovrascritto; con disco o cartella inutilizzabili l'errore non rivela percorsi; i permessi sono riservati al
proprietario. Sono i comportamenti che il test di contratto (uguale per il finto) non può provare perché dipendono dal filesystem.
Livello: I (integrazione con il filesystem, in una cartella temporanea di pytest). Scenari: R6 (LFS-01..12; D1 della revisione: LFS-13..24,
cartella radice sicura e portabilità).
Come eseguirlo:  pytest tests/test_local_file_storage.py -v   (alcune prove sono saltate su Windows: niente permessi POSIX)
"""
import errno
import io
import logging
import os
import stat
import sys
from types import SimpleNamespace

import pytest

import app.modules.applications.file_storage as file_storage_module
from app.modules.applications.file_storage import LocalFileStorage
from app.modules.applications.ports import FileTooLarge, StorageUnavailable, StoredFileNotFound

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="permessi e collegamenti simbolici POSIX")


@pytest.fixture()
def root(tmp_path):
    return tmp_path / "uploads"


@pytest.fixture()
def storage(root):
    return LocalFileStorage(root)


def test_the_file_lives_directly_in_the_folder_under_the_generated_key(storage, root):
    """LFS-01. Input: un save. Atteso: nella cartella c'è UN solo file, il cui nome è esattamente la chiave restituita
    (32 caratteri esadecimali, nessuna estensione né nome del client)."""
    stored = storage.save(io.BytesIO(b"%PDF-1.4"), 100)
    assert [p.name for p in root.iterdir()] == [stored.key]
    assert (root / stored.key).read_bytes() == b"%PDF-1.4"


@posix_only
def test_folder_and_files_are_private_to_the_owner(storage, root):
    """LFS-02. Input: un save che crea la cartella. Atteso: cartella 0700 e file 0600 (nessun accesso per gruppo o altri utenti)."""
    stored = storage.save(io.BytesIO(b"x"), 100)
    assert stat.S_IMODE(root.stat().st_mode) == 0o700
    assert stat.S_IMODE((root / stored.key).stat().st_mode) == 0o600


def test_the_folder_is_created_on_first_use_including_parents(tmp_path):
    """LFS-03. Input: cartella indicata con livelli intermedi che non esistono. Atteso: creata al primo save."""
    deep = tmp_path / "a" / "b" / "uploads"
    LocalFileStorage(deep).save(io.BytesIO(b"x"), 10)
    assert deep.is_dir()


def test_relative_paths_with_dots_are_resolved_once_and_files_stay_inside(tmp_path, monkeypatch):
    """LFS-04. Input: cartella data come percorso relativo con '..'. Atteso: viene trasformata in un percorso assoluto
    senza '..' e i file finiscono lì (non ci si sposta se poi cambia la cartella di lavoro)."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "x").mkdir()
    storage = LocalFileStorage("x/../uploads")
    assert ".." not in storage.root.parts and storage.root == tmp_path / "uploads"
    stored = storage.save(io.BytesIO(b"x"), 10)
    monkeypatch.chdir("/")
    with storage.open(stored.key) as f:
        assert f.read() == b"x"


@pytest.mark.parametrize("key", ["../segreto", "../../etc/passwd", "..%2Fsegreto", "/etc/passwd", "uploads/../segreto",
                                  "." * 32, "segreto"])
def test_no_key_can_reach_a_file_outside_the_folder(storage, root, tmp_path, key):
    """LFS-05. Contesto: fuori dalla cartella esiste un file riservato. Input: chiavi come potrebbero comparire in un
    database MANOMESSO (percorsi relativi, assoluti, '..'). Atteso: open -> StoredFileNotFound, delete -> nessun effetto: il
    file esterno resta intatto."""
    storage.save(io.BytesIO(b"x"), 10)                          # la cartella esiste
    secret = tmp_path / "segreto"
    secret.write_bytes(b"riservato")
    with pytest.raises(StoredFileNotFound):
        storage.open(key)
    storage.delete(key)
    assert secret.read_bytes() == b"riservato"


@posix_only
def test_a_symlink_with_a_valid_key_is_never_followed(storage, root, tmp_path):
    """LFS-06. Contesto: qualcuno mette nella cartella un collegamento simbolico con un nome-chiave valido che punta a un file
    riservato fuori dalla cartella. Atteso: open -> StoredFileNotFound (non legge il file esterno); delete rimuove solo il
    collegamento, il file esterno resta."""
    storage.save(io.BytesIO(b"x"), 10)
    secret = tmp_path / "segreto"
    secret.write_bytes(b"riservato")
    key = "a" * 32
    (root / key).symlink_to(secret)
    with pytest.raises(StoredFileNotFound):
        storage.open(key)
    storage.delete(key)
    assert not (root / key).is_symlink() and secret.read_bytes() == b"riservato"


@posix_only
def test_a_folder_with_a_valid_key_name_is_not_a_file(storage, root):
    """LFS-07. Contesto: nella cartella c'è una SOTTOCARTELLA con nome-chiave valido. Atteso: open -> StoredFileNotFound."""
    storage.save(io.BytesIO(b"x"), 10)
    (root / ("b" * 32)).mkdir()
    with pytest.raises(StoredFileNotFound):
        storage.open("b" * 32)


def test_an_existing_file_is_never_overwritten_even_on_a_key_collision(storage, root, monkeypatch):
    """LFS-08. Contesto: il generatore di chiavi restituisce due volte la chiave di un file esistente (collisione simulata).
    Atteso: il file esistente resta intatto, il nuovo contenuto riceve un'altra chiave."""
    taken = "c" * 32
    storage.save(io.BytesIO(b"x"), 10)
    (root / taken).write_bytes(b"originale")
    keys = iter([taken, taken, "d" * 32])
    monkeypatch.setattr(file_storage_module, "uuid4", lambda: type("U", (), {"hex": next(keys)})())
    stored = storage.save(io.BytesIO(b"nuovo"), 10)
    assert stored.key == "d" * 32
    assert (root / taken).read_bytes() == b"originale" and (root / stored.key).read_bytes() == b"nuovo"


def test_when_the_folder_cannot_be_used_the_error_is_generic_and_logged(tmp_path, caplog):
    """LFS-09. Contesto: al posto della cartella dei curriculum esiste un FILE. Atteso: StorageUnavailable il cui messaggio non
    contiene il percorso; il dettaglio è nel log a livello ERROR."""
    blocker = tmp_path / "uploads"
    blocker.write_bytes(b"sono un file")
    with caplog.at_level(logging.ERROR), pytest.raises(StorageUnavailable) as error:
        LocalFileStorage(blocker).save(io.BytesIO(b"x"), 10)
    assert str(tmp_path) not in str(error.value) and str(tmp_path) not in repr(error.value)
    assert any(r.levelno == logging.ERROR for r in caplog.records)


def test_a_write_failure_midway_leaves_no_partial_file(storage, root, monkeypatch):
    """LFS-10. Contesto: durante la scrittura il disco si riempie (ENOSPC). Atteso: StorageUnavailable e nella cartella non
    resta nessun file parziale."""
    real_fdopen = os.fdopen

    class Full:
        def __init__(self, f):
            self.f = f

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.f.close()

        def write(self, data):
            raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(file_storage_module.os, "fdopen", lambda fd, mode: Full(real_fdopen(fd, mode)))
    with pytest.raises(StorageUnavailable):
        storage.save(io.BytesIO(b"x" * 10), 100)
    assert list(root.iterdir()) == []


def test_an_oversized_file_is_removed_and_reported_as_too_large(storage, root):
    """LFS-11. Input: 3 blocchi da 64 KB con limite 100 KB. Atteso: FileTooLarge e cartella vuota (il file creato per
    iniziare la scrittura è stato rimosso)."""
    with pytest.raises(FileTooLarge):
        storage.save(io.BytesIO(b"x" * 200_000), 100_000)
    assert list(root.iterdir()) == []


def test_delete_failure_is_reported_without_paths(storage, root, tmp_path, monkeypatch):
    """LFS-12. Contesto: la cancellazione fallisce per permessi (il file non si può togliere). Atteso: StorageUnavailable,
    senza percorsi nel messaggio. (Il Service la tratta come 'file orfano da segnalare', non come fallimento dell'utente.)"""
    stored = storage.save(io.BytesIO(b"x"), 10)

    def refuse(path):
        raise PermissionError(errno.EACCES, "Permission denied", str(path))

    monkeypatch.setattr(file_storage_module.os, "unlink", refuse)
    with pytest.raises(StorageUnavailable) as error:
        storage.delete(stored.key)
    assert str(tmp_path) not in str(error.value)


# ---------------------------------------------------------------------------------------------------------------------
# D1 (revisione indipendente): la CARTELLA RADICE dei curriculum. O_NOFOLLOW protegge solo l'ultimo componente del percorso
# (il file); qui si prova che la radice stessa sia verificata e che una configurazione non sicura sia RIFIUTATA (fail-closed).
# ---------------------------------------------------------------------------------------------------------------------
def _files_in(path):
    return sorted(p.name for p in path.iterdir())


@posix_only
def test_a_root_that_is_a_symlink_is_refused_and_nothing_is_written_through_it(tmp_path, caplog):
    """LFS-13. Input: UPLOAD_DIR è un collegamento simbolico verso un'altra cartella (anche con permessi 0700).
    Atteso: save rifiutato con StorageUnavailable (messaggio senza percorsi); NESSUN file scritto nella destinazione del
    collegamento; il log (per l'amministratore) dice che è un collegamento simbolico e quale percorso correggere."""
    target = tmp_path / "altrove"
    target.mkdir(mode=0o700)
    link = tmp_path / "uploads"
    link.symlink_to(target)
    with caplog.at_level(logging.ERROR):
        with pytest.raises(StorageUnavailable) as error:
            LocalFileStorage(link).save(io.BytesIO(b"%PDF-1.4"), 100)
    assert str(tmp_path) not in str(error.value)
    assert _files_in(target) == []
    assert "collegamento simbolico" in caplog.text and str(link) in caplog.text


def test_a_root_that_is_a_regular_file_is_refused(tmp_path):
    """LFS-14. Input: il percorso configurato è un file, non una cartella. Atteso: StorageUnavailable, il file resta com'è."""
    not_a_dir = tmp_path / "uploads"
    not_a_dir.write_bytes(b"non toccarmi")
    with pytest.raises(StorageUnavailable):
        LocalFileStorage(not_a_dir).save(io.BytesIO(b"x"), 10)
    assert not_a_dir.read_bytes() == b"non toccarmi"


@posix_only
@pytest.mark.parametrize("mode", [0o755, 0o750, 0o770, 0o707, 0o777])
def test_a_preexisting_root_open_to_group_or_others_is_refused_without_changing_it(tmp_path, caplog, mode):
    """LFS-15. Input: cartella GIÀ ESISTENTE con permessi più larghi di 0700 (il 0700 richiesto in creazione non vale per
    una cartella creata da altri). Atteso: save rifiutato (fail-closed), permessi della cartella NON modificati (EMA non
    tocca cartelle che non ha creato), nessun file scritto, e il log suggerisce chmod 700 con il percorso."""
    existing = tmp_path / "uploads"
    existing.mkdir()
    existing.chmod(mode)
    with caplog.at_level(logging.ERROR):
        with pytest.raises(StorageUnavailable) as error:
            LocalFileStorage(existing).save(io.BytesIO(b"x"), 10)
    assert str(tmp_path) not in str(error.value)
    assert stat.S_IMODE(existing.stat().st_mode) == mode
    assert _files_in(existing) == []
    assert "chmod 700" in caplog.text and str(existing) in caplog.text


@posix_only
def test_a_preexisting_private_root_is_accepted_and_its_content_is_left_alone(tmp_path):
    """LFS-16. Input: cartella già esistente con permessi 0700 e un file preesistente. Atteso: salvataggio normale,
    il file preesistente è intatto, i permessi restano 0700."""
    existing = tmp_path / "uploads"
    existing.mkdir(mode=0o700)
    (existing / "preesistente").write_bytes(b"mio")
    stored = LocalFileStorage(existing).save(io.BytesIO(b"%PDF-1.4"), 100)
    assert (existing / "preesistente").read_bytes() == b"mio"
    assert (existing / stored.key).read_bytes() == b"%PDF-1.4"
    assert stat.S_IMODE(existing.stat().st_mode) == 0o700


@posix_only
def test_a_symlink_in_a_PARENT_component_is_allowed_only_the_root_itself_is_checked(tmp_path):
    """LFS-17. Input: la cartella radice è reale, ma un componente PADRE del percorso è un collegamento simbolico (come
    /tmp o /var su macOS, che puntano a /private/...). Atteso: si lavora normalmente. Limite dichiarato: si verifica la
    radice, non tutti i padri (altrimenti molte macchine legittime non partirebbero)."""
    real = tmp_path / "reale"
    real.mkdir()
    (tmp_path / "scorciatoia").symlink_to(real)
    stored = LocalFileStorage(tmp_path / "scorciatoia" / "uploads").save(io.BytesIO(b"%PDF-1.4"), 100)
    assert (real / "uploads" / stored.key).read_bytes() == b"%PDF-1.4"


@posix_only
def test_reading_and_deleting_also_refuse_a_root_that_became_a_symlink(tmp_path):
    """LFS-18. Input: la radice era sicura, poi viene sostituita da un collegamento a una cartella che contiene un file con
    la stessa chiave. Atteso: open e delete NON toccano il file di destinazione (StorageUnavailable); il file di
    destinazione esiste ancora. (Verifica a ogni operazione; la sostituzione DURANTE l'operazione resta un limite TOCTOU.)"""
    root = tmp_path / "uploads"
    storage = LocalFileStorage(root)
    key = storage.save(io.BytesIO(b"vero"), 100).key
    elsewhere = tmp_path / "altrove"
    elsewhere.mkdir(mode=0o700)
    (elsewhere / key).write_bytes(b"estraneo")
    (root / key).unlink()
    root.rmdir()
    root.symlink_to(elsewhere)
    with pytest.raises(StorageUnavailable):
        storage.open(key)
    with pytest.raises(StorageUnavailable):
        storage.delete(key)
    assert (elsewhere / key).read_bytes() == b"estraneo"


def test_the_root_policy_on_posix_requires_the_owner_and_no_access_for_others():
    """LFS-19. Input: stat simulati (funzione pura, senza toccare il disco) con altro proprietario, permessi larghi o
    proprietario senza rwx. Atteso: ognuno è un problema, con una frase per l'amministratore; 0700 e un utente giusto no."""
    problem = file_storage_module._root_problem
    folder = stat.S_IFDIR
    me = 1000
    assert problem(SimpleNamespace(st_mode=folder | 0o700, st_uid=me), posix=True, euid=me) is None
    assert "altro utente" in problem(SimpleNamespace(st_mode=folder | 0o700, st_uid=0), posix=True, euid=me)
    assert "0700" in problem(SimpleNamespace(st_mode=folder | 0o755, st_uid=me), posix=True, euid=me)
    assert "0700" in problem(SimpleNamespace(st_mode=folder | 0o500, st_uid=me), posix=True, euid=me)
    assert "collegamento simbolico" in problem(SimpleNamespace(st_mode=stat.S_IFLNK | 0o777, st_uid=me), posix=True, euid=me)
    assert "non è una cartella" in problem(SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_uid=me), posix=True, euid=me)


def test_the_root_policy_on_windows_does_not_apply_posix_permissions_but_refuses_reparse_points():
    """LFS-20. Input: stat simulati con la semantica di Windows (nessun uid, permessi 0o777 che non significano nulla).
    Atteso: una cartella normale è accettata (NON si finge sicurezza con i bit POSIX); un reparse point (collegamento o
    junction) è rifiutato. Verificato solo sulla funzione pura: Windows reale NON è stato provato."""
    problem = file_storage_module._root_problem
    plain = SimpleNamespace(st_mode=stat.S_IFDIR | 0o777, st_uid=0, st_file_attributes=0)
    reparse = SimpleNamespace(st_mode=stat.S_IFDIR | 0o777, st_uid=0, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
    assert problem(plain, posix=False, euid=None) is None
    assert "reparse point" in problem(reparse, posix=False, euid=None)


def test_files_are_opened_in_binary_mode_flag_on_every_platform(root, monkeypatch):
    """LFS-21. Su Windows os.open senza O_BINARY traduce i fine riga e corrompe i PDF. Input: si sostituisce la costante
    del modulo con un bit innocuo e si spiano le chiamate a os.open. Atteso: lo stesso bit è passato sia in scrittura
    sia in lettura; e la costante vale davvero os.O_BINARY dove esiste (0 altrove)."""
    marker = os.O_CLOEXEC if hasattr(os, "O_CLOEXEC") else 0o2000000
    assert file_storage_module._BINARY == getattr(os, "O_BINARY", 0)
    monkeypatch.setattr(file_storage_module, "_BINARY", marker)
    seen = []
    real_open = os.open
    monkeypatch.setattr(os, "open", lambda path, flags, *a, **k: (seen.append(flags), real_open(path, flags, *a, **k))[1])
    storage = LocalFileStorage(root)
    key = storage.save(io.BytesIO(b"x"), 10).key
    storage.open(key).close()
    assert len(seen) == 2 and all(flags & marker for flags in seen)


def test_the_exact_bytes_survive_a_round_trip_including_line_endings(storage):
    """LFS-22. Input: un PDF di prova con \r\n, \n, byte NUL e 0x1A (Ctrl-Z). Atteso: lo stesso identico contenuto
    in lettura (nessuna traduzione di fine riga, nessun troncamento)."""
    payload = b"%PDF-1.4\r\n1 0 obj\n\x00\x1a\r\n%%EOF\r\n"
    key = storage.save(io.BytesIO(payload), 1000).key
    with storage.open(key) as handle:
        assert handle.read() == payload


@posix_only
def test_ordinary_save_open_delete_still_work_on_a_preexisting_private_root(tmp_path):
    """LFS-23. Regressione D1: con una cartella preesistente 0700 il ciclo salva -> leggi -> cancella funziona e la
    cancellazione è idempotente."""
    existing = tmp_path / "uploads"
    existing.mkdir(mode=0o700)
    storage = LocalFileStorage(existing)
    key = storage.save(io.BytesIO(b"%PDF-1.4"), 100).key
    with storage.open(key) as handle:
        assert handle.read() == b"%PDF-1.4"
    storage.delete(key)
    storage.delete(key)
    assert _files_in(existing) == []


def test_reading_or_deleting_before_the_root_exists_is_not_an_error_and_creates_nothing(tmp_path):
    """LFS-24. Input: cartella mai creata. Atteso: open dà 'non trovato', delete è idempotente, e nessuna delle due
    crea la cartella (solo save la crea)."""
    missing = tmp_path / "uploads"
    storage = LocalFileStorage(missing)
    with pytest.raises(StoredFileNotFound):
        storage.open("a" * 32)
    storage.delete("a" * 32)
    assert not missing.exists()
