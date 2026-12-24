# Report delle mutation check

Una *mutation check* altera temporaneamente UN controllo di sicurezza o di architettura, esegue i test pertinenti e verifica che almeno uno fallisca; poi il file viene ripristinato e i test rieseguiti. Se nessun test fallisce, il controllo non è protetto e il test è insufficiente.

**Riepilogo: 147 mutazioni catturate su 147 (52 delle Fasi B e C + 61 di C1-C4 e Fase D + 34 del consolidamento D1, D2, D3, D5); nessuna è sopravvissuta.**

**Cosa è stato rieseguito.** Le 113 storiche sono state eseguite il 2026-11-29 sul codice della Fase D prima del consolidamento e **non sono state rieseguite dopo** (come richiesto dalla revisione); dopo il consolidamento la suite completa (1110 test, `-W error`) passa. Le 34 nuove sono state eseguite sul codice finale. Per queste ultime il motivo del fallimento è stato controllato a mano (riga mostrata dal runner e, in un caso, riesecuzione isolata): il runner continua a segnalare solo che un test è fallito, e migliorarlo è la voce D7 della Fase F.

**Come sono stati prodotti questi dati.** Le tabelle sono generate dagli esiti reali degli script di mutazione, rieseguiti il 2026-11-29 (quelli di C1-C4 e Fase D sul codice finale della Fase D; non ricostruiti a memoria). Per ogni mutazione sono indicati: il controllo alterato, il primo test che l'ha intercettata (gli script usano `-x`: i test che avrebbero fallito dopo il primo non sono elencati; per B2/B3/B4 sono elencati i primi due), l'esito e il ripristino. Gli script di B-C stanno fuori dal repository; quelli di C1-C4 e Fase D sono in `mutation_checks/` (`python mutation_checks/mutate_d.py`, con `runner.py` comune) e si possono rieseguire: ogni mutazione modifica un file alla volta e lo ripristina in un blocco `finally`, poi la suite completa viene rieseguita con `-W error`.

**Limite.** Una mutazione catturata dimostra che *quel* difetto verrebbe visto, non che non ne esistano altri. Le mutazioni sono state scelte tra i difetti realistici di ciascun controllo.

## B1 - regole dello scanner di architettura

Controllo alterato in: `tests/architecture_rules.py`. Test eseguiti: tests/test_architecture.py.

| # | Controllo alterato | Test che ha intercettato la mutazione | Esito |
|---|---|---|---|
| 1 | R-14: torna ad ammettere gli import dal proprio modulo | `test_scanner_detects_each_violation[public importa l'adapter SQL del proprio modulo]` | catturata |
| 2 | R-15: le guardie le può importare chiunque | `test_scanner_detects_each_violation[service importa le guardie del proprio modulo]` | catturata |
| 3 | R-15: guards.py può importare di tutto dal proprio modulo | `test_scanner_detects_each_violation[guards importa il service]` | catturata |
| 4 | R-15: guards.py può importare qualsiasi libreria | `test_scanner_detects_each_violation[guards importa jwt]` | catturata |
| 5 | R-16: file intermedi in app/ liberi di importare i moduli | `test_scanner_detects_each_violation[composition importa il service di un modulo]` | catturata |
| 6 | R-16: i moduli possono importare composition/main | `test_scanner_detects_each_violation[un modulo importa composition]` | catturata |
| 7 | R-16: lista chiusa allargata (composition importa anche il service) | `test_scanner_detects_each_violation[composition importa il service di un modulo]` | catturata |
| 8 | R-17: __init__.py può riesportare l'interno | `test_init_cannot_reexport_private_units[__init__ riesporta il service]` | catturata |
| 9 | R-08 esteso: il package root di un altro modulo è ammesso | `test_scanner_detects_each_violation[un modulo importa un oggetto dal package root di un altro]` | catturata |
| 10 | R-07: il core può importare composition/main | `test_scanner_detects_each_violation[il core importa composition]` | catturata |

Ripristino e riesecuzione dopo l'ultima mutazione del gruppo: **193 passed in 2.32s**.

