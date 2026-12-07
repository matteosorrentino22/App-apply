# Sprint 90 — Candidature (fase manuale) e piano Executive

> **Periodo:** 2026-12-06 · **Branch:** `sprint-90-candidature` (da `main` al commit f28352d, mai su `main`) · **Stato:** **rilasciato in produzione il 2026-12-07** (OK del committente; merge fast-forward su `main`, deploy secondo `DEPLOY.md` §4.14). Lo **Sprint 91** (agente automatico) parte dopo il rilascio di questo.

## Input
Il committente vuole automatizzare le candidature. Riferimento tecnico: `Docs/design/CANDIDATURE-PROPOSTA.md` (proposta del 2026-12-06), rivista con il committente. Decisioni: `Docs/design/SPEC-DELTA.md` **A29, A30, A31, A33, A34(a)**. Mockup approvati in `Docs/design/mockups/` (`SCREENS.md`, "Sprint 90–91"). Requisito trasversale: app "executive", **pochi tocchi da telefono**; quando l'utente decide di candidarsi deve vedere soprattutto **le azioni che gli sono richieste**.

Numero: `git log` e `ls sprints/` arrivano a 89.

## Parte 0 — Misura (prima di scrivere codice)
Sui job raccolti negli ultimi 30 giorni: quanti sono Easy Apply di LinkedIn e quanti hanno un link esterno; tra gli esterni, domini e ATS più frequenti (Greenhouse, Lever, Workday, SmartRecruiters…) con conteggi e percentuali; quanti richiedono probabilmente un login. Controllare anche, su risposte grezze della fonte, **quali campi contengono il link al sito dell'azienda** (es. `applyUrl`, `applyType`) e perché oggi "Vai all'annuncio" porta quasi sempre su LinkedIn. Riportare i numeri nella scheda: servono per lo Sprint 91.

