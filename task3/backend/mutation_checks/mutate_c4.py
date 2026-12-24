"""Mutation check C4: una sessione separata in un provider deve essere vista dai test di sessione request-scoped."""
from runner import run_group

TESTS = ["tests/test_request_session.py"]
M = [
 ("C4: il Unit of Work di jobs usa una sessione diversa da quella del repository", "app/modules/jobs/deps.py",
  "uow=SQLUnitOfWork(session), clock=clock)", "uow=SQLUnitOfWork(Session(session.get_bind())), clock=clock)"),
 ("C4: il CompanyLookup usa una sessione propria", "app/modules/auth/deps.py",
  "    return SQLCompanyLookup(session)", "    return SQLCompanyLookup(Session(session.get_bind()))"),
 ("C4: il repository dei refresh token usa una sessione propria", "app/modules/auth/deps.py",
  "tokens=SQLRefreshTokenRepository(session),", "tokens=SQLRefreshTokenRepository(Session(session.get_bind())),"),
 ("C4: get_session non chiude la sessione", "app/core/db.py",
  "    with Session(engine) as session:\n        yield session", "    session = Session(engine)\n    yield session"),
 ("C4: get_session non chiude la sessione se c'è un'eccezione (niente finally)", "app/core/db.py",
  "    with Session(engine) as session:\n        yield session",
  "    session = Session(engine)\n    yield session\n    session.close()"),
 ("C4: un lookup fa commit da solo", "app/modules/auth/sql_company_lookup.py",
  "        rows = self.session.exec(", "        self.session.commit()\n        rows = self.session.exec("),
]
if __name__ == "__main__":
    run_group("C4", TESTS, M, out_name="c4")
