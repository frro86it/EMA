"""Mutation check D2 (revisione): commit fallito + rollback fallito = esito indeterminato; nessun dato personale nei log."""
from runner import run_group

S = "app/modules/applications/service.py"
R = "app/modules/applications/router.py"
D = "app/modules/applications/domain.py"
RAISE = '            raise OutcomeUncertain("esito del salvataggio indeterminato (commit e rollback falliti)") from error\n'
TESTS = ["tests/test_applications_service.py", "tests/test_applications_router.py"]
M = [
 ("D2: con il rollback fallito si continua a interrogare la sessione", S, RAISE, "            pass\n"),
 ("D2: con il rollback fallito si cancella comunque il file", S, RAISE, "            self._remove_file(key)\n" + RAISE),
 ("D2: l'errore indeterminato perde la causa originale (niente 'from error')", S, RAISE,
  '            raise OutcomeUncertain("esito del salvataggio indeterminato (commit e rollback falliti)") from None\n'),
 ("D2: con commit e rollback falliti l'invio viene dichiarato riuscito", S, RAISE, "            return\n"),
 ("D2: il log dell'esito indeterminato riporta il messaggio dell'errore del commit (dati personali)", S,
  "application.id, type(error).__name__, type(rollback_error).__name__, key)", "application.id, error, type(rollback_error).__name__, key)"),
 ("D2: dopo un rollback riuscito il file si cancella senza verificare", S,
  "persisted = self.applications.get_by_id(application.id) is not None", "persisted = False"),
 ("D2: il log della verifica fallita riporta il messaggio dell'errore (dati personali)", S,
  "type(verify_error).__name__, key, application.id)", "verify_error, key, application.id)"),
 ("D2: il log del rollback fallito prima del commit riporta il messaggio (dati personali)", S,
  "key, type(rollback_error).__name__)", "key, rollback_error)"),
 ("D2: prima del commit il file non si cancella più se il rollback fallisce (esito certo ignorato)", S,
  "        self._remove_file(key)\n\n    def _after_failed_commit", "        if False:\n            self._remove_file(key)\n\n    def _after_failed_commit"),
 ("D2: il router registra la catena di eccezioni dell'esito indeterminato (dati personali)", R,
  "    if isinstance(error, OutcomeUncertain):", "    if False:"),
 ("D2: OutcomeUncertain non è più un DataInconsistency (il router non lo gestisce)", D,
  "class OutcomeUncertain(DataInconsistency):", "class OutcomeUncertain(Exception):"),
]
if __name__ == "__main__":
    run_group("D2", TESTS, M, out_name="e2")