## B6 - R-14 e R-15 come liste chiuse (correzione dalla revisione indipendente)

Controllo alterato in: `tests/architecture_rules.py`. Test eseguiti: tests/test_architecture.py.

| # | Controllo alterato | Test che ha intercettato la mutazione | Esito |
|---|---|---|---|
| 1 | R-14 riammette app.core.clock | `test_scanner_detects_each_violation[public importa SystemClock]` | catturata |
| 2 | R-14 riammette qualsiasi file di app/ (dipendenza indiretta) | `test_scanner_detects_each_violation[public importa la configurazione]` | catturata |
| 3 | R-15 riammette il public di altri moduli | `test_scanner_detects_each_violation[guards importa il public di un altro modulo]` | catturata |
| 4 | R-15 riammette file intermedi di app/ | `test_scanner_detects_each_violation[guards importa la configurazione]` | catturata |

Ripristino e riesecuzione dopo l'ultima mutazione del gruppo: **193 passed in 2.87s**.

## B2 - contratti pubblici di auth (AuthenticatedCompany, CompanyInfo, CompanyLookup)

Controllo alterato in: `app/modules/auth/public.py`. Test eseguiti: tests/test_auth_public.py + tests/test_architecture.py.

| # | Controllo alterato | Test che ha intercettato la mutazione | Esito |
|---|---|---|---|
| 1 | AuthenticatedCompany non più frozen | `test_authenticated_company_compares_by_value_and_is_hashable, test_authenticated_company_exposes_no_sensitive…` | catturata |
| 2 | CompanyInfo non più frozen | `test_company_info_exposes_no_sensitive_data, test_company_info_is_an_immutable_value` | catturata |
| 3 | CompanyInfo espone anche l'email | `test_company_info_exposes_no_sensitive_data, test_company_info_has_exactly_id_and_name` | catturata |
| 4 | CompanyLookup: aggiunto un metodo per id singolo (rischio N+1) | `test_company_lookup_has_a_single_batch_method` | catturata |
| 5 | AuthenticatedCompany: aggiunto il campo password_hash | `test_authenticated_company_exposes_no_sensitive_data, test_authenticated_company_has_exactly_one_field` | catturata |
| 6 | riesportata l'entità privata Company | `test_public_module_exposes_only_its_contract, test_rule_holds_in_real_code[R-14]` | catturata |

Ripristino e riesecuzione dopo l'ultima mutazione del gruppo: **203 passed in 3.14s**.

## B3 - guardia require_company

Controllo alterato in: `app/modules/auth/guards.py`. Test eseguiti: tests/test_auth_guards.py + tests/test_architecture.py + ....

| # | Controllo alterato | Test che ha intercettato la mutazione | Esito |
|---|---|---|---|
| 1 | la guardia ignora l'autenticazione: id costante | `test_company_id_comes_only_from_the_authenticated_context_not_from_the_client, test_require_company_builds_th…` | catturata |
| 2 | la guardia usa il campo sbagliato (email) | `test_company_id_comes_only_from_the_authenticated_context_not_from_the_client, test_require_company_builds_th…` | catturata |
| 3 | la guardia non dipende più da get_current_company (rotta aperta a tutti) | `test_authentication_errors_pass_through_the_guard_unchanged, test_company_id_comes_only_from_the_authenticate…` | catturata |
| 4 | la guardia importa l'entità privata (viola R-15) | `test_rule_holds_in_real_code[R-15]` | catturata |

Ripristino e riesecuzione dopo l'ultima mutazione del gruppo: **198 passed in 2.73s**.

## B4 - controlli di sicurezza esistenti (provati dai test HTTP con token veri)

Controllo alterato in: `app/modules/auth/deps.py, jwt_token_provider.py`. Test eseguiti: tests/test_auth_guards_http.py.

