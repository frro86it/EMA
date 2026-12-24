"""Test UNITARI di AuthService (app/modules/auth/service.py): la logica di business pura.

Che cosa prova: le regole di registrazione, login, refresh con rotazione, logout. Nessun database e
nessun HTTP: il Service riceve repository finti in memoria (tests/fakes.py) che contano anche
i commit e i rollback.
Livello: S (service; finti anche per hash, token e orologio). Scenari: R1-01..05/10, R2-01..06/11/13/15..18, R3-01..06/10. (R3-09, logout senza header, si prova a livello API.)
Come eseguirlo:  pytest tests/test_auth_service.py -v
"""
from datetime import timedelta

import pytest

from app.modules.auth.domain import AuthError, EmailAlreadyUsed
from app.modules.auth.service import AuthService
from tests.fakes import (
    FakeClock, FakeCompanyRepository, FakePasswordHasher, FakeRefreshTokenRepository,
    FakeTokenProvider, FakeUnitOfWork,
)


class Env:
    """Il Service con tutti i suoi collaboratori finti (repository, hash, token, orologio): nessun database,
    nessuna libreria di sicurezza, nessuna rete. Tutto è ispezionabile dal test."""

    def __init__(self):
        self.clock = FakeClock()
        self.companies = FakeCompanyRepository()
        self.tokens = FakeRefreshTokenRepository()
        self.uow = FakeUnitOfWork()
        self.hasher = FakePasswordHasher()
        self.token_provider = FakeTokenProvider(self.clock)
        self.service = AuthService(self.companies, self.tokens, self.uow,
                                   self.hasher, self.token_provider, self.token_provider, self.clock)

    def active_tokens(self, company_id=None):
        return [t for t in self.tokens.items.values()
                if not t.is_revoked and (company_id is None or t.company_id == company_id)]


@pytest.fixture()
def env():
    return Env()


def registered(env, email="hr@acme.it", name="Acme"):
    """Registra un'azienda e fa il login: restituisce l'esito del login."""
    env.service.register(name, email, "password123")
    return env.service.login(email, "password123")


# ============================ R1 - registrazione ============================
def test_register_hashes_password_and_normalizes_email(env):
    """R1-01/02. Input: nome ' Acme ', email 'HR@Acme.IT', password 'password123'.
    Atteso: nome e email normalizzati; la password è salvata come l'hash prodotto dal PasswordHasher (mai in
    chiaro) e quell'hash la verifica; la data di creazione è quella dell'orologio iniettato; 1 commit.
    (Che l'hash sia proprio Argon2 lo prova test_security.py sull'adapter vero.)"""
    c = env.service.register(" Acme ", "HR@Acme.IT", "password123")
    assert c.email == "hr@acme.it" and c.name == "Acme"
    assert c.password_hash != "password123" and env.hasher.verify("password123", c.password_hash)
    assert c.created_at == env.clock.now()
    assert env.uow.commits == 1


def test_register_does_not_issue_tokens(env):
    """R1-01. Atteso: la registrazione non fa login, quindi nessun refresh token viene salvato."""
    env.service.register("Acme", "hr@acme.it", "password123")
    assert env.tokens.items == {}


def test_register_duplicate_email_does_not_commit(env):
    """R1-03/04. Contesto: azienda già registrata. Input: stessa email, anche con maiuscole diverse.
    Atteso: EmailAlreadyUsed e nessun commit in più (resta solo quello della prima registrazione)."""
    env.service.register("Acme", "hr@acme.it", "password123")
    with pytest.raises(EmailAlreadyUsed):
        env.service.register("Altra", "HR@acme.it", "password123")
    assert env.uow.commits == 1


def test_register_race_condition_rolls_back(env):
    """R1-05. Contesto: il pre-controllo non vede il duplicato (due richieste in contemporanea) ma il
    vincolo UNIQUE sì. Atteso: EmailAlreadyUsed, 1 rollback, nessun commit oltre al primo."""
    env.service.register("Acme", "hr@acme.it", "password123")
    env.companies.find_by_email = lambda email: None
    with pytest.raises(EmailAlreadyUsed):
        env.service.register("Altra", "hr@acme.it", "password123")
    assert env.uow.rollbacks == 1 and env.uow.commits == 1


