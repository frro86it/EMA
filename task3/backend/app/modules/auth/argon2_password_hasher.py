"""Adapter della porta PasswordHasher: password con Argon2 (libreria pwdlib)."""
from uuid import uuid4

from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError


class Argon2PasswordHasher:
    def __init__(self) -> None:
        self._hasher = PasswordHash.recommended()
        # Hash "finto" per verify_dummy: costa quanto uno vero, ma non corrisponde a nessuna password.
        # Casuale a ogni istanza, quindi non è un segreto scritto nel codice.
        self._dummy_hash = self._hasher.hash(f"finta-{uuid4().hex}")

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, password: str, password_hash: str) -> bool:
        try:
            return self._hasher.verify(password, password_hash)
        except UnknownHashError:
            return False   # hash illeggibile nel database: non è una password corretta, non un errore 500

    def verify_dummy(self, password: str) -> None:
        self._hasher.verify(password, self._dummy_hash)
