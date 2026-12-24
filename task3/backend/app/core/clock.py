"""Orologio condiviso: la porta `Clock` e l'adapter di sistema.

`Clock` è l'unica capacità condivisa da tutti i moduli (per questo sta in core). Chi ha bisogno
dell'ora la riceve dal costruttore e non chiama mai `datetime.now()`: così i test la controllano.
"""
from datetime import datetime, timezone
from typing import Protocol


def utcnow() -> datetime:
    """Data/ora attuale in UTC, con fuso (SQLModel lo richiede)."""
    return datetime.now(timezone.utc)


class Clock(Protocol):
    def now(self) -> datetime:
        """Istante attuale, in UTC e con fuso."""
        ...


class SystemClock:
    """Adapter di produzione: l'ora vera."""

    def now(self) -> datetime:
        return utcnow()
