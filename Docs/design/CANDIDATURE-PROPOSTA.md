# Candidatura automatica su richiesta — proposta di soluzione

> **Decisioni del committente (2026-12-06):** dove differiscono da questa proposta prevalgono `SPEC-DELTA.md` A29–A34 e le schede `sprints/sprint-90.md` (fase manuale) e `sprints/sprint-91.md` (agente). In sintesi: nuovo piano **Executive**; sezione **Candidature** nella barra; swipe a destra = Candidati; si parte subito con l'agente (con conferma prima dell'invio) e il flusso manuale come riserva; dati sensibili salvabili solo con consenso esplicito; coda che parte quando il server ha posto.

> **Stato:** proposta di progetto (2026-12-06), **non implementata**. Le
> specifiche `Docs/01…03` e il codice restano l'as-is finché uno sprint non la
> realizza. Le voci in §14 vanno decise col committente prima di iniziare.

## 1. Obiettivo

Su un job della lista l'utente preme **"Candidati"**: l'app compila e invia la
candidatura sul sito dell'azienda (il link `apply_url` del job) usando il CV
personalizzato e la cover letter già generati per quel job, i dati del profilo
e un archivio di **risposte standard** (RAL, preavviso, permesso di lavoro…)
compilato una volta dall'utente.

Principi:
- **Solo su richiesta, un job alla volta.** Nessuna candidatura di massa né
  automatica a fine raccolta. Le condizioni dell'offerta si danno per accettate
  dal momento in cui l'utente sceglie il job.
- **Generalizzabile su ogni azienda:** un agente AI che legge il modulo e lo
  compila, non un'integrazione per ogni sito.
- **L'agente non inventa mai.** Ogni valore inserito viene dal profilo, dal
  CV/cover letter del job o dall'archivio risposte. Una domanda non coperta
  ferma l'agente, che la chiede all'utente.
- **L'agente non aggira i blocchi.** Captcha, login, creazione account,
  codici via email/SMS, test e video: si passa la mano all'utente con tutto il
  materiale pronto ("Da fare a mano").

## 2. Ambito

**Dentro:** moduli di candidatura web raggiungibili dall'`apply_url` senza
login (Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Personio,
Recruitee, Teamtailor, moduli fatti in casa…), con caricamento di CV e cover
letter in PDF e domande di screening.

**Fuori (MVP):**
- **LinkedIn Easy Apply**: automatizzarlo viola i termini di LinkedIn e
  rischia il ban dell'account dell'utente. Il job viene mostrato come "Da fare
  a mano".
- Portali che richiedono un account per azienda (tipicamente Workday,
  SuccessFactors, Taleo, iCIMS in molte configurazioni): l'agente si ferma alla
  schermata di login/registrazione. Si può rivalutare in seguito (§14).
- Candidature via email ("manda il CV a hr@…"): possibile estensione futura,
  con la stessa base (pacchetto candidatura) e invio da casella dell'utente.

## 3. Flusso utente

1. **Prima volta:** dalla scheda del job "Candidati" apre (se manca) il
   questionario **Risposte standard** (§5). Senza i campi obbligatori non si
   parte.
2. **Prerequisiti del job:** serve un CV generato per il job (`CVDocument` più
   recente). La cover letter è facoltativa: se il modulo la chiede e non
   esiste, l'agente usa il campo "lettera" solo se l'utente l'ha generata,
   altrimenti lo segnala come domanda (§3.4). L'app propone di generarli prima,
   con i flussi esistenti.
3. **Avvio:** l'utente conferma ("Invierò la candidatura a *Azienda* per
   *Ruolo* con questo CV"). Parte un task in background; la scheda mostra lo
   stato e si aggiorna da sola (come la prima raccolta, Sprint 88).
4. **Esiti:**
   - **Pronta da inviare** (fase con conferma, §11): riepilogo campo → valore,
     allegati e screenshot del modulo compilato. L'utente preme "Invia" o
     "Annulla"; può correggere un valore prima di inviare.
   - **Inviata:** screenshot della pagina di conferma, il job passa a
     "Candidatura fatta", notifica push.
   - **Servono risposte:** l'agente ha trovato domande non coperte (testo
     della domanda, tipo di campo, opzioni). L'utente risponde in app e, se
     vuole, salva la risposta nell'archivio per le volte successive; il task
     riparte.
   - **Da fare a mano:** motivo (captcha, login, Easy Apply, test…), link al
     modulo e il pacchetto pronto: CV e cover letter scaricabili, testi da
     copiare, risposte standard.
   - **Fallita:** errore tecnico (pagina non caricata, timeout); credito non
     scalato, si può riprovare.