## Esito della misura (2026-12-06, sola lettura, nessun dato personale)
| Misura | Risultato |
|---|---|
| Job raccolti negli ultimi 30 giorni | 8.328 |
| `apply_url` salvato verso LinkedIn | **8.328 (100 %)**: nessun link al sito dell'azienda è mai stato salvato |
| Annunci grezzi della fonte esaminati (esecuzioni del 04–05/12, l'unico storico disponibile sull'account attuale della fonte) | 258 |
| `applyType` = `EXTERNAL` (candidatura sul sito dell'azienda) | 202 (**78 %**) |
| `applyType` = `EASY_APPLY` (candidatura dentro LinkedIn) | 56 (**22 %**) |
| Campi della fonte con il link al sito dell'azienda | **nessuno**: `applyUrl` e `jobUrl` contengono sempre il link LinkedIn dell'annuncio, anche per gli `EXTERNAL`; nessun altro campo contiene link esterni; l'actor non ha un'opzione per ottenerlo (schema di input letto il 2026-12-06) |
| Descrizioni con un link | 772 su 8.328 (9 %); domini di ATS citati nel testo: trascurabili (non utilizzabili per misurare gli ATS) |
| ATS più frequenti e quanti richiedono un login | **non misurati**: il link vero si trova solo nella pagina pubblica dell'annuncio su LinkedIn (o nel suo reindirizzamento), e lo scaricamento in serie di quelle pagine non è stato autorizzato in questa sessione; serve una decisione del committente |

**Perché "Vai all'annuncio" porta sempre su LinkedIn:** la fonte restituisce in `applyUrl` il link LinkedIn dell'annuncio anche per le candidature esterne, e il codice salva `applyUrl or jobUrl`, cioè sempre LinkedIn. Il tipo `applyType` non viene salvato.

## Parte 1 — Piano Executive (A29)
- Nuovo valore del piano, sopra Pro: **tutto ciò che vale per Pro vale per Executive** (massimali, raccolta automatica, modalità, lavoro dei desideri…), in più le Candidature. Assegnato dal Django Admin.
- Free e Pro vedono le Candidature bloccate con invito a **Executive** (mockup `candidature-bloccata`, `candidature-swipe-upsell`).

## Parte 2 — Sezione Candidature e avvio (A30)
- Barra: **Jobs · Candidature · Ricerche · Profilo · Impostazioni** (mobile e desktop).
- **Swipe a destra** sulla card del job = Candidati (a sinistra resta archivia); pulsante **Candidati** nel dettaglio (mockup `detail-candidati`, con "Genera CV" secondario). La candidatura viene creata, il job resta in lista, avviso "Aggiunta alle candidature · N azioni da fare" con Annulla.
- Lista (mockup `candidature-lista`): Risposte standard in cima; filtri Da fare / In corso / Inviate / Colloquio / Offerta / Rifiutate; card piccole con stato, ruolo, azienda, riga di contesto e badge "N azioni". Swipe a sinistra su una card = rimuovi, con Annulla.
- Le candidature già segnate a mano come "Candidatura fatta" compaiono come **Inviate** (migrazione dei dati). La segnatura manuale dal dettaglio resta per tutti i piani.

## Parte 3 — Azioni della candidatura (A31)
- Mockup `candidatura-azioni`, `candidatura-cv-in-generazione`: azioni numerate con barra di avanzamento.
  1. **Risposte standard** (solo la prima volta): questionario `risposte-standard`, con tutti i campi di §5 della proposta; i **dati sensibili** (categorie protette, EEO) si salvano **solo con consenso esplicito separato**, altrimenti si risponde sempre "Preferisco non rispondere".
  2. **CV**: "Generalo tu" fa partire la generazione **in background** (l'azione mostra "In generazione…" e si spunta da sola; l'utente può continuare a usare l'app) oppure "Lo genero e lo modifico" (editor attuale). Nessuna generazione automatica allo swipe.
  3. **Cover letter**: nello Sprint 90, finché non c'è l'agente, azione facoltativa ("Generala tu" / "Salta"); dallo Sprint 91 viene chiesta solo se il modulo la richiede.
- Stati della candidatura (non del job): Da completare, Inviata, Colloquio, Offerta, Rifiutata, Da fare a mano (e quelli dello Sprint 91). Dopo l'invio, schermata `candidatura-inviata` per aggiornare lo stato.

## Parte 4 — Invio manuale (A33)
- Finché non c'è l'agente, **tutte** le candidature si inviano così (mockup `candidatura-a-mano-pacchetto`, `candidatura-a-mano-conferma`): pacchetto pronto (CV e cover letter da scaricare, risposte con pulsante Copia, dati del profilo), pulsante "Apri il modulo" sul link migliore disponibile; al ritorno nell'app "Hai inviato la candidatura?" → Inviata e job in "Candidatura fatta".

## Parte 5 — Link al sito dell'azienda (A34a) — **tolta dallo sprint**
*Decisione del committente (2026-12-06), dopo la misura: la fonte non restituisce il link al sito dell'azienda, quindi "Vai all'annuncio" resta com'è (link LinkedIn). Il testo sotto resta come storico della richiesta.*

- Salvare sia il link LinkedIn sia quello del sito dell'azienda. "Vai all'annuncio" porta al **sito dell'azienda** quando c'è (etichetta "Sito azienda"), altrimenti a LinkedIn ("Candidati su LinkedIn"). Correggere la lettura dei campi della fonte in base alla Parte 0.

## Decisioni del committente (2026-12-06)
- Approvate tutte le proposte: piano **Executive**, modelli in una nuova app `applications`, CV "Generalo tu" **in background con quota scalata una volta sola**, migrazione delle "Candidatura fatta" a **Inviate**, **informativa 1.3**.
- "Vai all'annuncio" resta com'è (Parte 5 tolta).
- Link al modulo dell'azienda nello Sprint 91: letto dalla pagina pubblica dell'annuncio su LinkedIn solo al momento della candidatura (dettagli in `sprints/sprint-91.md` e SPEC-DELTA A34); da questo sprint si salva `applyType` della fonte (Easy Apply → "Da fare a mano").

## Implementazione
**Backend**
- `User.Plan.EXECUTIVE` (`accounts/0015`), `User.PRO_TIER_PLANS`, property `has_pro_features` e `has_applications`; tutti i controlli `plan == "pro"` sostituiti (massimali in `usage.py` e nelle tre generazioni, import, raccolta automatica, ricerche, lavoro dei desideri, `/me`); `SEARCH_LIMITS["executive"]` = valori Pro; segnale del downgrade solo verso Free.
- `Job.apply_type` (`""` / `external` / `easy_apply`, `jobs/0026`) dalla normalizzazione Apify (`applyType`), salvato in raccolta ed esposto nel `JobSerializer`.
- Nuova app `apps/applications`: modelli `ApplicationAnswers` e `JobApplication`, admin, servizi (azioni calcolate, creazione idempotente, invio, esito, collegamento con "Candidatura fatta" in `apps/jobs/application.py`), API (§12.5 delle tecniche, 403 `executive_required`), migrazione dati `0002` delle "Candidatura fatta" a Inviate.
- CV in background: `start_background_cv_generation` (guardia e riserva nella richiesta) e task `apps.cv.tasks.generate_cv_in_background`; se la coda non è raggiungibile la riserva torna indietro (409).
- Export (`application_answers`, `job_applications`) e cancellazione in cascata; informativa **1.3** (`legal.py`, `PrivacyContent.jsx`, `Docs/legal/`): risposte standard, nessun invio all'AI o a terzi in questo sprint, dati sensibili (art. 9) solo con consenso esplicito separato, revocabile, cancellati alla revoca. Quattro messaggi nuovi del server tradotti in inglese.

**Frontend**
- Barra a 5 voci (`AppShell.jsx`; etichette a 11 px, a capo se serve con il testo Grande).
- Swipe a destra in `SwipeToArchive` / `JobCard` / `JobListPage` (avviso con "N azioni da fare" e Annulla solo per una candidatura nuova; invito a Executive per Free e Pro, `ExecutiveUpsellSheet`); "Candidati" nel dettaglio con "Genera CV ▾" o "Segna candidatura fatta" in secondario (`SplitButton variant="secondary"`).
- `pages/applications/`: lista con filtri, card e swipe a sinistra per rimuovere; vista bloccata; candidatura con azioni numerate, avanzamento, aggiornamento ogni 10 s durante il CV in background, pacchetto per l'invio con "Copia", "Apri il modulo su LinkedIn", "L'ho già inviata", domanda "Hai inviato la candidatura?" al ritorno nell'app, esito; risposte standard con i dati sensibili solo dopo la spunta del consenso.
- "Lo genero e lo modifico" e "Generala" aprono il dettaglio del job con il pannello già aperto.
- `utils/plan.js` (`hasProFeatures`, `hasApplications`) al posto di `plan === 'pro'`. Traduzioni it/en (sezione `applications`, `account.plan_executive`).

**Differenze rispetto ai mockup:** niente "Sito azienda" (Parte 5 tolta); nella lista niente filtro "In corso" (nessuno stato dell'agente in questo sprint); il passo 4 delle azioni è "Invio" a mano; "Scopri Executive" porta alle Impostazioni (piano gestito dall'amministratore).

## Verifica (2026-12-07)
- Backend **569 test OK** (13 nuovi in `apps/applications/tests.py`), `makemigrations --check` senza differenze.
- Frontend: build OK, `oxlint` 0 errori (9 avvisi, gli stessi), 1027 chiavi presenti in it ed en.
- E2e completa (Chromium più `layout.spec.js` su iPhone 13 e iPhone SE): primo giro 94 su 106; i 12 falliti erano due test della barra ancora a 4 voci (aggiornati) e i controlli d'impaginazione: a 320–360 px le etichette della barra a 5 voci andavano a capo spezzando le parole e la barra cresceva di 5 px oltre lo spazio riservato in fondo. Corretto con etichette su una riga (11 px, un po' più piccole sotto i 380 px) e altezza della barra misurata (`--app-tabbar-h`, come la barra azione). Dopo le correzioni `layout.spec.js` e la navigazione **27 su 27**, `applications.spec.js` e `account.spec.js` **20 su 20**.
- Durante gli e2e `web`, `worker` e `beat` di produzione fermi dalle 00:01:06 alle 00:44:43 UTC del 2026-12-07 (nessuna raccolta in programma prima delle 07:00, backup alle 03:30), riavviati con il codice di prima (nessun deploy), API 200, stack da un solo file compose.

## Da fare prima del rilascio
- ~~OK del committente su merge e deploy~~ fatto il 2026-12-07 (35 candidature Inviate dalla migrazione); al primo accesso tutti riaccettano l'informativa 1.3.
- Validare il testo del consenso ai dati sensibili.
- Assegnare il piano Executive dall'Admin a chi deve provarlo.

## Da provare dal telefono (dopo il rilascio, con un utente Executive)
- Barra a 5 voci; swipe a destra su un job → avviso con Annulla; secondo swipe → "È già tra le candidature".
- Candidatura: "Salta" della cover letter, risposte standard (con e senza consenso), "Generalo tu" che si spunta da solo dopo qualche minuto anche uscendo dalla pagina.
- "Prepara l'invio" → "Copia" su una risposta, "Apri il modulo su LinkedIn", ritorno nell'app → "Hai inviato la candidatura?" → Sì → esito Colloquio.
- Con un utente Free o Pro: swipe a destra e "Candidati" aprono l'invito; sezione bloccata.

## Indicazioni per chi implementa (non vincolanti)
- Nuova app Django `applications` (dominio distinto), modelli `ApplicationAnswers` e `JobApplication` come in §9 della proposta, con i soli campi che servono a questo sprint; guardia di concorrenza come la generazione CV (una candidatura attiva per job).
- La generazione CV in background richiede un task Celery (oggi è sincrona): riusare il meccanismo "in corso" della prima raccolta (Sprint 88) per lo stato.
- Nessuna dipendenza nuova in questo sprint.

## Da aggiornare nello stesso commit dell'implementazione
`CLAUDE.md` (piano Executive, nuova app, stati della candidatura distinti da quelli del job), specifiche 01 e 02 (piani, nuova sezione, modelli, API §12, test §13), **informativa** (risposte standard, RAL, dati sensibili con consenso separato; nuova versione in `apps/accounts/legal.py`), export e cancellazione account, traduzioni, `.env.example`, `CHANGELOG.md`, questa scheda, test backend ed e2e.

## Punti da verificare in revisione (con le risposte, 2026-12-07)
1. **Esito della misura (Parte 0):** se gli Easy Apply sono la grande maggioranza, il valore dello Sprint 91 cambia. → No: gli Easy Apply sono il 22 %, le candidature esterne il 78 %.
2. **Generazione CV in background:** quota e credito scalati una volta sola anche se l'utente esce dalla pagina. → Sì: riserva nella richiesta, il task non riserva; una seconda richiesta durante la generazione è rifiutata (409); errore del task o coda non raggiungibile restituiscono la riserva (test backend).
3. **Swipe a destra e Annulla:** cosa succede se nel frattempo è partita la generazione del CV. → Annulla toglie solo la candidatura: il CV in generazione continua e resta sul job (quota già scalata, come per una generazione dal dettaglio). Annulla compare solo per una candidatura appena creata, mai per una che esisteva già.
4. **Migrazione "Candidatura fatta" → Inviate:** data di invio sconosciuta per i casi storici. → Si usa `date_application_done` (la data della marcatura); `origin = manual_mark`.
5. **Dati sensibili:** testo del consenso da validare; conservazione e cancellazione. → Testo del mockup ("Acconsento a salvarli e usarli nelle candidature"); salvati solo con la spunta, cancellati togliendola, nell'export, cancellati con l'account; nell'Admin non compaiono in elenco. Il testo resta da validare dal committente.
6. **Nome e prezzo di Executive:** nessun pagamento in app; il testo "Scopri Executive" porta alla pagina Limiti e piano. → Porta alle Impostazioni (riquadro del piano, "gestito dall'amministratore"); nel pannello è scritto "Il piano lo attiva l'amministratore.". Il prezzo non è in app.
