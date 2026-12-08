# Sprint 93 — Correzioni delle candidature dopo le prime prove reali

> **Periodo:** 2026-12-08 · **Branch:** `sprint-93-correzioni-candidature` (da `main` al commit 2693bec, dopo il rilascio dello Sprint 92) · **Stato:** implementato, approvato dal committente il 2026-12-08 e rilasciato (sezione Rilascio).

## Input
Le prime candidature reali dopo lo Sprint 92 (account Executive di prova del committente, 2026-12-08) e la verifica di Claude Code sui dati di produzione hanno mostrato quattro casi. Tracking: ID 32, 33, 34.

| Caso | Cosa si vedeva | Causa reale |
|---|---|---|
| Azienda con certificato errato (sito carriere in fr/en) | "Il sito blocca l'assistente", con il link alla pagina carriere in inglese | Il sito manda un certificato intermedio sbagliato: il nostro browser non apre nessuna pagina. Il codice tratta ogni errore di apertura come "bloccato" e dà come link la prima pagina fallita. La versione francese è stata provata solo cambiando `/en/` in `/fr/`, mentre il percorso vero è tradotto |
| Azienda su Workday con Cloudflare | "Il sito blocca l'assistente", con la home del portale | Blocco vero (429 "Just a moment…"). In più due errori nostri: la ricerca diretta di Workday non parte perché il nome del portale si legge male da `/de-de/`; l'annuncio giusto trovato con `site:` viene scartato (pagina vuota per il blocco) e all'utente arriva la home invece dell'annuncio |
| Azienda su Teamtailor | Bollino Automatica, poi "Da fare a mano" senza invio | L'agente ha scambiato il pulsante "Postuler", che **apre** il modulo, per il pulsante d'**invio**, che le regole dello Sprint 91 non gli fanno premere. Non c'erano domande senza risposta. In più, come portale era stato scelto un link di login, e il bollino Automatica era stato dato senza aver visto il modulo |
| Big Four | "Il portale chiede un account" | Corretto |

Decisioni: `SPEC-DELTA.md` **A36**. Mockup: `candidature-aggiorna`, `candidature-aggiorna-in-corso`, `candidatura-serve-link-sito`. Per il resto valgono i mockup dello Sprint 92.

## Cosa deve fare

### 1. Pulsante "Aggiorna" e aggiornamento automatico (ID 32)
- In alto a destra nella pagina **Candidature**, accanto al titolo, il pulsante **"Aggiorna"** (icona e testo, alto almeno 44 px). Mentre aggiorna mostra la rotellina e la lista resta visibile (`candidature-aggiorna`, `candidature-aggiorna-in-corso`).
- **Aggiornamento automatico** della lista finché almeno una candidatura è in uno stato in corso ("cerchiamo il modulo", "controlliamo il link", In coda, In compilazione, Invio in corso), con lo stesso intervallo della pagina della singola candidatura (Sprint 91: 10 s). Si ferma quando nessuna è più in corso o la pagina non è visibile. Quando qualcosa finisce, la lista si aggiorna da sola.
- Sotto i filtri, una riga piccola: "Aggiornata alle HH:MM", e se c'è qualcosa in corso "· si aggiorna da sola mentre cerchiamo i moduli".