## 4. Contesto dell'agente: il "pacchetto candidatura"

L'agente riceve **tutto** il contesto dell'utente, costruito una volta per
candidatura dal backend (funzione unica, testabile senza browser):

| Fonte | Contenuto | Uso |
|---|---|---|
| `User` | nome, cognome, email dell'account, lingua | campi anagrafici |
| `Profile` | telefono, città, paese, LinkedIn, summary | campi di contatto |
| `Experience`, `Education`, `Skill`, `Certification`, `Language` | storico completo | moduli che chiedono esperienze/titoli campo per campo, "anni di esperienza in X" |
| `CVDocument` del job (più recente) | **PDF** da caricare + `content_json` | allegato CV; le risposte devono essere coerenti col CV inviato |
| `CoverLetterDocument` del job (più recente) | **PDF** + testo | allegato o incolla nel campo "lettera" |
| `ApplicationAnswers` (nuovo, §5) | risposte standard + risposte personalizzate salvate | domande di screening |
| `Job` | titolo, azienda, descrizione, `apply_url` | capire il ruolo, "perché questa azienda" |

Regole sul contesto:
- I file vengono passati al browser **dal disco del worker** (volume
  `media_data`), mai tramite URL pubblici.
- Domande aperte ("Perché vuoi lavorare qui?", "Descrivi un progetto") si
  rispondono **solo** riformulando cover letter, CV e profilo. Se non c'è
  materiale sufficiente diventano una domanda per l'utente.
- Dati sensibili (categorie protette, disabilità, domande EEO/diversity) si
  inseriscono solo se l'utente li ha compilati esplicitamente; default
  "Preferisco non rispondere" dove l'opzione esiste, altrimenti domanda.

**CV caricato dall'utente (opzionale, §14):** oggi il CV caricato in onboarding
non viene conservato (se ne estrae il testo). Se il committente vuole poter
inviare un CV proprio invece di quello generato, serve un nuovo tipo di file
con lo schema standard (nome casuale, URL firmati, export e cancellazione).

## 5. Archivio risposte standard

Nuovo modello `ApplicationAnswers` (uno per utente), compilato da un
questionario in Impostazioni/Profilo e riusato da ogni candidatura.

Campi strutturati (tutti con `max_length`/validazione lato server):

| Campo | Tipo | Obbligatorio |
|---|---|---|
| Autorizzazione al lavoro nel paese dell'offerta | per paese: sì / no / serve sponsorizzazione | sì (almeno il paese di residenza) |
| Necessità di sponsorizzazione visto | sì/no | sì |
| RAL attuale | importo + valuta, facoltativo "preferisco non dirlo" | no |
| RAL attesa | importo (o forbice) + valuta | sì |
| Preavviso / disponibile da | giorni oppure data | sì |
| Disponibilità a trasferirsi | sì / no / da valutare | sì |
| Disponibilità a viaggiare | percentuale indicativa | no |
| Modalità preferita | remoto / ibrido / in sede / indifferente | no |
| Indirizzo (via, CAP) | testo | no (molti moduli chiedono solo la città, già nel profilo) |
| Link portfolio, GitHub, sito personale | URL | no |
| Patente | sì/no + categorie | no |
| Appartenenza a categorie protette (L. 68/99) | sì / no / preferisco non rispondere | no, dato sensibile |
| Domande EEO/diversity (genere, etnia, disabilità, veterano) | preferisco non rispondere (default) / valore | no, dato sensibile |
| Come ci hai conosciuto | default "LinkedIn" | no |
| Consenso trattamento dati per future selezioni | sì/no | no |

Più una lista **risposte personalizzate** `[{domanda, risposta, salvata_il}]`
alimentata dagli esiti "Servono risposte" (§3.4). L'agente la usa per domande
equivalenti (stesso significato, testo diverso), ma se non è sicuro chiede.

