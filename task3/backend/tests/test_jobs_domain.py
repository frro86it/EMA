"""Test del DOMINIO di Jobs (app/modules/jobs/domain.py): l'entità `Job` e le sue regole.

Che cosa prova: un annuncio ha sempre titolo e descrizione non vuoti e non oltre i limiti, appartiene a un'azienda,
ha un id generato dal dominio e un istante deciso da chi lo crea (il dominio non legge l'orologio).
Nessun database, nessun HTTP: sono classi Python normali.
Livello: D (dominio). Scenari: R4 (JOB-D01..08). Come eseguirlo:  pytest tests/test_jobs_domain.py -v
"""
from datetime import datetime, timezone

import pytest

from app.modules.jobs.domain import (
    DESCRIPTION_MAX_LENGTH, TITLE_MAX_LENGTH, InvalidJob, Job,
)

NOW = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)


def make(**overrides):
    values = dict(company_id="c-1", title="Sviluppatore Python", description="Backend con FastAPI", created_at=NOW)
    values.update(overrides)
    return Job.create(**values)


def test_create_builds_a_job_owned_by_the_company():
    """JOB-D01. Input: dati validi. Atteso: un Job con id UUID generato dal dominio, company_id, titolo, descrizione e
    istante ESATTAMENTE quelli ricevuti (il dominio non chiama datetime.now())."""
    job = make()
    assert (job.company_id, job.title, job.description, job.created_at) == (
        "c-1", "Sviluppatore Python", "Backend con FastAPI", NOW)
    assert len(job.id) == 36 and job.id.count("-") == 4


def test_each_job_gets_a_different_id():
    """JOB-D02. Input: due annunci con gli stessi dati. Atteso: id diversi."""
    assert make().id != make().id


def test_title_and_description_are_trimmed_but_inner_text_is_kept():
    """JOB-D03. Input: spazi e a-capo ai bordi, a-capo dentro la descrizione. Atteso: bordi tolti; il testo interno
    (anche su più righe) resta intatto."""
    job = make(title="  Cuoco  ", description="\n Riga 1\n\nRiga 2 \n")
    assert job.title == "Cuoco"
    assert job.description == "Riga 1\n\nRiga 2"


@pytest.mark.parametrize("title", ["", "   ", "\n\t "])
def test_blank_title_is_rejected(title):
    """JOB-D04. Input: titolo vuoto o fatto solo di spazi/a-capo. Atteso: InvalidJob."""
    with pytest.raises(InvalidJob):
        make(title=title)


@pytest.mark.parametrize("description", ["", "   ", "\n\n"])
def test_blank_description_is_rejected(description):
    """JOB-D05. Input: descrizione vuota o solo spazi. Atteso: InvalidJob."""
    with pytest.raises(InvalidJob):
        make(description=description)


def test_length_limits_are_inclusive():
    """JOB-D06. Input: titolo e descrizione lunghi esattamente il massimo, poi uno in più. Atteso: il massimo passa,
    il massimo + 1 è InvalidJob (limiti inclusivi, contati dopo aver tolto gli spazi ai bordi)."""
    assert make(title="t" * TITLE_MAX_LENGTH, description="d" * DESCRIPTION_MAX_LENGTH)
    with pytest.raises(InvalidJob):
        make(title="t" * (TITLE_MAX_LENGTH + 1))
    with pytest.raises(InvalidJob):
        make(description="d" * (DESCRIPTION_MAX_LENGTH + 1))
    assert make(title="  " + "t" * TITLE_MAX_LENGTH + "  ")     # gli spazi non contano nel limite


def test_a_job_must_belong_to_a_company():
    """JOB-D07. Input: company_id vuoto. Atteso: InvalidJob (un annuncio senza azienda non esiste)."""
    with pytest.raises(InvalidJob):
        make(company_id="")


def test_invalid_job_is_a_value_error_with_a_readable_message():
    """JOB-D08. Atteso: InvalidJob è un ValueError e porta un messaggio comprensibile (il router lo userebbe per un 422)."""
    with pytest.raises(ValueError, match="titolo"):
        make(title=" ")