| # | Controllo alterato | Test che ha intercettato la mutazione | Esito |
|---|---|---|---|
| 1 | issuer locale: l'issuer non viene più controllato | `test_guard_depends_only_on_the_validator_port_and_requires_the_local_issuer` | catturata |
| 2 | azienda inesistente: un token firmato vale comunque | `test_token_of_a_nonexistent_company_is_401` | catturata |
| 3 | tipo di token: il refresh token vale come access token | `test_refresh_token_cannot_open_a_guarded_route` | catturata |
| 4 | scadenza: i token non scadono più | `test_expired_access_token_is_401` | catturata |
| 5 | claim obbligatori: exp non più richiesto | `test_signed_token_missing_a_claim_is_401` | catturata |
| 6 | claim obbligatori: sub non più richiesto | `test_signed_token_missing_a_claim_is_401` | catturata |

Ripristino e riesecuzione dopo l'ultima mutazione del gruppo: **18 passed in 3.76s**.

## Fase C - Jobs, FK, CompanyLookup, JobLookup, composition

Controllo alterato in: `file indicati nel nome`. Test eseguiti: test di Jobs, contratti, inventario, composition, db.

| # | Controllo alterato | Test che ha intercettato la mutazione | Esito |
|---|---|---|---|
| 1 | FK: il PRAGMA foreign_keys non viene attivato | `test_foreign_keys_are_enforced_at_the_database_level` | catturata |
| 2 | conftest: il DB di prova non attiva le FK | `test_foreign_keys_are_enforced_at_the_database_level` | catturata |
| 3 | modello jobs senza chiave esterna verso companies | `test_foreign_keys_are_enforced_at_the_database_level` | catturata |
| 4 | elenco privato: nessun filtro per azienda (SQL) | `test_each_company_sees_only_its_own_jobs_in_the_private_list` | catturata |
| 5 | /mine restituisce l'elenco pubblico | `test_mine_is_not_swallowed_by_the_detail_route` | catturata |
| 6 | /mine non richiede autenticazione | `test_the_private_list_requires_authentication` | catturata |
| 7 | POST /jobs non richiede autenticazione | `test_s1_a_company_registers_logs_in_and_publishes_and_the_job_is_on_the_board` | catturata |
| 8 | l'output pubblico espone company_id | `test_publish_returns_201_and_the_public_shape_without_company_id` | catturata |
| 9 | rotta /{job_id} dichiarata prima di /mine | `test_mine_is_not_swallowed_by_the_detail_route` | catturata |
| 10 | 500 espone il dettaglio dell'errore | `test_data_inconsistency_is_a_generic_500_and_the_detail_goes_only_to_the_log` | catturata |
| 11 | tetto del limit rimosso | `test_bad_pagination_is_422_and_never_reaches_the_service[limit=101]` | catturata |
| 12 | il service inventa il nome dell'azienda mancante | `test_get_never_invents_a_company_name` | catturata |
| 13 | il service non fa rollback su errore del repository | `test_publish_rolls_back_when_the_repository_refuses_the_job` | catturata |
| 14 | l'elenco recupera il nome azienda una volta per annuncio (N+1) | `test_list_public_is_newest_first_with_names_from_a_single_lookup_call` | catturata |
| 15 | CompanyLookup SQL: una query per azienda (N+1) | `test_sql_lookup_uses_one_query_for_many_companies` | catturata |
| 16 | CompanyLookup SQL: legge anche l'email | `test_sql_lookup_uses_one_query_for_many_companies` | catturata |
| 17 | JobLookup: l'appartenenza ignora l'azienda | `test_belongs_to_company_is_false_for_another_company[sql]` | catturata |
| 18 | ordine dal più vecchio | `test_each_company_sees_only_its_own_jobs_in_the_private_list` | catturata |
| 19 | le date lette dal DB perdono il fuso | `test_sql_mapper_always_gives_utc_dates_with_a_timezone` | catturata |
| 20 | il dominio non toglie gli spazi al titolo | `test_title_and_description_are_trimmed_but_inner_text_is_kept` | catturata |
| 21 | composition: Jobs senza CompanyLookup reale (nome fisso) | `test_s1_a_company_registers_logs_in_and_publishes_and_the_job_is_on_the_board` | catturata |
| 22 | un'azienda può impersonarne un'altra: il body decide il proprietario | `test_the_owner_is_the_authenticated_company_not_the_body` | catturata |