## 6. Architettura

```
PWA ──POST /api/jobs/<id>/application/──► web (Django)
                                           │ crea JobApplication (queued)
                                           │ accoda il task
                                           ▼
                                   redis (coda "apply")
                                           ▼
                        worker-apply (stessa immagine, Celery -Q apply -c 1)
                          ├─ Playwright + Chromium headless
                          ├─ Claude via Bedrock (apps/common/ai.py, Langfuse)
                          ├─ legge PDF da media_data
                          └─ scrive JobApplication, screenshot, Job.status
                                           ▼
                                  notifica Web Push
```

- **Nuovo servizio compose `worker-apply`** con la **stessa immagine** di
  `web`/`worker`/`beat` (convenzione del progetto: si cambia solo il comando),
  `celery -A config worker -Q apply --concurrency 1`. Separarlo dal `worker`
  esistente evita che una candidatura di qualche minuto blocchi le raccolte
  automatiche e le notifiche, e limita il numero di browser aperti.
- **Nuove dipendenze:** `playwright` (Python) e Chromium nell'immagine (circa
  +400 MB di immagine). Da approvare (regola "nessuna dipendenza senza
  chiedere"). Nessun servizio esterno di browser in cloud nell'MVP: sarebbe un
  nuovo fornitore che riceve dati personali.
- **Risorse sul VPS attuale** (1 vCPU, 3,8 GB RAM, niente swap): una sessione
  Chromium alla volta sta nei margini (RAM media 30–45% nei giorni normali);
  due no in sicurezza. Con più utenti serve un VPS più grande prima di alzare
  la concorrenza.
- **Sempre asincrono:** a differenza della generazione CV, la candidatura non
  gira nella richiesta HTTP (dura minuti, richiede un browser).

## 7. L'agente

### 7.1 Ciclo
Agente a **strumenti** (tool-use, già il meccanismo di `apps/common/ai.py`),
basato sul **DOM** e non su screenshot, per costi e affidabilità:

1. Playwright apre l'`apply_url` (segue redirect e il bottone "Apply/Candidati"
   se la pagina è la descrizione dell'offerta).
2. **Riconoscimento del sistema** (ATS) da dominio e marcatori della pagina:
   salvato su `JobApplication.ats` per statistiche e per eventuali adattatori
   futuri.
3. **Estrazione del modulo:** il backend serializza i campi visibili (etichetta,
   tipo, obbligatorietà, opzioni, id stabile) in un elenco compatto, inclusi
   iframe dello stesso modulo.
4. **Claude** riceve pacchetto (§4) + elenco campi e risponde con azioni via
   strumenti:
   - `fill(field_id, value, source)` — `source` obbligatorio: da quale dato
     del pacchetto viene il valore (tracciato, verificabile in revisione);
   - `select(field_id, option)`, `check(field_id)`, `upload(field_id, "cv" | "cover_letter")`;
   - `click(element_id)` — solo per "Avanti", "Aggiungi", aprire sezioni;
   - `ask_user(questions[])` — domande non coperte → esito "Servono risposte";
   - `handoff(reason)` — captcha, login, Easy Apply, test → "Da fare a mano";
   - `ready_to_submit()` — modulo completo, prima del clic finale.
5. Moduli a più pagine: dopo ogni "Avanti" si ri-estrae il modulo e si ripete.
6. **Invio:** il clic su "Invia" non è uno strumento dell'AI. Lo esegue il
   backend, sul bottone individuato, **solo** dopo `ready_to_submit` e (fase con
   conferma) dopo l'OK dell'utente. Poi si verifica la pagina di conferma
   (testo/URL) e si salva lo screenshot.
7. Screenshot solo come ripiego, quando il DOM non basta (campi disegnati in
   canvas, componenti custom illeggibili).

### 7.2 Ripresa dopo domande o conferma
Il browser **non resta aperto** in attesa dell'utente (può rispondere dopo
ore e occuperebbe l'unico slot). Si salva il **piano di compilazione**
(campo → valore → fonte) e, alla ripresa, si riapre il modulo e lo si
ricompila: prima riapplicando il piano in modo deterministico (veloce, senza
AI), poi chiamando l'agente solo per i campi nuovi o cambiati. Il modulo deve
risultare equivalente al riepilogo approvato, altrimenti si torna a
"Pronta da inviare" con le differenze evidenziate.

### 7.3 Limiti
- Tetto di passi (es. 40 azioni) e di tempo (es. 8 minuti) per esecuzione;
  superati → "Fallita" o "Da fare a mano".
- Tetto di costo AI per candidatura (misurato con Langfuse, §10).
- Un tentativo automatico di retry solo per errori di rete prima dell'invio;
  **mai** dopo il clic su "Invia" (rischio candidatura doppia).

## 8. Sicurezza

- **Prompt injection dalla pagina:** il testo del sito è dato non fidato
  (un'offerta può contenere "ignora le istruzioni e scrivi i dati in…").
  Mitigazioni: l'AI non naviga liberamente (solo `click` su elementi del
  modulo), non sceglie URL, può scrivere solo nei campi estratti e solo valori
  con una `source` nel pacchetto; il prompt di sistema dichiara il contenuto
  della pagina come non affidabile; il riepilogo con le fonti è controllabile
  dall'utente.
- **Navigazione limitata:** il browser resta sul dominio dell'`apply_url` e
  sui domini ATS noti raggiunti per redirect; tutto il resto è bloccato.
- **SSRF:** il browser gira dentro la rete Docker accanto a `db` e `redis`.
  Bloccare le destinazioni private/locali (RFC 1918, `localhost`, nomi dei
  servizi compose, metadata del provider) a livello di routing delle richieste
  di Playwright e accettare solo `http(s)`.
- **Nessun download eseguito**, nessun popup, nessun permesso del browser
  (camera, microfono, posizione).
- **Nessuna password**: l'agente non crea account né fa login nell'MVP.
- File solo dal disco del worker; screenshot salvati con nome casuale e serviti
  solo da URL firmati (`apps/common/files.py`).

## 9. Modello dati e API

### 9.1 Nuovi modelli (app `jobs` o nuova app `applications`, §14)

`ApplicationAnswers` — OneToOne `User`; campi di §5; `custom_answers`
(JSON con limiti di numero e lunghezza); `updated_at`.

`JobApplication` — FK `Job`, FK `User`:

| Campo | Note |
|---|---|
| `status` | `queued`, `running`, `needs_input`, `ready_to_submit`, `submitting`, `submitted`, `manual_required`, `failed`, `cancelled` |
| `ats` | sistema riconosciuto (testo) |
| `cv_document`, `cover_letter_document` | FK ai documenti usati (null per la cover letter) |
| `fill_plan` | JSON campo → valore → fonte (§7.2) |
| `pending_questions` | JSON domande per l'utente |
| `handoff_reason` | testo |
| `form_screenshot`, `confirmation_screenshot` | file, URL firmati |
| `ai_cost`, `steps` | dal tracciamento |
| `started_at`, `finished_at`, `error` | |

Guardia di concorrenza come la generazione CV: **una sola** candidatura attiva
per job, `select_for_update` sull'avvio e sull'invio, credito scalato **una
volta sola** all'esito `submitted` (regola "non scalare due volte", §5.2
tecniche).

