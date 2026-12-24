"""Politica di paginazione (limit/offset) condivisa dagli elenchi di tutti i moduli.

Valori: `limit` da 1 a 100 (default 50); `offset` da 0 a 10_000. Il tetto dell'offset (cento pagine piene) evita valori
patologici, per esempio un intero oltre i 64 bit che il driver SQL non sa gestire: fuori politica la risposta è 422, mai 500.

ATTENZIONE: il tetto NON è un rate limiting. Chi vuole può comunque chiedere molte pagine valide: la protezione dagli
abusi è prevista in Fase F. Non si usa la paginazione "a cursore": per la dimensione di EMA sarebbe sproporzionata.

Sta in `core` perché è una regola trasversale (Jobs e Applications devono comportarsi allo stesso modo) e non dipende
da nessun modulo.
"""
from fastapi import Query

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 100
MAX_OFFSET = 10_000


def limit_query():
    return Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE)


def offset_query():
    return Query(0, ge=0, le=MAX_OFFSET)
