# ADR 0001 - Monolite modulare con Ports & Adapters
**Stato:** accettata
**Contesto:** il progetto è anche un laboratorio per un percorso monolite -> microservizi -> cloud nativo. Serve poter sostituire persistenza e tecnologie senza riscrivere la logica.
**Decisione:** un modulo per dominio; dominio e service dipendono solo da contratti (`Protocol`); gli adapter concreti li sceglie solo `deps.py`. Struttura delle cartelle invariata: contano i confini, verificati da test (`ARCHITECTURE_RULES.md`).
**Conseguenze:** più file per modulo; test veloci con finti; estrazione futura di un modulo = nuovi adapter e configurazione.
