# Deploy e operatività in produzione

> Stato descritto: **as-is al 2026-11-14** (Sprint 70, account, profilo, notifiche e frontend).
> Riferimenti: `Docs/02-specifiche-tecniche-v5.md` §8 (infrastruttura), `CLAUDE.md` (regola "un solo file compose").
> Questo file è nel repository pubblico: **non** riportare qui dominio, IP, email, nomi di account o utenti, token.

---

## 1. Architettura in produzione

Un unico VPS Linux (1 vCPU, ~4 GB RAM) con Docker Engine + plugin Compose. Tutto lo stack parte da **`docker-compose.prod.yml`** (mai `docker-compose.yml`, che è solo per sviluppo — vedi §5).

| Servizio | Immagine / build | Ruolo |
|---|---|---|
| `db` | `postgres:16-alpine` | Database (volume `postgres_data`) |
| `redis` | `redis:7-alpine` | Broker/result backend Celery (db 0/1) e cache Django condivisa (db 2: throttling, limite login admin, cache autocomplete) |
| `web` | `./backend` | `migrate` + `collectstatic` all'avvio, poi `gunicorn --workers 4 --timeout 1800 --max-requests 300 --max-requests-jitter 60` |
| `worker` | `./backend` (stessa immagine) | `celery worker` — concorrenza = n. CPU (oggi 1) |
| `worker-apply` | `./backend` (stessa immagine) | Sprint 91: `celery worker -Q apply -c 1 --prefetch-multiplier 1`, solo la compilazione automatica delle candidature (un Chromium alla volta); `mem_limit: 1300m`, volume `media_data` per gli screenshot |
| `beat` | `./backend` (stessa immagine) | `celery beat` con `DatabaseScheduler` (task schedulati salvati nel DB) |
| `frontend-build` | `./frontend` | One-shot: `npm run build` della PWA nel volume `frontend_dist`, poi termina |
| `caddy` | `caddy:2-alpine` | HTTPS automatico (Let's Encrypt) su `$DOMAIN`, reverse proxy `/api/*`, path dell'admin (`DJANGO_ADMIN_PATH`), `/accounts/*` → `web:8000`; serve direttamente `/static/*` e la PWA con fallback su `index.html`; **`/media/*` → 404** (il volume `media_data` non è montato in Caddy); header di sicurezza e access log (§8.1) |

**Memoria con l'agente (Sprint 91).** Una sessione di Chromium usa 400–900 MB. Il task la apre solo se `MemAvailable` del VPS è almeno `APPLY_MIN_FREE_MEMORY_MB` (1400); altrimenti la candidatura resta In coda e si riprova ogni minuto, fino a `APPLY_QUEUE_MAX_WAIT_HOURS` (24), poi "Non riuscita". Se le candidature restano spesso in attesa (log del `worker-apply`: `waiting_memory`) il VPS va ingrandito (il committente è d'accordo). L'immagine del backend con Chromium pesa circa 2,5 GB (+1,7 GB): controllare lo spazio su disco prima della build (`df -h /`, `docker system df`).

`web`, `worker`, `worker-apply` e `beat` girano come utente non privilegiato `app` (**uid 1000**, `backend/Dockerfile`, Sprint 66): codice di root in sola lettura, scrivibili solo `/app/staticfiles`, `/app/mediafiles` e `/app/backups` (volume `local_backups` dei backup locali, montato su `web` e `worker`, Sprint 67). Tutti i servizi hanno la rotazione dei log Docker (`json-file`, 5 × 10 MB per container).

Perché `--timeout 1800` e 4 worker gunicorn: la **raccolta manuale** ("Collect now") esegue raccolta + scoring in sincrono dentro la richiesta HTTP (fino a ~100 job, scoring in parallelo con `SCORING_CONCURRENCY=5`); con il timeout di default i worker venivano uccisi a metà lasciando job senza punteggio (Sprint 45). Stesso rischio per generazione CV/cover letter (Sprint 44). Dallo Sprint 84 `--max-requests 300 --max-requests-jitter 60`: ogni worker riparte dopo 300–360 richieste, perché la sua memoria cresce nel tempo (il 2026-11-17, dopo 25 ore, `web` occupava 1,25 GiB con worker da 230 a 430 MB). Con worker sync la ripartenza avviene solo dopo aver finito la richiesta in corso: le operazioni lunghe non vengono interrotte; il jitter evita che i 4 worker ripartano insieme.

Dipendenze di sistema nell'immagine backend (`backend/Dockerfile`): librerie Pango/Cairo per WeasyPrint, `postgresql-client` (`pg_dump`/`pg_restore` per backup/ripristino), **`fonts-crosextra-caladea`** (font compatibile Cambria usato dal template CV — senza, Pango ricade su DejaVu; Sprint 52).

