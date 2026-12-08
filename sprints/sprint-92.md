# Sprint 92 — Link al modulo dell'azienda

> **Periodo:** 2026-12-08 · **Branch:** `sprint-92-link-modulo` (da `main` al commit 2bfeb49, dopo il rilascio dello Sprint 91) · **Stato:** **rilasciato in produzione il 2026-12-08** (fast-forward in `main` dopo l'OK del committente).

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

---

## Implementazione (2026-12-08)

**Controllo preliminare sulla lettura da LinkedIn (Sprint 91).** In produzione: 40 candidature, **nessuna** con `form_url`, le candidature esterne tutte "Da fare a mano" con motivo `no_form_link`, nessun log di link letto. La lettura è stata **tolta** (`form_link.py` ora contiene solo i controlli sul link incollato).

**Backend** (`apps/applications/`, migrazione `0005_link_search`):
- modelli: stato `needs_link`, motivi `site_blocked` e `user_choice`, campi `form_system`, `link_state`, `link_requested_at`; `CompanyCareerSite` (cache per azienda, righe `fixed` dall'Admin, scadenza `LINK_CACHE_DAYS`); `FormLinkSearch` (misura di ogni ricerca);
- `link_finder.py`: strategie a–i della scheda (cache → Google via Apify + Haiku → ATS dalla pagina → API pubbliche di SmartRecruiters, Workday, Greenhouse, Lever, Personio, Recruitee o lista/ricerca della pagina dell'ATS → `site:` → navigazione con Haiku, due tentativi, 15 passi e 90 s ciascuno con il tempo controllato anche durante il caricamento → verifica → "Candidati" fino al modulo e classificazione); `navigate.js` legge link, pulsanti e campi; nessuna compilazione (solo la casella di ricerca del sito), cookie chiusi solo con "necessari / rifiuta / chiudi";
- `browser.py`: `FormSession(any_public_host=True)` per la ricerca (sempre con il blocco SSRF), stato HTTP del documento, nuovi ATS (Umantis, d.vinci, jobalino, Abacus, prospective, Softgarden, refline, JOIN, SAP);
- `tasks.find_form_link` sulla coda `apply` con il controllo della memoria; esiti, cache, notifiche "Serve il link" e "da fare a mano: <motivo breve>", `RunLog`; ricerche perse rimandate dal task periodico;
- API `form-link/` e `by-hand/`; `retry` rifà la ricerca per le candidature `no_form_link` dello Sprint 91;
- Admin: siti carriere (lista fissa modificabile), ricerche in sola lettura con riepilogo per esito e strategia, tempi, costi e credito Apify del mese con avviso all'80 %; Google saltato oltre il 90 % del credito.

**Frontend:** bollino Automatica (candidatura e lista), primo passo "Modulo sul sito dell'azienda" (in ricerca, in controllo, trovato), pagina **Serve il link** (`LinkViews.jsx`), motivi nuovi nelle card e nel riquadro "Va fatta a mano", "Apri il modulo sul sito dell'azienda" nel passo d'invio e nel pacchetto, avviso dello swipe, aggiornamento ogni 10 s durante la ricerca; testi it/en.

**Informativa 1.5** (2026-12-08): ricerca del modulo con Google via Apify (solo nome dell'azienda e titolo), lettura delle pagine pubbliche con il modello AI, sito carriere in memoria per azienda, link incollato aperto dal server. Al primo accesso tutti la riaccettano.

**Decisioni prese in implementazione** (da confermare in revisione):
- pagina "non chiara" dopo "Candidati" (né account, né captcha, meno di 3 campi): conta come modulo, con una nota; decide poi l'agente dello Sprint 91 (che passa a mano se serve);
- Umantis e SuccessFactors: nessuna API pubblica affidabile usata; si cercano nella lista e nella casella di ricerca della pagina dell'ATS e poi con `site:` e la navigazione (la scheda chiedeva "almeno" questi due per la ricerca diretta);
- la lista fissa dei grandi portali è **vuota** al rilascio: si compila da Admin (nel repository pubblico niente URL di aziende reali); le righe aggiunte a mano sono fisse di default;
- un link incollato non viene verificato contro l'annuncio (lo ha scelto l'utente), solo classificato;
- tetto complessivo di una ricerca `LINK_SEARCH_MAX_SECONDS` = 420 s, oltre ai 90 s per tentativo di navigazione.

**Differenze dai mockup:** in `Docs/design/SCREENS.md`, sezione Sprint 92 (card unica dei passi; nel "Da fare a mano" restano le 4 azioni dell'invio a mano dello Sprint 90 con "Apri il modulo" nel passo d'invio, invece dei 3 passi del mockup; "Sito non raggiungibile" apre la pagina che ha bloccato; messaggio in più per i link non validi).

## Verifica
- **Backend:** 609 test Django, tutti verdi (`-e DJANGO_DEBUG=true -e REGISTRATION_INVITE_CODE=`, Postgres usa e getta); 28 nuovi in `test_sprint92.py`, con il sito finto in locale (`test_sites/`), Google finto e modello finto: nessuna chiamata a Google, Apify, LinkedIn o siti reali. `makemigrations --check`: nessuna differenza.
- **e2e** (Chromium, stack usa e getta con la produzione accesa, quindi senza il server di anteprima): `applications.spec.js` 6/6 (nuovo test "link al modulo dell'azienda (stati finti)"), `layout.spec.js` 9/9. Le schermate dello Sprint 92 sono state aggiunte a `layout.spec.js` nel controllo prima del rilascio (punto sotto); gli altri file e2e non sono stati rilanciati.
- **Controllo prima del rilascio (2026-12-08):** aggiunto a `layout.spec.js` il test "link al modulo dell'azienda" (lista con Automatica / Serve il link / Easy Apply con un'azienda lunghissima, Serve il link anche con l'errore del link di LinkedIn, controllo del link, modulo trovato con il bollino, Da fare a mano con link diretto e motivo; italiano e inglese con il testo Grande). Esito: **30/30** su Chromium (360/390/1280 px), iPhone 13 e iPhone SE; `applications.spec.js` 6/6 dopo le correzioni. Problemi trovati e corretti:
  - nella card della lista, con un'azienda lunga, il motivo ("Easy Apply di LinkedIn", "modulo non trovato", "il portale chiede un account") spariva nel troncamento della riga "azienda · motivo": ora l'azienda si accorcia e il motivo, se non sta sulla riga, va sotto intero (il test controlla che non sia tagliato);
  - il giro "in inglese" di `layout.spec.js` (anche quello dello Sprint 91) restava in italiano: dopo l'accesso la PWA usa la lingua salvata nell'account; il test ora cambia `interface_language` e controlla `lang="en"`.
- **Lint** (`oxlint src e2e`): 0 errori (9 avvisi già presenti). **Build** Vite: ok.
- **Traduzioni:** `makemessages`/`compilemessages`, 10 voci nuove tradotte, nessuna `fuzzy`; `test_i18n` verde; chiavi it/en della PWA allineate.
- Nessuna ricerca reale fatta con il codice dello sprint: la prima va fatta dopo il rilascio da un account di prova del committente (`DEPLOY.md` §4.16).

## Risposte ai "Punti da verificare in revisione"
1. **Copertura reale:** misurabile da subito in Admin → Form link searches (percentuali per esito e strategia, tempi, costi). Da guardare dopo 2–3 settimane; i numeri delle prove (31/50, 10 moduli senza account) restano l'unica stima.
2. **Confidenza media:** accettata come da scheda (si/alta o si/media), la confidenza è salvata in `FormLinkSearch.confidence` per controllare a mano un campione. Se ci sono annunci sbagliati basta accettare solo "alta" (una riga in `link_finder._verify`); la conferma prima dell'invio resta obbligatoria.
3. **Credito Apify:** la ricerca usa al massimo 3 query Google per candidatura (nella prova circa 0,008 $ di Apify a job) e smette di usare Google oltre il 90 % del credito del mese, così le raccolte hanno la precedenza; avviso in Admin oltre l'80 %. Se il credito non basta resta da decidere piano a pagamento o chiave separata.
4. **Cache:** 30 giorni (`LINK_CACHE_DAYS`); le righe fisse non scadono e la ricerca non le sovrascrive; la lista fissa è vuota e si gestisce da Admin → Company career sites.
5. **Siti che bloccano:** "Da fare a mano" con motivo `site_blocked`, contati in Admin (esito `blocked`). Nessun tentativo di aggirarli.
6. **Lettura da LinkedIn:** tolta, i log di produzione mostrano che non ha mai trovato un link.

## Cosa manca / dubbi aperti
- prima ricerca reale e misura dei costi dopo il rilascio;
- riaccettazione dell'informativa 1.5 da parte di tutti gli utenti al primo accesso;
- piano Apify condiviso con le raccolte (punto 3);

## Rilascio (2026-12-08)
- Prima: nessuna raccolta negli ultimi 30 minuti, nessuna candidatura in coda o in compilazione, worker vuoti; backup locale; tag `pre-sprint92` delle immagini; fast-forward di `main`.
- Build e `up -d` da `docker-compose.prod.yml`. **Problema:** con il solo `build web` (come scritto in `DEPLOY.md`) `worker`, `worker-apply` e `beat` erano ripartiti con l'immagine vecchia: ricostruiti e riavviati subito (pochi minuti con il codice vecchio, nessun task in corso); `DEPLOY.md` §4.16 corretto.
- Verifiche: migrazione `applications/0005_link_search` applicata; `worker-apply` `ready` con `find_form_link` registrato; informativa **1.5** attiva (le API chiedono di riaccettarla, come previsto); Admin delle ricerche e dei siti carriere 200 con il credito Apify del mese (6 % usato); home, login e API 200; nessun errore nei log.
- Nessuna ricerca reale fatta durante il rilascio: la prima la fa il committente da un account Executive di prova.
- Ricontrollo dopo il rilascio (stessa giornata, sessione ripresa): stack tutto da `docker-compose.prod.yml`, codice nuovo in `web`, `worker`, `worker-apply` e `beat`, `0005_link_search` applicata, `worker-apply` `ready` con `find_form_link`, informativa 1.5 (le API rispondono 403 "devi accettare l'informativa" finché non la si riaccetta, come previsto), credito Apify in Admin (6 % del mese), home e Admin 200, nessun errore nei log, nessuna ricerca del modulo avviata. Rilanciati su iPhone SE i due test di impaginazione delle candidature: verdi.
