# Sprint 94 — Prova delle candidature automatiche e correzioni piccole

> **Periodo:** 2026-12-12 · **Branch:** `sprint-94-prova-candidature` (da `main` al commit cc14cdd, dopo il rilascio dello Sprint 93) · **Stato:** prova fatta in produzione; correzioni piccole sul branch, **non rilasciate** (merge e deploy solo dopo l'OK del committente).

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

## Proposte non implementate (da decidere dopo il report)
- **OTP** con la sessione aperta (sopra).
- **Doppio invio dopo "invio non confermato"**: oggi da "Da fare a mano · invio da controllare" si può incollare un link o rifare la ricerca e l'agente arriva di nuovo a "Pronta da inviare". Proposta: dopo un clic d'invio partito, nuova compilazione solo dopo la risposta dell'utente a "È arrivata l'email di conferma?".
- **Memoria**: Chromium chiuso dal kernel (limite di `worker-apply` 1300 MB) su un portale carriere pesante; con le sessioni di Claude Code aperte sul VPS la memoria libera resta spesso sotto la soglia di 1400 MB e le candidature aspettano. Proposte: bloccare immagini e font nella compilazione, limite del container più alto o soglia rivista, misura su Langfuse/dmesg.
- **Validazione dei portali Phenom** ("Email is required" con il campo pieno): uscire dal campo (blur) dopo la compilazione.
- **Radio senza etichetta** nei portali Phenom ("jsqData"): etichetta dal contenitore della domanda.
- **Annuncio chiuso**: motivo dedicato invece di "Modulo non compilabile".
- **Pagina di manutenzione** salvata come `form_url`: non salvare pagine di errore o manutenzione come link del modulo.

## Verifica
- **Backend:** 645 test Django, tutti verdi (immagine di produzione con il codice del branch montato, `-e DJANGO_DEBUG=true -e REGISTRATION_INVITE_CODE=`, PostgreSQL usa e getta su una rete dedicata, rimossi a fine prova); 10 nuovi. Nuovi test in `test_sprint94.py` solo con moduli finti in locale (`test_forms/sprint94*.html`): data, menu oltre le 80 opzioni, casella coperta, CV tolto dal campo, domanda personalizzata, invio dopo l'analisi del CV con il campo svuotato e ricompilato, conferma AJAX in fondo a una pagina lunga (e un errore nello stesso riquadro), link in una nuova scheda, widget Turnstile dentro e fuori un modulo, giro di domande, menu troncati in domande a testo, etichetta del campo nelle risposte.
- Nessun sito reale nei test.

## Cosa manca
- Decisione del committente sulle correzioni e sulle proposte; poi merge, deploy e una nuova prova sulle candidature ferme.
- Conferma dell'invio su Lever (email dell'azienda).