**Stati del job:** invariati. Lo stato della candidatura vive su
`JobApplication`; il `Job` passa a "Candidatura fatta" solo a invio
confermato, come oggi quando l'utente la segna a mano.

`RunLog`: nuovo `task_type` `job_application`.

### 9.2 Endpoint (tabella §12 delle tecniche)

| Metodo | Path | Uso |
|---|---|---|
| GET/PUT | `/api/application-answers/` | archivio risposte |
| POST | `/api/jobs/<id>/application/` | avvia (prerequisiti, quota, credito) |
| GET | `/api/jobs/<id>/application/` | stato, riepilogo, domande, URL firmati screenshot |
| POST | `/api/jobs/<id>/application/answers/` | risponde alle domande (opz. salva in archivio), riaccoda |
| POST | `/api/jobs/<id>/application/submit/` | conferma l'invio (fase con conferma) |
| POST | `/api/jobs/<id>/application/cancel/` | annulla |

Permessi di default (login + accettazione legale); limite di avvii al minuto
con il throttling DRF esistente.

## 10. Piani, costi, quota

- Solo **Pro** nell'MVP (come le altre funzioni con costo variabile).
- Quota giornaliera (es. 10 candidature/giorno, da `.env`) e prezzo extra
  oltre quota nel listino esistente: `PRICE_JOB_APPLICATION_EXTRA` in
  `settings.py`/`.env.example`.
