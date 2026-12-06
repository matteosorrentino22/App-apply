# Sprint 90 — Candidature (fase manuale) e piano Executive

> **Periodo:** 2026-12-06 · **Branch:** `sprint-90-candidature` (da `main` al commit f28352d, mai su `main`) · **Stato:** **progettato e approvato (mockup), da implementare**; merge e deploy non fatti. Lo **Sprint 91** (agente automatico) parte dopo il rilascio di questo.

## Input
Il committente vuole automatizzare le candidature. Riferimento tecnico: `Docs/design/CANDIDATURE-PROPOSTA.md` (proposta del 2026-12-06), rivista con il committente. Decisioni: `Docs/design/SPEC-DELTA.md` **A29, A30, A31, A33, A34(a)**. Mockup approvati in `Docs/design/mockups/` (`SCREENS.md`, "Sprint 90–91"). Requisito trasversale: app "executive", **pochi tocchi da telefono**; quando l'utente decide di candidarsi deve vedere soprattutto **le azioni che gli sono richieste**.

Numero: `git log` e `ls sprints/` arrivano a 89.

## Parte 0 — Misura (prima di scrivere codice)
Sui job raccolti negli ultimi 30 giorni: quanti sono Easy Apply di LinkedIn e quanti hanno un link esterno; tra gli esterni, domini e ATS più frequenti (Greenhouse, Lever, Workday, SmartRecruiters…) con conteggi e percentuali; quanti richiedono probabilmente un login. Controllare anche, su risposte grezze della fonte, **quali campi contengono il link al sito dell'azienda** (es. `applyUrl`, `applyType`) e perché oggi "Vai all'annuncio" porta quasi sempre su LinkedIn. Riportare i numeri nella scheda: servono per lo Sprint 91.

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

## Parte 5 — Link al sito dell'azienda (A34a)
- Salvare sia il link LinkedIn sia quello del sito dell'azienda. "Vai all'annuncio" porta al **sito dell'azienda** quando c'è (etichetta "Sito azienda"), altrimenti a LinkedIn ("Candidati su LinkedIn"). Correggere la lettura dei campi della fonte in base alla Parte 0.

## Indicazioni per chi implementa (non vincolanti)
- Nuova app Django `applications` (dominio distinto), modelli `ApplicationAnswers` e `JobApplication` come in §9 della proposta, con i soli campi che servono a questo sprint; guardia di concorrenza come la generazione CV (una candidatura attiva per job).
- La generazione CV in background richiede un task Celery (oggi è sincrona): riusare il meccanismo "in corso" della prima raccolta (Sprint 88) per lo stato.
- Nessuna dipendenza nuova in questo sprint.

## Da aggiornare nello stesso commit dell'implementazione
`CLAUDE.md` (piano Executive, nuova app, stati della candidatura distinti da quelli del job), specifiche 01 e 02 (piani, nuova sezione, modelli, API §12, test §13), **informativa** (risposte standard, RAL, dati sensibili con consenso separato; nuova versione in `apps/accounts/legal.py`), export e cancellazione account, traduzioni, `.env.example`, `CHANGELOG.md`, questa scheda, test backend ed e2e.

## Punti da verificare in revisione
1. **Esito della misura (Parte 0):** se gli Easy Apply sono la grande maggioranza, il valore dello Sprint 91 cambia.
2. **Generazione CV in background:** quota e credito scalati una volta sola anche se l'utente esce dalla pagina.
3. **Swipe a destra e Annulla:** cosa succede se nel frattempo è partita la generazione del CV.
4. **Migrazione "Candidatura fatta" → Inviate:** data di invio sconosciuta per i casi storici.
5. **Dati sensibili:** testo del consenso da validare; conservazione e cancellazione.
6. **Nome e prezzo di Executive:** nessun pagamento in app; il testo "Scopri Executive" porta alla pagina Limiti e piano.
