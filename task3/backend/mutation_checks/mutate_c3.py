"""Mutation check C3: l'inventario delle rotte deve accorgersi da solo se un access token non è davvero verificato.
Si eseguono SOLO i test di tests/test_route_inventory.py, per provare che è l'inventario a intercettare."""
from runner import run_group

TESTS = ["tests/test_route_inventory.py"]
M = [
 ("C3: l'access token accetta anche un token di tipo sbagliato (refresh)", "app/modules/auth/jwt_token_provider.py",
  '        if payload.get("type") != expected_type:\n            raise InvalidToken("tipo di token errato")\n', ""),
 ("C3: la scadenza dell'access token non viene controllata", "app/modules/auth/jwt_token_provider.py",
  '        if self._timestamp(payload["exp"]) <= now:\n            raise ExpiredToken("token scaduto")\n', ""),
 ("C3: la firma non è verificata (qualunque token ben formato passa)", "app/modules/auth/jwt_token_provider.py",
  'options={"require": required, "verify_exp": False, "verify_iat": False},',
  'options={"require": required, "verify_exp": False, "verify_iat": False, "verify_signature": False},'),
]
if __name__ == "__main__":
    run_group("C3", TESTS, M, out_name="c3")
