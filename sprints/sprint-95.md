# Sprint 95 — Candidature automatiche che partono davvero

> **Periodo:** 2026-12-13 · **Branch:** `sprint-95-candidature` (da `main` al commit ac96cdc, dopo il rilascio dello Sprint 94) · **Stato:** in corso. Primo rilascio (R1) con le correzioni delle cinque candidature "Automatica"; seguono OTP, verifica delle altre candidature, portali con account e confronto dei modelli.

## Input
Il committente ha chiesto, sull'account Executive di prova, di portare fino all'invio vero le cinque candidature segnate **Automatica** (nessuna era mai partita dall'inizio alla fine) e di rendere automatizzabili il più possibile quelle "a mano". Il ciclo, per ogni candidatura: invio dall'agente di produzione (`worker-apply`, una alla volta) seguito da log, RunLog, Langfuse e screenshot; causa esatta; correzione sul branch con un test su sito finto; test verdi, merge in `main` e deploy (backup prima, tutti i servizi, nessuna raccolta in corso: **solo per questo sprint il committente autorizza i rilasci tra un giro e l'altro**); nuovo tentativo. Il committente ha autorizzato l'invio di queste candidature.

Parti successive: OTP via email con la sessione aperta (al massimo 10 minuti, il clic che manda il codice mai ripetuto), domande a scelta di Phenom e uscita dal campo, motivo dedicato per l'annuncio chiuso; verifica di tutte le altre candidature; proposta e prova sui portali con registrazione (credenziali cifrate dell'utente o account creato dall'agente); confronto Sonnet 5.5 / Opus 5.5 / Haiku 5.5 fino a "Pronta da inviare" (mai un doppio invio; il modello di produzione non si cambia senza dirlo al committente).

Regole fisse: mai un secondo invio della stessa candidatura; nessun blocco anti-bot aggirato (stealth, captcha, proxy, user-agent finti); domande senza risposta: neutre scelte dall'agente, fatti sull'utente solo da profilo, CV e risposte standard (altrimenti la risposta più prudente); nessun dato personale, credenziale o nome di azienda nel repository. Il dettaglio per azienda è solo nel report al committente: qui i casi sono descritti per tipo di portale.

## Diagnosi delle cinque candidature "Automatica" (2026-12-13)
| Portale | Esito prima dello sprint | Causa trovata |
|---|---|---|
| Lever | "invio non confermato" (poi "email non arrivata") | Il pulsante "Submit application" chiama un **captcha invisibile** (hCaptcha) e il modulo parte solo quando il widget risponde. Il browser dell'agente bloccava l'iframe del widget (dominio non del modulo, e nell'elenco dei widget esclusi dagli iframe dello Sprint 94): il clic non inviava nulla. Screenshot dopo il clic: modulo ancora compilato, nessuna conferma. |
| Phenom | "invio non confermato" (poi "email non arrivata") | Il clic d'invio **non è mai partito**: il velo scuro del banner dei cookie (OneTrust) intercettava il clic e Playwright è scaduto dopo 10 s; l'errore dopo il clic era trattato come "invio forse partito". In più: domande a scelta con l'etichetta tecnica del fieldset ("jsqData") invece della domanda, una domanda obbligatoria a scelta senza risposta, l'email compilata quattro volte (il sito la convalida solo quando si esce dal campo) e un piano di ripresa con valori del profilo superati (l'utente li aveva cambiati dopo la prima compilazione). |
| Sito proprio con modulo a passi | "Pronta da inviare" | L'agente aveva caricato il CV in un campo nascosto e chiamato "pronta" con il pulsante **"Apply for this role"**, che apre il modulo (27 passi) e non lo invia. |
| Sito proprio (hosting di un costruttore di siti) | Non riuscita, "errore tecnico" | Il sito **non risponde dal server** (nessuna connessione TCP verso l'indirizzo del sito; verso altri indirizzi sì): blocco di rete esterno, non aggirabile (niente proxy). |
| Phenom (altra azienda) | Da completare | Manca il CV della candidatura. |

## Rilascio R1 — correzioni
Browser (`browser.py`):
1. **Widget captcha dell'invio**: gli iframe dei widget (hCaptcha, reCAPTCHA, Turnstile: `CAPTCHA_WIDGET_DOMAINS`, `/recaptcha/` su google.com) si caricano come in un browser normale, solo come iframe e mai come pagina principale, **senza essere letti né risolti**. Se dopo il clic d'invio il widget mostra una prova visibile e nessuna richiesta d'invio è partita verso i domini del modulo (`FormSession.writes`, `form_writes`), l'esito è `captcha`: **Da fare a mano** con "verifica anti-robot", mai un tentativo di risolverla.
2. **Banner dei cookie**: all'apertura del modulo e prima del clic d'invio si chiude il banner (`CONSENT_JS`, solo dentro i contenitori del consenso: OneTrust, Cookiebot, Usercentrics, Didomi e contenitori con "cookie"/"consent"; prima "Rifiuta"/"Solo necessari", poi "Chiudi", infine "Accetta"). Se un clic è intercettato da un altro elemento si chiude il banner e si riprova una volta; se non c'è un banner o il clic resta coperto, `ClickBlocked`: il clic **non è mai partito**.
3. **Uscita dal campo** dopo ogni compilazione (`blur`), per i siti che convalidano solo allora (Phenom).
4. **Sito che non risponde**: gli errori di rete all'apertura (connessione rifiutata, scaduta, nome inesistente) sono riconosciuti (`UNREACHABLE_RE`, `FormBlocked.unreachable`).

Snapshot e agente (`snapshot.js`, `agent.py`):
5. **Domande a scelta**: l'etichetta del gruppo di radio viene dall'etichetta del gruppo (aria), dalla legenda del fieldset solo se contiene solo quel gruppo, altrimenti dal testo del contenitore più vicino che contiene la domanda meno il testo delle opzioni; obbligatoria anche con `aria-required` sul contenitore. Il testo di ogni opzione (anche senza `<label>`) resta sul pulsante (`data-aa-option`) e il browser sceglie la stessa opzione vista dall'agente.
6. **Pulsante che apre il modulo**: `ENTRY_RE` con "Apply for this role/position/job/vacancy", "Start application" e simili; `entry_like` anche fuori da un modulo. `ready_to_submit` rifiuta un pulsante d'ingresso in una pagina senza modulo e una pagina senza campi visibili; un CV caricato in un campo file nascosto (`hidden`) non conta come "compilato" e non impedisce di aprire il modulo.
7. **Annuncio chiuso**: handoff `posting_closed` dell'agente.
8. **Ripresa** (`fresh_plan`): di più voci sullo stesso campo resta l'ultima; un valore dal profilo o dalle risposte standard che non c'è più nel pacchetto non si ripete (lo ricompila l'agente con i dati di oggi).

Esiti (`tasks.py`, `link_finder.py`, migrazione `applications/0008_sprint95_reasons`, solo le scelte):
9. Invio: `not_clicked` → **Non riuscita** ("il clic d'invio non è partito: un elemento della pagina copre il pulsante"), si può riprovare senza rischio di doppio invio; `captcha` → **Da fare a mano**/`captcha`.
10. Motivi nuovi **`unreachable`** ("il sito dell'azienda non risponde al nostro assistente", Da fare a mano, al posto di "errore tecnico") e **`posting_closed`** ("l'annuncio risulta chiuso o non più disponibile"), anche dalla ricerca del link (esito `closed` di `FormLinkSearch` quando titolo, intestazioni o inizio della pagina dicono che l'annuncio è chiuso: `CLOSED_RE`). Testi nell'app in italiano e inglese, notifica con il motivo breve.

Test (`test_sprint95.py`, 16 test, solo moduli finti `test_forms/sprint95*.html` in locale; il widget e gli host "esterni" sono un secondo server su 127.0.0.2): banner dei cookie chiuso all'apertura e prima del clic, pulsante coperto da un velo che non è un banner (`not_clicked`, nessun invio), clic intercettato ritentato una volta dopo aver chiuso il banner; captcha invisibile che risponde e modulo inviato, prova visibile dopo il clic (`captcha`, nessun invio), widget mai come pagina principale; domande a scelta come in Phenom (etichette, opzioni, obbligatorietà, scelta per testo con valori tecnici) ed email convalidata all'uscita dal campo, poi invio; "Apply for this role" che apre il modulo a passi e non è mai l'invio; annuncio chiuso riconosciuto; sito che non risponde (`unreachable`, anche nel task); handoff `posting_closed`; piano di ripresa senza valori superati.

## Verifica
- R1: `test_sprint95` 16/16 (tre esecuzioni di fila); suite completa 668 test, verde dopo una correzione: nel log di Playwright di un clic intercettato compare anche "performing click action" (l'evento viene fermato prima di arrivare al pulsante, come nel caso reale), quindi il clic è "mai partito" se manca "click action done"; il test del banner tardivo ora lo fa comparire quando il puntatore arriva sul pulsante (prima dipendeva dai tempi). `apps.applications` + `test_i18n` 129/129 dopo la correzione; lint (9 avvisi già presenti) e build del frontend.

## Cosa manca (in corso)
- Nuovi tentativi delle cinque candidature dopo R1; OTP con la sessione aperta; verifica delle altre candidature; portali con account; confronto dei modelli.
