"""Test della CONFIGURAZIONE (app/core/config.py): cosa succede se mancano i segreti.

Scenari coperti: R2-14 (il server non deve partire senza un JWT_SECRET valido quando AUTH_MODE=local) e
CFG-01..08 (AUTH_MODE esplicito: `local` o `oidc`, nessun valore di riserva, nessun fallback verso il
provider locale, `oidc` senza adapter impedisce l'avvio, il segreto locale serve solo in `local`).
Come eseguirlo:  pytest tests/test_config.py -v
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.composition import AuthModeNotAvailable, ensure_auth_mode_supported
from app.core.config import Settings

LONG_SECRET = "x" * 40
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def local_mode(monkeypatch):
    """I test storici di questo file riguardano la modalità locale: AUTH_MODE=local di default per loro.
    I test nuovi lo cambiano o lo tolgono apposta."""
    monkeypatch.setenv("AUTH_MODE", "local")


def test_server_does_not_start_without_a_jwt_secret(monkeypatch):
    """R2-14. Contesto: nessun JWT_SECRET nell'ambiente. Input: si creano le impostazioni.
    Atteso: errore di validazione, quindi il server non si avvia con un segreto pubblico."""
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("secret", ["", "corto", "x" * 31])
def test_a_too_short_secret_is_rejected(monkeypatch, secret):
    """R2-14. Input: segreti di 0, 5 e 31 caratteri. Atteso: rifiutati (servono almeno 32,
    la lunghezza minima consigliata per una chiave HS256)."""
    monkeypatch.setenv("JWT_SECRET", secret)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_a_secret_of_32_characters_is_accepted(monkeypatch):
    """R2-14. Input: segreto di esattamente 32 caratteri. Atteso: accettato (limite incluso)."""
    monkeypatch.setenv("JWT_SECRET", "y" * 32)
    assert Settings(_env_file=None).jwt_secret == "y" * 32


def test_default_lifetimes_are_one_hour_and_seven_days(monkeypatch):
    """Durata dei token. Contesto: solo il segreto è impostato. Atteso: access 3600 s (1 ora),
    refresh 604800 s (7 giorni), algoritmo HS256."""
    monkeypatch.setenv("JWT_SECRET", LONG_SECRET)
    monkeypatch.delenv("ACCESS_TTL_SECONDS", raising=False)
    monkeypatch.delenv("REFRESH_TTL_SECONDS", raising=False)
    s = Settings(_env_file=None)
    assert (s.access_ttl_seconds, s.refresh_ttl_seconds) == (3600, 604800)
    assert s.jwt_algorithm == "HS256"


def test_lifetimes_can_be_overridden_from_the_environment(monkeypatch):
    """Comodo per provare il refresh: ACCESS_TTL_SECONDS=30 nell'ambiente deve valere 30."""
    monkeypatch.setenv("JWT_SECRET", LONG_SECRET)
    monkeypatch.setenv("ACCESS_TTL_SECONDS", "30")
    assert Settings(_env_file=None).access_ttl_seconds == 30


# ---------------------------------------------------------------- AUTH_MODE (S1)
def test_auth_mode_has_no_default(monkeypatch):
    """CFG-01. Contesto: AUTH_MODE non impostato (ma il segreto sì). Atteso: errore di validazione.
    La modalità è esplicita: se dimenticata in produzione il server non parte, invece di scegliere
    in silenzio l'autenticazione locale (sarebbe un fallback non voluto)."""
    monkeypatch.delenv("AUTH_MODE", raising=False)
    monkeypatch.setenv("JWT_SECRET", LONG_SECRET)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("value", ["", "LOCAL", "Local", "azure", "entra", "none", "test"])
def test_unknown_auth_mode_is_rejected(monkeypatch, value):
    """CFG-02. Input: valori diversi da `local`/`oidc` (anche per maiuscole e il nome 'test').
    Atteso: rifiutati. Non esiste una modalità 'test' in produzione: i test iniettano i finti."""
    monkeypatch.setenv("AUTH_MODE", value)
    monkeypatch.setenv("JWT_SECRET", LONG_SECRET)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_local_mode_requires_the_secret(monkeypatch):
    """CFG-03. Contesto: AUTH_MODE=local senza JWT_SECRET. Atteso: errore (i token locali si firmano con quello)."""
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_oidc_mode_does_not_require_the_local_secret(monkeypatch):
    """CFG-04. Contesto: AUTH_MODE=oidc senza JWT_SECRET. Atteso: le impostazioni sono valide e il segreto
    locale è assente. Con un provider esterno un segreto locale non serve e non deve esserci."""
    monkeypatch.setenv("AUTH_MODE", "oidc")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    s = Settings(_env_file=None)
    assert s.auth_mode == "oidc"
    assert s.jwt_secret is None


def test_a_too_short_secret_is_rejected_even_if_the_mode_is_oidc(monkeypatch):
    """CFG-05. Input: oidc + segreto di 5 caratteri. Atteso: rifiutato. Un segreto, se presente, deve essere
    valido: non si accetta un valore debole 'perché tanto non si usa'."""
    monkeypatch.setenv("AUTH_MODE", "oidc")
    monkeypatch.setenv("JWT_SECRET", "corto")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_local_mode_is_supported_at_startup(monkeypatch):
    """CFG-06. Input: Settings con AUTH_MODE=local. Atteso: nessun errore all'avvio."""
    monkeypatch.setenv("JWT_SECRET", LONG_SECRET)
    ensure_auth_mode_supported(Settings(_env_file=None))


