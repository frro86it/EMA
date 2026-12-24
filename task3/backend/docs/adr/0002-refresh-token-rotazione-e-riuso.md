# ADR 0002 - Rotazione del refresh token e riuso
**Stato:** accettata (R3-10)
**Decisione:** il refresh token si usa una volta (rotazione). Se un token già revocato ricompare, si revocano **tutte** le sessioni attive dell'azienda e si risponde 401, sia che la revoca derivasse da rotazione sia da logout. Il logout è idempotente e risponde sempre 204. L'access token non è revocabile prima della scadenza (max 1 h).
**Conseguenze:** un client vecchio che riprova dopo un logout fa cadere anche le altre sessioni: scelta prudente, riscrivibile se si distingue il motivo della revoca. La revoca in rotazione deve essere atomica (vedi ADR 0003).
