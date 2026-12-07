# Sprint 91 — Candidatura automatica (agente)

> **Periodo:** 2026-12-06 · **Branch:** `sprint-91-candidatura-automatica` (da `main` al commit a2e0df3, dopo il rilascio dello Sprint 90) · **Stato:** **rilasciato in produzione il 2026-12-07** (merge in `main` e deploy con l'OK del committente).

## Input
Seconda parte delle Candidature (Sprint 90). Riferimento tecnico: `Docs/design/CANDIDATURE-PROPOSTA.md` §6–§8, §13. Decisioni: `SPEC-DELTA.md` **A32, A34(b)**. Mockup: `candidatura-in-compilazione`, `candidature-notifiche`, `candidatura-servono-risposte`, `candidatura-pronta` (e la lista con i nuovi stati).

## Cosa deve fare
- Per i job con **modulo esterno senza login**, appena CV e risposte standard sono pronti la candidatura passa **In coda** e poi **In compilazione**: l'agente apre il modulo, lo compila con CV, cover letter (se richiesta), profilo e risposte standard.
- **Coda:** una candidatura alla volta; parte **solo quando il server ha risorse libere** (stato "In coda: parte appena possibile").
- **Autonomia dell'agente:** può saltare i campi facoltativi, mettere valori neutri nelle domande di marketing ("Come ci hai conosciuto" = LinkedIn), riformulare da CV/cover letter/profilo le domande aperte, calcolare "anni di esperienza in X" dalle esperienze. **Non inventa mai fatti** sull'utente.
- **Servono risposte:** per domande obbligatorie senza dato (o la cover letter quando il modulo la chiede e non esiste) si ferma, invia una **notifica** "Servono N risposte per la candidatura a …", l'utente risponde in app (con "Salva tra le risposte standard") e l'agente riprende da solo.
- **Conferma obbligatoria prima dell'invio:** stato **Pronta da inviare** con notifica, screenshot del modulo compilato, riepilogo campo → valore con la **fonte** di ogni valore ("Risposte standard", "Dal profilo", "Dalla cover letter", "Scelto da noi"). "Invia candidatura" / "Annulla".
- **Inviata:** screenshot della conferma, job in "Candidatura fatta", notifica.
- **Riserva:** Easy Apply di LinkedIn, login/registrazione, captcha, test → **Da fare a mano** (flusso dello Sprint 90, con il motivo). Errori tecnici → **Fallita**, si può riprovare.

## Correzioni dello Sprint 90 da includere
- **Filtri della sezione Candidature:** il numero è attaccato all'etichetta ("Da fare0", "Inviate25"). Va staccato con uno spazio o mostrato come nel mockup `candidature-lista` ("Da fare 3": numero dopo l'etichetta, separato e un po' più tenue). Verificare anche in inglese e con la dimensione del testo Grande.
- **Pulsanti in fondo al dettaglio del job:** con il CV già generato oggi compaiono due pulsanti grandi, "Segna candidatura fatta" e "Candidati", che occupano troppo spazio. "Segna candidatura fatta" va spostato nel **menu dei tre puntini** in alto (per tutti i piani); in fondo resta **solo "Candidati"** a tutta larghezza (per Free e Pro apre l'invito a Executive, come oggi). Senza CV generato la barra in fondo resta com'è (mockup `detail-candidati`).

## Indicazioni per chi implementa (non vincolanti)
- Componenti approvate dal committente: **Playwright + Chromium** nell'immagine e un **processo Celery dedicato** (`worker-apply`, coda `apply`, concorrenza 1), stessa immagine di web/worker/beat. Controllare la memoria libera prima di avviare una sessione del browser; se il VPS non basta, segnalarlo (il committente è d'accordo a ingrandirlo).
- Agente a strumenti sul DOM (§7 della proposta), clic finale di invio eseguito dal backend solo dopo la conferma, ripresa con piano di compilazione salvato (§7.2), limiti di passi/tempo/costo (§7.3), sicurezza (§8: prompt injection, navigazione limitata, blocco SSRF, nessun login).
- Modello AI configurabile (`BEDROCK_APPLY_MODEL`), tracciato su Langfuse (Sprint 89). Quota e prezzo extra da fissare dopo la misura dei costi.
- Test con moduli finti in locale (§13); **mai** candidature reali nei test automatici.

## Da aggiornare nello stesso commit dell'implementazione
`CLAUDE.md` (nuove dipendenze e servizio), specifiche 01 e 02, `DEPLOY.md` (nuovo servizio, risorse), `.env.example`, informativa (siti/ATS delle aziende come destinatari, screenshot conservati), export e cancellazione, `CHANGELOG.md`, questa scheda, test.

## Punti da verificare in revisione
1. **Copertura reale** dai numeri della misura dello Sprint 90.
2. **Costo AI per candidatura** e prezzo extra/quota per Executive.
3. **Durata di conservazione** di screenshot e piano di compilazione.
4. **Passaggio all'invio diretto** (senza conferma): criteri, da decidere dopo i primi risultati.
5. **Dimensione del VPS** necessaria con il browser attivo insieme alle raccolte.

## Decisione del committente sul link al modulo (2026-12-06)
La misura dello Sprint 90 ha mostrato che la fonte restituisce solo il link LinkedIn anche per le candidature esterne (78 % degli annunci) e nessun link al sito dell'azienda. Decisione (SPEC-DELTA A34(b)):
- il link al modulo si legge dalla **pagina pubblica dell'annuncio su LinkedIn**, come fa già l'import da link, **solo al momento della candidatura**: un job alla volta, solo per Executive, solo dopo "Candidati" e solo per i job con candidatura esterna (`Job.apply_type = external`, salvato dallo Sprint 90);
- se la lettura fallisce la candidatura diventa **"Da fare a mano"** con il link LinkedIn;
- gli **Easy Apply** vanno subito in "Da fare a mano" (già dallo Sprint 90);
- la misura degli ATS (più frequenti, quanti chiedono un login) si fa in questo sprint su un piccolo campione di candidature vere.

Lo Sprint 91 non è più bloccato dalla mancanza del link.

## Decisioni del committente sulla proposta (2026-12-07)
- **Modello:** si parte con **Sonnet 5.5** (`eu.anthropic.claude-sonnet-5-5`, verificato con una chiamata dal worker di produzione); si misurano i costi su Langfuse e, se costa troppo, si passa a Haiku 5.5 cambiando solo `BEDROCK_APPLY_MODEL`.
- **Memoria:** se non c'è memoria libera la candidatura **continua ad aspettare in coda** (nessun limite a 30 minuti); dopo **24 ore** diventa "Non riuscita" con "Riprova".
- **Limiti:** in fase di test non si taglia: restano solo reti di sicurezza larghe e configurabili contro i cicli (non misurabili dall'utente). L'unico limite per l'utente è **10 candidature automatiche al giorno**; oltre, le candidature restano in coda per i giorni successivi.

## Implementazione
**Backend** (`apps/applications/`):
- `form_link.py`: legge il link al modulo dalla pagina pubblica dell'annuncio su LinkedIn (`applyUrl` / link `externalApply`, parametro `url=`), solo alla creazione della candidatura, una GET, solo per job `external`; il link è accettato solo se pubblico e non LinkedIn.
- `netguard.py`: URL accettati solo se tutti gli indirizzi DNS dell'host sono pubblici; dominio registrabile.
- `snapshot.js` + `browser.py` (`FormSession`): Chromium headless di Playwright, nessun download, service worker bloccati, ogni richiesta controllata (`context.route`), documenti scaricati senza seguire i reindirizzamenti (`route.fetch(max_redirects=0)`) così ogni passo è ricontrollato, nomi dei servizi del compose irraggiungibili, navigazione limitata al dominio del modulo e agli ATS noti; screenshot, verifica della conferma.
- `package.py`: dati dell'utente per l'agente (profilo, esperienze con anni per ruolo senza doppi conteggi, risposte standard con i dati sensibili solo col consenso, risposte date in app, CV e cover letter in PDF).
- `agent.py`: ciclo a strumenti (compila, scegli, spunta, carica, clic, leggi, chiedi all'utente, passa a mano, pronta) con Sonnet 5.5, prompt caching, tracce Langfuse con il costo; clic d'invio rifiutati all'agente; piano di compilazione ripetuto senza AI alla ripresa e all'invio; `submit` con il clic del backend.
- `tasks.py`: `run_application` (coda `apply`, controllo della memoria con attesa fino a 24 ore, compilazione, invio con esiti inviata / non confermata / rifiutata / modulo cambiato), notifiche, `RunLog` `job_application`, `dispatch_queued_applications` ogni 15 minuti, pulizia di screenshot e piani (90 giorni dopo l'invio, 30 per le non inviate).
- `services.py`: strada della candidatura alla creazione, avvio automatico quando risposte standard e CV sono pronti (anche dal segnale del CV), massimale giornaliero con `run_date`, risposte alle domande (con "Salva tra le risposte standard"), invio, annulla, riprova.
- API: `questions/`, `send/`, `cancel/`, `retry/`; screenshot da URL firmati (`/api/files/application-screenshot/…`).
- Migrazioni `applications/0003_agent`, `0004_dispatch_schedule`, `jobs/0027`. Servizio `worker-apply` nei due compose; Playwright + Chromium nel `Dockerfile`.
- Informativa **1.4** (agente, siti delle aziende e loro fornitori di moduli come titolari autonomi, screenshot e conservazione), export con gli screenshot, cancellazione dei file con candidatura e account. 17 testi nuovi tradotti in inglese.

**Frontend:** `AgentViews.jsx` (avanzamento, domande, riepilogo con fonti e "Invia candidatura"), stati e filtro "In corso" in `applicationStatus.js`, rami per stato e banner "Non riuscita" in `ApplicationPage.jsx`, aggiornamento automatico ogni 10 secondi mentre l'agente lavora, circa 100 testi nuovi in it/en.

**Correzioni dello Sprint 90:** nei filtri il numero è uno `span` separato, dopo l'etichetta e più tenue; nel dettaglio del job "Segna candidatura fatta" è sempre nel menu ⋯ e, con il CV, in fondo resta solo "Candidati" a tutta larghezza.

**Correzione trovata in verifica:** se il worker si interrompe dopo il clic d'invio (es. memoria esaurita), il task ripreso non clicca una seconda volta: la candidatura passa a "Da fare a mano" con "invio non confermato"; lo stesso per un errore subito dopo il clic.

## Verifica
- Test backend: `apps/applications/test_sprint91.py` (rete e link, coda, massimale, memoria, endpoint, invio interrotto, agente con **moduli finti in locale**: un server HTTP locale e un modello finto, nessuna chiamata AI e nessun sito reale). Risultati in fondo.
- e2e: `applications.spec.js` aggiornato (i job di prova senza tipo di candidatura sono "Da fare a mano"), nuovo test del dettaglio con il CV e delle schermate dell'agente con stati finti (`set_e2e_application`, solo con DEBUG); `layout.spec.js` con le schermate dell'agente con testi lunghi, in inglese e con il testo Grande.
- Lint e build del frontend, chiavi di traduzione presenti in it/en.

## Risposte ai punti da verificare in revisione
1. **Copertura reale:** da misurare sulle prime candidature vere (campo `form_host` e motivi del "Da fare a mano" in Admin). Il formato della pagina pubblica di LinkedIn da cui si legge il link **non è stato verificato su una pagina reale** (nessuna lettura di LinkedIn durante lo sprint): da controllare alla prima candidatura.
2. **Costo AI per candidatura:** si misura su Langfuse (`apply_agent`, costo per trace) e nel campo `ai_cost`; quota e prezzo extra per Executive da decidere dopo.
3. **Conservazione:** screenshot e piano 90 giorni dopo l'invio, 30 per le candidature non inviate; il riepilogo resta con la candidatura.
4. **Invio diretto senza conferma:** non fatto; la conferma resta obbligatoria.
5. **VPS:** Chromium usa 400–900 MB; il task parte solo con almeno 1400 MB liberi. L'immagine cresce di circa 1,7 GB. Se le candidature restano spesso in attesa di memoria, ingrandire il VPS.

## Differenze rispetto ai mockup
Vedi `Docs/design/SCREENS.md` (Sprint 90–91): pagina del modulo senza totale, frase sul server occupato solo In coda, nessun "non è nel tuo profilo" sotto le domande, tre azioni con l'agente.

## Esito dei test (2026-12-07)
- Backend: **585 test verdi** (suite completa con `DJANGO_DEBUG=true`, compresi `test_i18n` e i 15 di `test_sprint91.py`); `makemigrations --check` senza differenze.
- e2e: **108 test verdi** (suite completa, un worker) più il nuovo test di impaginazione delle schermate dell'agente (3 su 3: chromium, iPhone 13, iPhone SE).
- Frontend: chiavi di traduzione presenti in it/en, oxlint senza errori, build riuscita.
- Nessuna candidatura reale, nessuna lettura di LinkedIn e nessuna chiamata AI nei test.

## Rilascio (2026-12-07)
Con l'OK del committente: merge fast-forward in `main`, deploy da `docker-compose.prod.yml` secondo `DEPLOY.md` §4.15 (dettagli in §9). Verificati migrazioni, task periodico, `worker-apply` pronto, Chromium avviabile nel container, informativa 1.4, sito e API 200. **Da fare:** prima candidatura reale da un account Executive di prova del committente, per verificare la lettura del link da LinkedIn e misurare il costo su Langfuse.