def test_register_same_password_gives_different_hashes(env):
    """R1-10. Input: due aziende con la stessa password. Atteso: hash diversi (sale diverso)."""
    a = env.service.register("Acme", "a@acme.it", "password123")
    b = env.service.register("Beta", "b@acme.it", "password123")
    assert a.password_hash != b.password_hash


# ================================ R2 - login ================================
def test_login_issues_tokens_and_stores_refresh(env):
    """R2-01. Input: credenziali giuste. Atteso: access e refresh token, expires_in 3600, un solo
    refresh salvato e attivo, e un solo commit per il login."""
    env.service.register("Acme", "hr@acme.it", "password123")
    commits = env.uow.commits
    r = env.service.login("hr@acme.it", "password123")
    assert r.expires_in == 3600 and r.company.email == "hr@acme.it"
    assert len(env.tokens.items) == 1 and len(env.active_tokens()) == 1
    assert env.uow.commits == commits + 1


def test_login_email_is_case_insensitive(env):
    """R2-02. Input: login con 'HR@ACME.IT' dopo la registrazione con 'hr@acme.it'. Atteso: login riuscito."""
    env.service.register("Acme", "hr@acme.it", "password123")
    assert env.service.login("HR@ACME.IT", "password123").company.email == "hr@acme.it"


@pytest.mark.parametrize("email,pwd", [("hr@acme.it", "sbagliata1"), ("nessuno@x.it", "password123")])
def test_login_failure_leaves_no_trace(env, email, pwd):
    """R2-03/04. Input: password sbagliata, oppure email inesistente.
    Atteso: AuthError, nessun refresh token salvato, nessun commit."""
    env.service.register("Acme", "hr@acme.it", "password123")
    commits = env.uow.commits
    with pytest.raises(AuthError):
        env.service.login(email, pwd)
    assert env.uow.commits == commits and env.tokens.items == {}


def test_wrong_password_and_unknown_email_give_the_same_message(env):
    """R2-04. Atteso: il messaggio dell'errore è identico nei due casi: chi prova non capisce
    se è sbagliata l'email o la password."""
    env.service.register("Acme", "hr@acme.it", "password123")
    with pytest.raises(AuthError) as wrong_password:
        env.service.login("hr@acme.it", "sbagliata1")
    with pytest.raises(AuthError) as unknown_email:
        env.service.login("nessuno@x.it", "password123")
    assert str(wrong_password.value) == str(unknown_email.value)


def test_login_with_unknown_email_still_spends_the_verification_time(env):
    """R2-05. Contesto: nessuna azienda con quell'email. Input: login. Atteso: AuthError e verify_dummy chiamata
    una volta, così il tempo di risposta è quello di un'email esistente e non rivela quali email sono registrate.
    Con un'email esistente e password sbagliata verify_dummy NON viene chiamata (la verifica vera basta)."""
    env.service.register("Acme", "hr@acme.it", "password123")
    with pytest.raises(AuthError):
        env.service.login("nessuno@x.it", "password123")
    assert env.hasher.dummy_verifications == 1
    with pytest.raises(AuthError):
        env.service.login("hr@acme.it", "sbagliata1")
    assert env.hasher.dummy_verifications == 1


def test_two_logins_give_two_independent_active_sessions(env):
    """R2-06. Input: due login della stessa azienda (due dispositivi).
    Atteso: due refresh token diversi, entrambi attivi."""
    first = registered(env)
    second = env.service.login("hr@acme.it", "password123")
    assert first.refresh_token != second.refresh_token
    assert len(env.active_tokens()) == 2


def test_get_company(env):
    """R2-13. Input: id di un'azienda esistente e di una inesistente.
    Atteso: l'azienda nel primo caso, None nel secondo (la guardia dei token lo trasforma in 401)."""
    r = registered(env)
    assert env.service.get_company(r.company.id).email == "hr@acme.it"
    assert env.service.get_company("inesistente") is None


