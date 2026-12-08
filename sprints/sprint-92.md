# Sprint 92 — Link al modulo dell'azienda

> **Periodo:** 2026-12-08 · **Branch:** `sprint-92-link-modulo` (da `main` al commit 2bfeb49, dopo il rilascio dello Sprint 91) · **Stato:** da implementare.

## Input
Lo Sprint 91 legge il link al modulo dalla pagina pubblica dell'annuncio su LinkedIn, che però non lo contiene: in produzione tutte le candidature diventano "Da fare a mano". Due prove sul VPS (2026-12-07/08, script in `/tmp`, niente codice dell'app) hanno misurato un'alternativa su 50 annunci reali:
- **prova 1**, ricerca Google con uno script fisso: 13 link trovati su 50;
- **prova 2**, agente che naviga come una persona (Google via Apify + Playwright + Haiku 5.5) sui 37 rimasti: altri 18 trovati.

**Risultato complessivo: 31 su 50 (62 %).** Sui 50 annunci:
- **10 moduli compilabili senza account**, più 5 casi "non chiari" (un passaggio intermedio prima del modulo);
- circa 5 portali chiedono un account;
- 4 siti bloccano il nostro browser (403/429).

Costo medio **circa 0,01 $ a job** (Apify 0,008 $, Bedrock 0,0015 $), circa 42 s a job; la RAM libera sul VPS non è mai scesa sotto 1,1 GB.

Decisioni: `SPEC-DELTA.md` **A35**. Mockup: `candidatura-link-swipe`, `candidature-lista-automatica`, `candidatura-cerco-modulo`, `candidatura-modulo-trovato`, `candidatura-serve-link`, `candidatura-serve-link-errore`, `candidatura-controllo-link`, `candidatura-a-mano-link-diretto`, `candidatura-a-mano-pacchetto-azienda`, `candidatura-a-mano-motivi`, `candidature-notifiche-link`.

## Cosa deve fare

### 1. Quando parte la ricerca
- Alla creazione della candidatura (swipe a destra o "Candidati"), per gli **Executive**, solo per i job con candidatura **esterna** (`Job.apply_type = external`).
- Lavora **in background, in parallelo alla generazione del CV**: non blocca le altre azioni.
- L'avviso dello swipe diventa "Aggiunta alle candidature · cerchiamo il modulo dell'azienda".
- Nella candidatura compare un **nuovo primo passo, "Modulo sul sito dell'azienda"**, con lo stato "Lo stiamo cercando" (mockup `candidatura-cerco-modulo`).
- **Easy Apply:** nessuna ricerca. Restano "Da fare a mano" su LinkedIn come oggi, ma la candidatura e la card della lista dicono chiaramente **"Easy Apply di LinkedIn"** (`candidature-lista-automatica`, `candidatura-a-mano-motivi`).

### 2. Le strategie dell'agente per trovare il link (in ordine)
Ci si ferma appena una strategia trova l'annuncio con confidenza sufficiente (punto h).

**a. Cache per azienda.** Per ogni azienda si salvano:
- il **sito carriere** (dominio ufficiale);
- l'**ATS** a cui il sito rimanda, con il suo dominio;
- la data dell'ultimo controllo.

La cache non contiene dati degli utenti: è condivisa tra tutti e riusata per tutti i job della stessa azienda, così non si ripagano le ricerche. Va scaduta dopo un periodo configurabile (proposta: 30 giorni).

