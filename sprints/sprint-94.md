# Sprint 94 — Prova delle candidature automatiche e correzioni piccole

> **Periodo:** 2026-12-12 · **Branch:** `sprint-94-prova-candidature` (da `main` al commit cc14cdd, dopo il rilascio dello Sprint 93) · **Stato:** prova fatta in produzione; correzioni piccole e, con l'OK del committente, blocco del doppio invio, memoria, iframe e pagine di errore; **rilasciato** il 2026-12-12 (sezione "Rilascio").

## Input
Il committente ha chiesto di portare avanti una per una, con l'agente di produzione (coda `worker-apply`, una alla volta, col controllo della memoria), tutte le candidature "Da fare" dell'account Executive di prova (prima quelle col bollino Automatica, poi Serve il link e Da fare a mano, esclusi gli Easy Apply), con l'autorizzazione a inviarle, raccogliendo tutti i problemi. Regole della prova: domande neutre scelte da Claude Code, domande di fatto solo da profilo, CV e risposte standard (mai fatti inventati), OTP inseriti dal committente, nessun aggiramento dei blocchi anti-bot, nessun account o login sui portali, correzioni solo piccole e sicure su questo branch. Prima di tutto la verifica del bug dell'OTP (il sito ne chiede un secondo).

Nove candidature provate. Il dettaglio per azienda è solo nel report al committente (il repository è pubblico); qui i casi sono descritti per tipo di portale.

