# ADR 0003 - Revoca atomica del refresh token
**Stato:** accettata
**Contesto:** "leggi il token, controlla che non sia revocato, revocalo" non è atomico: due richieste simultanee possono ruotare lo stesso token e creare due sessioni da un solo token.
**Decisione:** il repository espone `revoke_if_active(jti, quando) -> bool`, un aggiornamento condizionale (`UPDATE ... WHERE revoked_at IS NULL`). Se restituisce `False` il token era già stato usato: si tratta come riuso.
**Conseguenze:** un solo vincitore per ogni token, anche con più processi o PostgreSQL. Il contratto vale per finto e SQL (contract test).
