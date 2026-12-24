"""Mutation check D1 (revisione): la cartella radice dei curriculum deve essere verificata e rifiutata se non sicura."""
from runner import run_group

F = "app/modules/applications/file_storage.py"
TESTS = ["tests/test_local_file_storage.py", "tests/test_file_storage_contract.py"]
M = [
 ("D1: la radice che è un collegamento simbolico non viene rifiutata", F,
  '    if stat.S_ISLNK(info.st_mode):\n        return "è un collegamento simbolico"\n', ""),
 ("D1: i permessi larghi di una cartella preesistente non vengono controllati", F,
  "        if mode & 0o077 or mode & 0o700 != 0o700:", "        if False:"),
 ("D1: il proprietario della cartella non viene controllato", F,
  "        if info.st_uid != euid:", "        if False:"),
 ("D1: la politica POSIX viene applicata anche dove non ha significato (Windows)", F,
  "    if posix:\n        if info.st_uid", "    if True:\n        if info.st_uid"),
 ("D1: un reparse point (junction) non viene rifiutato", F,
  '    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:\n        return "è un reparse point (collegamento o junction)"\n', ""),
 ("D1: open non verifica la radice (la segue)", F,
  "        if self._inspect_root() is None:\n            raise StoredFileNotFound(key)", "        if not self.root.exists():\n            raise StoredFileNotFound(key)"),
 ("D1: delete non verifica la radice (la segue)", F,
  "        if self._inspect_root() is None:\n            return ", "        if not self.root.exists():\n            return "),
 ("D1: save non verifica la radice se esiste già (solo mkdir)", F,
  "        if self._inspect_root() is None:\n            try:\n                self.root.mkdir(",
  "        if not self.root.exists():\n            try:\n                self.root.mkdir("),
 ("D1: la cartella viene creata con permessi 0755", F, "mode=0o700)   # la crea privata", "mode=0o755)   # la crea privata"),
 ("D1: la lettura non usa la modalità binaria (O_BINARY)", F,
  "os.open(path, os.O_RDONLY | _NOFOLLOW | _BINARY)", "os.open(path, os.O_RDONLY | _NOFOLLOW)"),
 ("D1: la scrittura non usa la modalità binaria (O_BINARY)", F,
  "os.O_EXCL | _NOFOLLOW | _BINARY, 0o600)", "os.O_EXCL | _NOFOLLOW, 0o600)"),
 ("D1: il file non è più creato con O_EXCL (può sovrascrivere)", F,
  "os.O_CREAT | os.O_EXCL | _NOFOLLOW", "os.O_CREAT | _NOFOLLOW"),
]
if __name__ == "__main__":
    run_group("D1", TESTS, M, out_name="e1")
