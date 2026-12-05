# Sprint 87 — Sezione Ricerche, ricerche compatte, tetti di job, weekend, novità

> **Periodo:** 2026-12-05 · **Branch:** `sprint-87-ricerche-compatte` (da `main` al commit 0879c5d, mai su `main`) · **Stato:** **progettato e approvato (mockup), da implementare**; merge e deploy non fatti.

## Input
Il committente vuole (1) separare le ricerche dalle Impostazioni in una sezione propria e (2) ridurre i costi: le raccolte sono ferme dal 04/12 per il credito della fonte esaurito, e con i limiti attuali (Pro 50 città attive, 150 job per chiamata) un Pro al massimo costerebbe circa 15 $/mese di fonte e circa 160 $/mese di scoring AI, contro un abbonamento Pro previsto di circa 19,90 €. Obiettivo: circa **10 € al mese** per un Pro che usa tutto. L'automazione delle candidature è un tema successivo, fuori da questo sprint.

Numero: `git log` e `ls sprints/` arrivano a 86.

**Misure fatte (2026-12-05, Claude Code):**
- **Fonte:** si pagano ~0,005 $ per evento di avvio, 4 eventi per chiamata (~0,02 $ anche con 0 job), più ~0,0007 $ per job restituito. Nessun minimo di 150 risultati: la frase di `CLAUDE.md` sul "minimo billing" va corretta. Dal 26/11 al 01/12: 132 chiamate, 1.811 job, 3,91 $; metà delle ultime 60 chiamate non ha restituito nulla.
- **Scoring AI** (Haiku 4.5): ~4.800 token in ingresso e ~850 in uscita per job, circa **0,9 centesimi per job**. L'uscita vale circa metà del costo.

Decisioni: `Docs/design/SPEC-DELTA.md` **A21–A27**. Mockup approvati in `Docs/design/mockups/` (vedi `SCREENS.md`, "Sprint 87"): `ricerche-sezione-pro`, `ricerche-sezione-free`, `ricerche-limite-5`, `ricerca-ruolo-pro`, `ricerca-azienda-pro`, `ricerca-ruolo-free`, `jobs-weekend`, `novita-popup`, `detail-sotto-6`.

## Parte 1 — Sezione Ricerche (A21)
- Barra: **Jobs · Profilo · Ricerche · Impostazioni** (mobile e desktop). La sezione contiene ricerche salvate, Lavoro dei desideri e raccolta automatica (Pro; per i Free bloccata con badge PRO). Le voci escono da Impostazioni.
- In cima, il riquadro: "Ogni giorno valutiamo al massimo 150 job (Free: 30), scelti tra quelli più adatti a te: l'app mira ai lavori che fanno davvero al caso tuo."
- Pulsante "Nuova" disattivato quando il limite è raggiunto; avviso quando si prova ad attivare una sesta ricerca (Pro) o una seconda (Free).

## Parte 2 — Ricerche compatte (A22)
- Una ricerca ha: tipo (Ruolo / Azienda), **nome facoltativo** (vuoto = primo elemento), **lista ordinata** di ruoli/parole chiave o aziende, paese, **Dove** = Città (chip) oppure **Tutto il paese** (solo Pro), modalità di lavoro (solo Pro, come oggi).
- Limiti (dal `.env`): Ruolo Pro 5 elementi / 10 città, Free 1 / 5; Azienda Pro 20 / 10, Free 5 / 5. Pro **5 ricerche attive** (salvate come oggi); Free **1 ricerca** in tutto. Il conteggio è per ricerca, non più per città. Il Lavoro dei desideri è in più.
- La scheda della ricerca mostra elementi, località, "Fino a N job per raccolta", interruttore Attiva/Spenta.

## Parte 3 — Una chiamata per ricerca, tetto di job (A23)
- Ogni ricerca attiva genera **una** chiamata alla fonte per raccolta, con tutti gli elementi e tutte le località. Tetto (`maxItems`, dal `.env`): Ruolo Pro 100 / Free 30; Azienda Pro 150 / Free 50; Lavoro dei desideri 30.
- Il pannello spiega il tetto e chiede di mettere in alto gli elementi più importanti.

**Indicazioni per chi implementa (non vincolanti):** la fonte accetta `keyword` (lista), `locations` (lista; `location` è il campo vecchio), `companyInclude` (lista), `distance`, `workType`, `maxItems`. Per una ricerca per azienda resta il keyword neutro attuale con `companyInclude`. Per "tutto il paese" la località è il solo paese in inglese (es. "Italy"), senza `distance`. **Da verificare con una chiamata di prova appena c'è credito:** se la fonte rispetta l'ordine degli elementi e delle località, come si riempie il tetto tra le combinazioni, se il solo paese funziona. Il raggruppamento attuale per tipo e località tra ricerche dello stesso utente (sprint-39) va sostituito da una chiamata per ricerca. Correggere `CLAUDE.md` (Stack → Fonte offerte) con il modello di costo misurato.