# ========================= R2 - refresh con rotazione =========================
def test_refresh_rotates_with_a_single_commit(env):
    """R2-15. Input: refresh con un token valido. Atteso: nuovo refresh token diverso; il vecchio
    revocato e il nuovo attivo; UN SOLO commit (revoca ed emissione sono atomiche)."""
    first = registered(env)
    commits = env.uow.commits
    second = env.service.refresh(first.refresh_token)
    assert second.refresh_token != first.refresh_token
    assert env.uow.commits == commits + 1
    revoked = [t for t in env.tokens.items.values() if t.is_revoked]
    assert len(revoked) == 1 and len(env.active_tokens()) == 1


def test_reuse_of_old_refresh_revokes_everything_and_commits(env):
    """R2-16. Contesto: il token è già stato ruotato. Input: si ripresenta il vecchio.
    Atteso: AuthError; tutti i token dell'azienda revocati; la revoca è committata PRIMA dell'errore
    (altrimenti verrebbe annullata); anche il token nuovo non vale più."""
    first = registered(env)
    second = env.service.refresh(first.refresh_token)
    commits = env.uow.commits
    with pytest.raises(AuthError):
        env.service.refresh(first.refresh_token)
    assert env.uow.commits == commits + 1
    assert env.active_tokens() == []
    with pytest.raises(AuthError):
        env.service.refresh(second.refresh_token)


def test_reuse_by_one_company_does_not_touch_other_companies(env):
    """R2-16. Contesto: due aziende con una sessione attiva ciascuna; l'azienda A subisce un furto.
    Atteso: le sessioni di A sono tutte revocate, quelle di B restano attive."""
    a = registered(env, "a@acme.it", "A")
    b = registered(env, "b@acme.it", "B")
    env.service.refresh(a.refresh_token)
    with pytest.raises(AuthError):
        env.service.refresh(a.refresh_token)
    assert env.active_tokens(a.company.id) == []
    assert len(env.active_tokens(b.company.id)) == 1


def test_refresh_rejects_access_token_and_garbage(env):
    """R2-11/17. Input: un access token al posto del refresh, poi una stringa spazzatura.
    Atteso: AuthError in entrambi i casi."""
    r = registered(env)
    with pytest.raises(AuthError):
        env.service.refresh(r.access_token)
    with pytest.raises(AuthError):
        env.service.refresh("abc")


def test_refresh_rejects_an_expired_refresh_token(env):
    """R2-17. Contesto: login, poi l'orologio avanza di 8 giorni (il refresh dura 7).
    Input: refresh. Atteso: AuthError, nessun commit."""
    r = registered(env)
    env.clock.advance(days=8)
    commits = env.uow.commits
    with pytest.raises(AuthError):
        env.service.refresh(r.refresh_token)
    assert env.uow.commits == commits


def test_refresh_unknown_jti(env):
    """R2-17. Contesto: il token ha firma valida ma il suo jti non è nell'archivio.
    Atteso: AuthError ('sconosciuto')."""
    r = registered(env)
    env.tokens.items.clear()
    with pytest.raises(AuthError):
        env.service.refresh(r.refresh_token)


def test_refresh_for_a_deleted_company(env):
    """R2-17. Contesto: l'azienda è stata eliminata dopo il login. Input: refresh.
    Atteso: AuthError e nessun commit (il token non viene nemmeno toccato)."""
    r = registered(env)
    env.companies.items.clear()
    commits = env.uow.commits
    with pytest.raises(AuthError):
        env.service.refresh(r.refresh_token)
    assert env.uow.commits == commits and len(env.active_tokens()) == 1


def test_refresh_lost_race_is_treated_as_reuse(env):
    """R2-18 (la race condition, lato service). Contesto: due richieste di refresh con lo stesso token.
    La prima ha già ruotato il token (revocato + emesso il nuovo), ma la seconda lo aveva letto PRIMA e lo
    vede ancora attivo. Input: la seconda richiesta prova il refresh.
    Atteso: AuthError, nessun nuovo token emesso, e tutte le sessioni dell'azienda revocate come per ogni riuso
    (anche quello emesso dalla prima richiesta), con la revoca committata."""
    from dataclasses import replace
    first = registered(env)
    stale_view = env.tokens.get_by_jti(next(iter(env.tokens.items)))      # letto quando era attivo
    winner = env.service.refresh(first.refresh_token)                      # la prima richiesta vince
    tokens_before = len(env.tokens.items)
    commits = env.uow.commits
    env.tokens.get_by_jti = lambda jti: replace(stale_view) if jti == stale_view.jti else None

    with pytest.raises(AuthError):
        env.service.refresh(first.refresh_token)

    assert len(env.tokens.items) == tokens_before          # nessun token nuovo
    assert env.active_tokens() == []                       # anche quello del vincitore è revocato
    assert env.uow.commits == commits + 1
    with pytest.raises(AuthError):
        env.service.refresh(winner.refresh_token)