Servizi esterni:
- **AWS Bedrock** (Claude) — scoring, generazione CV/cover letter/messaggi, chat degli editor, parsing CV in onboarding.
- **Apify** — actor `cheap_scraper~linkedin-job-scraper` per la raccolta offerte (pay-per-result, minimo 150 risultati fatturati per chiamata).
- **LinkedIn guest API** (`jobs-guest/jobs/api/jobPosting/{id}`, nessuna chiave) — import di un job da URL. Dallo Sprint 92 non si usa più per il link al modulo delle candidature.
- **Apify Google Search** (Sprint 92) — actor `apify~google-search-scraper` (`APIFY_GOOGLE_ACTOR`) con la stessa chiave `APIFY_API_TOKEN` delle raccolte: trova il sito carriere delle aziende per la ricerca del modulo (solo nome dell'azienda e titolo). Condivide il credito mensile con le raccolte: sopra `LINK_APIFY_STOP_PERCENT` (90 %) del credito la ricerca salta Google; in Admin → Form link searches il credito del mese, con un avviso oltre l'80 %.
- **Nominatim (OpenStreetMap)** — autocomplete città, nessuna chiave.
- **Web Push** (VAPID) — notifiche, nessun servizio a pagamento.
- **Gmail SMTP** (Sprint 67) — email di servizio (verifica dell'indirizzo, recupero password, conferma di cancellazione), inviate dal worker Celery. Facoltativo: senza credenziali l'app funziona senza email (§3).

## 2. Provisioning una tantum del VPS

```
./docker/vps-setup.sh
```

Installa e attiva `unattended-upgrades`. Docker Engine + Compose vanno installati a parte.

**Attenzione alle porte 80/443:** sul VPS non devono girare altri stack che le pubblicano. Incidente reale (17/10/2026): dopo un riavvio del server, un vecchio stack di prototipo (n8n + Traefik, `restart: always`) ha preso le porte 80/443 prima di Caddy (`unless-stopped`) → sito in 404. Risolto con `docker compose down` su quello stack (volumi preservati, container rimossi). Dopo ogni riavvio del VPS verificare con `ss -tlnp | grep -E ':80 |:443 '` e `docker ps -a` che le porte siano di `app-apply-caddy-1`.

## 3. Configurazione (`.env`)

Copiare `.env.example` in `.env` alla radice del repo sul VPS e compilare. `.env` non è mai committato. Chiavi:

| Gruppo | Chiavi | Note |
|---|---|---|
| Django | `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` | Host = dominio reale; origins = `https://<dominio>`. Dallo Sprint 66 `DJANGO_DEBUG` mancante = `false`, e con `DEBUG=false` l'avvio fallisce se `DJANGO_SECRET_KEY` è vuota o contiene "insecure" |
| Admin | `DJANGO_ADMIN_PATH` (default `admin/`, con "/" finale) | Sprint 66. Letta da Django **e** dal container `caddy` (`docker-compose.prod.yml` la passa a entrambi dal `.env`): Caddy inoltra a Django solo quel path. Un path non standard riduce i tentativi automatici; il valore reale non va scritto nel repository |
| Registrazione | `REGISTRATION_INVITE_CODE` | Sprint 66. Se valorizzato la registrazione richiede questo codice (da comunicare ai tester); vuoto = registrazione aperta |
| Titolare del trattamento | `LEGAL_CONTROLLER_NAME`, `LEGAL_CONTROLLER_EMAIL`, `LEGAL_CONTROLLER_ADDRESS` (facoltativo) | Sprint 67. Mostrati nelle pagine pubbliche `/privacy` e `/terms` (via `GET /api/legal/`). **Solo nel `.env`, mai nel repository.** Se nome o email mancano le pagine mostrano l'avviso "dati del titolare da completare" |
| Email | `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`, `EMAIL_HOST` (`smtp.gmail.com`), `EMAIL_PORT` (587), `EMAIL_USE_TLS` (true), `PUBLIC_BASE_URL` | Sprint 67. `EMAIL_HOST_PASSWORD` è una **password per le app** dell'account Google (richiede la verifica in due passaggi; gli spazi sono ignorati). `DEFAULT_FROM_EMAIL` vuota = `EMAIL_HOST_USER`. `PUBLIC_BASE_URL` (link nelle email) vuota = `https://$DOMAIN`. **Senza utente/password**: nessuna email (warning nei log del worker), nuovi account già verificati, "Password dimenticata?" mostra "non disponibile", registrazione con email già usata → errore esplicito come prima |
| Cache | `REDIS_CACHE_URL` (default `redis://redis:6379/2`) | Sprint 66. Cache Django condivisa dai worker gunicorn |
| Database | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST=db`, `POSTGRES_PORT=5432` | |
| Celery | `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Redis del compose |
| AI (Bedrock) | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_BEDROCK_REGION`, `BEDROCK_SCORING_MODEL`, `BEDROCK_CV_GENERATION_MODEL`, `BEDROCK_CV_PARSING_MODEL` | Scoring su Haiku 4.5, generazione e parsing su Opus 5. Dallo Sprint 67 **in UE**, come dichiarato nell'informativa: `AWS_BEDROCK_REGION=eu-central-1` e profili di inferenza `eu.anthropic.claude-haiku-4-5-20251001-v1:0` / `eu.anthropic.claude-opus-5` (instradamento solo verso regioni AWS dell'UE; vanno abilitati in Bedrock → Model access nella regione di Francoforte). Sono anche i default del codice. L'API Anthropic diretta non è più usata (dal 18/08/2026) |
| Agente delle candidature (Sprint 91) | `BEDROCK_APPLY_MODEL` (`eu.anthropic.claude-sonnet-5-5`), `APPLY_DAILY_LIMIT` (10), `APPLY_MIN_FREE_MEMORY_MB` (1400), `APPLY_QUEUE_MAX_WAIT_HOURS` (24), `APPLY_SAFETY_MAX_STEPS` (300), `APPLY_SAFETY_MAX_MINUTES` (45), `APPLY_SAFETY_MAX_COST_USD` (10) | Facoltative, default tra parentesi. Il modello va abilitato in Bedrock come gli altri (verificato con una chiamata il 2026-12-07). Le `APPLY_SAFETY_*` sono reti contro i cicli, larghe per la fase di prova (0 = spenta). Si applicano ricreando anche `worker-apply` |
| Ricerca del modulo (Sprint 92) | `BEDROCK_LINK_MODEL` (`eu.anthropic.claude-haiku-5-5`), `LINK_SEARCH_ENABLED` (true), `LINK_CACHE_DAYS` (30), `LINK_MAX_GOOGLE_QUERIES` (5), `LINK_NAV_MAX_STEPS` (15), `LINK_NAV_MAX_SECONDS` (90), `LINK_SEARCH_MAX_SECONDS` (420), `LINK_PAGE_PAUSE_SECONDS` (2), `APIFY_GOOGLE_ACTOR` (`apify~google-search-scraper`), `APIFY_WARN_PERCENT` (80), `LINK_APIFY_STOP_PERCENT` (90) | Facoltative, default tra parentesi. Con `LINK_SEARCH_ENABLED=false` le candidature esterne vanno subito in "Serve il link". Si applicano ricreando `worker-apply` (e `web` per l'Admin) |
| Observability AI (Langfuse) | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | Sprint 89. Con le due chiavi valorizzate ogni chiamata AI è una trace su Langfuse (prompt, risposta, token, costo, latenza); vuote = disattivato. `LANGFUSE_BASE_URL=https://cloud.langfuse.com` (regione UE). Chiavi dal progetto Langfuse → Settings → API Keys, mai nel repository |
| Fonte offerte | `APIFY_API_TOKEN` | Unica variabile letta dal codice (altre varianti nel `.env` sono ignorate) |
| Login Google | `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` | **Oggi vuote in produzione** → login Google non attivo e, dallo Sprint 67, pulsante nascosto (compare solo con `GOOGLE_OAUTH_CLIENT_ID` valorizzato). Non valorizzarle prima di aver completato il flusso (sessione → token, accettazioni legali) |
| Push | `VAPID_PRIVATE_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_CLAIMS_EMAIL` | |
| Ricerche, tetti e screening (Sprint 86–87) | `SEARCH_FREE_MAX_SAVED` (1), `SEARCH_FREE_MAX_ACTIVE` (1), `SEARCH_PRO_MAX_SAVED` (100), `SEARCH_PRO_MAX_ACTIVE` (5); elementi per ricerca `SEARCH_FREE_MAX_ROLE_ITEMS` (1), `SEARCH_FREE_MAX_COMPANY_ITEMS` (5), `SEARCH_PRO_MAX_ROLE_ITEMS` (5), `SEARCH_PRO_MAX_COMPANY_ITEMS` (20); città `SEARCH_FREE_MAX_CITIES_PER_SEARCH` (5), `SEARCH_PRO_MAX_CITIES_PER_SEARCH` (10, anche per il lavoro dei desideri); tetto di job per chiamata `SEARCH_FREE_ROLE_MAX_RESULTS` (30), `SEARCH_FREE_COMPANY_MAX_RESULTS` (50), `SEARCH_PRO_ROLE_MAX_RESULTS` (100), `SEARCH_PRO_COMPANY_MAX_RESULTS` (150), `SEARCH_WISH_MAX_RESULTS` (30); job valutati al giorno `SCORING_FREE_DAILY_CAP` (30), `SCORING_PRO_DAILY_CAP` (150), `SCORING_WISH_DAILY_CAP` (30); dettagli sotto 6 al giorno `SCORE_DETAILS_FREE_DAILY_LIMIT` (10), `SCORE_DETAILS_PRO_DAILY_LIMIT` (30); `COLLECTION_WEEKEND_PAUSE` (true; false solo negli ambienti di prova) | Facoltative, default tra parentesi. Interi ≥ 1: un valore non valido blocca l'avvio di `web`/`worker`/`beat` con un messaggio. Si applicano con §4.2; abbassarli non spegne né cancella ricerche già oltre il nuovo limite (vale dalla prossima creazione o attivazione) |
| Prezzi extra (€) | `PRICE_MANUAL_CV_EXTRA` (1.50), `PRICE_IMPORT_EXTRA` (0.50), `PRICE_COVER_LETTER_EXTRA` (1.50), `PRICE_MANUAL_JOB_EXTRA` (0.50), `PRICE_REFERRAL_MESSAGE_EXTRA` (1.00), `PRICE_CV_DRAFT_CHAT_MESSAGE` (0.20), `PRICE_COVER_LETTER_DRAFT_CHAT_MESSAGE` (0.20) | Facoltative: tra parentesi il default in `config/settings.py` |
| Deploy | `DOMAIN`, `CADDY_EMAIL` | Solo `docker-compose.prod.yml` |
| Backup | `BACKUP_S3_ENDPOINT_URL`, `BACKUP_S3_BUCKET`, `BACKUP_S3_ACCESS_KEY`, `BACKUP_S3_SECRET_KEY`, `BACKUP_S3_REGION`, `BACKUP_LOCAL_DIR` (default `/app/backups`) | **S3 oggi vuote in produzione** → backup locale ruotato a 7 giorni (Sprint 67), vedi §6 |

Dopo una modifica a `.env` un `restart` **non basta**: i container vanno ricreati (§4.2).

## 4. Avvio e aggiornamento

### 4.1 Primo avvio / rilascio di una nuova versione

```
cd /root/App-apply
git pull                                   # oppure si lavora direttamente su main sul VPS
docker compose -f docker-compose.prod.yml up -d --build
```

`web` applica le migrazioni e `collectstatic` a ogni avvio; `frontend-build` ricompila la PWA nel volume e Caddy la serve subito. `web`, `worker`, `worker-apply` (dallo Sprint 91) e `beat` condividono la stessa immagine: dopo una modifica al backend vanno ricostruiti **tutti** (altrimenti i worker eseguono codice vecchio).

### 4.2 Applicare una modifica a `.env`

```
docker compose -f docker-compose.prod.yml up -d --force-recreate web worker worker-apply beat
```

Procedura completa con le verifiche in §7.6.

### 4.3 Verifica di coerenza dello stack (prima e dopo ogni intervento)

```
for c in $(docker ps -q); do docker inspect $c --format '{{.Name}} {{index .Config.Labels "com.docker.compose.project.config_files"}}'; done
```

Tutti i container `app-apply-*` devono riportare `.../docker-compose.prod.yml`. Vedi l'incidente del 17/08/2026 in `CLAUDE.md`.

### 4.4 Test

```
docker compose -f docker-compose.prod.yml build web
docker compose -f docker-compose.prod.yml run --rm --no-deps -e DJANGO_DEBUG=true -e REGISTRATION_INVITE_CODE= web python manage.py test --noinput   # suite backend (465 test, OK al 2026-11-14, Sprint 71)
docker compose -f docker-compose.prod.yml run --rm --no-deps web python manage.py makemigrations --check --dry-run
docker compose -f docker-compose.prod.yml run --rm --no-deps web python manage.py check --deploy                     # con DEBUG=false: nessun problema atteso
cd frontend && npm run test:e2e                                                     # Playwright (e2e/*.spec.js)
```

`run --rm --no-deps` usa l'immagine appena ricostruita senza toccare i container in esecuzione (si collega al `db` di produzione solo per creare/distruggere il database di test). Nei test la cache è una `DummyCache`: niente contatori su Redis. Dallo Sprint 67 i test ignorano le credenziali SMTP e il codice di invito del `.env` (email in memoria, task Celery eseguiti in linea) e il gate delle accettazioni legali è spento salvo nei test dedicati. Frontend senza toccare la PWA in produzione: `docker compose -f docker-compose.prod.yml build frontend-build` e poi `docker run --rm --entrypoint sh app-apply-frontend-build -c "npm run build && npx oxlint src"` (mai `run`/`up` del servizio `frontend-build`, che sovrascrive il volume servito da Caddy). Caddyfile: `docker run --rm -v $PWD/docker/caddy/Caddyfile.prod:/etc/caddy/Caddyfile:ro -e DOMAIN=example.com -e CADDY_EMAIL=a@example.com caddy:2-alpine caddy validate --config /etc/caddy/Caddyfile`.

`-e DJANGO_DEBUG=true` è necessario: con la configurazione di produzione (`DEBUG=false` → redirect HTTPS) il test client riceve 301 su tutte le chiamate API e circa 60 test falliscono senza che ci sia una regressione. Il database di test è separato (`test_<db>`), i dati di produzione non vengono toccati.

Con `REGISTRATION_INVITE_CODE` valorizzato in `.env` due test di registrazione (`accounts/test_security.py`) rispondono 400: aggiungere `-e REGISTRATION_INVITE_CODE=` al comando dei test. Per non condividere il server PostgreSQL di produzione (e il nome `test_<db>`) con altre esecuzioni in parallelo, si può usare un PostgreSQL usa e getta su una rete Docker dedicata, passando `POSTGRES_HOST`/`POSTGRES_PASSWORD` di quel container (procedura usata nello Sprint 68, `sprints/sprint-68.md`).

**Memoria (Sprint 81):** sul VPS (4 GB, con la produzione accanto) gli e2e vanno lanciati con un solo worker e il runner limitato (`docker run --memory=1400m … npx playwright test --workers=1`), mai insieme ai test backend: il 2026-11-15 tre browser in parallelo (WebKit compreso) e i test backend hanno esaurito la memoria e il kernel ha chiuso processi (la produzione non ne ha risentito). I test e2e usano i comandi `set_e2e_account` e `seed_e2e_jobs` per preparare account e job di prova. Contro un backend con `REGISTRATION_INVITE_CODE` valorizzato va passato lo stesso codice in `E2E_INVITE_CODE` (Sprint 70); le registrazioni via API presuppongono un backend senza invio email configurato (Sprint 67). Dallo Sprint 66 il login è limitato a 10 tentativi al minuto per IP: una suite e2e lunga lanciata contro lo stesso ambiente può ricevere 429.

### 4.5 Rilascio dello Sprint 66 (sicurezza) — passi una tantum, in ordine

Da eseguire a mano sul VPS, nella cartella del repository. Effetti visibili: **tutti gli utenti devono rifare il login** (i vecchi token vengono cancellati) e la registrazione richiede il codice di invito, se configurato.

1. **Backup locale** del database (§6, "Backup manuale locale").
2. **`.env`**: aggiungere `REGISTRATION_INVITE_CODE=<codice>` e, se si vuole spostare l'admin, `DJANGO_ADMIN_PATH=<path>/` (con "/" finale; da quel momento `/admin/` non risponde più). `REDIS_CACHE_URL` serve solo se diverso dal default.
3. **Build** delle immagini: `docker compose -f docker-compose.prod.yml build web worker beat frontend-build`.
4. **Fermare** i servizi applicativi: `docker compose -f docker-compose.prod.yml stop web worker beat`.
5. **Proprietario dei volumi** (i container ora girano come uid 1000; i volumi esistenti sono di root):
   ```
   docker run --rm -v app-apply_media_data:/m -v app-apply_static_data:/s alpine chown -R 1000:1000 /m /s
   ```
   I volumi creati da zero dopo questo sprint ereditano già il proprietario giusto dall'immagine.
6. **Avvio**: `docker compose -f docker-compose.prod.yml up -d`. `web` applica le migrazioni (`accounts/0007` `AuthToken`, `accounts/0008` cancella i vecchi token DRF, `cv/0009`, `profiles/0009`, `jobs/0016`), `frontend-build` ricompila la PWA, `caddy` viene ricreato (cambiano volumi e variabili) e carica il nuovo `Caddyfile.prod`. Se `caddy` non fosse stato ricreato: `docker compose -f docker-compose.prod.yml exec caddy caddy reload --config /etc/caddy/Caddyfile`.
7. **File media esistenti** (nomi casuali, foto ripulite dai metadati, eliminazione dei file non più referenziati):
   ```
   docker compose -f docker-compose.prod.yml exec web python manage.py secure_media_files --dry-run --delete-orphans   # solo elenco
   docker compose -f docker-compose.prod.yml exec web python manage.py secure_media_files                             # rinomina
   docker compose -f docker-compose.prod.yml exec web python manage.py secure_media_files --delete-orphans            # elimina gli orfani
   ```
   Il comando è idempotente: rilanciato, non rinomina di nuovo i file già sistemati.
8. **Verifiche**: coerenza dello stack (§4.3); `docker compose -f docker-compose.prod.yml exec web id` → `uid=1000(app)`; `curl -sI https://<dominio>/` mostra `strict-transport-security`, `content-security-policy`, `x-frame-options` e nessun header `server`; un vecchio URL `/media/...` risponde 404; dalla PWA: login, download di CV e cover letter, anteprima PDF negli editor (CSP), foto nel profilo; login all'admin sul path configurato; access log presente in `docker compose -f docker-compose.prod.yml exec caddy ls -la /var/log/caddy`.

### 4.6 Rilascio dello Sprint 67 (privacy e GDPR) — passi una tantum, in ordine

Effetti visibili: al prossimo accesso **tutti gli utenti esistenti vedono la schermata di accettazione** di informativa, termini ed età minima (gli utenti esistenti risultano già con email verificata); con l'email configurata i nuovi iscritti devono confermare l'indirizzo prima di accedere.

1. **Backup locale** del database e dei media (§6, "Backup manuale locale").
2. **Data di entrata in vigore**: se il rilascio non avviene il 14/11/2026, aggiornare `PRIVACY_DATE` e `TERMS_DATE` in `backend/apps/accounts/legal.py` alla data effettiva (è la data mostrata agli utenti) prima della build.
3. **`.env`** (valori reali solo lì):
   - `LEGAL_CONTROLLER_NAME`, `LEGAL_CONTROLLER_EMAIL` e, se si vuole, `LEGAL_CONTROLLER_ADDRESS`;
   - `EMAIL_HOST_USER` (indirizzo Gmail), `EMAIL_HOST_PASSWORD` (password per le app: Account Google → Sicurezza → Verifica in due passaggi → Password per le app), facoltativo `DEFAULT_FROM_EMAIL`; `PUBLIC_BASE_URL` solo se i link non devono puntare a `https://$DOMAIN`;
   - Bedrock UE: `AWS_BEDROCK_REGION=eu-central-1`, `BEDROCK_SCORING_MODEL=eu.anthropic.claude-haiku-4-5-20251001-v1:0`, `BEDROCK_CV_GENERATION_MODEL=eu.anthropic.claude-opus-5`, `BEDROCK_CV_PARSING_MODEL=eu.anthropic.claude-opus-5` (prima verificare in console che i profili `eu.` siano abilitati per le credenziali in uso).
4. **Build**: `docker compose -f docker-compose.prod.yml build web worker beat frontend-build`.
5. **Avvio**: `docker compose -f docker-compose.prod.yml up -d`. `web` applica `accounts/0009` (campi `email_verified`, `notifications_enabled`, tabella `LegalAcceptance`) e `accounts/0010` (utenti esistenti verificati); viene creato il volume `local_backups` (proprietario uid 1000 ereditato dall'immagine); `frontend-build` ricompila la PWA. Il `Caddyfile.prod` è cambiato (access log): se `caddy` non viene ricreato, `docker compose -f docker-compose.prod.yml exec caddy caddy reload --config /etc/caddy/Caddyfile`.
6. **Verifiche**:
   - coerenza dello stack (§4.3); `docker compose -f docker-compose.prod.yml exec worker ls -ld /app/backups` → proprietario `app`;
   - da browser senza login: `/privacy` e `/terms` in italiano e inglese, **senza** l'avviso "dati del titolare da completare";
   - accesso con un utente esistente → schermata di accettazione; dopo l'accettazione l'app funziona; in Impostazioni compaiono le versioni accettate;
   - registrazione di prova (con il codice di invito) → email di verifica ricevuta (controllare anche lo spam), link → "Indirizzo confermato", login; "Password dimenticata?" → email → nuova password;
   - Impostazioni → "Esporta i miei dati" scarica lo ZIP; eliminare l'account di prova → email di conferma;
   - backup locale lanciato a mano (§6) e file presenti in `/app/backups`;
   - una generazione o uno scoring riusciti (profili Bedrock `eu.`): in caso di errore i `RunLog` riportano il messaggio di Bedrock;
   - log del worker senza warning "Email non configurata".
7. **Comunicare ai tester** che al prossimo accesso dovranno accettare informativa e termini.
8. **Dopo 7 giorni**: eliminare dal VPS i dump manuali più vecchi in `backups/` del repository (es. `pre_*.dump`, `pre_sprint66_media.tgz`): contengono dati personali, non rientrano nella rotazione e l'informativa dichiara una conservazione dei backup di 7 giorni.

### 4.7 Rilascio dello Sprint 68 (lista job, scoring, raccolta) — passi una tantum, in ordine

Lo sprint contiene tre migrazioni `jobs/0017` (nuovi campi), `jobs/0018` (backfill della ricerca di provenienza) e `jobs/0019` (rimozione di `discarded_by_cap`). La **0019 si rifiuta di partire finché esistono job con `discarded_by_cap=True`**: per questo, prima di `up -d`, si applicano le migrazioni fino alla 0018 e si lanciano i comandi con un container usa e getta. Se si facesse subito `up -d`, `web` non partirebbe (errore esplicito della 0019 nei log): basta eseguire i passi 5–6 e rilanciare `up -d`.

1. **Backup locale** del database (§6, "Backup manuale locale"): i passi 6 e 7 eliminano e modificano dati.
2. **Build**: `docker compose -f docker-compose.prod.yml build web worker beat frontend-build`.
3. **Fermare** i servizi applicativi: `docker compose -f docker-compose.prod.yml stop web worker beat`.
4. **Migrazioni fino alla 0018**: `docker compose -f docker-compose.prod.yml run --rm --no-deps web python manage.py migrate jobs 0018`.
5. **Job del vecchio cap di intake** (decisione del committente: eliminarli con documenti e bozze):
   ```
   docker compose -f docker-compose.prod.yml run --rm --no-deps web python manage.py delete_discarded_by_cap_jobs            # dry-run: conteggi per stato e documenti collegati
   docker compose -f docker-compose.prod.yml run --rm --no-deps web python manage.py delete_discarded_by_cap_jobs --confirm
   ```
   Al 2026-11-14 (dump di prima dello Sprint 66) erano 988 job, nessuno con CV, cover letter, messaggi o bozze; uno era marcato "candidatura fatta". Un job da conservare va smarcato prima del `--confirm` (il campo non è più nel modello Django, quindi non da Admin): `docker compose -f docker-compose.prod.yml run --rm --no-deps web python manage.py dbshell -- -c "UPDATE jobs_job SET discarded_by_cap = false WHERE id = <id>;"`.
6. **Punteggi storici su scala 1–5** (×2, marcati con `score_rescaled_from_legacy`; idempotente):
   ```
   docker compose -f docker-compose.prod.yml run --rm --no-deps web python manage.py rescale_legacy_scores            # dry-run: quanti per valore
   docker compose -f docker-compose.prod.yml run --rm --no-deps web python manage.py rescale_legacy_scores --confirm
   ```
   Taglio di default 2026-09-24 21:00 UTC (passaggio reale alla scala 1–10, verificato sui dati: vedi `sprints/sprint-68.md`). Il dry-run segnala eventuali punteggi > 5 prima del taglio, che non vengono toccati.
7. **Avvio**: `docker compose -f docker-compose.prod.yml up -d` (`web` applica la `jobs/0019` e le migrazioni non ancora applicate; `frontend-build` ricompila la PWA).
8. **Facoltativo — job senza punteggio**: la raccolta successiva (automatica o manuale; fino allo Sprint 76 il ciclo notturno) li ritenta da sola (al massimo 3 fallimenti per job). Per farlo subito: `docker compose -f docker-compose.prod.yml exec web python manage.py retry_unscored_jobs --dry-run`, poi senza `--dry-run` (una chiamata AI per job).
9. **Verifiche**: coerenza dello stack (§4.3); in Admin la lista Job non ha più il filtro "discarded by cap", i job riscalati hanno `score_rescaled_from_legacy`; la mattina dopo, `RunLog` `collection` con le righe per gruppo e i contatori degli scarti.

### 4.8 Rilascio dello Sprint 70 (account, profilo, notifiche, frontend)

Nessuna migrazione, nessuna variabile d'ambiente nuova, nessun comando sui dati. Il cambio dell'email di accesso è disponibile solo con l'invio email configurato (Sprint 67, `EMAIL_HOST_USER`/`EMAIL_HOST_PASSWORD`).

1. **Build**: `docker compose -f docker-compose.prod.yml build web worker beat frontend-build`.
2. **Avvio**: `docker compose -f docker-compose.prod.yml up -d` (`frontend-build` ricompila la PWA).
3. **Prima volta dopo il rilascio**: le schede già aperte eseguono ancora il bundle precedente, che non conosce l'avviso "Nuova versione disponibile": vanno ricaricate una volta a mano (o chiuse e riaperte). Dai rilasci successivi l'avviso compare da solo (entro 30 minuti o al ritorno sulla scheda).
4. **Verifiche**: coerenza dello stack (§4.3); dalla PWA: Impostazioni con il titolo "Impostazioni", "I tuoi limiti di oggi" con contatori e prezzi, fuso orario modificabile; "Esci" (icona in alto a destra) da una pagina qualsiasi; Profilo con foto rimovibile, tecnologie e obiettivo; cambio email di prova (link al nuovo indirizzo, avviso al vecchio, login con il nuovo indirizzo dopo la conferma).

### 4.9 Rilascio dello Sprint 71 (testi del backend in it/en) e traduzioni

Nessuna migrazione, nessuna variabile d'ambiente nuova, nessun cambio alla build: il catalogo compilato `backend/locale/en/LC_MESSAGES/django.mo` è nel repository ed entra nell'immagine con il resto del codice (l'immagine non contiene `gettext`).

1. **Build**: `docker compose -f docker-compose.prod.yml build web worker beat frontend-build` (il `worker` serve per le notifiche e lo scoring in inglese, `frontend-build` perché la PWA invii `Accept-Language`).
2. **Avvio**: `docker compose -f docker-compose.prod.yml up -d`.
3. **Prima volta dopo il rilascio**: le schede aperte con il bundle precedente non mandano ancora `Accept-Language` e ricevono i messaggi in italiano (o nella lingua del browser, se italiano o inglese) finché non si aggiornano ("Nuova versione disponibile — Aggiorna", Sprint 70).
4. **Verifiche**: coerenza dello stack (§4.3); dalla PWA con interfaccia in inglese un login con password errata mostra "Invalid credentials.", in italiano "Credenziali non valide."; il Django Admin resta in italiano. Da shell: `curl -s -H 'Accept-Language: en' -H 'Content-Type: application/json' -d '{"email":"x@example.com","password":"x"}' https://$DOMAIN/api/accounts/login/`.

**Aggiungere o modificare un testo rivolto all'utente** (regola in `CLAUDE.md`): marcarlo con `gettext` (`_("…")`, msgid in italiano, segnaposto con nome `%(nome)s`), poi rigenerare `.po` e `.mo` in un container usa e getta con `gettext` installato, dalla radice del repository:

```
docker compose -f docker-compose.prod.yml build web
docker run --rm -u root -v "$PWD/backend:/app" -e DJANGO_DEBUG=true app-apply-web sh -c "
  apt-get update -qq && apt-get install -y -qq --no-install-recommends gettext >/dev/null &&
  python manage.py makemessages -l en --add-location=file --no-obsolete --ignore=staticfiles --ignore=mediafiles --ignore=backups &&
  python manage.py compilemessages -l en --ignore=staticfiles --ignore=mediafiles --ignore=backups"
```

Poi completare in `backend/locale/en/LC_MESSAGES/django.po` le voci con `msgstr ""` e togliere i `#, fuzzy` (makemessages propone in automatico traduzioni di frasi simili, spesso sbagliate: vanno controllate e il flag rimosso), rilanciare lo stesso comando per ricompilare il `.mo` e committare entrambi i file. `apps/common/test_i18n.py` fallisce se restano voci vuote o fuzzy o se il `.mo` non corrisponde al `.po`. Il comando non usa il database e scrive solo in `backend/locale/`; i file creati da root nel bind mount vanno eventualmente riassegnati all'utente del repository.

### 4.10 Rilascio dello Sprint 77 (raccolta automatica Pro, niente ciclo notturno) — passi una tantum, in ordine

Migrazioni: `accounts/0011` e `0012` (campi della raccolta automatica; dallo Sprint 81 `0012` **non attiva nulla**: l'automatica parte spenta per tutti, Pro compresi, e ogni Pro la accende da sé), `jobs/0021` e `0022` (**toglie il PeriodicTask del ciclo notturno delle 02:00** e crea "Raccolte automatiche Pro (ogni 15 minuti)"), `notifications/0003` (**toglie la notifica delle 10:00**). Nessuna variabile d'ambiente nuova. L'informativa passa alla versione 1.1: tutti gli utenti la riaccettano al primo accesso.

1. **Prima:** backup del database (§6) e verifica di coerenza dello stack (§4.3). Rilasciare in un orario lontano dalle 02:00 (nessun ciclo notturno in corso) e possibilmente dopo le 02:00 del giorno, così il giorno del rilascio resta coperto dal ciclo notturno appena girato. Avvisare i Pro che la raccolta automatica va attivata (non è preimpostata).
2. **Build e avvio** di `web`, `worker`, `beat` e `frontend-build` da `docker-compose.prod.yml` (§4.1): le migrazioni partono con il `web`. Il `beat` (`DatabaseScheduler`) legge i PeriodicTask aggiornati da solo; riavviarlo comunque con gli altri.
3. **Verifiche:** Django Admin → *Periodic tasks*: presenti "Raccolte automatiche Pro (ogni 15 minuti)", "Promemoria di inattività" e il backup; assenti "Ciclo notturno…" e "Notifica mattutina…". Admin → *Users*: "auto collection enabled" spento per tutti. Quando un Pro la attiva, il giorno dopo all'orario scelto: `RunLog` `collection` (SUCCESS, o SKIPPED se aveva già raccolto a mano).
4. **Ritorno indietro** (solo se necessario, prima che i Pro cambino le impostazioni): `migrate jobs 0021` e `migrate notifications 0002` ricreano il ciclo delle 02:00 e la notifica delle 10:00 (il codice va riportato alla versione precedente, perché i task vecchi non esistono più nella nuova).

### 4.11 Rilascio dello Sprint 84 (ricerche su più città, modalità, lavoro dei desideri) — passi una tantum, in ordine

Migrazioni: `searches/0004` (aggiunge `cities`, `work_mode`, `is_wish` e la tabella `JobWish`; **copia la città di ogni ricerca in `cities` e rimuove la colonna `city`**; un paese vuoto è ricavato dalle altre ricerche con la stessa città) e `jobs/0024` (`work_mode` e `is_wish_match` sui job, `work_modes` sui filtri salvati; solo campi nuovi con default). Nessuna variabile d'ambiente nuova (la derivazione delle keyword del desiderio usa `BEDROCK_SCORING_MODEL`). L'informativa passa alla versione **1.2**: tutti gli utenti la riaccettano al primo accesso.

1. **Prima:** backup del database (§6) e verifica di coerenza dello stack (§4.3), in un orario senza raccolte automatiche dei Pro in corso. La migrazione è stata provata su una copia del backup di produzione (tutte le ricerche con una città, nessun paese vuoto).
2. **Build e avvio** di `web`, `worker`, `beat` e `frontend-build` da `docker-compose.prod.yml` (§4.1): le migrazioni partono con il `web`. Riavviare anche `worker` e `beat` (codice di raccolta e scoring nuovo).
3. **Verifiche:** Impostazioni → Ricerche salvate: ogni ricerca mostra "città · paese" e lo stato di prima; "Città attive n di 50" per i Pro. Alla prima raccolta dopo il rilascio: `RunLog` `collection` con i gruppi "tipo · città, paese" (eventualmente con la modalità) e job con `work_mode` valorizzato.
4. **Ritorno indietro** (solo se necessario): `migrate searches 0003` rimette `city` (= prima città di `cities`; le città oltre la prima, il desiderio e le modalità si perdono) e `migrate jobs 0023`; poi il codice della versione precedente.

### 4.12 Rilascio dello Sprint 87 (sezione Ricerche, ricerche compatte, tetti, weekend) — passi una tantum, in ordine

Migrazioni: `accounts/0013` (versione delle novità chiuse: gli utenti già registrati partono da 0 e vedono il pop-up), `jobs/0025` (`Job.score_details_pending`, `DailyQuota.score_details_count`), `searches/0005` (nome, elementi, tutto il paese; copia di `keywords` in `items`), **`searches/0006` (unisce le ricerche: Pro con stesso tipo, paese e modalità, attive e spente separatamente, al massimo 5 attive; Free tutte spente; job e filtri salvati ricollegati alla ricerca che resta)** e `searches/0007` (toglie `keywords`). Provate su una copia del backup di produzione del 2026-12-05: Pro da 65 a 24 ricerche (al massimo 5 attive per utente), Free 9 tutte spente, nessun job collegato a una ricerca cancellata. Variabili nuove tutte facoltative (§3). L'informativa non cambia.

1. **Prima:** credito della fonte disponibile e nuova chiave in `.env` (`APIFY_API_TOKEN`, mai nel repository), **senza riavviare** `web`, `worker` e `beat` (con il codice vecchio partirebbero raccolte con i limiti vecchi e senza blocco del weekend). Chiamata di prova fatta il 2026-12-05 con un comando una tantum (`docker compose -f docker-compose.prod.yml run --rm --no-deps -T … web`, chiave dal `.env`, nessun container attivo toccato): esiti nella scheda dello Sprint 87.
2. **Backup** del database (§6) e verifica di coerenza dello stack (§4.3), senza raccolte in corso (meglio di sabato o domenica, quando le raccolte non partono). Nel `.env` impostare `BEDROCK_SCORING_MODEL=eu.anthropic.claude-haiku-5-5` (scoring con Haiku 5.5, decisione del committente).
3. **Build e avvio** di `web`, `worker`, `beat` e `frontend-build` da `docker-compose.prod.yml` (§4.1): le migrazioni partono con il `web`.
4. **Verifiche:** sezione Ricerche (4ª voce della barra) con "n di 5 attive"; Admin → Saved searches: elementi uniti, al massimo 5 attive per utente Pro, nessuna attiva per i Free; al primo accesso compare il pop-up delle novità. Alla prima raccolta (da lunedì): `RunLog` `collection` con una riga per ricerca, `ricevuti`, `doppioni_titolo`, `scartati_seniority`, `oltre_tetto`, `valutati` e i token dello scoring.
5. **Ritorno indietro** (solo se necessario): `migrate searches 0004` rimette `keywords` (= primo elemento) ma **non separa le ricerche unite** (per tornare alle ricerche di prima serve il backup del punto 2); poi `migrate jobs 0024`, `migrate accounts 0012` e il codice della versione precedente.

### 4.13 Rilascio dello Sprint 89 (Langfuse)

Nessuna migrazione. Nuova dipendenza `langfuse` (immagine da ricostruire) e variabili `LANGFUSE_*` (§3).

1. Nel `.env` le tre variabili `LANGFUSE_*`.
2. **Build e avvio** di `web`, `worker` e `beat` da `docker-compose.prod.yml` (§4.1).
3. **Verifica:** `docker compose -f docker-compose.prod.yml exec web python -c "from langfuse import Langfuse; print(Langfuse().auth_check())"` stampa `True`; dopo una qualsiasi azione AI la trace compare in Langfuse → Tracing. Le trace lette via API usano `GET /api/public/v2/observations` (la vecchia `/api/public/traces` risponde 410 dal 2026-11-16).

### 4.14 Rilascio dello Sprint 90 (piano Executive, Candidature in fase manuale)

Migrazioni: `accounts/0015` (valore `executive` del piano), `jobs/0026` (`Job.apply_type`, vuoto per i job già raccolti), `applications/0001` (tabelle delle candidature) e `applications/0002` (una candidatura **Inviata** per ogni job già "Candidatura fatta", con la data della marcatura; all'indietro le toglie). Nessuna variabile nuova, nessuna dipendenza nuova. **Informativa 1.3**: al primo accesso dopo il rilascio tutti gli utenti la riaccettano.

1. **Backup** del database (§6) e verifica di coerenza dello stack (§4.3), senza raccolte in corso.
2. **Build e avvio** di `web`, `worker`, `beat` e `frontend-build` da `docker-compose.prod.yml` (§4.1). Il `worker` va ricostruito anche lui: esegue il nuovo task `apps.cv.tasks.generate_cv_in_background` (CV "Generalo tu").
3. **Verifiche:** `showmigrations applications` con le due migrazioni applicate; in Admin → Job applications tante righe `manual_mark` quanti i job "Candidatura fatta"; barra a 5 voci; con un utente Executive (§7.5) swipe a destra, "Generalo tu" che si spunta da solo (log del `worker`), risposte standard; Free e Pro vedono la sezione bloccata.
4. **Ritorno indietro** (solo se necessario): `migrate applications zero`, `migrate jobs 0025`, `migrate accounts 0014` (prima riportare a `pro` gli eventuali utenti `executive`) e il codice della versione precedente.

### 4.15 Rilascio dello Sprint 91 (candidatura automatica con agente)

Migrazioni: `applications/0003_agent` (stati e campi dell'agente, solo schema), `applications/0004_dispatch_schedule` (task periodico "Candidature in coda (ogni 15 minuti)"), `jobs/0027` (tipo `job_application` dei `RunLog`). Nuova dipendenza **Playwright + Chromium** nell'immagine (circa +1,7 GB) e nuovo servizio **`worker-apply`**. Variabili nuove facoltative (§3). **Informativa 1.4**: al primo accesso tutti la riaccettano.

1. **Spazio e memoria:** `df -h /` con almeno 5 GB liberi (build con la vecchia immagine ancora presente); nessuna raccolta in corso. **Backup** del database (§6) e coerenza dello stack (§4.3).
2. Nel `.env`, se servono valori diversi dai default, le variabili `BEDROCK_APPLY_MODEL` e `APPLY_*`.
3. **Build** (una alla volta, il VPS ha 1 vCPU): `docker compose -f docker-compose.prod.yml build web` (le altre usano la stessa immagine), poi `build frontend-build`.
4. **Avvio:** `docker compose -f docker-compose.prod.yml up -d web worker worker-apply beat frontend-build`. Le migrazioni partono con il `web`; il `beat` legge il nuovo PeriodicTask da solo.
5. **Verifiche:**
   - coerenza dello stack (§4.3) anche per `worker-apply`; `docker compose -f docker-compose.prod.yml logs worker-apply` con `apply@… ready` e la coda `apply`;
   - `docker compose -f docker-compose.prod.yml exec worker-apply python -c "from playwright.sync_api import sync_playwright; p=sync_playwright().start(); b=p.chromium.launch(); print(b.version); b.close(); p.stop()"` stampa la versione di Chromium;
   - in Admin → Periodic tasks "Candidature in coda (ogni 15 minuti)" attivo;
   - prima candidatura reale **solo da un account Executive di prova del committente**, su un annuncio scelto da lui: controllare che il link al modulo sia stato letto (Admin → Job applications, campo `form_host`), lo stato fino a "Pronta da inviare" e il costo della trace `apply_agent` in Langfuse. Il formato della pagina pubblica di LinkedIn da cui si legge il link non è stato verificato su una pagina reale prima del rilascio.
6. **Ritorno indietro** (solo se necessario): fermare `worker-apply`, `migrate applications 0002` e `migrate jobs 0026` (le candidature negli stati dell'agente vanno prima riportate a `to_complete` o `manual_required` da Admin), codice della versione precedente.

### 4.16 Rilascio dello Sprint 92 (link al modulo dell'azienda)

Migrazione `applications/0005_link_search` (stato `needs_link`, campi del link, tabelle `CompanyCareerSite` e `FormLinkSearch`; solo schema). Nessuna dipendenza nuova, nessun servizio nuovo: la ricerca gira nel `worker-apply`. Variabili nuove facoltative (§3). **Informativa 1.5**: al primo accesso tutti la riaccettano.

1. **Backup** del database (§6) e coerenza dello stack (§4.3); nessuna raccolta in corso.
2. Nel `.env`, se servono valori diversi dai default, le variabili `BEDROCK_LINK_MODEL`, `LINK_*` e `APIFY_*` (la chiave Apify è già quella delle raccolte). `BEDROCK_LINK_MODEL` va abilitato in Bedrock come gli altri (è lo stesso Haiku 5.5 dello scoring).
3. **Build** (una alla volta): `docker compose -f docker-compose.prod.yml build web worker worker-apply beat` (stesso Dockerfile ma **un'immagine per servizio**: con il solo `build web` gli altri ripartono con il codice vecchio; dopo la prima build le altre usano la cache e durano pochi secondi), poi `build frontend-build`.
4. **Avvio:** `docker compose -f docker-compose.prod.yml up -d web worker worker-apply beat frontend-build`.
5. **Verifiche:** coerenza dello stack; Admin → Company career sites e Form link searches raggiungibili, con il credito Apify del mese; prima ricerca reale **solo da un account Executive di prova del committente** su un annuncio scelto da lui: esito e costi in Admin → Form link searches, log del `worker-apply` (`find_form_link`). Facoltativo: aggiungere in Admin i siti carriere fissi dei grandi portali (righe `fixed`).
6. **Ritorno indietro** (solo se necessario): riportare da Admin le candidature `needs_link` a `manual_required`, poi `migrate applications 0004` e codice della versione precedente.

### 4.17 Rilascio dello Sprint 93 (correzioni delle candidature)

Migrazione `applications/0006_sprint93_link_kind` (campi `link_kind` e `careers_url` della candidatura, motivi `unreadable` e `certificate`, esiti `posting` e `unreadable` e campo `certificate` di `FormLinkSearch`; solo schema). Nessuna dipendenza nuova (i certificati intermedi si leggono con `cryptography`, già presente), nessun servizio nuovo, informativa invariata (1.5): la connessione non verificata si usa solo per leggere pagine pubbliche, mai per mandare dati dell'utente. Cambia il default di `LINK_MAX_GOOGLE_QUERIES` da 3 a **5** (query nelle lingue nazionali per la Svizzera): se nel `.env` c'è un valore, va aggiornato a mano.

**R2** — migrazione `applications/0009_sprint95_session_expired` (solo le scelte: motivo `session_expired`). Il codice di verifica passa solo dalla cache Redis già presente (chiave `apply-code:<id>`, durata 10 minuti), mai nel database: nessuna variabile o servizio nuovo. Durante l'attesa del codice o della conferma il `worker-apply` resta occupato da quella candidatura (al massimo 10 minuti per attesa, le altre aspettano in coda). Informativa invariata (1.5): il codice è una risposta a una domanda del modulo (punto "Compilazione automatica") e non viene conservato.

**R3** — nessuna migrazione, variabile, servizio o testo nuovo: solo il codice della ricompilazione dell'invio (`agent.py`, `browser.py`).

**R4** — come R3: solo `browser.py` (banner dei cookie chiuso quando una scelta non cambia stato).

**R5** — come R3: solo `package.py` (nome breve dei file caricati nei moduli).

**R6** — come R3: solo `agent.py` (riepilogo finale senza campi accettato come pagina d'invio).

**R7** — come R3: solo `agent.py` (ripulitura del piano di ripresa, domande con etichette ripetute).

**R8** — come R3: solo `browser.py` e `agent.py` (date a mese e anno dal calendario, prompt sui campi riempiti dal portale).

**R9 — accessi ai portali (Parte 4, strada A)** — migrazione `applications/0010_sprint95_portal_credentials` (modello `PortalCredential`, motivo `login_rejected`); **informativa 1.6** (gli utenti la riaccettano al prossimo accesso); variabile nuova `PORTAL_CREDENTIALS_KEY` (chiave Fernet, vuota = funzione spenta, pagina "Accessi ai portali" con il solo avviso). Prima del rilascio la chiave si aggiunge al `.env` senza stamparla:

```
docker run --rm app-apply-web python -c "from cryptography.fernet import Fernet; print('PORTAL_CREDENTIALS_KEY=' + Fernet.generate_key().decode())" >> .env
```

La chiave **non si cambia**: con una chiave nuova gli accessi salvati non si leggono più (gli utenti li devono salvare di nuovo). Il backup del database contiene solo la forma cifrata; la chiave sta solo nel `.env` (conservarne una copia fuori dal server, in un posto sicuro, se si vuole poter ripristinare gli accessi da un backup).

**R10** — come R3: solo `agent.py`, `link_finder.py` e `navigate.js` (pagine di verifica nella compilazione, pagine di ricerca delle offerte).

**R11** — come R3: solo `browser.py` e `link_finder.py` (verifica del CDN sulle richieste di dati della pagina).

**R12** — come R3: solo `agent.py` (pagina di revisione e invio con un link d'invio).

**R13** — come R3: solo `agent.py` (prompt e avviso sui dati del riepilogo presi dal profilo del portale).

**R14** — come R3: solo `agent.py` (salvataggio della modifica del profilo, invio solo dalla pagina di revisione e invio).

**R15** — come R3: solo `agent.py` (clic finale solo sulla pagina e sull'offerta della compilazione). Le candidature già "Pronte" prima di R15 non hanno il controllo: con un ritorno alla candidatura da una ricerca si ricompilano (§7.9).

**R16** — migrazione `applications/0011_sprint95_next_step` (solo le scelte del motivo); `agent.py`, `tasks.py` e il frontend (testo del motivo). Build di tutti i servizi, compreso `frontend-build`.

1. **Backup** del database (§6) e coerenza dello stack (§4.3); nessuna raccolta, ricerca del modulo o candidatura in corso.
2. **Build** come §4.16 punto 3 (`web worker worker-apply beat`, poi `frontend-build`), **avvio** come §4.16 punto 4.
3. **Verifiche:** coerenza dello stack; `0006` applicata; Admin → Form link searches con la colonna e il filtro "certificate" e il riepilogo dei certificati; lista Candidature con "Aggiorna" e la riga "Aggiornata alle …". Prima ricerca reale solo da un account Executive di prova del committente.
4. **Ritorno indietro** (solo se necessario): `migrate applications 0005` e codice della versione precedente (le candidature con i motivi nuovi tornano con il motivo grezzo, da sistemare in Admin).

### 4.18 Rilascio dello Sprint 94 (doppio invio, memoria, iframe, pagine di errore)

Migrazione `applications/0007_sprint94_not_received` (solo le scelte del motivo: `not_received`). Nessuna dipendenza, variabile d'ambiente o servizio nuovo; informativa invariata (1.5): il browser scarica meno risorse (niente immagini e font), l'iframe di un ATS riceve gli stessi dati che riceverebbe il modulo sul suo sito.

1. **Backup** del database (§6) e coerenza dello stack (§4.3); nessuna raccolta, ricerca del modulo o candidatura in corso (stati `queued`, `running`, `submitting`; `link_state` `searching`/`checking`).
2. **Build** di tutti i servizi da `docker-compose.prod.yml` (`web worker worker-apply beat`, poi `frontend-build`), una alla volta; **avvio** con `up -d`.
3. **Verifiche:** coerenza dello stack; `0007` applicata; `worker-apply` pronto sulla coda `apply`; home, API e Admin 200; nessun errore nei log. Le candidature già in "invio non confermato" mostrano subito la domanda "È arrivata l'email di conferma?".
4. **Ritorno indietro** (solo se necessario): candidature con motivo `not_received` da riportare a `failed`/`error` in Admin, `migrate applications 0006` e codice della versione precedente.

### 4.19 Rilasci dello Sprint 95 (candidature automatiche che partono davvero)

Solo per lo Sprint 95 il committente ha autorizzato rilasci tra un tentativo e l'altro delle candidature di prova; la procedura è sempre questa.

**R1** — migrazione `applications/0008_sprint95_reasons` (solo le scelte: motivi `unreachable`, `posting_closed`, esito `closed`). Nessuna dipendenza, variabile d'ambiente o servizio nuovo; informativa invariata (1.5): il browser lascia caricare i widget anti-robot che il modulo usa per il proprio invio (senza risolverli) e chiude i banner dei cookie preferendo "Rifiuta".

1. **Backup** del database (§6) e coerenza dello stack (§4.3); nessuna raccolta, ricerca del modulo o candidatura in corso (stati `queued`, `running`, `submitting`; `link_state` `searching`/`checking`; `celery inspect active` vuoto).
2. **Tag** delle immagini attuali (`app-apply-<servizio>:pre-sprint95-rN`), fast-forward di `main`, **build** di `web worker worker-apply beat` una alla volta, poi `frontend-build`; **avvio** con `up -d`.
3. **Verifiche:** coerenza dello stack; migrazione applicata; `worker-apply` pronto sulla coda `apply`; home, API e Admin 200; nessun errore nei log.
4. **Ritorno indietro** (solo se necessario): candidature con i motivi nuovi da riportare a `failed`/`error` in Admin, `migrate applications 0007` (R1) o `0008` (R2), immagini `pre-sprint95-rN`.

## 5. Task schedulati (Celery Beat, `DatabaseScheduler`)

Creati da migrazioni dati (modificabili da Django Admin → Periodic tasks):

| Task | Quando | Migrazione |
|---|---|---|
| Raccolte automatiche Pro — `apps.jobs.tasks.run_automatic_collections`: avvia nel worker la raccolta dei Pro con l'automatica attiva quando, nel loro fuso, arriva l'orario scelto (una volta per giorno locale; consuma la quota di una raccolta al giorno) | ogni 15 minuti | `jobs/0022_replace_nightly_cycle_schedule` (che ha tolto il ciclo notturno delle 02:00, `jobs/0003`) |
| Promemoria di inattività (7 giorni) | ogni 15 minuti | `notifications/0002_schedule_notification_tasks` (la notifica mattutina della stessa migrazione è stata tolta da `notifications/0003`) |
| Backup giornaliero database + media (S3 se configurato, altrimenti locale ruotato a 7 giorni) | 03:30 Europe/Rome | `common/0001_schedule_backup` |
| Candidature in coda — `apps.applications.tasks.dispatch_queued_applications` (Sprint 91): manda al `worker-apply` le candidature in coda del giorno o perse dalla coda, avvia quelle pronte, chiude le compilazioni ferme da 2 ore, cancella screenshot e piani scaduti (90/30 giorni); dallo Sprint 92 rimanda al worker anche le ricerche del modulo perse | ogni 15 minuti | `applications/0004_dispatch_schedule` |

## 6. Backup e ripristino

Il task `apps.common.tasks.backup_database` (03:30) esegue `pg_dump -Fc` + archivio dei file media:
- **con `BACKUP_S3_*` configurato** li carica sul bucket S3-compatibile (fuori dal VPS); la conservazione si regola con le regole del bucket;
- **senza S3 (situazione attuale, Sprint 67)** li scrive nel volume Docker `local_backups`, montato in `/app/backups` su `web` e `worker`: `db-AAAA-MM-GG.dump` e `media-AAAA-MM-GG.tar.gz` (file `0600`, cartella `0700`, uid 1000). A ogni esecuzione cancella i backup con data più vecchia degli **ultimi 7 giorni** (`BACKUP_LOCAL_KEEP_DAYS`), come dichiarato nell'informativa privacy. La rotazione considera solo i file con quel formato di nome: copie con altri nomi messe nella cartella non vengono toccate (e non vanno lasciate lì oltre i 7 giorni). Il dump viene scritto in una sottocartella temporanea e poi spostato: un `pg_dump` fallito non sostituisce né cancella i backup esistenti.

> ⚠️ **Limite:** i backup locali stanno sullo stesso VPS dei dati: un guasto del disco o del server li perde insieme al database. Copiarli periodicamente fuori dal VPS (sotto) o configurare un bucket resta consigliato. I backup non sono cifrati.

Backup lanciato a mano (S3 o locale secondo la configurazione):

```
docker compose -f docker-compose.prod.yml exec worker python manage.py shell -c "from apps.common.tasks import backup_database; backup_database()"
docker compose -f docker-compose.prod.yml exec worker ls -la /app/backups
```

**Copiare un backup fuori dal VPS** (dal proprio computer, con accesso SSH al VPS; il volume si legge con un container usa e getta):

```
# sul VPS: copia del giorno voluto in una cartella temporanea leggibile solo da root
docker run --rm -v app-apply_local_backups:/b:ro -v /root/backup-export:/out alpine \
  sh -c "cp /b/db-AAAA-MM-GG.dump /b/media-AAAA-MM-GG.tar.gz /out/"
# dal proprio computer
scp root@<vps>:/root/backup-export/db-AAAA-MM-GG.dump root@<vps>:/root/backup-export/media-AAAA-MM-GG.tar.gz .
# sul VPS, a copia verificata
rm -rf /root/backup-export
```

Chi conserva una copia fuori dal VPS deve rispettare la stessa conservazione dichiarata (7 giorni) o aggiornare l'informativa.

Backup manuale locale prima di interventi distruttivi (dump nella cartella `backups/` del repo, non versionata, **fuori** dalla rotazione: da cancellare a mano entro 7 giorni):

```
docker compose -f docker-compose.prod.yml exec -T db pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB" > backups/manual_$(date +%Y%m%d_%H%M%S).dump
```

Ripristino di prova (**mai contro la produzione**: `pg_restore --clean --if-exists` sovrascrive il database a cui punta il comando; usare un ambiente separato):
- `python manage.py restore_backup AAAA-MM-GG --confirm` — scarica `db-AAAA-MM-GG.dump` dal bucket se S3 è configurato, altrimenti lo cerca in `BACKUP_LOCAL_DIR`;
- `python manage.py restore_backup --file /percorso/db-AAAA-MM-GG.dump --confirm` — da un file qualunque (es. una copia portata fuori dal VPS).
- I file media si ripristinano estraendo l'archivio nella cartella media dell'ambiente di prova: `tar -xzf media-AAAA-MM-GG.tar.gz -C <cartella>` (contiene la cartella `media/`).

## 7. Runbook operativo

Comandi da lanciare in `/root/App-apply`. Abbreviazione usata sotto: `SHELL_DJANGO='docker compose -f docker-compose.prod.yml exec -T web python manage.py shell -c'`. Identificare sempre l'utente per id (`User.objects.get(pk=<id>)`), non scrivere email nei documenti.

### 7.1 Raccolta offerte fallita con 403 da Apify / credito Apify esaurito
Sintomo: raccolta automatica e "Raccogli ora" falliscono per **tutti** gli utenti, `RunLog` di tipo `collection` in `failure` con 403 dall'endpoint `run-sync-get-dataset-items`. Causa tipica: credito mensile dell'account Apify esaurito (piano free = 5 $/mese), non token invalido.
1. Verificare il consumo: `GET https://api.apify.com/v2/users/me/limits` con il token (dal container `web`).
2. Ricaricare credito / cambiare piano sull'account, **oppure** passare a un token di un altro account con credito: aggiornare `APIFY_API_TOKEN` in `.env` (si può tenere il vecchio valore in una variabile di comodo con altro nome: il codice legge solo `APIFY_API_TOKEN`).
3. Ricreare `web worker beat` (§4.2) e verificare `GET https://api.apify.com/v2/users/me` → 200.

### 7.2 Credenziali/modello Bedrock
Le chiamate AI passano tutte da `apps/common/ai.py`. Per ruotare le chiavi AWS o cambiare modello: aggiornare `AWS_*` / `BEDROCK_*` in `.env` e ricreare i container (§4.2). Errori di quota/credenziali compaiono nei `RunLog` (scoring, generazioni, chat).

### 7.3 Utente bloccato dalla quota di raccolta (409 "già eseguita oggi")
Il limite è `COLLECTION_DAILY_LIMIT = 1` raccolta al giorno per utente, **automatica o manuale**, uguale per Free e Pro (`apps/jobs/tasks.py`, Sprint 77); senza ricerche attive non si consuma. Per concederne un'altra oggi (Sprint 68): Django Admin → **Users**, selezionare l'utente e scegliere l'azione **"Azzera la quota di raccolta manuale di oggi"**. L'azione **"Azzera tutti i contatori giornalieri di oggi"** azzera anche gli altri contatori (`manual_cv_count`, `cover_letter_count`, `referral_message_count`, `import_count`, `manual_job_count`, `collection_count`, `cv_import_count`); dalla lista **Daily quotas** l'azione "Azzera tutti i contatori delle righe selezionate" vale per righe di qualunque giorno. Il "giorno" è quello di Europe/Rome.

Il 409 può anche indicare una raccolta già in corso (`User.collection_in_progress`, visibile e modificabile nella scheda utente in Admin, sezione "Raccolta e inattività"): la guardia è condivisa con la raccolta automatica, quindi una raccolta manuale è respinta anche mentre gira l'automatica di quell'utente. Il lock scade da solo dopo 2 ore (`COLLECTION_STALE_AFTER`).

### 7.4 Rilanciare la raccolta di un solo utente
Da shell, con la stessa funzione della raccolta automatica (Sprint 77; prima `run_nightly_cycle_for_user`):
```
$SHELL_DJANGO "
from apps.accounts.models import User; from apps.jobs.tasks import run_automatic_collection_for_user
print(run_automatic_collection_for_user(User.objects.get(pk=<id>)))"
```
Usa la stessa guardia e **la stessa quota** della raccolta manuale: se la raccolta di oggi è già stata fatta, è in corso o non ci sono ricerche attive l'utente viene saltato con un `RunLog` `skipped` (per forzarla, prima azzerare la quota come in §7.3). Ritenta anche i job senza punteggio e, se trova job nuovi, invia la notifica push. Non controlla piano né attivazione (lo fa il task Celery). **Ogni gruppo ricerca×location è una chiamata Apify a pagamento** (≥150 risultati fatturati). I job già presenti non vengono duplicati (dedup su `external_id`).

### 7.5 Cambiare piano o credito di un utente
Da Django Admin (`/admin/` → Users: campi `plan`, `extra_credit`) oppure da shell (`u.plan = User.Plan.PRO; u.save(update_fields=['plan'])`; dallo Sprint 90 anche `User.Plan.EXECUTIVE`, che ha tutto il Pro più le Candidature). Il passaggio da Pro o Executive a Free disattiva tutte le ricerche (regola di downgrade, specifiche funzionali §4.2); Executive→Pro non le tocca e lascia salvate candidature e risposte standard.

### 7.6 Dopo aver cambiato `.env` (codice di invito, credenziali email, chiavi, prezzi)
Un `restart` **non basta**: i container leggono `.env` solo quando vengono creati. Procedura:
1. Verificare la coerenza dello stack (§4.3): tutti i container `app-apply-*` devono riportare `docker-compose.prod.yml`. Se no, fermarsi.
2. Ricreare solo i servizi applicativi, **senza rebuild**, dal file di produzione (mai `docker-compose.yml`; `caddy`, `db`, `redis` e `frontend-build` non vanno toccati):
   ```
   docker compose -f docker-compose.prod.yml up -d --force-recreate web worker beat
   ```
   Le immagini restano quelle in uso: non serve che il checkout sia su `main`, purché `docker-compose.prod.yml` non differisca (`git diff main -- docker-compose.prod.yml` vuoto).
3. Verificare che i valori siano caricati **senza stamparli** (né in chiaro, né in un log): per ogni variabile solo "impostato / non impostato", per esempio
   ```
   docker compose -f docker-compose.prod.yml exec -T worker python -c "import os; print('REGISTRATION_INVITE_CODE', bool(os.environ.get('REGISTRATION_INVITE_CODE')))"
   ```
   Per confermare che il container abbia il valore **nuovo** si può confrontare un hash (`sha256`) del valore nel container con quello del `.env`, stampando solo "coincide sì/no". Le email partono dal `worker` (Celery): è lì che vanno controllate le credenziali email. `GET /api/legal/` espone `email_enabled`.
4. Controllare che i servizi rispondano e che i log siano puliti: `curl -s -o /dev/null -w '%{http_code}' https://<dominio>/api/legal/` → 200; `docker compose -f docker-compose.prod.yml exec -T worker celery -A config inspect ping` → `pong`; `docker compose -f docker-compose.prod.yml logs --since 5m web worker beat | grep -i -E "error|exception|traceback"` → vuoto. `web`, `worker` e `beat` non hanno un healthcheck nel compose (solo `db` e `redis`).
5. Se il `.env` è stato modificato con vim, controllare che non sia rimasto il file di swap (`..env.swp`, contiene i segreti) e che nessun editor sia ancora aperto prima di cancellarlo.

### 7.6.1 Interventi sul `.env` di produzione (storico)
- 2026-11-15: aggiunti `LEGAL_CONTROLLER_NAME` e `LEGAL_CONTROLLER_EMAIL` (indirizzo non impostato), su indicazione del committente. I container **non** sono stati ricreati: i dati del titolare compaiono in `/privacy` e `/terms` dal primo `up -d --force-recreate web worker beat` (al più tardi con il rilascio del redesign, `Docs/design/RELEASE.md`).

- 2026-12-06: aggiunte le variabili `LANGFUSE_*` (Sprint 89) e ricreati `web`, `worker` e `beat`.

### 7.7 Diagnosi rapida
- Log applicativi: `docker compose -f docker-compose.prod.yml logs --tail 200 web|worker|beat|caddy` (errori 5xx di Django, warning, invii push falliti; mai token o query string).
- Access log HTTP (JSON, 14 giorni): `docker compose -f docker-compose.prod.yml exec caddy tail -n 50 /var/log/caddy/access.log`.
- Utente con "sessione scaduta" o da disconnettere da un dispositivo: Django Admin → Auth tokens (eliminare la riga del dispositivo); da shell `from apps.accounts.tokens import revoke_all_tokens; revoke_all_tokens(User.objects.get(pk=<id>))` lo disconnette ovunque.
- Utente bloccato dal limite dei login all'admin (429): attendere 15 minuti dal primo errore.
- Quota giornaliera dell'import CV esaurita (409): contatore `cv_import_count` di `DailyQuota`, stesso schema di §7.3.
- Vulnerabilità note delle dipendenze (controllo manuale periodico): `docker compose -f docker-compose.prod.yml run --rm --no-deps --user root web sh -c "pip install -q pip-audit && pip-audit"` e, in `frontend/`, `npm audit --omit=dev`.
- Esiti di raccolta, scoring, generazioni e chat: modello `RunLog` (Django Admin), con `task_type`, `status`, `message`. Dettaglio di ogni chiamata AI (prompt, risposta, token, costo, tentativi falliti): Langfuse → Tracing, filtrando per nome (`scoring`, `cv_generation`…) o per id utente (Sprint 89).
- PDF generato ma "pagina bianca" al download: quasi sempre stack misto dev/prod (§4.3).
- Candidature automatiche (Sprint 91): stato, motivo, errore tecnico, passi e costo in Admin → Job applications; esito di ogni esecuzione nei `RunLog` `job_application`; dettaglio delle chiamate AI in Langfuse (`apply_agent`). Candidature ferme "In coda": log del `worker-apply` (`waiting_memory` = memoria libera sotto `APPLY_MIN_FREE_MEMORY_MB`; nessun log = servizio fermo o coda non raggiungibile, le riprende il task ogni 15 minuti). Un "Invio non confermato dal sito" non va mai rimandato da Admin: l'utente controlla l'email dell'azienda.
- Ricerca del modulo (Sprint 92): Admin → Form link searches (esito, strategia, passi, secondi, query Google, costi Apify e AI; in cima le percentuali e il credito Apify del mese) e `RunLog` `job_application`. Un sito carriere sbagliato in cache si corregge o si fissa in Admin → Company career sites (`fixed`); le righe fisse non scadono e la ricerca non le sovrascrive.
- Email di servizio (Sprint 67) non arrivate: log del worker (`docker compose -f docker-compose.prod.yml logs --tail 200 worker`): "Email non configurata" = credenziali mancanti nel `.env`; errori SMTP di autenticazione = password per le app errata o revocata. I task ritentano 3 volte sugli errori di rete. Un utente che non trova l'email di verifica può chiederne un'altra dal login (3 all'ora per indirizzo); in alternativa, da Django Admin → Users, spuntare `email_verified`.
- Utente che non vuole accettare la nuova versione di informativa/termini: dalla schermata di accettazione può comunque esportare i dati o eliminare l'account. Il registro delle accettazioni è in Django Admin → Legal acceptances (sola lettura).
- Richieste sui dati da parte di un utente (accesso, cancellazione): l'utente le fa da solo da Impostazioni ("Esporta i miei dati", "Elimina account"). Anche eliminare un utente da Django Admin (o da shell con `user.delete()`) cancella tutte le sue righe, i suoi file su disco e il testo dei suoi `RunLog` (segnali di `apps/accounts/signals.py`); solo l'email di conferma parte esclusivamente dalla cancellazione fatta dall'utente.
- Copie delle email inviate: Gmail conserva ogni messaggio nella cartella "Posta inviata" dell'account mittente (indirizzo del destinatario e testo, nessun dato del profilo); vanno ripulite periodicamente a mano.
- Job senza punteggio (Sprint 68): ogni raccolta (automatica o manuale) li ritenta finché `Job.scoring_failures` non arriva a 3; a mano `python manage.py retry_unscored_jobs [--dry-run] [--user-id <id>] [--ignore-limit]` (`--ignore-limit` include quelli già arrivati a 3).
- Raccolta parziale: il `RunLog` `collection` riporta una riga per gruppo (`gruppo <tipo> · <città>, <paese>: ok, offerte=N` oppure `ERRORE …`) e gli scarti (`scartati_campi_mancanti`, `scartati_troppo_lunghi`, `scartati_duplicati`); con almeno un gruppo fallito lo stato è `failure` anche se gli altri gruppi sono stati raccolti.

### 7.8 Correggere a mano risposte standard o link di una candidatura

Su richiesta del titolare dell'account (mai di propria iniziativa), da `docker compose -f docker-compose.prod.yml exec web python manage.py shell`, una riga alla volta e controllando prima il valore attuale:
- **Risposte standard** (`ApplicationAnswers` dell'utente): indirizzo nel campo `address` (solo via e numero), CAP, città e paese nelle risposte personalizzate o nel profilo (`Profile.city`, `Profile.country_code`); le risposte personalizzate salvate per sbaglio durante una compilazione (`custom_answers`, con "Salva tra le risposte standard") si tolgono dalla lista. Mai copiare questi dati nel repository o nei commit.
- **Link del modulo** salvato su una pagina di errore o di manutenzione (prima dello Sprint 94): `JobApplication.form_url`/`form_host` riportati al link dell'annuncio o del modulo vero, `link_kind` coerente.
- Annotare l'intervento in §9 in forma generica (mai email, nomi o valori).

### 7.9 Ricompilare da capo una candidatura (piano azzerato, Sprint 95)

Quando una candidatura "Pronta da inviare" o "Non riuscita" è stata compilata con un errore dell'agente poi corretto (es. pulsante d'ingresso scambiato per l'invio, valori superati), e **non è mai stato premuto l'invio** (`started_at` di un invio assente, nessun "invio non confermato"), dalla shell di `web`: stato `to_complete`, `fill_plan` vuoto, `submit_button` vuoto, `pending_questions` vuoto, `reason`/`error` vuoti, poi `services.maybe_start(application)`, che la rimette in coda se risposte standard e CV ci sono. Mai su una candidatura `submitting`, `submitted` o con motivo `submit_unverified`/`not_received` (blocco del doppio invio, Sprint 94). Annotare l'intervento in §9.

### 7.10 Accessi ai portali (Sprint 95, strada A)

- Gli accessi li salva e li cancella solo l'utente dalla pagina "Accessi ai portali"; non sono in Django Admin e non vanno mai letti, stampati o copiati a mano (né nei log né nelle note di §9).
- Un accesso rifiutato dal portale (`last_result` = `rejected`) non si riprova finché l'utente non lo salva di nuovo; la candidatura resta "Da fare a mano" con `login_rejected`.
- Chiave persa o cambiata: gli accessi esistenti non si decifrano più (l'agente fa handoff `login_required`); si cancellano (`PortalCredential.objects.all().delete()` dalla shell) e gli utenti li salvano di nuovo.

## 8. Sicurezza HTTP, log e conservazione (Sprint 66)

### 8.1 Header e CSP

`Caddyfile.prod` aggiunge a tutte le risposte (anche a quelle di Django, sostituendone i valori equivalenti: niente header duplicati) `Strict-Transport-Security: max-age=31536000` (senza `includeSubDomains`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN` (dallo Sprint 83, prima `DENY`), `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` (camera, microfono, geolocalizzazione, pagamenti, USB negati), e toglie `Server`. La `Content-Security-Policy` è in modalità applicata (non report-only): solo risorse della stessa origine, stili inline ammessi (Radix), immagini anche `data:`/`blob:`, `frame-src`/`object-src` limitati a `blob:` per l'anteprima PDF degli editor, `frame-ancestors 'self'` (dallo Sprint 83, prima `'none'`: il PDF in blob eredita la CSP della pagina e con `'none'` Safari su iPhone non lo mostrava nell'iframe; resta vietato incorniciare l'app da altri siti). Testo completo e motivazioni in `Docs/02-specifiche-tecniche-v5.md` §8.3. Se una futura modifica della PWA carica risorse esterne (font, script, API di terzi) la CSP va aggiornata, altrimenti il browser le blocca (errore visibile nella console).

Caddy limita inoltre il corpo delle richieste su `/api/*` a 10 MB.

### 8.2 Log e conservazione

- **Access log di Caddy**: JSON su file nel volume `caddy_logs` (`/var/log/caddy/access.log`), ruotato ogni 24 ore (o a 10 MiB) e cancellato automaticamente dopo **14 giorni** (`roll_keep_for 336h`). Contengono gli IP dei client, quindi la conservazione è volutamente breve (14 giorni, come da informativa). La firma dei download e dell'export (`?s=`) e, dallo Sprint 67, i token dei link di verifica email e di recupero password (`?t=`, `?token=`) sono sostituiti con `REDACTED`; `Authorization`, `Cookie`, `Set-Cookie` e `Referer` (che riporterebbe gli stessi token) non sono registrati.
- **Altre conservazioni dichiarate nell'informativa** (Sprint 67): backup 7 giorni (§6), dati del throttling al massimo 24 ore (cache Redis, il limite più lungo è quello giornaliero dell'export), token di accesso 30 giorni di inattività.
- **Log dei container** (Django, Celery, Postgres, Redis, stdout di Caddy): driver `json-file` con rotazione a dimensione (5 file da 10 MB per container). Django registra errori 5xx, warning e i log del package `apps`; nessun token né query string.

## 9. Storico verifiche di deploy

- Sprint 21 (sandbox, senza VPS): validati `docker compose -f docker-compose.prod.yml config`, gunicorn con `DJANGO_DEBUG=false` dietro proxy (redirect HTTPS/cookie sicuri, nessun loop), `collectstatic`, round-trip `pg_dump -Fc` → `pg_restore` su PostgreSQL 16, `npm run build`.
- Produzione reale (da luglio 2026): certificato Let's Encrypt emesso da Caddy, stack completo in esecuzione da `docker-compose.prod.yml`.
- Non ancora verificati in produzione: backup su storage esterno e test di ripristino end-to-end (bucket non configurato, §6).
- Sprint 67 (in container, prima del deploy): backup locale con rotazione e ripristino da file locale coperti dai test con `pg_dump`/`pg_restore` simulati; non ancora verificati in produzione l'invio reale via Gmail, i profili Bedrock `eu.` e un ripristino reale da backup locale.
- 2026-12-07, rilascio dello Sprint 91 (§4.15): nessun task in corso, backup giornaliero lanciato a mano prima, fast-forward di `main`, build una alla volta di `web`, `worker`, `worker-apply`, `beat` e `frontend-build`, `up -d` alle 12:48 UTC; migrazioni `applications/0003`–`0004` e `jobs/0027` applicate, PeriodicTask "Candidature in coda (ogni 15 minuti)" attivo, `worker-apply` pronto sulla coda `apply` (circa 260 MiB a riposo), Chromium 159 avviato nel container, informativa 1.4; sito e API 200, stack da un solo file compose, memoria disponibile circa 1,9 GB dopo l'avvio. Nessuna candidatura automatica reale ancora eseguita
- 2026-12-07, rilascio dello Sprint 90 (§4.14): backup prima (dump manuale e backup giornaliero), fast-forward di `main`, build di `web`, `worker`, `beat` e `frontend-build`, `up -d` alle 08:57 UTC; migrazioni `accounts/0015`, `jobs/0026`, `applications/0001`–`0002` applicate (35 candidature Inviate create dai 35 job "Candidatura fatta"), informativa 1.3, task `generate_cv_in_background` registrato nel worker; sito e API 200, stack da un solo file compose. Prima, durante gli e2e (00:01–00:44 UTC), `web`, `worker` e `beat` fermi e riavviati con il codice precedente
- 2026-11-15, rilascio del redesign (sprint 72–81, `Docs/design/RELEASE.md`): backup del database e dei file, fast-forward di `main` (tag `pre-redesign` sul commit precedente), build a bassa priorità, `up -d` da `docker-compose.prod.yml`, migrazioni dello Sprint 77 applicate, Caddy ricreato. Verificati: HTTPS e sito 200, pagine legali con il titolare, accesso di un utente esistente con la riaccettazione dell'informativa 1.1, log senza errori, Beat con le raccolte automatiche ogni 15 minuti e senza ciclo delle 02:00 né notifica delle 10:00, nessuna raccolta automatica preimpostata. Interruzioni: API circa 45 s durante l'avvio di `web`, sito circa 3 s alla ricreazione di Caddy.
- 2026-11-17, rilascio dello Sprint 82: stessa procedura (backup, fast-forward, build, `up -d`); migrazione `jobs/0023` (solo campi nuovi con default vuoto).
- 2026-12-05 (sabato), rilascio dello Sprint 88: `web`, `worker` e `beat` fermi dalle 19:11 UTC per gli e2e (100 su 100); backup con un comando una tantum; tag `pre-sprint88`, fast-forward, build, `up -d` alle 19:33 UTC (sito fermo circa 22 minuti); migrazione `accounts/0014` (`first_collection_at`); home e API 200, stack tutto da `docker-compose.prod.yml`, ricerche invariate, nessuna raccolta dopo il rilascio.
- 2026-12-08, rilascio dello Sprint 92 (§4.16): nessuna raccolta né candidatura in corso, backup locale, tag `pre-sprint92` delle immagini, fast-forward, build, `up -d`. Migrazione `applications/0005_link_search` applicata; `worker-apply` pronto con i task `find_form_link` e `run_application`; informativa 1.5 attiva (le API rispondono 403 con l'invito ad accettarla finché l'utente non la riaccetta, come previsto); Admin → Form link searches e Company career sites 200 con il credito Apify del mese; home, login e API 200, nessun errore nei log, stack tutto da `docker-compose.prod.yml`. Problema: il primo `up -d` dopo il solo `build web` ha lasciato `worker`, `worker-apply` e `beat` con l'immagine vecchia (ogni servizio ha la sua): ricostruiti e riavviati pochi minuti dopo, procedura corretta in §4.16. Nessuna ricerca reale fatta durante il rilascio.
- 2026-12-12, rilascio dello Sprint 94 (§4.18): nessuna raccolta, ricerca del modulo o candidatura in corso, backup locale, tag `pre-sprint94` delle immagini, fast-forward, build di `web worker worker-apply beat` e poi `frontend-build`, `up -d` alle 11:10 UTC. Migrazione `applications/0007_sprint94_not_received` applicata; `worker-apply` pronto; tutti i container da `docker-compose.prod.yml` con l'immagine nuova; home, API pubbliche e Admin 200, nessun errore nei log. Prima del rilascio, su richiesta del titolare, correzione a mano delle risposte standard e della città del profilo di un account di prova (§7.8). Nessuna candidatura reale rilanciata.
- 2026-12-12, prova delle candidature dello Sprint 94: il link del modulo di una candidatura, salvato su una pagina di manutenzione del portale, è stato riportato a mano all'indirizzo del modulo (§7.8).
- 2026-12-13, rilascio R1 dello Sprint 95 (§4.19): nessuna raccolta, ricerca del modulo o candidatura in corso, backup locale, tag `pre-sprint95-r1`, fast-forward, build di `web worker worker-apply beat frontend-build` una alla volta, `up -d` alle 20:57 UTC; migrazione `applications/0008` applicata, `worker-apply` pronto, home, API e Admin 200, nessun errore nei log, stack da un solo file compose.
- 2026-12-13, rilascio R2 dello Sprint 95 (§4.19): stessa procedura di R1 (backup, tag `pre-sprint95-r2`, build una alla volta, `up -d` alle 21:23 UTC); migrazione `applications/0009` applicata, `worker-apply` pronto, home, API e Admin 200, nessun errore, stack da un solo file compose.
- 2026-12-13, rilasci R3–R8 dello Sprint 95 (§4.19): stessa procedura (backup, tag `pre-sprint95-r3`…`-r8`, build una alla volta, `up -d`), nessuna migrazione; `worker-apply` pronto, home, API e Admin 200, stack da un solo file compose.
- 2026-12-14, rilascio R9–R10 dello Sprint 95 (§4.19): `PORTAL_CREDENTIALS_KEY` aggiunta al `.env` senza stamparla (copia temporanea del `.env` cancellata dopo il rilascio), backup, tag `pre-sprint95-r9`, build una alla volta, `up -d` alle 23:53 UTC del 13; migrazione `applications/0010` applicata, informativa 1.6 attiva, chiave letta da `web` e `worker-apply`, home, API e Admin 200, stack da un solo file compose.
- 2026-12-14, rilasci R14 (11:40 UTC) e R15 dello Sprint 95 (§4.19): stessa procedura, nessuna migrazione. Prima di R15 la candidatura di prova, pronta dopo un ritorno da una ricerca, è stata tolta da Pronta (piano azzerato) e ricompilata dopo il rilascio; mai inviata.
- 2026-12-14, prova dello Sprint 95: una candidatura messa "Pronta da inviare" con il pulsante che salvava il profilo sul portale (errore corretto in R14) è stata tolta subito da Pronta (Da fare a mano, piano azzerato) perché non si potesse confermare; mai inviata.
- 2026-12-14, rilasci R12 (09:57 UTC) e R13 dello Sprint 95 (§4.19): stessa procedura (backup, tag `pre-sprint95-r12`/`-r13`, build una alla volta, `up -d`), nessuna migrazione; `worker-apply` pronto, home, API e Admin 200, stack da un solo file compose. Una candidatura con l'accesso salvato, passata a mano per l'errore corretto in R12 e mai inviata, ricompilata da capo (§7.9).
- 2026-12-14, rilascio R11 dello Sprint 95 (§4.19): stessa procedura (backup, tag `pre-sprint95-r11`, build una alla volta, `up -d` alle 00:10 UTC circa), nessuna migrazione; `worker-apply` pronto, home, API e Admin 200, stack da un solo file compose.
- 2026-12-14, prova dello Sprint 95: tre link incollati da un utente controllati di nuovo con R10 e R11 (stesso link, come "Usa questo link"), per correggere il motivo.
- 2026-12-13, prova dello Sprint 95: due candidature di prova compilate con errori poi corretti (pulsante d'ingresso preso per l'invio; valori superati e una domanda obbligatoria saltata) e mai inviate sono state rimesse a Da completare con il piano azzerato (§7.9) per una nuova compilazione.
- 2026-12-08, rilascio dello Sprint 93 (§4.17): nessuna raccolta, ricerca del modulo o candidatura in corso, backup locale, tag `pre-sprint93` delle immagini, fast-forward, build di `web worker worker-apply beat` e poi `frontend-build`, `up -d`. Migrazione `applications/0006_sprint93_link_kind` applicata; `worker-apply` pronto; tutti i container da `docker-compose.prod.yml` con l'immagine nuova; home, API e Admin 200, informativa invariata (1.5), nessun errore nei log. Nessun problema. Nessuna ricerca reale fatta durante il rilascio.
- 2026-12-05 (sabato), rilascio dello Sprint 87 (§4.12): chiamata di prova alla fonte con un comando una tantum; `web`, `worker` e `beat` fermi dalle 17:52 UTC per gli e2e; backup con un comando una tantum (`run --rm --no-deps worker`); `BEDROCK_SCORING_MODEL` nel `.env` passato a Haiku 5.5; tag `pre-sprint87`, fast-forward, build, `up -d` alle 18:14 UTC (sito fermo circa 23 minuti in tutto). Migrazioni `accounts/0013`, `jobs/0025`, `searches/0005`–`0007` applicate con gli stessi conteggi della prova sulla copia; home e API 200, stack tutto da `docker-compose.prod.yml`, nessuna raccolta nel weekend.
- 2026-12-05, test e2e dello Sprint 87 sul VPS: `web`, `worker` e `beat` di produzione fermati per circa 25 minuti per lasciare memoria allo stack e2e usa e getta, poi riavviati da `docker-compose.prod.yml` con verifica 200.
- 2026-11-24, rilascio dello Sprint 86: tag `pre-sprint86` delle immagini, fast-forward, build di `web`, `worker`, `beat` e `frontend-build`, `up -d`; nessuna migrazione, nessuna variabile `SEARCH_*` nel `.env` (valgono i predefiniti); home e API 200, stack tutto da `docker-compose.prod.yml`.
- 2026-11-18, rilascio dello Sprint 84 (§4.11): backup del database prima, tag `pre-sprint84` delle immagini, fast-forward, build, `up -d`; migrazioni `jobs/0024` e `searches/0004` applicate (tutte le ricerche con città e paese), informativa 1.2, gunicorn con `--max-requests 300 --max-requests-jitter 60`; home e API 200, stack tutto da `docker-compose.prod.yml`, `web` a circa 340 MiB subito dopo l'avvio.
- 2026-11-18, test e2e dello Sprint 84 sul VPS: `web`, `worker` e `beat` di produzione fermati per circa 22 minuti per lasciare memoria allo stack e2e usa e getta (il `web` acceso da un giorno occupava oltre 1 GB), poi riavviati da `docker-compose.prod.yml` con verifica 200. Con poca memoria libera, non far girare la suite e2e completa insieme alla produzione.
- 2026-11-17, prova dell'anteprima PDF su telefono (anteprima, pagina di prova temporanea): con gli header della produzione l'iframe da blob resta bianco su iPhone (Safari) e si vede con `frame-ancestors 'self'`; Chrome per Android non ha un visualizzatore PDF incorporato (`navigator.pdfViewerEnabled` falso). Correzioni nello Sprint 83.

## 10. Istanza di anteprima (dati finti, dal telefono)

Uno stack Compose **separato** dalla produzione (`appapply-preview`) per provare un branch dal telefono con dati finti: web (1 processo), Postgres e Redis propri, Caddy interno; niente worker né beat (nessuna raccolta, notifica o backup), nessuna chiave reale (AI, Apify, email, push non funzionano), registrazione chiusa (codice d'invito casuale non comunicato). I file modello sono in `docker/preview/`; l'istanza vera vive in una cartella **fuori da git** sul VPS (es. `/root/app-apply-preview`, permessi 700) e prende il codice dalla copia di lavoro separata (`/root/App-apply-dev`), mai dalla cartella di produzione.

- **Accesso:** `https://anteprima.<dominio>`. Il Caddy di produzione ha il blocco `anteprima.{$DOMAIN}` (`docker/caddy/Caddyfile.prod`) che inoltra a `appapply-preview-gateway:80`, alias del Caddy dell'anteprima sulla rete della produzione (`app-apply_default`): nessuna porta pubblicata, nessun container di produzione modificato. Con l'anteprima spenta il sottodominio risponde 502. Il DNS deve risolvere il sottodominio sul VPS (un record jolly del dominio basta).
- **Due livelli di accesso:** password del sito (basic auth su pagine e file, non su `/api/*`, dove la PWA usa già l'header `Authorization` per il token) e login dell'app con l'utente di prova. Credenziali generate a caso da `preview.sh init` solo nella cartella dell'istanza (`CREDENZIALI.txt`, `.env.preview`, `auth.caddy`, permessi 600); si leggono sul VPS con `cat <cartella>/CREDENZIALI.txt`, mai copiate nel repository o in chat.
- **Risorse:** limiti per container (web 512 MB / 0,5 CPU, db 256 MB / 0,5, redis 64 MB, caddy 64 MB) e peso CPU basso (`cpu_shares` 256 contro 1024 della produzione). Le build girano con `nice`/`ionice`; il frontend si compila in un container limitato (0,5 CPU, 900 MB) dentro l'immagine con le dipendenze npm già installate (`appapply-e2e-frontend-build`, da ricostruire se cambiano le dipendenze). `preview.sh` misura il tempo di risposta della produzione ogni 15 s durante le build.

| Operazione | Comando (nella cartella dell'istanza) |
|---|---|
| Prima installazione | copiare i file di `docker/preview/` nella cartella; `./preview.sh init` (segreti e credenziali), `./preview.sh build`, `./preview.sh up`, `./preview.sh seed` |
| Aggiornare a un altro branch | nella copia di lavoro `git checkout <branch>`; poi `./preview.sh update` (ricostruisce web e frontend, riavvia; dati conservati) |
| Ripartire dai dati di prova | `./preview.sh seed` (ricrea l'utente di prova e i suoi dati) |
| Stato e consumo | `./preview.sh status` |
| Spegnere (dati conservati) | `./preview.sh down` |
| Cancellare tutto | `./preview.sh destroy` (container, volumi, immagine del backend); poi togliere il blocco `anteprima.{$DOMAIN}` dal Caddyfile e ricaricare Caddy come sotto; infine cancellare la cartella dell'istanza |

**Modifica del Caddyfile di produzione** (aggiunta o rimozione del blocco): il file è montato come singolo file, quindi va riscritto **nello stesso inode** (`cat nuovo > docker/caddy/Caddyfile.prod`, non un editor che crea un file nuovo), poi `docker exec <caddy> caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile` e `docker exec <caddy> caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile` (ricarica senza interruzioni); verificare che il sito risponda 200 prima e dopo e tenere una copia del file precedente per il ripristino.
