# CLAUDE.md

## Progetto
App che centralizza e automatizza la ricerca di lavoro: raccoglie offerte da LinkedIn (una raccolta al giorno per utente: automatica all'orario scelto per i Pro, manuale "Raccogli" per tutti; Sprint 77) e ne valuta l'affinità con il profilo dell'utente (punteggio 1–10 + match/gap). I Pro ricevono una notifica a fine raccolta automatica se ci sono job nuovi e trovano la lista già pronta; su ogni offerta genera su richiesta CV personalizzato in PDF (con "colma i gap"), cover letter e messaggi di networking, li rifinisce con editor + chat AI e traccia la candidatura. Nessuna generazione automatica di CV (rimossa, Sprint 45).

**Piani (Sprint 90):** Free, Pro ed **Executive**. Executive ha tutto ciò che ha Pro (nel codice: `User.PRO_TIER_PLANS`, `user.has_pro_features`, `hasProFeatures()` in `frontend/src/utils/plan.js` — mai più `plan == "pro"`) e in più la sezione **Candidature** (`user.has_applications`): swipe a destra o "Candidati", azioni da un tocco (risposte standard, CV anche in background, cover letter), invio **a mano** con pacchetto pronto e "Hai inviato la candidatura?". **Dallo Sprint 91 un agente compila da solo i moduli** sul sito dell'azienda (`apps/applications/agent.py`, `browser.py`; SPEC-DELTA A32, A34b): coda con una compilazione alla volta (servizio `worker-apply`), "Servono risposte" con notifica, **nessun invio senza la conferma dell'utente** (il clic finale lo fa il backend, mai due volte), riserva "Da fare a mano" per Easy Apply, login, captcha e test. Massimale 10 candidature automatiche al giorno (oltre restano in coda per i giorni dopo). **Dallo Sprint 92 l'app cerca da sola il link al modulo** sul sito dell'azienda (`apps/applications/link_finder.py`, task `find_form_link` sulla coda `apply`; SPEC-DELTA A35): sito carriere da Google via Apify (solo azienda e titolo) e cache per azienda (`CompanyCareerSite`, elenco fisso dall'Admin), annuncio cercato con le API pubbliche dei portali, la ricerca del sito o la navigazione con Haiku, verifica, apertura del modulo **senza compilarlo**; esiti registrati in `FormLinkSearch`. Senza esito lo stato **Serve il link** chiede all'utente di incollarlo. La lettura del link dalla pagina pubblica di LinkedIn (Sprint 91) è stata tolta: in produzione non aveva mai funzionato.

Riferimenti (documenti vivi, sempre allineati all'as-is):
- `Docs/01-specifiche-funzionali-v6.md` — cosa fa l'app
- `Docs/02-specifiche-tecniche-v5.md` — come è costruita (modello dati, flussi, API, test)
- `Docs/03-specifiche-funzionali-contenuto-cv-v5.md` — regole di contenuto/impaginazione del CV (prevale su 01/02 per questi temi)
- `Docs/CHANGELOG.md` — storico versioni delle specifiche · `DEPLOY.md` — deploy e runbook · `sprints/` — storico sprint
- Le versioni precedenti delle specifiche sono in `Docs/archivio/` (solo storico, non usarle come riferimento). I commenti nel codice citano ancora `§` delle versioni v3/v4: la numerazione dei paragrafi esistenti è stata mantenuta nelle nuove versioni.

## Stack
- **Backend:** Python + Django (+ Django REST Framework per l'API interna consumata dalla PWA)
- **Task in background:** Celery + Redis (raccolte automatiche Pro raccolta+scoring, promemoria di inattività, backup). Le azioni su richiesta (generazione CV/cover letter/messaggi, chat degli editor, raccolta manuale "Raccogli ora") girano invece in modo **sincrono** nella richiesta HTTP (gunicorn `--timeout 1800`). Eccezioni: la prima raccolta nel weekend (Sprint 88), il CV "Generalo tu" di una candidatura (Sprint 90, task `apps.cv.tasks.generate_cv_in_background`: guardia e riserva di quota/credito **nella richiesta**, una volta sola; il task restituisce la riserva se fallisce) e la compilazione automatica delle candidature (Sprint 91, task `apps.applications.tasks.run_application` sulla coda `apply`, dallo Sprint 92 anche la ricerca del modulo `find_form_link`, consumata solo dal servizio `worker-apply` con concorrenza 1 e Chromium di Playwright; parte solo con memoria libera sufficiente)
- **Scheduler:** Celery Beat con `DatabaseScheduler` (ogni 15 min: raccolte automatiche dei Pro all'orario scelto nel loro fuso, promemoria di inattività e, dallo Sprint 91, candidature in coda; backup 03:30 Europe/Rome). Nessun ciclo notturno né notifica delle 10:00 (rimossi nello Sprint 77). **Una raccolta al giorno per utente**, automatica o manuale (`COLLECTION_DAILY_LIMIT`, giorno Europe/Rome), **solo dal lunedì al venerdì** nel fuso dell'utente (Sprint 87; anche il lunedì annunci delle ultime 24 ore: la fonte non accetta 72 ore). **Unica eccezione** (Sprint 88): la prima raccolta di chi completa l'onboarding di sabato o domenica con una ricerca attiva parte da sola in background (task Celery), con gli annunci degli ultimi 7 giorni, una sola volta per utente: ogni raccolta costa chiamate Apify
- **Frontend:** React come PWA (no pubblicazione store, no cache offline — solo reattività dell'API)
- **Database:** PostgreSQL
- **Fonte offerte:** Apify (actor `cheap_scraper~linkedin-job-scraper`), dietro un'interfaccia interna sostituibile — dallo Sprint 87 **una chiamata per ricerca attiva** per raccolta, con tutti i ruoli/aziende e tutte le località della ricerca (la fonte non rispetta l'ordine degli elementi: chiamata di prova del 2026-12-05) e un tetto di job (`maxItems`: Ruolo Pro 100 / Free 30, Azienda Pro 150 / Free 50, Lavoro dei desideri 30, dal `.env`). **Costo reale misurato (2026-12-05):** circa 0,02 $ di avvio per chiamata (4 eventi da 0,005 $, anche con 0 job) più circa 0,0007 $ per job restituito; **nessun minimo di 150 risultati** (la vecchia nota sul "minimo billing" era sbagliata). Dopo la raccolta uno screening senza AI scarta doppioni e seniority lontana e tiene solo i migliori (Pro 150 / Free 30 al giorno, più 30 del Lavoro dei desideri): solo questi vanno allo scoring e in lista. L'import di un singolo job da URL usa invece l'API guest di LinkedIn (sprint-24), senza Apify
- **Motore AI:** Claude via AWS Bedrock (SDK `anthropic`, client `AnthropicBedrock`, non l'API Anthropic diretta — passaggio 18/08/2026 per credito esaurito sulla chiave Anthropic) — scoring, generazione CV/cover letter/messaggi di networking, chat degli editor, parsing del CV caricato in onboarding. Modelli per uso configurati da env (`BEDROCK_SCORING_MODEL` — dallo Sprint 87 Haiku 5.5 nel profilo europeo, `BEDROCK_CV_GENERATION_MODEL`, `BEDROCK_CV_PARSING_MODEL`, dallo Sprint 91 `BEDROCK_APPLY_MODEL` — Sonnet 5.5, da valutare Haiku 5.5 dopo la misura dei costi su Langfuse, dallo Sprint 92 `BEDROCK_LINK_MODEL` — Haiku 5.5 per la ricerca del modulo). Bedrock non supporta l'output strutturato nativo (`output_config.format`): l'helper condiviso `apps/common/ai.py` forza lo schema via tool-use (`tool_choice`), unico punto da toccare per tutte le chiamate AI; unica eccezione l'agente delle candidature (Sprint 91), che ha un proprio ciclo a strumenti con il client e gli helper Langfuse di `ai.py`. Ogni chiamata è tracciata su **Langfuse** (Sprint 89: prompt, risposta, token, costo, latenza per funzione e utente; variabili `LANGFUSE_*`, spento senza chiavi e nei test)
- **Generazione CV/cover letter:** template HTML/CSS → PDF (WeasyPrint, font Caladea compatibile Cambria installato nell'immagine). Solo PDF, nessuna pipeline Word. Editor in-app con bozza (`CVDraft`/`CoverLetterDraft`) e chat AI a proposta→conferma (Sprint 51–63)
- **Credito extra:** saldo in euro (`Decimal`) con listino prezzi unitari configurabile per azione
- **Autenticazione:** email/password (nativa Django) + login Google (django-allauth; implementato ma oggi non configurato in produzione)
- **Notifiche:** Web Push standard (es. libreria `pywebpush`), nessun servizio esterno a pagamento
- **Hosting:** VPS singolo economico (es. Hetzner)
- **Deploy:** Docker Compose (Django, PostgreSQL, Redis, worker Celery, dallo Sprint 91 `worker-apply` per l'agente delle candidature, Caddy) + Caddy come reverse proxy con HTTPS automatico
- **Amministrazione:** Django Admin per gestione piani e credito (nessun voucher implementato, nessun checkout self-service nell'MVP)

## Principi guida
- Semplicità e manutenibilità prima di tutto: no over-engineering
- Architettura monolitica, non introdurre microservizi/servizi extra
- Preferire soluzioni standard/documentate a quelle esotiche
- MVP per una cerchia ristretta di utenti di test: nessun requisito di scala da rispettare
- Il *cosa* è definito nelle specifiche funzionali, il *come* nelle specifiche tecniche: in caso di dubbio implementativo, verificare prima lì

## Convenzioni di codice
Proposte nello Sprint 01, in vigore da qui in avanti:

- **Struttura repo:** codice Django in `backend/`, PWA React in `frontend/`, deploy (`docker-compose*.yml`, `docker/`) alla radice, specifiche in `Docs/` (versioni superate in `Docs/archivio/`), schede sprint in `sprints/`.
- **Progetto Django:** cartella di settings/config si chiama `config` (non il nome dell'app), con `config/settings.py` unico (niente split `base/dev/prod`: la differenza dev/prod passa da variabili d'ambiente e da `docker-compose.yml` vs `docker-compose.prod.yml`, non da moduli di settings diversi — coerente con "no over-engineering").
- **App Django:** vivono in `backend/apps/<nome_app>/`, importate come `apps.<nome_app>` in `INSTALLED_APPS`. Un'app per dominio funzionale (`accounts`, `common`, `profiles`, `searches`, `jobs`, `cv`, `notifications`, dallo Sprint 90 `applications`), non un'unica app monolitica né un'app per modello.
- **Migrazioni:** sempre generate e **committate** nel repository (mai in `.gitignore`); `makemigrations --check` deve restituire nessuna differenza prima di chiudere uno sprint che tocca i modelli.
- **Config/segreti:** solo variabili d'ambiente (mai hardcoded), lette in `settings.py` con `os.environ.get(...)`; `.env.example` alla radice documenta le chiavi attese, `.env` reale mai committato.
- **Docker:** un'unica immagine (`backend/Dockerfile`) condivisa da `web`/`worker`/`worker-apply`/`beat`, differenziati solo dal comando lanciato in `docker-compose.yml`. Dallo Sprint 91 l'immagine contiene Playwright + Chromium (dipendenza approvata dal committente, circa +1,7 GB).
- **Testi rivolti all'utente nel backend (Sprint 71):** ogni nuovo messaggio d'errore/validazione, testo di notifica o di email va scritto in italiano dentro `gettext` (`_("…")`, `gettext_lazy` per le costanti di modulo; segnaposto con nome `%(nome)s`, mai f-string) e tradotto in inglese in `backend/locale/en/LC_MESSAGES/django.po`, ricompilando e committando anche il `.mo` (comandi in `DEPLOY.md` §4.9; `apps/common/test_i18n.py` fallisce con voci vuote, `fuzzy` o `.mo` non aggiornato). Fuori da una richiesta (task Celery) usare `translation.override(user.interface_language)`. Non si traducono prompt AI, log, `RunLog` e Django Admin.
- **Stile Python:** niente docstring multi-riga salvo motivare un vincolo non ovvio (es. perché `AUTH_USER_MODEL` punta a un modello custom fin dal primo sprint); niente helper/astrazioni introdotte in anticipo su bisogni futuri.

## Deploy — non mescolare mai `docker-compose.yml` e `docker-compose.prod.yml`

Incidente reale (17/08/2026): sul VPS, `caddy` girava da `docker-compose.prod.yml`
(volumi Docker `static_data`/`media_data`/`frontend_dist`), mentre
`web`/`worker`/`beat`/`frontend` erano stati avviati da `docker-compose.yml`
(dev, bind-mount locale). I due stack non condividono lo storage: i CV
generati finivano nella cartella locale del bind-mount, invisibile a Caddy,
che serve `/media/*` e `/static/*` direttamente dai volumi Docker (vedi
`Caddyfile.prod`) — risultato: PDF generato ma introvabile, pagina bianca al
download, apparentemente casuale/legato al dispositivo ma in realtà
100% lato server.

Regola: su questo VPS pubblico (dominio con TLS reale) **tutti** i servizi
vanno avviati da un solo file compose — sempre `docker-compose.prod.yml`
(procedura in `DEPLOY.md`), mai un mix. Prima di ogni deploy o intervento sul
VPS, verificare la coerenza dello stack in esecuzione:

```
docker inspect <container> --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}'
```

Deve restituire lo stesso path (`.../docker-compose.prod.yml`) per **tutti**
i container del progetto. Se qualcuno avvia `docker-compose.yml` (dev) sul
VPS per debug rapido, va sempre riportato a `docker-compose.prod.yml` con
`build` + `up -d` prima di lasciare il server, non lasciato "per ora così".

## Sicurezza e privacy — regole fisse (Sprint 66–67)
- I file degli utenti (CV, cover letter, foto, export) **non si servono mai** da `/media/*` (Caddy risponde 404): solo da URL firmati a scadenza generati per il proprietario (`apps/common/files.py`). Ogni nuovo tipo di file segue lo stesso schema, con nome casuale su disco.
- Ogni nuova view eredita i permessi di default (login + accettazione legale): dichiarare `permission_classes` solo per gli endpoint che devono esserne esenti, motivandolo.
- Nuovi dati personali raccolti, nuovi fornitori che li ricevono o nuove conservazioni vanno riportati nell'informativa (`frontend/src/legal/`, copia in `Docs/legal/`) aumentandone la versione in `apps/accounts/legal.py` (gli utenti la riaccettano al prossimo accesso), e coperti da export e cancellazione account.
- Testi liberi che finiscono al modello AI o nei PDF hanno sempre un `max_length` lato server.

## Redesign UI (sprint 72–81)
Il redesign è documentato in `Docs/design/` (`README.md`, `DESIGN.md`, `SCREENS.md`, `SPEC-DELTA.md`, `IMPLEMENTATION-PLAN.md`; sprint da 72). Finché uno sprint non lo implementa, **le specifiche in `Docs/01…03` e il codice restano l'as-is**. Le decisioni sulla raccolta (SPEC-DELTA A4/A5, B1–B4) sono implementate nello Sprint 77 e descritte nelle specifiche: Free solo raccolta manuale 1/giorno; Pro raccolta automatica all'orario scelto (nel fuso dell'utente; la attiva l'utente, mai preimpostata — Sprint 81) che condivide la stessa quota giornaliera della manuale; nessun ciclo notturno per nessuno. Le voci ancora **da decidere** sono in `SPEC-DELTA.md §B`: in caso di dubbio chiedere, non assumere.
- Il template PDF del CV è fuori dal redesign; nessun font o risorsa da servizi esterni.

## Cosa NON fare
- Non introdurre dipendenze/librerie non necessarie senza chiedere
- Non modificare l'architettura decisa nelle specifiche tecniche
  senza segnalarlo esplicitamente
- Non reintrodurre il download CV in Word (escluso dall'MVP — solo PDF)
- Non implementare cache offline o sincronizzazione dati sul dispositivo nella PWA ("apertura lista immediata" = reattività dell'API, non cache locale)
- Non introdurre filtri di ricerca oltre keywords, location e tipo ricerca.
  Deroghe esplicite accettate dal committente: il tipo ricerca (Job role
  keyword / Company, sprint-39, per usare `companyInclude` lato Apify);
  dallo Sprint 84 (SPEC-DELTA A17–A19) più città per ricerca con raggio fisso
  di 25 miglia, la **modalità di lavoro** (Qualsiasi / Remoto / Ibrido / In
  sede, solo Pro) e la ricerca nascosta del **lavoro dei desideri** (solo
  Pro, keyword ricavate dall'AI e non mostrate); dallo Sprint 87 (A22) **più
  ruoli o aziende per ricerca** (chip, senza priorità: la fonte non rispetta l'ordine) e **tutto il
  paese** (solo Pro) al posto delle città. Ogni altro filtro di ricerca
  resta escluso
- Non aggiungere stati del job oltre ai tre stabili (nuovo, CV generato, candidatura fatta) più il transitorio (CV in generazione). Gli stati della **candidatura** (Sprint 90: Da completare, Da fare a mano, Inviata, Colloquio, Offerta, Rifiutata; dallo Sprint 91 anche In coda, In compilazione, Servono risposte, Pronta da inviare, Invio in corso, Non riuscita; dallo Sprint 92 Serve il link; `JobApplication.status`) sono un'altra cosa e non toccano questo vincolo: il job passa a "candidatura fatta" solo quando l'utente conferma l'invio
- Non mandare le risposte standard delle candidature all'AI o a terzi senza aggiornare l'informativa (dallo Sprint 91 vanno al modello AI e ai siti delle aziende per la compilazione automatica: informativa 1.4); i **dati sensibili** (categorie protette, EEO) si salvano e si usano solo con il consenso separato e si cancellano alla revoca
- Agente delle candidature: mai inviare un modulo senza la conferma dell'utente, mai un secondo clic di invio, mai creazione di account; l'accesso a un portale solo con l'accesso salvato dall'utente per quel sito (Sprint 95, `PortalCredential` cifrato con `PORTAL_CREDENTIALS_KEY`), scritto dal sistema e mai dal modello, un tentativo per compilazione, utente e password mai al modello, in Langfuse o nei log; navigazione solo verso host pubblici e i domini del modulo (blocco SSRF in `browser.py`); **mai candidature reali nei test automatici**, solo i moduli finti in `apps/applications/test_forms/`; la ricerca del link (Sprint 92) non compila moduli, non accede e non aggira blocchi anti-bot (niente stealth, captcha, proxy o user-agent finti), e nei test usa solo il sito finto `apps/applications/test_sites/`, un modello finto e un Google finto (mai Google, Apify, LinkedIn o siti reali)
- **Certificati (Sprint 93, `apps/applications/tls.py`):** con una catena incompleta si completa prima come un browser (intermedio dall'indirizzo AIA, connessione verificata); solo se non basta si ignora l'errore, **solo** per la catena incompleta di quell'host e **solo** per leggere pagine pubbliche nella ricerca del link: mai per certificati scaduti, di altri domini o autofirmati, mai per compilare o inviare (lì la candidatura va "Da fare a mano" con motivo `certificate`). Ogni caso si registra (`FormLinkSearch.certificate`, note in Admin, RunLog)
- **Pulsante d'ingresso (Sprint 93):** l'agente può premere un pulsante che apre il modulo ("Postuler", "Apply", "Bewerben"…, `entry_like` in `snapshot.js`) solo se nella pagina non ha ancora compilato nulla e il modulo non è già visibile; il clic d'invio finale resta solo del backend, dopo la conferma. Mai bollino Automatica senza aver visto il modulo; "bloccato" solo per i blocchi veri (403/429 con pagina di verifica dopo un nuovo tentativo); sui 429 `Retry-After` (10–30 s) e al massimo 2 nuovi tentativi, mai aggirare Cloudflare
- Non far scalare due volte lo stesso massimale/credito per la stessa azione (vedi guardia di concorrenza sulla generazione CV, §5.2 tecniche)

## Workflow sprint
Il progetto è diviso in sprint, ognuno in un file sprint-NN.md nella
cartella /sprints. Ogni sprint va completato e verificato prima di
passare al successivo. A fine sprint, aggiornare il relativo file con
esito, problemi riscontrati, requisiti soddisfatti.

**Documentazione as-is obbligatoria a ogni sprint** (regola introdotta il
2026-11-14 dopo che gli sprint 40–64 erano stati rilasciati senza
documentazione e ricostruiti a posteriori):
1. Prima di scegliere il numero, guardare sia `git log --oneline` sia
   `ls sprints/`: il numero è il successivo al massimo dei due, e lo
   stesso numero va usato nel commit, nei commenti del codice e nel file
   (in passato le tre numerazioni sono divergite — vedi `sprints/sprint-44.md`).
2. Creare/aggiornare `sprints/sprint-NN.md` (richiesta, decisioni prese col
   committente, implementazione, verifica, cosa manca).
3. Aggiornare **nello stesso commit** le specifiche in `Docs/` toccate dalla
   modifica (01 funzionali, 02 tecniche — modello dati, flussi, tabella API
   §12, test §13 —, 03 contenuto CV), così che descrivano sempre l'as-is;
   aggiornare la riga corrispondente in `Docs/CHANGELOG.md`. Se cambiano
   deploy, variabili d'ambiente o procedure operative: `DEPLOY.md` e
   `.env.example`.
4. Interventi operativi fatti a mano sul VPS (dati, `.env`, container) che
   cambiano il comportamento dell'app vanno annotati nel runbook di
   `DEPLOY.md` §7 in forma generica (mai email, nomi utente, token: il
   repository GitHub è pubblico).
5. Test backend nel container di produzione: sempre con
   `-e DJANGO_DEBUG=true` (vedi `DEPLOY.md` §4.4), altrimenti ~60 test
   falliscono per il redirect HTTPS senza che ci sia una regressione; e con
   `-e REGISTRATION_INVITE_CODE=` (il codice di invito reale del `.env` fa
   fallire i test di registrazione).
