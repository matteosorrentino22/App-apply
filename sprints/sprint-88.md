# Sprint 88 — Weekend più compatto, niente tetto in vista, prima raccolta per chi si registra nel weekend

> **Periodo:** 2026-12-05 · **Branch:** `sprint-88-weekend-prima-raccolta` (da `main` al commit b0e5c01, mai su `main`) · **Stato:** **rilasciato in produzione il 2026-12-05** (sabato, con l'OK del committente); da provare dal telefono.

## Input
Ritocchi chiesti dal committente dopo il rilascio dello Sprint 87:
1. Il riquadro del weekend nella lista Jobs occupa troppo spazio: va accorciato e deve comparire **solo** il sabato e la domenica (oggi è già così: compare solo quando il server segnala il weekend; va mantenuto).
2. Un nuovo utente che si registra nel weekend non può raccogliere nulla e trova la lista vuota.
3. Nella sezione Ricerche il riquadro "Ogni giorno valutiamo al massimo N job" fa pensare che l'app non voglia raccogliere di più: l'utente deve percepire che i job mostrati sono quelli disponibili.

Numero: `git log` e `ls sprints/` arrivano a 87.

Decisione: `Docs/design/SPEC-DELTA.md` **A28**. Mockup in `Docs/design/mockups/` (vedi `SCREENS.md`, "Sprint 87 e Sprint 88"): `jobs-weekend`, `jobs-prima-raccolta`, `ricerche-sezione-pro`, `ricerche-sezione-free`, `novita-popup`. Gli altri mockup dello Sprint 87 sono stati riallineati all'as-is (ruoli e aziende a chip, testo del tetto), senza nulla da implementare.

## Cosa deve fare
1. **Weekend (lista Jobs):** un solo riquadro, senza titolo e senza la riga "La lista resta quella dell'ultima raccolta", con il testo: "Nel weekend non vengono raccolti job, lavora su quelli raccolti nell'ultima settimana. Consiglio: raccogli la sera, quando gli annunci del giorno sono già online." Compare solo il sabato e la domenica, nel fuso dell'utente. Stesso testo anche nel pannello "Raccogli" e nel messaggio del server, se presenti. Traduzione inglese coerente.
2. **Sezione Ricerche:** togliere il riquadro "Ogni giorno valutiamo al massimo N job…" per Pro e Free (chiavi `dailyCapPro` / `dailyCapFree`). Nell'invito al Pro dei Free, al posto di "Fino a N job valutati al giorno invece di M": "Più job a ogni raccolta". Il riquadro del tetto **per ricerca** nel pannello della ricerca resta com'è.
3. **Pop-up delle novità:** terzo punto "Ti mostriamo i job più adatti a te, già ordinati." (al posto di quello con 150 e 30). Non cambiare la versione delle novità: chi l'ha già chiuso non lo rivede.
4. **Prima raccolta per chi si registra nel weekend:** quando un utente **completa l'onboarding di sabato o domenica** (fuso dell'utente) e ha almeno una ricerca attiva, parte da sola una raccolta che prende gli annunci degli **ultimi 7 giorni**, con gli stessi tetti e lo stesso screening delle altre raccolte. La lista mostra lo stato del mockup `jobs-prima-raccolta` ("Stiamo raccogliendo i tuoi primi job, tra gli annunci degli ultimi 7 giorni. Ci vuole qualche minuto.") finché non arrivano i job. Avviene una sola volta per utente. Nei giorni feriali non cambia nulla: il nuovo utente raccoglie a mano come oggi.

## Indicazioni per chi implementa (non vincolanti)
- La fonte accetta una finestra di pubblicazione di 24 ore, 7 giorni o 30 giorni (prova dello Sprint 87): per la prima raccolta usare 7 giorni.
- La raccolta può partire in background (Celery), come quelle automatiche, così l'onboarding non resta bloccato; serve un modo per mostrare lo stato "in corso" nella lista (stesso meccanismo della raccolta automatica, se c'è).
- Registrare nel RunLog che si tratta della prima raccolta (per distinguerla nei costi).
- Nessuna dipendenza nuova; nessun dato personale nei file.

## Da aggiornare nello stesso commit dell'implementazione
`CLAUDE.md` (Scheduler: eccezione al blocco del weekend per la prima raccolta di chi si registra nel weekend), specifiche 01 (onboarding, §4.3–4.4, sezione Ricerche, novità) e 02 (raccolta, API se cambia, test §13), traduzioni, questa scheda, `CHANGELOG.md`, test backend ed e2e.

