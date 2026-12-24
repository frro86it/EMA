# ADR 0004 - Hash, token e orologio come porte; adapter dentro il modulo auth
**Stato:** accettata e realizzata
**Contesto:** il service importava `jwt`, `settings` e le funzioni di `core/security.py`: logica di business legata a una libreria e alla configurazione globale.
**Decisione**
- `PasswordHasher` (`hash`, `verify`, `verify_dummy`) e `TokenProvider` (`issue_*`, `read_*`) sono porte in `modules/auth/ports.py`. Gli adapter `Argon2PasswordHasher` e `JwtTokenProvider` stanno in `modules/auth`; `core/security.py` non esiste più.
- `Clock` (`now()`) è una porta **condivisa**, quindi sta in `core/clock.py` con l'adapter `SystemClock`. Il dominio non legge più l'ora: `Company.create` riceve `created_at` dal service.
- Gli adapter non leggono `settings`: segreto, algoritmo e durate arrivano dal costruttore, composto in `deps.py` (unico punto che legge la configurazione).
- Gli errori di PyJWT diventano `InvalidToken` / `ExpiredToken` (sottoclasse). Il service non conosce `jwt`.
- La scadenza si controlla con l'orologio iniettato, non con quello della libreria. Per questo l'adapter verifica da sé che `exp` e `iat` siano numeri veri (non stringhe né booleani) e che `iat` non sia nel futuro: con i controlli della libreria spenti, un `exp: "mai"` firmato bene non scadrebbe mai.
- Un hash illeggibile nel database dà `verify -> False`, non un errore 500.
**Conseguenze:** service e dominio non importano librerie esterne (R-01, R-02, R-03, verificate da test). In Fase 4 un `TokenProvider` RS256 con JWKS si aggiunge come nuovo adapter senza toccare il service. I test del service usano finti per hash, token e orologio; i contract test (`test_ports_contract.py`) li tengono allineati agli adapter veri. I test di scadenza fanno avanzare l'orologio invece di riportarlo indietro.


**Aggiornamento (ADR 0005, S2):** `TokenProvider` è stata divisa in tre porte: `TokenIssuer`, `AccessTokenValidator` e `RefreshTokenReader`. `JwtTokenProvider` le realizza tutte e tre con una sola classe.