## Esito della prova (2026-12-12)
| Portale | Esito | Dove si è fermata |
|---|---|---|
| Sito WordPress con modulo in AJAX | inviata (confermata dall'email dell'azienda) | il backend aveva segnato "invio non confermato" due volte: in tutto **due invii** |
| Lever | inviata? da confermare | "invio non confermato": il clic è partito mentre il sito analizzava il CV |
| Phenom (portale carriere di un'azienda) | ferma | menu dei paesi oltre le 80 voci, casella della privacy personalizzata, due domande senza etichetta, giro infinito di domande |
| Teamtailor | ferma | data di nascita (`<input type="date">`) e CV caricato che il sito toglie dal campo |
| Teamtailor | ferma | annuncio chiuso |
| Workday (da un sito aziendale) | ferma | "Jetzt bewerben" apre una nuova scheda; poi Workday in manutenzione |
| ATS dualoo in iframe | ferma | iframe escluso; il widget Turnstile dentro il modulo letto come "pagina di verifica" |
| Portale carriere con OTP via email | ferma | bug dell'OTP (sotto) e crash di Chromium per memoria |
| Sito irraggiungibile dal VPS | ferma | nessuna connessione TCP (anche con curl) |

### Bug dell'OTP (verificato su RunLog e Langfuse)
Prima esecuzione: CV caricato, email inserita, clic su "invia codice", `ask_user` per il codice → la candidatura va in Servono risposte e **il browser si chiude** (`_fill` chiude sempre la `FormSession` a fine task). Alla ripresa una nuova sessione ripete il piano (`agent.replay`) **compreso il clic che invia il codice**: il sito manda un nuovo OTP e quello inserito dall'utente non vale più. Proposta (non implementata, da decidere): domanda di tipo `otp` che tiene aperta la sessione dentro il task e legge la risposta dal database per un tempo massimo (es. 10 minuti, `worker-apply` occupato nel frattempo; `answer_questions` non rimette in coda se il task sta aspettando); il clic che fa partire un codice si segna nel piano e non si ripete mai nel replay; scaduto il tempo, la candidatura torna in Servono risposte con il testo "codice scaduto, ne chiediamo uno nuovo".

## Correzioni fatte sul branch (piccole e sicure)
Agente e browser (`agent.py`, `browser.py`, `snapshot.js`, `package.py`, `services.py`):
1. **Giro infinito di domande** (regressione dello Sprint 93): le risposte date per la candidatura salvano anche l'etichetta del campo (`user_answers[].field`); il pacchetto ha l'elenco delle domande già risposte (`Package.answered`) e un handoff `unsupported` su un campo già risposto resta "Da fare a mano" con la nota dell'agente invece di riproporre la domanda. Nel pacchetto la riga della risposta indica anche il campo.
2. **Date**: per `<input type="date">` il browser converte GG-MM-AAAA (anche con / e .) in AAAA-MM-GG; il campo è segnato "(data: AAAA-MM-GG)" nella pagina letta dall'agente. Dopo ogni compilazione si rilegge il valore: se il campo è rimasto vuoto l'agente riceve un errore chiaro invece di "ok" (`ValueNotAccepted`).
3. **Menu lunghi**: oltre le 80 opzioni il menu è segnato come troncato; l'agente può scegliere un'opzione non elencata (la cerca il browser) e le domande all'utente su questi menu diventano a testo libero (anche oltre le 30 opzioni).
4. **Caselle personalizzate**: se il clic di Playwright non cambia lo stato, clic dal DOM e controllo dello stato.
5. **CV caricato e tolto dal campo**: un campo file obbligatorio vuoto non blocca "Pronta da inviare" se il nome del file caricato in questa pagina compare nella pagina (alcuni ATS caricano subito e svuotano il campo).
6. **Etichette**: se il contenitore più vicino al campo è vuoto si sale di tre livelli al massimo prima di usare il nome tecnico (domande personalizzate di Lever: prima "cards[…][field0]").
7. **Link che aprono una nuova scheda** (`target=_blank`, es. "Jetzt bewerben" verso l'ATS): si aprono nella stessa pagina se il dominio è permesso (prima la nuova scheda nasceva vuota e si chiudeva).
8. **Invio**: prima del clic finale, se il piano carica un file si aspetta che il sito finisca di elaborarlo (nessuna richiesta di pagina, script o AJAX in corso per 0,7 s, al massimo 15 s: `wait_quiet`) e si ricompilano i campi svuotati dal sito; dopo il clic si aspetta allo stesso modo la risposta AJAX. `networkidle` di Playwright scatta una sola volta, al primo caricamento: l'attesa di prima dopo il clic era di fatto 0,3 s.
9. **Conferma dell'invio**: un messaggio di ringraziamento in un riquadro `role="alert"` non è un errore; conta anche una conferma comparsa nel testo completo della pagina dopo il clic (non presente prima), oltre l'estratto di 2500 caratteri; più frasi di conferma (francese, tedesco, italiano, inglese).
10. **Widget Turnstile**: l'iframe di `challenges.cloudflare.com` dentro un modulo con campi non è una pagina di verifica (`link_finder.WIDGET_MARKER_JS`); lo resta su una pagina senza campi. **dualoo** tra gli ATS noti (modulo in iframe sul sito dell'azienda).

CV (`apps/cv/tasks.py`): dopo un CV generato in background la candidatura parte subito (il segnale sul CV arrivava quando il job era ancora "in generazione"; prima partiva solo alla successiva apertura della lista).

## Seconda parte: completamento prima del rilascio (richiesta del committente)
Dopo il report il committente ha chiesto, prima del rilascio: il blocco del doppio invio, il blocco di immagini, font e media con la misura della memoria, il modulo in un iframe di qualsiasi ATS nella pagina dell'annuncio, nessuna pagina di errore o manutenzione come link del modulo, test sui siti finti; poi la correzione delle sue risposte standard in produzione (solo dati, mai nel repository) e il rilascio se tutti i test sono verdi. Nessuna candidatura reale rilanciata: le candidature ferme restano come sono e la seconda prova si farà su job nuovi.

1. **Blocco del doppio invio** (`services.py`, `tasks.py`, `views.py`, migrazione `applications/0007_sprint94_not_received`): dopo un invio non confermato (`manual_required`/`submit_unverified`) la candidatura non si compila né si invia di nuovo (messa in coda, invio, "Usa questo link" anche con un link incollato di nuovo, "Riprova", rimozione: 409 "Prima dicci se è arrivata l'email di conferma dell'azienda.") finché l'utente non risponde a **"È arrivata l'email di conferma?"**: **Sì** → Inviata e job in "Candidatura fatta" (`submitted/`, come prima); **No** → Non riuscita con il motivo nuovo `not_received` ("l'email di conferma non è arrivata. Puoi riprovare…") e "Riprova" rimette in coda (nuova compilazione e nuova conferma prima dell'invio). Stessa regola se il job è già "Candidatura fatta" (anche segnato a mano): niente partenza automatica, 409 "Questa candidatura risulta già inviata." e un task già in coda la segna Inviata senza aprire il browser (`already_sent`). La rimozione è bloccata perché una candidatura nuova sullo stesso job ripartirebbe da capo: è così che nella prova c'è stato il secondo invio.
2. **Memoria** (`browser.py`): nella ricerca del link e nella compilazione il browser blocca anche **immagini e font** (oltre a media, websocket, eventsource, manifest); script, AJAX, pagine e i file caricati nel modulo passano. Misura sotto.
3. **Modulo in un iframe di qualsiasi ATS** (`browser.py`): nella compilazione un iframe di primo livello della pagina dell'annuncio (già su un dominio permesso) può venire da un host pubblico qualunque, sempre con il blocco SSRF e gli indirizzi interni bloccati; esclusi captcha, pubblicità, video, social, chat e banner dei cookie (`EMBED_BLOCKLIST`); l'iframe entra nella pagina letta dall'agente solo se contiene un modulo (almeno due campi visibili o un campo file). La pagina principale resta sui domini del modulo; un reindirizzamento dentro un iframe non allarga più i domini permessi.
4. **Pagine di errore o di manutenzione** (`link_finder.py`): mai salvate come link del modulo. Se l'annuncio (anche dopo un reindirizzamento, es. un portale in manutenzione) o la pagina dopo "Candidati" è una pagina di errore (HTTP 404/410/5xx, indirizzo tipo `maintenance-page`, `/404`, `/error`, o testo breve tipo "scheduled maintenance", "Wartungsarbeiten", "page not found", "pagina non trovata") l'esito è `unreadable` con il link di partenza (`posting`): Da fare a mano, l'utente può incollare di nuovo il link più tardi. Un annuncio "Maintenance Manager" non è una pagina di manutenzione (il testo conta solo su pagine brevi).