Ripristino e riesecuzione dopo l'ultima mutazione del gruppo: **665 passed in 24.99s**.

## Correzioni C1 e C2 - campi estranei e tetto dell'offset

Controllo alterato in: `app/modules/jobs/schemas.py, app/core/pagination.py`. Script: `mutation_checks/mutate_c.py`.

| # | Controllo alterato | Test che ha intercettato la mutazione | Esito |
|---|---|---|---|
| 1 | C1: JobIn torna ad ignorare i campi estranei | `test_the_owner_is_the_token_not_the_body` | catturata |
| 2 | C2: offset senza limite superiore | `test_offset_has_an_upper_bound_over_http` | catturata |
| 3 | C2: limit senza tetto | `test_pagination_limits_are_enforced_over_http` | catturata |
| 4 | C2: il tetto dell'offset è fuori di uno (ammette 10_001) | `test_offset_has_an_upper_bound_over_http` | catturata |

Ripristino e riesecuzione dopo l'ultima mutazione del gruppo: **954 passed in 37.95s**.

## Correzione C3 - inventario con refresh token veri e access token scaduti

Controllo alterato in: `app/modules/auth/jwt_token_provider.py`. Script: `mutation_checks/mutate_c3.py`.

| # | Controllo alterato | Test che ha intercettato la mutazione | Esito |
|---|---|---|---|
| 1 | C3: l'access token accetta anche un token di tipo sbagliato (refresh) | `test_every_protected_route_rejects_a_real_refresh_token_used_as_access_token[GET /api/auth/me]` | catturata |
| 2 | C3: la scadenza dell'access token non viene controllata | `test_every_protected_route_rejects_an_expired_access_token[GET /api/auth/me]` | catturata |
| 3 | C3: la firma non è verificata (qualunque token ben formato passa) | `test_every_protected_route_rejects_garbage_and_malformed_credentials[GET /api/auth/me]` | catturata |

Ripristino e riesecuzione dopo l'ultima mutazione del gruppo: **954 passed in 40.48s**.

## Correzione C4 - una sessione per richiesta sul wiring di produzione

Controllo alterato in: `app/modules/*/deps.py`. Script: `mutation_checks/mutate_c4.py`.

| # | Controllo alterato | Test che ha intercettato la mutazione | Esito |
|---|---|---|---|
| 1 | C4: il Unit of Work di jobs usa una sessione diversa da quella del repository | `test_one_request_uses_exactly_one_session_shared_by_all_components` | catturata |
| 2 | C4: il CompanyLookup usa una sessione propria | `test_one_request_uses_exactly_one_session_shared_by_all_components` | catturata |
| 3 | C4: il repository dei refresh token usa una sessione propria | `test_one_request_uses_exactly_one_session_shared_by_all_components` | catturata |
| 4 | C4: get_session non chiude la sessione | `test_the_session_is_closed_when_the_request_ends` | catturata |
| 5 | C4: get_session non chiude la sessione se c'è un'eccezione (niente finally) | `test_the_session_is_closed_when_the_request_ends` | catturata |
| 6 | C4: un lookup fa commit da solo | `test_lookups_never_commit_on_their_own` | catturata |

Ripristino e riesecuzione dopo l'ultima mutazione del gruppo: **954 passed in 41.85s**.

## Fase D - Applications (service, router, storage, repository, database)

Controllo alterato in: `file indicati nel nome della mutazione`. Script: `mutation_checks/mutate_d.py`.