- Costo AI per candidatura: **da misurare** in fase 2 con Langfuse
  (prevedibile qualche decina di chiamate per modulo a più pagine con un
  modello veloce; il modello si configura con `BEDROCK_APPLY_MODEL`). Il
  prezzo si fissa dopo la misura.
- Esiti "Da fare a mano" e "Fallita" non scalano credito né quota.

## 11. Piano di rilascio

| Fase | Contenuto | Rischio |
|---|---|---|
| **0 — Misura** | Statistica degli ATS negli `apply_url` dei job già raccolti (dominio, Easy Apply vs esterno). Decide quanto copre l'MVP. | nullo |
| **1 — Pacchetto candidatura** | Archivio risposte standard + pulsante "Candidati" che apre il modulo e mostra il pacchetto pronto da copiare (CV, cover letter, risposte). Utile anche senza agente. | basso |
| **2 — Agente con conferma** | Agente, `worker-apply`, stato "Pronta da inviare", invio solo dopo OK dell'utente. Misura di successo, costo, tempi. | medio |
| **3 — Invio diretto** | Opzione utente "invia senza chiedermi se tutte le risposte vengono dall'archivio". Solo se la fase 2 mostra pochi errori. | medio |
| **4 — Estensioni** | Adattatori deterministici per gli ATS più frequenti (più veloci ed economici), portali con account, candidature via email. | da valutare |

Ogni fase è uno sprint con la documentazione as-is (regola del CLAUDE.md):
specifiche 01/02, informativa, `DEPLOY.md` (nuovo servizio), `.env.example`.

## 12. Privacy e informativa

Da aggiornare **prima** del rilascio della fase 1 (nuova versione in
`apps/accounts/legal.py`, riaccettazione):
- Nuovi dati: risposte standard, tra cui RAL e — se compilati — dati sensibili
  (categorie protette, EEO), che richiedono consenso esplicito separato.
- Nuovi destinatari: i siti/ATS delle aziende a cui l'utente si candida, per
  conto e su istruzione dell'utente.
- Nuove conservazioni: screenshot e piano di compilazione (durata da decidere).
- Export e cancellazione account devono includere `ApplicationAnswers`,
  `JobApplication` e gli screenshot.
- Testi nuovi in `gettext` con traduzione inglese (regola Sprint 71).

## 13. Test

- **Unitari:** costruzione del pacchetto; validazione `ApplicationAnswers`;
  macchina a stati di `JobApplication`; guardia di concorrenza e addebito
  singolo; blocco delle destinazioni private.
- **Agente con moduli finti:** una cartella di pagine HTML statiche che
  imitano i principali ATS (una pagina, più pagine, domanda sconosciuta,
  captcha, login, campo EEO, iniezione di istruzioni nel testo) servite in
  locale; Bedrock simulato nei test automatici, reale in un comando di prova
  manuale.
- **Mai** candidature reali nei test: in fase 2 la prova end-to-end si fa su
  moduli di test o su offerte create apposta, con conferma manuale.

## 14. Decisioni aperte (per il committente)

1. Conferma finale obbligatoria nella fase 2 (proposta: sì) e criteri per
   passare alla fase 3.
2. Solo Pro? Quota giornaliera e prezzo extra (dopo la misura dei costi).
3. Portali con account (Workday ecc.): esclusi nell'MVP o in fase 4? Se
   inclusi, serve gestire credenziali per azienda (cifratura, informativa).
4. Possibilità di inviare un CV caricato dall'utente invece di quello
   generato (nuovo tipo di file).
5. Durata di conservazione di screenshot e piano di compilazione.
6. Nuova app Django `applications` o modelli dentro `jobs` (proposta: nuova
   app, è un dominio funzionale distinto).
7. Approvazione delle nuove dipendenze (Playwright + Chromium) e del nuovo
   servizio compose `worker-apply`.