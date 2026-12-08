# Sprint 93 — Correzioni delle candidature dopo le prime prove reali

> **Periodo:** 2026-12-08 · **Branch:** `sprint-93-correzioni-candidature` (da `main` al commit 2693bec, dopo il rilascio dello Sprint 92) · **Stato:** da implementare.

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
5. **Aggiornamento automatico:** consumo di richieste con molte candidature in corso.