| # | Controllo alterato | Test che ha intercettato la mutazione | Esito |
|---|---|---|---|
| 1 | service: l'invio non verifica che l'annuncio esista | `test_an_unknown_job_is_rejected_before_touching_the_archive` | catturata |
| 2 | service: l'elenco non verifica l'appartenenza dell'annuncio all'azienda | `test_a_company_lists_the_applications_of_its_own_job` | catturata |
| 3 | service: l'elenco usa exists invece di belongs_to_company | `test_a_company_lists_the_applications_of_its_own_job` | catturata |
| 4 | service: il dettaglio non verifica l'appartenenza (accesso a candidature altrui) | `test_a_company_reads_the_detail_of_its_own_application` | catturata |
| 5 | service: il download non verifica l'autorizzazione (curriculum altrui) | `test_the_cv_is_opened_only_after_the_authorization` | catturata |
| 6 | router: il download non richiede autenticazione | `test_s2_s3_the_candidate_applies_and_the_company_reads_the_application_and_the_cv` | catturata |
| 7 | router: l'elenco delle candidature non richiede autenticazione | `test_s2_s3_the_candidate_applies_and_the_company_reads_the_application_and_the_cv` | catturata |
| 8 | router: l'elenco delle candidature senza tetto sull'offset | `test_company_listing_defaults_and_bad_pagination` | catturata |
| 9 | router: nessun limite sull'intera richiesta (max_body_size) | `test_a_request_over_the_total_limit_is_413_and_never_reaches_the_service` | catturata |
| 10 | archivio: nessun limite di dimensione del file | `test_a_cv_over_the_cv_limit_is_413_and_leaves_nothing` | catturata |
| 11 | service: limite del curriculum non passato all'archivio (illimitato) | `test_a_pdf_over_the_limit_is_rejected_and_leaves_nothing` | catturata |
| 12 | service: nessuna validazione del formato PDF | `test_a_file_that_is_not_a_pdf_is_rejected_by_content[]` | catturata |
| 13 | dominio: il riconoscimento PDF guarda solo l'intestazione (non la fine) | `test_non_pdf_content_is_not_recognised[%PDF-1.4\n-nessun marcatore finale]` | catturata |
| 14 | service: il file non viene riavvolto dopo il controllo del formato | `test_a_valid_application_is_saved_with_its_cv_and_confirmed` | catturata |
| 15 | archivio: le chiavi non vengono validate (path traversal dal database) | `test_malformed_keys_are_never_found[local-/etc/passwd]` | catturata |
| 16 | archivio: si seguono i collegamenti simbolici in lettura | `test_a_symlink_with_a_valid_key_is_never_followed` | catturata |
| 17 | archivio: si può sovrascrivere un file esistente (niente O_EXCL) | `test_an_existing_file_is_never_overwritten_even_on_a_key_collision` | catturata |
| 18 | archivio: file leggibili da altri utenti (0644) | `test_folder_and_files_are_private_to_the_owner` | catturata |
| 19 | archivio: cartella leggibile da altri utenti (0755) | `test_folder_and_files_are_private_to_the_owner` | catturata |
| 20 | archivio: il file parziale non viene rimosso dopo un errore | `test_a_cv_over_the_cv_limit_is_413_and_leaves_nothing` | catturata |
| 21 | archivio: i dettagli del disco finiscono nel messaggio dell'errore | `test_when_the_folder_cannot_be_used_the_error_is_generic_and_logged` | catturata |
| 22 | service: nessuna pulizia del file dopo un errore del repository | `test_repository_failure_rolls_back_and_removes_the_file` | catturata |
| 23 | service: nessuna pulizia del file se l'annuncio sparisce (404) | `test_job_that_disappears_between_check_and_save_is_a_404_and_the_file_is_removed` | catturata |
| 24 | service: dopo un commit fallito il file si cancella SEMPRE (anche con esito incerto) | `test_commit_failure_with_unknown_outcome_keeps_the_file_and_logs_the_key` | catturata |
| 25 | service: dopo un commit fallito si ignora la verifica e si cancella il file | `test_commit_error_but_application_actually_saved_keeps_the_file_and_succeeds` | catturata |
| 26 | service: dopo un commit fallito con candidatura assente il file resta | `test_commit_failure_with_no_trace_of_the_application_removes_the_file` | catturata |
| 27 | service: un errore della pulizia nasconde l'errore originale | `test_failed_cleanup_does_not_hide_the_original_error_and_is_logged` | catturata |
| 28 | service: il curriculum mancante risulta un download riuscito (vuoto) | `test_a_missing_cv_file_is_reported_not_served` | catturata |
| 29 | modello: la candidatura non ha la chiave esterna verso jobs | `test_an_application_for_a_missing_job_is_rejected[sql]` | catturata |
| 30 | modello: la chiave del curriculum non è univoca | `test_the_cv_key_is_unique[sql]` | catturata |
| 31 | repository: ordine dal più vecchio | `test_listing_is_newest_first_and_paginated` | catturata |
| 32 | repository: l'elenco non filtra per annuncio | `test_a_company_sees_only_its_own_applications_in_the_listing` | catturata |
| 33 | composition: le chiavi esterne non sono attive (PRAGMA OFF) | `test_an_application_for_a_missing_job_is_rejected[sql]` | catturata |
| 34 | download: manca Cache-Control no-store | `test_cv_download_headers` | catturata |
| 35 | download: manca X-Content-Type-Options nosniff | `test_cv_download_headers` | catturata |
| 36 | download: il file si apre nel browser (inline) | `test_cv_download_headers` | catturata |
| 37 | conferma pubblica: espone l'email del candidato | `test_a_valid_submission_returns_201_with_a_minimal_receipt` | catturata |
| 38 | vista azienda: espone la chiave interna del file | `test_company_listing_uses_the_authenticated_company_and_pagination` | catturata |
| 39 | router: un errore di archivio nell'invio diventa 500 | `test_domain_errors_become_http_errors_with_fixed_messages[error4-503-Archivio dei curriculum non disponibile, riprova pi\xf9 tardi]` | catturata |
| 40 | config: il limite della richiesta può essere minore del file | `test_nonsensical_upload_limits_stop_the_server_from_starting[env3]` | catturata |
| 41 | deps: l'Unit of Work di applications usa una sessione diversa | `test_s2_s3_the_candidate_applies_and_the_company_reads_the_application_and_the_cv` | catturata |
| 42 | dominio: l'email non viene validata | `test_malformed_emails_are_rejected[senza-chiocciola]` | catturata |
| 43 | architettura: applications importa il repository SQL privato di jobs | `test_rule_holds_in_real_code[R-08]` | catturata |
| 44 | architettura: applications importa il service di jobs | `test_rule_holds_in_real_code[R-08]` | catturata |
| 45 | architettura: jobs importa applications (ciclo tra moduli) | `test_rule_holds_in_real_code[R-08]` | catturata |