## Parte 4 — Screening senza AI e tetto di job valutati (A24)
- Dopo la raccolta e prima dello scoring: **scartare** i doppioni (stesso titolo e azienda, anche in città diverse) e i job con **seniority molto lontana** dal profilo (es. Intern/Junior per chi ha molti anni di esperienza, Director/Head per chi ne ha pochi; anni richiesti dalla fonte quando presenti).
- **Ordinare** gli altri: prima i job delle ricerche per **azienda**, poi per **pre-punteggio** (somiglianza del titolo con ruoli/keyword della ricerca e ruoli del profilo; competenze e tecnologie del profilo nella descrizione, con più peso al titolo; parole del Lavoro dei desideri; seniority; meno candidati; più recente).
- Solo i primi **150 (Pro) / 30 (Free)** al giorno, più **30** del Lavoro dei desideri, vanno allo scoring e **compaiono in lista**; gli altri sono scartati e non si vedono. Il pre-punteggio **non si mostra mai**.
- Nessuna AI e nessuna libreria nuova per lo screening; regole semplici e documentate, pesi in un solo punto del codice.

## Parte 5 — Scoring in due tempi (A25)
- Una sola chiamata AI per job: punteggio e una riga di spiegazione; **corrispondenze e gap solo se il punteggio è ≥ 6**.
- Per i job **sotto 6**, corrispondenze e gap si generano **all'apertura del dettaglio**, una volta sola, con lo stato "Stiamo preparando corrispondenze e gap…".
- **Indicazioni:** valutare descrizione accorciata e cache del profilo nel prompt (Bedrock supporta la cache dei prompt) per ridurre i token in ingresso; misurare il costo per job prima e dopo.

## Parte 6 — Weekend (A26)
- Sabato e domenica, nel fuso dell'utente: nessuna raccolta manuale né automatica. "Raccogli" disattivato con il messaggio del mockup `jobs-weekend`. La raccolta automatica dice "Dal lunedì al venerdì".
- Il **lunedì** la raccolta prende gli annunci delle **ultime 72 ore** (stessi tetti).

## Parte 7 — Migrazione e pop-up delle novità (A27)
- **Pro:** unire le ricerche con stesso tipo, paese e modalità, rispettando i limiti di A22 (oltre i limiti una ricerca in più); poi restano attive le prime 5. **Free:** tutte spente; l'utente ne sceglie una.
- **Pop-up delle novità** per i soli utenti già registrati (mai a chi si registra dopo il rilascio): titolo, 3–4 punti, "Da fare" con le azioni richieste, pulsante "Vai alle Ricerche", "Non mostrare più" (salvato per utente con la versione delle novità; compare di nuovo alla versione successiva). Testo nel codice, in italiano e inglese (`gettext`/traduzioni del frontend). Testo di questo rilascio: vedi mockup `novita-popup`.

## Da aggiornare nello stesso commit dell'implementazione
`CLAUDE.md` (costo della fonte; nuovi limiti; nel vincolo sui filtri di ricerca aggiungere "più ruoli o aziende per ricerca" e "tutto il paese" (solo Pro) tra le deroghe accettate dal committente), specifiche 01 (§4.2–4.6, §4.21–4.23, nuova § per le novità) e 02 (modello `SavedSearch`, raccolta, screening, scoring, scheduler, API §12, test §13), `.env.example`, questa scheda, `CHANGELOG.md`, `DEPLOY.md` (passi di rilascio e migrazione), test backend ed e2e. Nessuna dipendenza nuova. Nessun dato personale nei file (repository pubblico). **Le raccolte ripartono solo dopo questo sprint**, con la nuova chiave della fonte nel `.env` del VPS (mai nel repository).

## Punti da verificare in revisione
1. **Ordine e tetto alla fonte:** se la fonte non rispetta l'ordine o riempie il tetto con la prima combinazione, la "priorità" va rivista (es. rotazione).
2. **Costo reale per Pro al massimo:** ricalcolarlo dopo il rilascio (fonte + AI) rispetto all'obiettivo di 10 €/mese.
3. **Regole di seniority:** il rischio di scartare job buoni; tenere le regole prudenti e misurare quanti job scarta.
4. **Job scartati dal tetto:** non sono visibili; valutare se registrarne il numero nel RunLog per tarare i tetti.
5. **Fuso e weekend:** utenti in fusi diversi; la raccolta automatica di venerdì sera dopo la mezzanotte locale cade di sabato.
6. **Unione delle ricerche nella migrazione:** nomi delle ricerche unite e ordine degli elementi.
7. **Dettaglio sotto 6 all'apertura:** tempo di attesa e costo se l'utente apre molti job bassi; eventuale limite giornaliero.