**b. Sito carriere.** Se manca dalla cache:
- ricerca Google via Apify (`apify/google-search-scraper`) con nome azienda + "careers / karriere / jobs / lavora con noi" (le parole nella lingua del paese dell'annuncio);
- Haiku sceglie il dominio ufficiale tra i risultati;
- **query di riserva** "<azienda> jobs" se nessun risultato è buono;
- **piccola lista fissa** dei portali carriere dei grandi datori di lavoro (es. ABB, banche cantonali, Big Four), **modificabile da Admin** senza rilascio.

**c. Dominio dell'ATS.** Dal sito carriere si segue il link "Offerte / Jobs / Stellen" e si salva il **dominio di arrivo**: molte aziende hanno la pagina "Karriere" sul proprio sito e gli annunci su un ATS (es. Umantis, SmartRecruiters). L'ATS si riconosce dall'host; elenco iniziale:
- SmartRecruiters, Workday, Umantis, SuccessFactors, Personio, Softgarden;
- Recruitee, Greenhouse, Lever, d.vinci, JOIN, Jobvite, jobalino, Abacus, prospective.

**d. Ricerca diretta nell'ATS.** Se l'ATS è noto, si cerca l'annuncio con la ricerca pubblica o l'API pubblica dell'ATS: almeno SmartRecruiters, Workday, Umantis e SuccessFactors.

**e. Ricerca Google `site:`.** `site:<dominio carriere o ATS> <titolo del job>`, con azienda e titolo **senza virgolette**.

**f. Navigazione come una persona** (Playwright + Chromium, Haiku 5.5 per capire la pagina e scegliere il passo):
- chiudere il banner dei cookie (solo "necessari" o "chiudi");
- aprire "Lavora con noi / Offerte / Jobs";
- usare la **casella di ricerca del sito**, i **filtri** (paese, città) e le **pagine successive**;
- **cambiare lingua** del sito in quella dell'annuncio (de/en/fr/it) e forzarla anche nei link trovati;
- nelle liste di risultati aprire **direttamente la voce con il titolo più simile**, senza aspettare la decisione di Haiku (nella prova l'agente aveva l'annuncio giusto sullo schermo e non lo ha aperto).

Limiti **rigidi** di 15 passi e 90 secondi per job: il tempo va controllato anche durante il caricamento delle pagine (nella prova un timeout di caricamento è arrivato a 146 s).

**g. Secondo tentativo.** Se l'annuncio non viene trovato, un secondo giro della sola navigazione: l'agente non dà sempre lo stesso risultato.

**h. Verifica dell'annuncio.** Titolo, azienda e città devono corrispondere all'annuncio LinkedIn:
- confidenza **alta o media**: link accettato;
- confidenza **bassa**: vale come "non trovato".

**i. Dal pulsante "Candidati" al modulo.** Si clicca il pulsante dell'azienda e si seguono i **passaggi intermedi** (es. "I'm interested", pagine di Jobvite o SmartRecruiters) fino al modulo vero. Poi si classifica:
- **modulo diretto** senza account → candidatura automatica;
- **account obbligatorio** (registrazione o login) → a mano;
- **verifica anti-robot visibile** (captcha da risolvere) → a mano. Il solo badge del reCAPTCHA invisibile **non** è un captcha: si prosegue;
- **sito che blocca** (403, 429, pagina di verifica) → a mano.

**Mai:** aggirare blocchi anti-bot (niente plugin stealth, risoluzione di captcha, proxy o user-agent finti), fare login, creare account o compilare moduli durante la ricerca. Pause tra le pagine; una ricerca alla volta, con lo stesso controllo della memoria della coda `apply`.

### 3. Esiti per l'utente
| Esito | Cosa vede | Mockup |
|---|---|---|
| Modulo trovato, senza account | Passo "Modulo trovato" con sistema e sito ("apri"); bollino **⚡ Automatica** sulla candidatura e nella lista; poi il flusso dello Sprint 91 | `candidatura-modulo-trovato` |
| Modulo non trovato | Nuovo stato **"Serve il link"** (conta come 1 azione, filtro "Da fare"): guida in 3 passi, "Apri l'annuncio su LinkedIn", campo "Link del modulo", "Usa questo link", "La faccio a mano" | `candidatura-serve-link` |
| Account, verifica o sito che blocca | **"Da fare a mano"** con il motivo e il pulsante **"Apri il modulo sul sito dell'azienda"** (link diretto al modulo, non più LinkedIn), anche nel pacchetto | `candidatura-a-mano-link-diretto`, `candidatura-a-mano-pacchetto-azienda`, `candidatura-a-mano-motivi` |
| Easy Apply | "Da fare a mano" con "Easy Apply di LinkedIn" nella card e nel riquadro | `candidature-lista-automatica`, `candidatura-a-mano-motivi` |

**Bollino ⚡ Automatica:** sfondo #2b2317, testo #f3e1b8, accanto al chip di stato, nella candidatura e nella card della lista. Compare solo quando il modulo è stato trovato senza account; "Da fare a mano" non ha un bollino in più. Nella lista, sotto il titolo, una riga col motivo ("modulo non trovato", "il portale chiede un account", "Easy Apply di LinkedIn", "cerchiamo il modulo").

### 4. Link incollato dall'utente
- **Controlli prima di accettarlo:**
  - deve essere un URL pubblico (`netguard`);
  - **non** deve essere di LinkedIn, altrimenti errore sotto il campo: "È un link di LinkedIn: serve la pagina del modulo sul sito dell'azienda." (`candidatura-serve-link-errore`).
- **Dopo "Usa questo link":** il passo diventa "Link del modulo · Lo stiamo controllando" (`candidatura-controllo-link`). L'agente apre il link e, se è la pagina dell'annuncio e non il modulo, prosegue fino al modulo (punto 2.i). Poi lo classifica e va negli esiti del punto 3.
- **"La faccio a mano":** "Da fare a mano" con il motivo "Hai scelto di farla a mano".
- **Cache:** il dominio di un link incollato che porta a un modulo valido aggiorna la cache dell'azienda.

### 5. Notifiche
Solo quando serve un'azione dell'utente (`candidature-notifiche-link`):
- "Serve il link al modulo per la candidatura a <azienda> · <ruolo>.";
- "Candidatura a <azienda> da fare a mano: <motivo breve>.".

Nessuna notifica quando la candidatura sarà automatica: lo si vede dal bollino, e la notifica arriva a "Pronta da inviare" come nello Sprint 91.

### 6. Costi, Apify e Admin
- **Nessun nuovo limite per l'utente.** Restano le 10 candidature automatiche al giorno dello Sprint 91 e reti di sicurezza configurabili (ricerche Google per job, passi, tempo).
- **Credito Apify:** si resta sul piano gratuito (5 $/mese), condiviso con le raccolte. In Admin:
  - credito usato e limite del mese, letti dall'API di Apify;
  - **avviso quando si supera l'80 %**.
  - Se il credito è esaurito la ricerca salta i passi con Google (b, e), usa cache, ATS e navigazione, e altrimenti va in "Serve il link". **Le raccolte hanno sempre la precedenza.**
- **Modello:** Haiku 5.5, configurabile con una variabile dedicata (es. `BEDROCK_LINK_MODEL`), tracciato su Langfuse.
- **Misura in Admin**, per ogni ricerca:
  - esito, strategia che ha trovato il link (cache / ATS / `site:` / navigazione / link dell'utente) e sistema del modulo;
  - motivo del "Da fare a mano";
  - passi, tempo, costo Apify e Bedrock.
  - Un riepilogo con le percentuali (trovati, automatici, a mano per motivo).
- **Lettura dalla pagina pubblica di LinkedIn (Sprint 91):** se nei log di produzione non ha mai restituito un link, si toglie. Se a volte funziona, resta come primo tentativo gratuito.

## Fuori da questo sprint
- **Portali con registrazione:** nel prossimo sprint si fa una **prova** con Claude Code: l'utente si registra da solo sul portale e salva le credenziali nell'app, così l'agente può entrare e compilare. Da valutare prima di svilupparla: sicurezza della conservazione delle credenziali, termini d'uso dei portali, informativa.
- Ricerca sul sito dell'azienda per gli Easy Apply (decisione: restano a mano su LinkedIn).

## Indicazioni per chi implementa (non vincolanti)
- Riusare l'infrastruttura dello Sprint 91: `worker-apply` (coda `apply`), `browser.py`/`FormSession`, `netguard.py`, controllo della memoria.
- Gli script della prova 2 e la cache dei siti carriere sono in `/tmp/agent-link` sul VPS: usarli come riferimento, **non** copiare dati personali.
- Test con siti finti in locale (server HTTP locale e modello finto, come `test_sprint91.py`); **mai** ricerche Google, Apify o siti reali nei test automatici.
- Nessuna nuova dipendenza prevista: se ne serve una, segnalarla e chiedere prima.

## Da aggiornare nello stesso commit dell'implementazione
- `CLAUDE.md`, specifiche 01 e 02, `DEPLOY.md` (variabili nuove), `.env.example`;
- informativa (siti carriere e Google via Apify usati per la ricerca);
- `CHANGELOG.md`, `SCREENS.md`, questa scheda, test.

## Punti da verificare in revisione
1. **Copertura reale in produzione:** i numeri delle prove vengono da 50 annunci soprattutto svizzeri. Verificarli in Admin dopo le prime settimane (link trovati, moduli senza account, casi "non chiari").
2. **Confidenza media:** nella prova 3 trovati su 18 erano "media". Verificare a mano un campione: se ci sono annunci sbagliati, accettare solo l'alta. La conferma prima dell'invio resta comunque obbligatoria.
3. **Credito Apify:** con il piano gratuito condiviso, controllare se le raccolte e le ricerche dei link ci stanno nei 5 $ al mese. Se non ci stanno, decidere tra piano a pagamento e chiave separata.
4. **Durata della cache per azienda** (proposta: 30 giorni) e **gestione della lista fissa** dei grandi portali in Admin.
5. **Siti che bloccano (403/429):** restano a mano. Verificare quanti sono in produzione.
6. **Lettura da LinkedIn dello Sprint 91:** togliere o tenere in base ai log.