Ripristino e riesecuzione dopo l'ultima mutazione del gruppo: **954 passed in 41.40s**.

## Fase D - guardie di autenticazione delle 3 rotte riservate di Applications

Controllo alterato in: `app/modules/applications/router.py`. Script: `mutation_checks/mutate_d2.py`.

| # | Controllo alterato | Test che ha intercettato la mutazione | Esito |
|---|---|---|---|
| 1 | router: il download non richiede autenticazione | `test_protection_matches_the_inventory[GET /api/company/applications/{application_id}/cv]` | catturata |
| 2 | router: l'elenco delle candidature non richiede autenticazione | `test_protection_matches_the_inventory[GET /api/company/jobs/{job_id}/applications]` | catturata |
| 3 | router: il dettaglio non richiede autenticazione | `test_protection_matches_the_inventory[GET /api/company/applications/{application_id}]` | catturata |

Ripristino e riesecuzione dopo l'ultima mutazione del gruppo: **954 passed in 43.03s**.

## Consolidamento D1 - cartella radice dei curriculum (LocalFileStorage)

Controllo alterato in: `app/modules/applications/file_storage.py`. Script: `mutation_checks/mutate_e1.py`.

| # | Controllo alterato | Test che ha intercettato la mutazione | Esito |
|---|---|---|---|
| 1 | D1: la radice che è un collegamento simbolico non viene rifiutata | `test_a_root_that_is_a_symlink_is_refused_and_nothing_is_written_through_it` | catturata |
| 2 | D1: i permessi larghi di una cartella preesistente non vengono controllati | `test_a_preexisting_root_open_to_group_or_others_is_refused_without_changing_it[493]` | catturata |
| 3 | D1: il proprietario della cartella non viene controllato | `test_the_root_policy_on_posix_requires_the_owner_and_no_access_for_others` | catturata |
| 4 | D1: la politica POSIX viene applicata anche dove non ha significato (Windows) | `test_the_root_policy_on_windows_does_not_apply_posix_permissions_but_refuses_reparse_points` | catturata |
| 5 | D1: un reparse point (junction) non viene rifiutato | `test_the_root_policy_on_windows_does_not_apply_posix_permissions_but_refuses_reparse_points` | catturata |
| 6 | D1: open non verifica la radice (la segue) | `test_reading_and_deleting_also_refuse_a_root_that_became_a_symlink` | catturata |
| 7 | D1: delete non verifica la radice (la segue) | `test_reading_and_deleting_also_refuse_a_root_that_became_a_symlink` | catturata |
| 8 | D1: save non verifica la radice se esiste già (solo mkdir) | `test_a_root_that_is_a_symlink_is_refused_and_nothing_is_written_through_it` | catturata |
| 9 | D1: la cartella viene creata con permessi 0755 | `test_the_file_lives_directly_in_the_folder_under_the_generated_key` | catturata |
| 10 | D1: la lettura non usa la modalità binaria (O_BINARY) | `test_files_are_opened_in_binary_mode_flag_on_every_platform` | catturata |
| 11 | D1: la scrittura non usa la modalità binaria (O_BINARY) | `test_files_are_opened_in_binary_mode_flag_on_every_platform` | catturata |
| 12 | D1: il file non è più creato con O_EXCL (può sovrascrivere) | `test_an_existing_file_is_never_overwritten_even_on_a_key_collision` | catturata |