Interfaccia (PWA): nella candidatura "Da fare a mano" con invio non confermato il riquadro **"È arrivata l'email di conferma?"** con "Sì, è arrivata" / "No, non è arrivata" e "Vedi la pagina dopo l'invio" (screenshot), al posto delle azioni dell'invio a mano e senza "Rimuovi"; nella lista il suggerimento "è arrivata l'email di conferma?" e lo swipe "Rimuovi" risponde con lo stesso invito. Non riuscita con `not_received` ha il suo testo.

### Memoria di Chromium prima e dopo (misura del 2026-12-12)
Annuncio finto in locale con modulo, 10 immagini JPEG 1920×1080 e 4 font (25,5 MB in tutto), Chromium headless della stessa immagine di produzione in un container usa e getta; PSS di tutti i processi di Chromium dopo il caricamento, lo scorrimento fino in fondo e la lettura del modulo, 3 prove per lato:

| | prova 1 | prova 2 | prova 3 | mediana |
|---|---|---|---|---|
| prima (solo media bloccati) | 340 MB | 339 MB | 332 MB | **339 MB** |
| dopo (immagini e font bloccati) | 187 MB | 188 MB | 188 MB | **188 MB** (−151 MB, −45%) |

Su un portale reale pesante il risparmio dipende dalle immagini della pagina; il limite del container (1300 MB) e la soglia di memoria libera (1400 MB) restano invariati.