# ================================ R3 - logout ================================
def test_logout_revokes_the_token_with_one_commit(env):
    """R3-01. Input: logout con un refresh token attivo.
    Atteso: il token è revocato, un solo commit, e un refresh successivo con lo stesso token fallisce (R3-02)."""
    r = registered(env)
    commits = env.uow.commits
    env.service.logout(r.refresh_token)
    assert env.active_tokens() == [] and env.uow.commits == commits + 1
    with pytest.raises(AuthError):
        env.service.refresh(r.refresh_token)


def test_second_logout_is_a_no_op(env):
    """R3-03. Contesto: due sessioni; si fa logout della prima, poi di nuovo della prima.
    Atteso: nessun errore, nessun commit in più, e la seconda sessione resta attiva
    (un logout ripetuto non scatena la revoca di massa)."""
    first = registered(env)
    second = env.service.login("hr@acme.it", "password123")
    env.service.logout(first.refresh_token)
    commits = env.uow.commits
    env.service.logout(first.refresh_token)
    assert env.uow.commits == commits
    assert len(env.active_tokens()) == 1
    env.service.refresh(second.refresh_token)


def test_logout_with_invalid_tokens_changes_nothing(env):
    """R3-04. Input: spazzatura, un access token, un refresh token scaduto.
    Atteso: nessun errore (non si rivela nulla), nessun commit, il token vero resta attivo."""
    expired = registered(env, "vecchia@acme.it", "Vecchia")
    env.clock.advance(days=8)
    live = registered(env)
    commits = env.uow.commits
    for bad in ["spazzatura", live.access_token, expired.refresh_token]:
        env.service.logout(bad)
    assert env.uow.commits == commits
    assert len(env.active_tokens(live.company.id)) == 1


def test_logout_with_unknown_jti_changes_nothing(env):
    """R3-05. Input: refresh token con firma valida ma mai emesso dal server (jti sconosciuto).
    Atteso: nessun errore, nessun commit, i token veri restano attivi."""
    registered(env)
    commits = env.uow.commits
    stranger = env.token_provider.issue_refresh_token("un-altro-id").token
    env.service.logout(stranger)
    assert env.uow.commits == commits and len(env.active_tokens()) == 1


def test_logout_closes_only_that_session(env):
    """R3-06. Contesto: due sessioni attive della stessa azienda. Input: logout della prima.
    Atteso: la prima è revocata, la seconda continua a fare refresh."""
    first = registered(env)
    second = env.service.login("hr@acme.it", "password123")
    env.service.logout(first.refresh_token)
    assert len(env.active_tokens()) == 1
    assert env.service.refresh(second.refresh_token).refresh_token


def test_refresh_with_a_logged_out_token_revokes_all_sessions(env):
    """R3-10 (decisione documentata). Contesto: due sessioni; la prima ha fatto logout.
    Input: un client vecchio prova un refresh con il token della prima.
    Atteso OGGI: AuthError e revoca di TUTTE le sessioni dell'azienda, anche la seconda: un token
    revocato che ricompare è trattato come un furto, senza distinguere logout e rotazione.
    Se in futuro si distingue il motivo della revoca, questo test va riscritto."""
    first = registered(env)
    second = env.service.login("hr@acme.it", "password123")
    env.service.logout(first.refresh_token)
    with pytest.raises(AuthError):
        env.service.refresh(first.refresh_token)
    assert env.active_tokens() == []
    with pytest.raises(AuthError):
        env.service.refresh(second.refresh_token)