## Punti da verificare in revisione
1. **Utente che completa l'onboarding senza ricerca attiva** nel weekend: nessuna raccolta (proposta); valutare un messaggio che lo inviti a crearne una.
2. **Costo della prima raccolta a 7 giorni:** il tetto limita i job, ma i risultati pagati alla fonte possono arrivare al tetto pieno; misurarlo nel RunLog.
3. **Registrazione completata di venerdì sera vicino alla mezzanotte:** vale il giorno locale al momento del completamento.
4. **Riquadro del weekend:** il testo dice "nell'ultima settimana", ma la lista mostra tutti i job dell'utente: valutare se va bene così o se serve un filtro.

## Proposta approvata dal committente (2026-12-05)
- **Avvio:** il server non sa quando finisce l'onboarding (lo sa l'app): a fine onboarding la PWA chiama `POST /api/jobs/first-collection/` senza attendere. Il server parte solo se è sabato o domenica nel fuso dell'utente, ha una ricerca attiva, non ha mai raccolto e non ha già avuto la prima raccolta (`User.first_collection_at`): così un utente esistente non ottiene una raccolta a 7 giorni. Se parte riserva la quota del giorno, segna `first_collection_at`, accende la guardia della raccolta e mette in coda un task Celery.
- **Stato "in corso":** `usage.actions.collection.first_running` (guardia accesa, con la sua scadenza di 2 ore); la lista mostra il riquadro del mockup `jobs-prima-raccolta` e ricontrolla ogni 15 secondi a pagina visibile; alla fine ricarica lista e statistiche.

## Implementazione
- **Backend:** `User.first_collection_at` (`accounts/0014`); `tasks.start_first_collection`, `run_first_collection` (Celery), `run_first_collection_for_user` (finestra di 7 giorni, `r604800`, RunLog "prima raccolta:", quota restituita se fallisce, guardia sempre spenta), `first_collection_running`; `FirstCollectionView`; `first_running` nei consumi; tolto `last_done_at`; nuovo testo del weekend del server (tradotto).
- **Frontend:** riquadro del weekend compatto (lista e pannello "Raccogli"); riquadro della prima raccolta con indicatore e stato vuoto "I job compariranno qui appena pronti."; onboarding che chiama la prima raccolta; sezione Ricerche senza riquadro del tetto giornaliero, "Più job a ogni raccolta" nell'invito; terzo punto del pop-up (stessa versione delle novità). Tolte le chiavi `weekendTitle`, `weekendLast`, `dailyCapPro`, `dailyCapFree`.

## Punti da verificare in revisione — risposte
1. Senza ricerca attiva nessuna raccolta (in onboarding la ricerca è obbligatoria; nessun messaggio aggiunto).
2. Costo della prima raccolta: nel RunLog con il prefisso "prima raccolta:" (conteggi e token).
3. Vale il giorno locale al momento della chiamata a fine onboarding.
4. "Nell'ultima settimana": la lista mostra tutti i job dell'utente; nessun filtro aggiunto.

## Verifica
- Backend **550 test OK** (6 nuovi in `apps/jobs/test_sprint88.py`), `makemigrations --check` senza differenze, catalogo inglese senza voci `fuzzy`.
- Frontend: build OK, `oxlint` 0 errori (9 warning, gli stessi), 694 chiavi presenti in it ed en.
- E2e completa (Chromium più `layout.spec.js` su iPhone 13 e iPhone SE): **100 su 100**, con `web`, `worker` e `beat` di produzione fermi dalle 19:11:59 UTC fino al deploy (sabato, nessun task né raccolta in corso).

## Rilascio (2026-12-05, sabato)
Backup del database con un comando una tantum (49 MB), tag `pre-sprint88` delle immagini, fast-forward di `main`, build di `web`, `worker`, `beat` e `frontend-build`, `up -d` alle 19:33:40 UTC (sito non raggiungibile dalle 19:11:59, circa 22 minuti). Migrazione `accounts/0014` applicata; home e API 200, nuovo frontend servito, tutti i container da `docker-compose.prod.yml`; ricerche invariate (Pro 24 con 17 attive, Free 9 spente); nessuna prima raccolta ancora avviata; oggi e domani weekend per tutti gli utenti e nessuna raccolta dopo il rilascio (le tre di stamattina erano fallite prima dello Sprint 87 con la vecchia chiave della fonte).