### Risposte standard dell'account di prova (solo dati di produzione)
Corrette a mano nel database di produzione, solo per l'account Executive di prova del committente (nessun dato nel repository): indirizzo con via (campo Indirizzo), CAP e regione (risposte personalizzate già presenti), città e paese nel profilo (gli stessi campi che l'agente legge come "Città" e "Paese"; valgono anche per i CV generati da qui in poi); tolte due risposte personalizzate salvate per sbaglio durante la prova (un "Country Code" e un "Country" sbagliati); prefisso del telefono indicato come risposta personalizzata. Procedura generica in `DEPLOY.md` §7.8.

## Proposte non implementate (da decidere)
- **OTP** con la sessione aperta (sopra).
- **Memoria**: limite del container o soglia rivisti, misura su Langfuse/dmesg (il blocco di immagini e font è fatto, sopra).
- **Validazione dei portali Phenom** ("Email is required" con il campo pieno): uscire dal campo (blur) dopo la compilazione.
- **Radio senza etichetta** nei portali Phenom ("jsqData"): etichetta dal contenitore della domanda.
- **Annuncio chiuso**: motivo dedicato invece di "Modulo non compilabile".

## Verifica
- **Backend:** 652 test Django, tutti verdi il 2026-12-12 (immagine di produzione con il codice del branch montato, `-e DJANGO_DEBUG=true -e REGISTRATION_INVITE_CODE=`, PostgreSQL usa e getta su una rete dedicata, rimossi a fine prova); 17 in `test_sprint94.py` (10 della prima parte, 7 nuovi: 4 del blocco del doppio invio, 1 dell'iframe con immagini e font bloccati, 2 delle pagine di errore). `makemigrations --check`: nessuna differenza. Solo moduli e siti finti in locale (`test_forms/sprint94*.html`, un secondo server su 127.0.0.2 come ATS "estraneo", il sito finto di `test_sprint93`): mai siti reali.
- **e2e** (stack usa e getta con la produzione accesa, backend dell'immagine di produzione con il codice del branch, dev server Vite, Chromium, un worker): `applications.spec.js` **8/8**, compreso il nuovo test "È arrivata l'email di conferma?" (stato finto `manual_unverified`).
- **Lint** (`oxlint src e2e`): 0 errori (9 avvisi già presenti). **Build** Vite: ok.
- **Memoria**: misura sopra (script usa e getta, non nel repository).

## Rilascio (2026-12-12)
- Prima: nessuna raccolta (sabato, nessun task Celery attivo, nessuna richiesta di scrittura nell'ultima mezz'ora), nessuna candidatura o ricerca del modulo in corso; backup locale del database e dei file (`backup_database`, `db-2026-12-12.dump`); tag `pre-sprint94` delle immagini `web`, `worker`, `worker-apply`, `beat`, `frontend-build`; correzione dei dati dell'account di prova (sopra) dopo il backup.
- Fast-forward di `main` al commit 9f6f42c; build una alla volta di `web`, `worker`, `worker-apply`, `beat`, poi `frontend-build`; `up -d` alle 11:10 UTC (tutti i servizi ricreati tranne `db`, `redis` e `caddy`, invariati).
- Dopo: migrazione `applications/0007_sprint94_not_received` applicata; `worker-apply` pronto con `find_form_link` e `run_application`; tutti i container da `docker-compose.prod.yml` con le immagini nuove; home, `/api/legal/` e login dell'Admin 200 (le API autenticate 401 senza token, come atteso); il bundle servito contiene la nuova chiamata `not-received/`; nessun errore nei log di `web`, `worker`, `worker-apply`, `beat` e `caddy`. Le candidature ferme della prova sono invariate (nessuna in coda o in compilazione); quella in "invio non confermato" mostra la domanda sull'email di conferma.
- Nessuna candidatura reale rilanciata.

## Cosa manca
- OTP con la sessione aperta e le altre proposte sopra.
- Seconda prova delle candidature reali su job nuovi aggiunti dal committente (le candidature ferme della prima prova restano come sono).
- Conferma dell'invio su Lever: la candidatura è in "invio non confermato" e mostra la domanda "È arrivata l'email di conferma?".