Ripristino e riesecuzione dopo l'ultima mutazione del gruppo: **1110 passed in 44.29s**.

## Consolidamento D2 - commit e rollback falliti, nessun dato personale nei log

Controllo alterato in: `app/modules/applications/service.py, router.py, domain.py`. Script: `mutation_checks/mutate_e2.py`.

| # | Controllo alterato | Test che ha intercettato la mutazione | Esito |
|---|---|---|---|
| 1 | D2: con il rollback fallito si continua a interrogare la sessione | `test_failed_commit_and_failed_rollback_means_undetermined_outcome_and_the_file_is_kept` | catturata |
| 2 | D2: con il rollback fallito si cancella comunque il file | `test_failed_commit_and_failed_rollback_means_undetermined_outcome_and_the_file_is_kept` | catturata |
| 3 | D2: l'errore indeterminato perde la causa originale (niente 'from error') | `test_failed_commit_and_failed_rollback_means_undetermined_outcome_and_the_file_is_kept` | catturata |
| 4 | D2: con commit e rollback falliti l'invio viene dichiarato riuscito | `test_failed_commit_and_failed_rollback_means_undetermined_outcome_and_the_file_is_kept` | catturata |
| 5 | D2: il log dell'esito indeterminato riporta il messaggio dell'errore del commit (dati personali) | `test_undetermined_outcome_is_logged_with_the_key_but_without_personal_data` | catturata |
| 6 | D2: dopo un rollback riuscito il file si cancella senza verificare | `test_commit_error_but_application_actually_saved_keeps_the_file_and_succeeds` | catturata |
| 7 | D2: il log della verifica fallita riporta il messaggio dell'errore (dati personali) | `test_when_the_verification_after_a_good_rollback_fails_the_log_has_no_personal_data` | catturata |
| 8 | D2: il log del rollback fallito prima del commit riporta il messaggio (dati personali) | `test_a_failed_rollback_after_a_failure_BEFORE_the_commit_still_removes_the_file` | catturata |
| 9 | D2: prima del commit il file non si cancella più se il rollback fallisce (esito certo ignorato) | `test_repository_failure_rolls_back_and_removes_the_file` | catturata |
| 10 | D2: il router registra la catena di eccezioni dell'esito indeterminato (dati personali) | `test_an_undetermined_outcome_is_a_generic_500_and_its_cause_never_reaches_the_log_text` | catturata |
| 11 | D2: OutcomeUncertain non è più un DataInconsistency (il router non lo gestisce) | `test_the_undetermined_error_is_a_data_inconsistency_so_http_answers_a_generic_500` | catturata |

Ripristino e riesecuzione dopo l'ultima mutazione del gruppo: **1110 passed in 46.89s**.