def test_oidc_without_an_adapter_stops_the_startup(monkeypatch):
    """CFG-07. Input: Settings con AUTH_MODE=oidc (adapter OIDC non ancora esistente). Atteso: errore chiaro
    all'avvio. Non si passa MAI al provider locale: meglio un server spento che uno che accetta token
    locali al posto di quelli del provider scelto."""
    monkeypatch.setenv("AUTH_MODE", "oidc")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(AuthModeNotAvailable, match="oidc"):
        ensure_auth_mode_supported(Settings(_env_file=None))


def _start_app(**env: str) -> subprocess.CompletedProcess:
    base = {k: v for k, v in os.environ.items() if k not in {"AUTH_MODE", "JWT_SECRET"}}
    return subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, '.'); import app.main"],
                          cwd=ROOT, env={**base, **env}, capture_output=True, text=True, timeout=60)


def test_the_real_app_does_not_start_with_oidc_even_with_a_local_secret():
    """CFG-08. Prova a processo vero: AUTH_MODE=oidc + JWT_SECRET valido (tentazione di usare il locale).
    Atteso: l'import dell'app fallisce con un messaggio su oidc; con AUTH_MODE=local parte.
    Dimostra il 'nessun fallback' sul percorso reale (main.py), non solo sulla funzione."""
    bad = _start_app(AUTH_MODE="oidc", JWT_SECRET=LONG_SECRET)
    assert bad.returncode != 0
    assert "oidc" in bad.stderr
    ok = _start_app(AUTH_MODE="local", JWT_SECRET=LONG_SECRET)
    assert ok.returncode == 0, ok.stderr


def test_env_example_leaves_the_secret_empty_so_copying_it_cannot_start_a_server(monkeypatch):
    """CFG-09. Contesto: chi copia `.env.example` in `.env` senza cambiarlo. Input: le impostazioni lette dal
    file `.env.example` vero. Atteso: errore di validazione (il server NON parte). Prima l'esempio conteneva un
    segreto di 48 caratteri, accettato dal server e noto a chiunque legga il repository pubblico: bastava
    copiare il file per avviare un server con token falsificabili."""
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=ROOT / ".env.example")


def test_env_example_has_no_value_for_the_secret():
    """CFG-10. Input: il testo di `.env.example`. Atteso: la riga JWT_SECRET esiste ed è vuota (nessun segreto,
    nemmeno d'esempio, in un file destinato a un repository pubblico), e AUTH_MODE=local è indicato."""
    lines = (ROOT / ".env.example").read_text().splitlines()
    secret_lines = [l for l in lines if l.startswith("JWT_SECRET=")]
    assert secret_lines == ["JWT_SECRET="]
    assert "AUTH_MODE=local" in lines


# ---------------------------------------------------------------- limiti dei curriculum (Fase D)
def _settings(monkeypatch, **env):
    monkeypatch.setenv("JWT_SECRET", LONG_SECRET)
    for key in ("UPLOAD_DIR", "MAX_CV_BYTES", "MAX_REQUEST_BYTES"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, str(value))
    return Settings(_env_file=None)


def test_upload_defaults_are_documented_and_proportionate(monkeypatch):
    """CFG-09. Nessuna variabile impostata. Atteso: cartella ./uploads, curriculum fino a 2 MiB, richiesta intera fino a 2,5 MiB
    (il margine in più serve ai campi di testo e ai separatori del multipart)."""
    s = _settings(monkeypatch)
    assert (s.upload_dir, s.max_cv_bytes, s.max_request_bytes) == ("./uploads", 2 * 1024 * 1024, 2_621_440)
    assert s.max_request_bytes > s.max_cv_bytes


def test_upload_limits_can_be_configured(monkeypatch):
    """CFG-10. Input: UPLOAD_DIR, MAX_CV_BYTES e MAX_REQUEST_BYTES impostati. Atteso: letti dall'ambiente."""
    s = _settings(monkeypatch, UPLOAD_DIR="/tmp/cv", MAX_CV_BYTES=1000, MAX_REQUEST_BYTES=5000)
    assert (s.upload_dir, s.max_cv_bytes, s.max_request_bytes) == ("/tmp/cv", 1000, 5000)


@pytest.mark.parametrize("env", [{"MAX_CV_BYTES": 0}, {"MAX_CV_BYTES": -5}, {"MAX_REQUEST_BYTES": 0},
                                   {"MAX_CV_BYTES": 5000, "MAX_REQUEST_BYTES": 5000},
                                   {"MAX_CV_BYTES": 6000, "MAX_REQUEST_BYTES": 5000}, {"UPLOAD_DIR": ""}])
def test_nonsensical_upload_limits_stop_the_server_from_starting(monkeypatch, env):
    """CFG-11. Input: limiti zero o negativi, limite della richiesta NON maggiore di quello del curriculum, cartella vuota.
    Atteso: errore di validazione all'avvio (un limite della richiesta più piccolo del file renderebbe ogni invio impossibile)."""
    with pytest.raises(ValidationError):
        _settings(monkeypatch, **env)