### 2. Esiti giusti quando l'agente non arriva al modulo (ID 33)
| Situazione | Esito per l'utente |
|---|---|
| **Annuncio non raggiunto** (non trovato, timeout, errore di rete, sito che blocca prima dell'annuncio) | **"Serve il link"**: se conosciamo il sito carriere dell'azienda lo mostriamo (`candidatura-serve-link-sito`). Testo: "Non abbiamo trovato l'annuncio sul sito dell'azienda. Se lo trovi, incolla qui il link". Pulsante "Apri il sito dell'azienda" e, più in piccolo, "oppure apri l'annuncio su LinkedIn". Il campo accetta sia il link dell'annuncio sia quello del modulo. Se non conosciamo il sito, resta la schermata dello Sprint 92 |
| **Annuncio trovato, ma il sito blocca davanti all'annuncio o al modulo** (blocco vero) | **"Da fare a mano"** con il motivo "Il sito dell'azienda non permette l'accesso al nostro assistente" e il pulsante **"Apri l'annuncio sul sito dell'azienda"**, col link all'**annuncio** |
| **Modulo raggiunto** | Come nello Sprint 92 (Automatica, account, verifica anti-robot) |

Regole:
- **Mai** un link alla pagina carriere o alla home di un portale chiamato "modulo".
- **"Bloccato" solo per i blocchi veri:**
  - 403 o 429 con pagina di verifica (Cloudflare "Just a moment…", captcha), dopo un nuovo tentativo;
  - timeout, errori di rete e di certificato **non** sono blocchi;
  - le parole che fanno riconoscere una pagina di verifica vanno ristrette (oggi basta "access denied" nel testo).
- **Note in Admin:** si salva sempre il motivo tecnico (codice HTTP o errore).
- **Annuncio trovato con `site:` ma non verificabile** perché la pagina è bloccata o vuota: si usa comunque il link trovato, se titolo e azienda dell'indirizzo o del risultato Google corrispondono, ed è "Da fare a mano" col link all'annuncio. Mai un invio automatico su un annuncio non verificato.

### 3. Siti con certificato configurato male (decisione del committente)
L'agente deve entrare anche nei siti con un errore di certificato, come quello del caso 1. Strada indicata, in ordine:
1. **Completare la catena come fa un browser normale**: recuperare il certificato intermedio mancante dall'indirizzo indicato nel certificato del sito (AIA). La connessione resta verificata. Se si può fare con le librerie già presenti, è la soluzione preferita.
2. Se non basta, **ignorare l'errore di certificato** solo per quell'host, solo per l'errore di catena incompleta o non verificabile, e **mai** per certificati scaduti, emessi per un altro dominio o autofirmati. Va registrato in Admin.

Se una delle due strade richiede una nuova dipendenza, chiedere prima. Va aggiornata l'informativa se cambia il modo in cui i dati arrivano ai siti delle aziende.

### 4. Lingue del sito carriere
- Leggere le **versioni linguistiche dichiarate dalla pagina** (link `hreflang` e selettore di lingua) invece di sostituire solo il segmento `/en/` → `/fr/`: i percorsi possono essere tradotti (`/fr/talents/postes-ouverts`).
- Cercare prima nella lingua dell'annuncio, poi nelle altre lingue del sito.
- Per la Svizzera anche query Google in de/fr/it.

### 5. Workday (decisione del committente: prima l'agente controlla)
- **Lettura del portale:** il nome si legge dal percorso in tutte le forme (`/de-de/`, `/en-US/`, maiuscole e minuscole), così la ricerca pubblica di Workday parte davvero.
- **429:** leggere `Retry-After`, aspettare (10–30 s) e riprovare al massimo 2 volte dentro il tempo della ricerca. Se resta 429 è un blocco vero e non si aggira.
- **Account:** con l'annuncio trovato, l'agente **apre "Candidati" e controlla** se c'è un'opzione senza account (es. candidatura come ospite). Se c'è, la candidatura è Automatica; se tutte le opzioni chiedono di creare un account o accedere, è "Da fare a mano: il portale chiede un account", col link all'annuncio. Senza compilare né creare account.

### 6. Pulsante che apre il modulo e domande senza risposta (ID 34)
- **Agente di compilazione e ricerca:** distinguere il **pulsante d'ingresso** ("Postuler", "Apply", "Bewerben", "Candidati", "Jetzt bewerben"…), che apre il modulo, dal **pulsante d'invio finale**. Quello d'ingresso si può cliccare **solo se nella pagina non c'è ancora nessun campo compilato da noi**. Il clic d'invio finale resta vietato all'agente: lo fa il backend dopo la conferma (Sprint 91).
- **"Modulo non compilabile"** vale solo se non c'è nessun modulo. Se restano campi obbligatori senza dato, il backend li trasforma **sempre** in domande ("Servono risposte" con notifica e "Salva tra le risposte standard", Sprint 91).
- **Ricerca:** una pagina "non riconosciuta" **non** prende il bollino Automatica. Prima il modulo va visto, anche passando dal pulsante d'ingresso.
- **Ricerca:** non scegliere **mai** come portale un link di login ("Connexion candidat", `/login`, `/signin`).

### 7. Costi Apify in Admin
Il costo Apify registrato per ricerca risulta sottostimato: si legge appena finisce la run, prima del conto definitivo. Rileggerlo dopo, o stimarlo dal numero di pagine, e confrontarlo con la console di Apify.

## Fuori da questo sprint
- **Prova sulle registrazioni ai portali** (l'utente si registra e salva le credenziali nell'app): sprint successivo.

## Indicazioni per chi implementa (non vincolanti)
- Test sul sito finto in locale per ogni caso: certificato con catena incompleta, pagina tradotta, Workday con `/de-de/`, 429 con `Retry-After`, Cloudflare, pulsante "Postuler" che apre il modulo, link di login. **Mai** siti reali nei test.
- Nessuna nuova dipendenza senza chiedere.

## Da aggiornare nello stesso commit dell'implementazione
- `CLAUDE.md` (regola dei certificati e del pulsante d'ingresso nella sezione sull'agente), specifiche 01 e 02;
- informativa, se serve (punto 3);
- `CHANGELOG.md`, `SCREENS.md`, questa scheda, test (anche `layout.spec.js` per le nuove schermate).

## Punti da verificare in revisione
1. **Certificati:** quanti siti hanno la catena incompleta e se il recupero dell'intermedio basta. Rischio da tenere presente con l'opzione 2: la connessione non è verificata e il CV e i dati dell'utente viaggiano verso un sito di cui non siamo certi.
2. **Pulsante d'ingresso:** verificare su un campione che l'agente non clicchi mai un pulsante che invia davvero (es. "candidatura in un clic" con CV già salvato sul portale).
3. **Workday senza account:** quante aziende lo permettono, dai numeri in Admin.
4. **Annuncio non verificato** (punto 2): controllare in Admin che i link dati all'utente siano davvero gli annunci giusti.
6. **Invii non voluti (aggiunto dal committente in revisione):** controllare in Admin (candidature, `RunLog` dell'agente e screenshot) che il pulsante d'ingresso non abbia mai fatto partire un invio non voluto: nessuna candidatura deve risultare inviata senza la conferma dell'utente.
5. **Aggiornamento automatico:** consumo di richieste con molte candidature in corso.

## Implementazione (2026-12-08)

**Certificati** (`apps/applications/tls.py`, nuovo; `browser.py`): quando la lettura di una pagina https fallisce, `FormSession._repair_tls` diagnostica l'host con `ssl`. Catena incompleta (codici OpenSSL 2/20/21): si scaricano gli intermedi dagli indirizzi AIA del certificato (solo host pubblici, ≤ 64 KB, DER/PEM/PKCS7 letti con `cryptography`, già nelle dipendenze) e la connessione resta **verificata** fino a una radice del sistema (`chain_completed`). Se non basta, e solo se il certificato è valido oggi, emesso per quell'host e non autofirmato, connessione non verificata (`unverified`) **solo nelle sessioni della ricerca del link**; tutto il resto è rifiutato. Le pagine di quell'host passano poi da `tls.fetch` (senza seguire i reindirizzamenti, che il browser ricontrolla come prima) e `route.fulfill`. Registrato in `FormLinkSearch.certificate` (colonna, filtro e conteggi nel riepilogo di Admin), nella nota e nel `RunLog` della compilazione. Nessuna nuova dipendenza.

**Ricerca del link** (`link_finder.py`, `navigate.js`, `tasks.py`):
- "bloccato" solo per i blocchi veri: pagina di verifica (marcatori Cloudflare/PerimeterX/DataDome, titolo "Just a moment…", testo di verifica su pagina corta) o 403/429 "accesso negato" dopo un nuovo tentativo; sui 429 `Retry-After` (10–30 s) e al massimo 2 nuovi tentativi, anche per le API pubbliche degli ATS (`_http`). Timeout, rete e certificati sono "irraggiungibile";
- esiti nuovi: blocco prima dell'annuncio → **Serve il link** con il sito carriere (`careers_url`, mai una pagina di login); annuncio trovato ma bloccato → **Da fare a mano** `site_blocked` con il link all'**annuncio** (`link_kind = posting`); annuncio trovato con `site:`/API ma pagina vuota → `unreadable`; modulo non visto dopo "Candidati" → `posting` (lo apre l'agente, niente bollino). L'annuncio non verificato si usa solo se titolo e azienda coincidono con l'indirizzo o il risultato Google (`_looks_like_posting`), e mai per un invio automatico;
- note tecniche sempre in Admin (`note` fino a 1000 caratteri);
- lingue: `navigate.js` legge hreflang, link con `lang` e selettore della lingua; prima la lingua dell'annuncio, poi le altre (lista, casella di ricerca, navigazione); `force_lang` non cambia più un `/en/` da solo; per la Svizzera query di riserva nelle altre lingue nazionali (`LINK_MAX_GOOGLE_QUERIES` 3 → 5);
- Workday: portale letto dopo la lingua in ogni forma; dopo "Candidati" si cerca un'opzione senza account (`GUEST_RE`) e la si apre senza compilare; senza opzione → "il portale chiede un account" con il link all'annuncio;
- mai un link di login come portale (`_discover_ats`, Google, navigazione);
- costo Apify riletto una volta 4 s dopo la fine della run (si tiene il valore più alto).

**Agente** (`agent.py`, `snapshot.js`): pulsante d'ingresso (`entry_like`, "APRE IL MODULO" nella pagina data al modello) premibile solo se nella pagina l'agente non ha compilato nulla e non ci sono campi obbligatori o file visibili; il pulsante d'invio resta rifiutato (ready_to_submit, clic finale del backend). Handoff `unsupported` con campi obbligatori vuoti → "Servono risposte" (esclusi campi trappola e senza etichetta; con un dato sensibile resta l'handoff). Quando la compilazione arriva al modulo `link_kind` diventa `form`.

**Frontend:** pulsante **Aggiorna** e riga "Aggiornata alle HH:MM · si aggiorna da sola…"; aggiornamento ogni 10 s solo con la pagina visibile e subito al ritorno; **Serve il link** con il riquadro Sito dell'azienda; "Apri l'annuncio sul sito dell'azienda" e testi per annuncio bloccato, non leggibile, certificato non verificabile e Workday con account; traduzioni it/en; stati finti `needs_link_site` e `manual_blocked_posting` in `set_e2e_application`.

**Migrazione** `applications/0006_sprint93_link_kind` (solo schema).

**Decisioni prese in implementazione** (confermate dal committente il 2026-12-08: certificati come sotto, informativa 1.5; pulsante d'ingresso lasciato com'è, anche dentro un `<form>`, perché molti siti hanno tutta la pagina in un unico modulo):
1. **Connessione non verificata solo per leggere.** La strada 2 vale solo nella ricerca del link (pagine pubbliche, nessun dato dell'utente). Per compilare e inviare serve la catena verificata (strada 1, AIA); se non c'è, la candidatura va "Da fare a mano" con il motivo nuovo `certificate` ("il certificato di sicurezza del sito non è verificabile"). Così CV e dati non viaggiano mai su una connessione non verificata e **l'informativa resta 1.5** (il modo in cui i dati arrivano ai siti non cambia). Nel caso reale dell'azienda col certificato errato Chromium apriva il sito, quindi l'AIA basta: la candidatura resta automatica.
2. Workday con account e senza opzione ospite: il link dato all'utente è l'annuncio (la pagina di accesso dipende dalla sessione), con il testo "Abbiamo trovato l'annuncio: aprilo e tocca Candidati".
3. Un "Candidati" che porta a una pagina di login vale come "account obbligatorio" (come nello Sprint 92); il divieto vale per la scelta del portale.
4. Annuncio trovato ma irraggiungibile o vuoto (non bloccato) → motivo `unreadable`.

**Differenze dai mockup:** in `Docs/design/SCREENS.md`, sezione Sprint 93: Aggiorna con il `Button` secondario e lo `Spinner` dell'app; la nota "si aggiorna da sola" solo con ricerche o compilazioni in corso; senza sito carriere noto restano i tre passi dello Sprint 92; "Da fare a mano" con il link all'annuncio e i motivi nuovi senza mockup. In più, con il testo Grande su schermi stretti il pulsante Aggiorna va sotto il titolo.

## Verifica (2026-12-08)
- **Backend:** 635 test Django, tutti verdi (`-e DJANGO_DEBUG=true -e REGISTRATION_INVITE_CODE=`, Postgres usa e getta); 26 nuovi in `test_sprint93.py`, un caso per ogni problema della scheda, con siti finti in locale (HTTP e HTTPS con certificati generati nel test: radice, intermedio servito come AIA, certificato finale), Google e modello finti: nessun sito reale. Aggiornati 2 test dello Sprint 92: un 403 prima dell'annuncio ora dà "non trovato" con il motivo nella nota, e `/es/` non si cambia più da solo. `makemigrations --check`: nessuna differenza.
- **e2e** (stack usa e getta con la produzione accesa, senza server di anteprima): `applications.spec.js` 7/7 (nuovo test Sprint 93); `layout.spec.js` 10/10 su Chromium (360/390/1280 px); le 4 prove delle candidature (Candidature, compilazione automatica, link al modulo, correzioni delle candidature) verdi anche su iPhone 13 e iPhone SE. Problemi trovati e corretti: con il testo Grande a 320–360 px titolo e Aggiorna sforavano di 2–3 px (ora il pulsante va a capo); il pulsante misurava 41 px nel WebKit emulato per lo zoom "Come il telefono" (16/17), mentre l'altezza CSS è 44 px: il test misura l'altezza CSS.
- **Lint** (`oxlint src e2e`): 0 errori (9 avvisi già presenti). **Build** Vite: ok.
- **Traduzioni:** 2 voci nuove del backend tradotte, nessuna `fuzzy`, `.mo` ricompilato; chiavi it/en della PWA aggiunte in coppia.
- Nessuna ricerca né candidatura reale fatta con il codice dello sprint.

## Risposte ai "Punti da verificare in revisione"
1. **Certificati:** i casi finiscono in Admin → Form link searches (colonna e filtro `certificate`, conteggi nel riepilogo: `chain_completed`, `unverified`, `refused`) e nella nota. Nel caso reale Chromium apriva il sito, quindi l'intermedio dall'AIA dovrebbe bastare. Il rischio indicato è stato chiuso così: la connessione non verificata si usa solo per **leggere** pagine pubbliche e mai per compilare o inviare. Se servisse, la candidatura va "Da fare a mano" con motivo `certificate`, e CV e dati non viaggiano mai su una connessione non verificata (informativa invariata, 1.5).
2. **Pulsante d'ingresso:** l'agente lo può premere solo se (a) il testo è uno dei testi d'ingresso ("Apply", "Postuler", "Bewerben", "Candidati"…, mai "Submit", "Invia", "Envoyer", "Absenden"), (b) nella pagina non ha compilato nulla e (c) non ci sono campi obbligatori o file visibili. Il caso "candidatura in un clic" con CV già salvato richiede un account sul portale, che l'agente non apre mai. Resta il caso teorico di un modulo con soli campi facoltativi e pulsante "Apply" come invio: da controllare su un campione nei `RunLog` e negli screenshot. Il committente ha scelto di non limitarla ai pulsanti fuori da un `<form>`: si controlla in Admin (punto 6).
3. **Workday senza account:** nella nota della ricerca c'è "opzione senza account: …" quando l'agente l'ha trovata; gli esiti `form` con sistema Workday contro `account` si contano in Admin (filtri esito e sistema).
4. **Annuncio non verificato:** le righe hanno la nota "annuncio non verificato: …" ed esito `blocked`/`unreadable`, con il link all'annuncio salvato nella candidatura; da controllare a mano in Admin. Il link si usa solo se titolo e azienda coincidono con l'indirizzo o il risultato Google, e mai per un invio automatico.
6. **Invii non voluti (aggiunto dal committente in revisione):** controllare in Admin (candidature, `RunLog` dell'agente e screenshot) che il pulsante d'ingresso non abbia mai fatto partire un invio non voluto: nessuna candidatura deve risultare inviata senza la conferma dell'utente.
5. **Aggiornamento automatico:** una GET della lista ogni 10 s solo con la pagina visibile e solo mentre qualcosa è in corso (stesso endpoint e stessa frequenza di prima, non per candidatura): con la pagina aperta circa 6 richieste al minuto per utente, indipendenti dal numero di candidature.

## Cosa manca / dubbi aperti
- prima prova reale dopo il rilascio sulle quattro aziende della verifica, da un account Executive di prova del committente;
- confronto del costo Apify riletto con la console di Apify dopo le prime ricerche;
- rilascio: nuova migrazione `0006` e default `LINK_MAX_GOOGLE_QUERIES` 5 (il `.env` di produzione non lo imposta), procedura in `DEPLOY.md` §4.17.

## Rilascio (2026-12-08)
- Prima: nessuna raccolta negli ultimi 30 minuti, nessuna candidatura in coda, in compilazione o in invio, nessuna ricerca del modulo in corso, worker vuoti; backup locale (`backup_database`); tag `pre-sprint93` delle immagini; fast-forward di `main` (commit `41d0454`).
- Build da `docker-compose.prod.yml` di `web`, `worker`, `worker-apply`, `beat` e poi `frontend-build`; `up -d` degli stessi servizi (§4.17).
- Verifiche: migrazione `applications/0006_sprint93_link_kind` applicata; `worker-apply` `ready` con `find_form_link` e `run_application`; tutti i container da `docker-compose.prod.yml` e i cinque servizi con l'immagine appena costruita (codice nuovo controllato in `web`, `worker`, `worker-apply` e `beat`); bundle della PWA nuovo (pulsante Aggiorna); home, `/api/legal/` e login dell'Admin 200 (le API delle candidature 401 senza accesso, come previsto); informativa ancora 1.5 (nessuna riaccettazione); `LINK_MAX_GOOGLE_QUERIES` = 5 (il `.env` non lo imposta); nessun errore nei log dei servizi nei 10 minuti dopo l'avvio.
- Problemi: nessuno.
- Nessuna ricerca né candidatura reale fatta durante il rilascio: la prova sulle quattro aziende la fa il committente.