## Consolidamento D3 e D5 - no-store sulle risposte riservate e caratteri di controllo

Controllo alterato in: `app/modules/applications/router.py, domain.py`. Script: `mutation_checks/mutate_e3.py`.

| # | Controllo alterato | Test che ha intercettato la mutazione | Esito |
|---|---|---|---|
| 1 | D3: l'elenco delle candidature non ha più Cache-Control: no-store | `test_private_json_with_personal_data_is_never_cached` | catturata |
| 2 | D3: il dettaglio della candidatura non ha più Cache-Control: no-store | `test_private_json_with_personal_data_is_never_cached` | catturata |
| 3 | D3: la politica diventa una cache lunga invece di no-store | `test_private_json_with_personal_data_is_never_cached` | catturata |
| 4 | D3: il download del CV perde Cache-Control: no-store | `test_cv_download_headers` | catturata |
| 5 | D5: nessun controllo dei caratteri di controllo | `test_control_characters_are_rejected_wherever_they_are[first_name-NUL-\x00-start]` | catturata |
| 6 | D5: il controllo avviene DOPO strip() (0x1F a inizio campo sparisce in silenzio) | `test_control_characters_are_rejected_wherever_they_are[first_name-tabulazione-\t-start]` | catturata |
| 7 | D5: i caratteri di controllo (Cc) non sono più vietati | `test_control_characters_are_rejected_wherever_they_are[first_name-NUL-\x00-start]` | catturata |
| 8 | D5: i separatori di riga e paragrafo (Zl, Zp) non sono più vietati | `test_control_characters_are_rejected_wherever_they_are[first_name-separatore di riga U+2028-\u2028-start]` | catturata |
| 9 | D5: si vietano anche i caratteri di formato (ZWNJ dei nomi persiani rifiutato) | `test_legitimate_international_names_are_kept_exactly[\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645]` | catturata |
| 10 | D5: l'email non è più controllata | `test_control_characters_are_rejected_wherever_they_are[email-NUL-\x00-start]` | catturata |
| 11 | D5: il messaggio di errore ripete il valore rifiutato | `test_the_error_message_never_repeats_the_rejected_value` | catturata |

Ripristino e riesecuzione dopo l'ultima mutazione del gruppo: **1110 passed in 48.01s**.

## Mutazioni non applicabili o non verificabili (dichiarato, non nascosto)
- **NON APPLICABILE - il nome originale del file come percorso**: il nome scelto dal candidato non arriva mai né al service né allo storage (il router legge solo il contenuto); la chiave è generata dal server. Non esiste una riga da mutare: è una proprietà strutturale, coperta da APR-02 e APA-10 (nomi malevoli: nessun file con quel nome, nessun URL statico).
- **NON TESTABILE - `fsync` dopo la scrittura**: la sua assenza non è osservabile senza simulare un crash del sistema operativo.
- **Test scritti dopo l'implementazione**: i test di contratto dello storage sono nati prima; i test di sicurezza di `LocalFileStorage` (LFS-*) sono stati scritti dopo il codice, e quelli di service, router e API sono passati quasi al primo colpo. Per questo sono stati validati con le mutazioni qui sopra, non per questo fidati.
- **Sovrapposizione di controlli (D1)**: togliendo il solo controllo «è un collegamento simbolico» la radice collegata viene comunque rifiutata dal controllo «non è una cartella» (un collegamento ha un tipo di file diverso da una cartella); la mutazione è catturata dal test che verifica il MOTIVO nel log. I due controlli si coprono a vicenda.
- **Test che falliscono con un `TypeError` (D1)**: per le mutazioni «proprietario non controllato» e «reparse point non rifiutato» il test fallisce perché la funzione restituisce `None` invece del motivo e il test usa `"..." in None`. Il difetto è rilevato, ma l'asserzione potrebbe essere più chiara (D7, Fase F).
- **Nessuna mutazione sulla bacheca pubblica senza `no-store` (D3)**: non esiste una riga da alterare senza introdurre un middleware; la proprietà è provata da APR-23 e APA-23.
