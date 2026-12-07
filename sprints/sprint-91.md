# Sprint 91 — Candidatura automatica (agente)

> **Periodo:** 2026-12-06 · **Branch:** `sprint-91-candidatura-automatica` (da `main` al commit a2e0df3, dopo il rilascio dello Sprint 90) · **Stato:** **progettato e approvato (mockup), da implementare**.

## Input
Seconda parte delle Candidature (Sprint 90). Riferimento tecnico: `Docs/design/CANDIDATURE-PROPOSTA.md` §6–§8, §13. Decisioni: `SPEC-DELTA.md` **A32, A34(b)**. Mockup: `candidatura-in-compilazione`, `candidature-notifiche`, `candidatura-servono-risposte`, `candidatura-pronta` (e la lista con i nuovi stati).

## Cosa deve fare
- Per i job con **modulo esterno senza login**, appena CV e risposte standard sono pronti la candidatura passa **In coda** e poi **In compilazione**: l'agente apre il modulo, lo compila con CV, cover letter (se richiesta), profilo e risposte standard.
- **Coda:** una candidatura alla volta; parte **solo quando il server ha risorse libere** (stato "In coda: parte appena possibile").
- **Autonomia dell'agente:** può saltare i campi facoltativi, mettere valori neutri nelle domande di marketing ("Come ci hai conosciuto" = LinkedIn), riformulare da CV/cover letter/profilo le domande aperte, calcolare "anni di esperienza in X" dalle esperienze. **Non inventa mai fatti** sull'utente.
- **Servono risposte:** per domande obbligatorie senza dato (o la cover letter quando il modulo la chiede e non esiste) si ferma, invia una **notifica** "Servono N risposte per la candidatura a …", l'utente risponde in app (con "Salva tra le risposte standard") e l'agente riprende da solo.
- **Conferma obbligatoria prima dell'invio:** stato **Pronta da inviare** con notifica, screenshot del modulo compilato, riepilogo campo → valore con la **fonte** di ogni valore ("Risposte standard", "Dal profilo", "Dalla cover letter", "Scelto da noi"). "Invia candidatura" / "Annulla".
- **Inviata:** screenshot della conferma, job in "Candidatura fatta", notifica.
- **Riserva:** Easy Apply di LinkedIn, login/registrazione, captcha, test → **Da fare a mano** (flusso dello Sprint 90, con il motivo). Errori tecnici → **Fallita**, si può riprovare.

## Correzioni dello Sprint 90 da includere
- **Filtri della sezione Candidature:** il numero è attaccato all'etichetta ("Da fare0", "Inviate25"). Va staccato con uno spazio o mostrato come nel mockup `candidature-lista` ("Da fare 3": numero dopo l'etichetta, separato e un po' più tenue). Verificare anche in inglese e con la dimensione del testo Grande.
- **Pulsanti in fondo al dettaglio del job:** con il CV già generato oggi compaiono due pulsanti grandi, "Segna candidatura fatta" e "Candidati", che occupano troppo spazio. "Segna candidatura fatta" va spostato nel **menu dei tre puntini** in alto (per tutti i piani); in fondo resta **solo "Candidati"** a tutta larghezza (per Free e Pro apre l'invito a Executive, come oggi). Senza CV generato la barra in fondo resta com'è (mockup `detail-candidati`).

## Indicazioni per chi implementa (non vincolanti)
- Componenti approvate dal committente: **Playwright + Chromium** nell'immagine e un **processo Celery dedicato** (`worker-apply`, coda `apply`, concorrenza 1), stessa immagine di web/worker/beat. Controllare la memoria libera prima di avviare una sessione del browser; se il VPS non basta, segnalarlo (il committente è d'accordo a ingrandirlo).
- Agente a strumenti sul DOM (§7 della proposta), clic finale di invio eseguito dal backend solo dopo la conferma, ripresa con piano di compilazione salvato (§7.2), limiti di passi/tempo/costo (§7.3), sicurezza (§8: prompt injection, navigazione limitata, blocco SSRF, nessun login).
- Modello AI configurabile (`BEDROCK_APPLY_MODEL`), tracciato su Langfuse (Sprint 89). Quota e prezzo extra da fissare dopo la misura dei costi.
- Test con moduli finti in locale (§13); **mai** candidature reali nei test automatici.

## Da aggiornare nello stesso commit dell'implementazione
`CLAUDE.md` (nuove dipendenze e servizio), specifiche 01 e 02, `DEPLOY.md` (nuovo servizio, risorse), `.env.example`, informativa (siti/ATS delle aziende come destinatari, screenshot conservati), export e cancellazione, `CHANGELOG.md`, questa scheda, test.

## Punti da verificare in revisione
1. **Copertura reale** dai numeri della misura dello Sprint 90.
2. **Costo AI per candidatura** e prezzo extra/quota per Executive.
3. **Durata di conservazione** di screenshot e piano di compilazione.
4. **Passaggio all'invio diretto** (senza conferma): criteri, da decidere dopo i primi risultati.
5. **Dimensione del VPS** necessaria con il browser attivo insieme alle raccolte.

## Decisione del committente sul link al modulo (2026-12-06)
La misura dello Sprint 90 ha mostrato che la fonte restituisce solo il link LinkedIn anche per le candidature esterne (78 % degli annunci) e nessun link al sito dell'azienda. Decisione (SPEC-DELTA A34(b)):
- il link al modulo si legge dalla **pagina pubblica dell'annuncio su LinkedIn**, come fa già l'import da link, **solo al momento della candidatura**: un job alla volta, solo per Executive, solo dopo "Candidati" e solo per i job con candidatura esterna (`Job.apply_type = external`, salvato dallo Sprint 90);
- se la lettura fallisce la candidatura diventa **"Da fare a mano"** con il link LinkedIn;
- gli **Easy Apply** vanno subito in "Da fare a mano" (già dallo Sprint 90);
- la misura degli ATS (più frequenti, quanti chiedono un login) si fa in questo sprint su un piccolo campione di candidature vere.

Lo Sprint 91 non è più bloccato dalla mancanza del link.
