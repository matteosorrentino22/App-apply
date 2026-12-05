# Sprint 87 — Sezione Ricerche, ricerche compatte, tetti di job, weekend, novità

> **Periodo:** 2026-12-05 · **Branch:** `sprint-87-ricerche-compatte` (da `main` al commit 0879c5d, mai su `main`) · **Copia di lavoro:** `/root/App-apply-dev` · **Stato:** **rilasciato in produzione il 2026-12-05** (sabato, con l'OK del committente); da provare dal telefono.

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
- Il **lunedì** la raccolta prende gli annunci delle **ultime 72 ore** (stessi tetti). *Modificato il 2026-12-05 dopo la chiamata di prova: la fonte non accetta 72 ore, anche il lunedì 24 ore.*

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

## Decisioni prese col committente prima del codice (2026-12-05)
- **Seniority:** scarto solo i casi molto lontani: stage/tirocinio con 3 o più anni di esperienza nel profilo, junior/entry level con 8 o più, ruoli direttivi (Head of, Director, VP, Chief…) con meno di 4; anni richiesti dalla fonte (`yearsOfExperience`) che superano di oltre 6 quelli del profilo. Anni del profilo dalle date delle esperienze (sovrapposizioni una volta); senza date nessuno scarto.
- **Pre-punteggio:** pesi in un solo dizionario (`apps/jobs/screening.py`): titolo ↔ elementi della ricerca fino a 40; titolo ↔ ruoli del profilo fino a 20; competenze e tecnologie nel titolo (5 l'una, max 15) e nella descrizione (1 l'una, max 15); parole del desiderio fino a 10; seniority vicina +5 / lontana −5; candidati < 25 +5, > 200 −3; ultime 24 ore +3. Prima i job delle ricerche per azienda.
- **Doppioni:** titolo + azienda normalizzati (minuscole, senza accenti, punteggiatura e diciture di genere), nella raccolta e rispetto ai job degli ultimi 14 giorni; resta la deduplica per id.
- **Migrazione:** Pro unite per tipo, paese e modalità, attive e spente separatamente; elementi nell'ordine di creazione (prima quelli delle attive); oltre il massimale una ricerca in più; oltre 10 città → tutto il paese (OK del committente); restano attive le 5 che contengono più ricerche attive, a parità la più vecchia; nome vuoto. Free tutte spente.
- **Dettaglio sotto 6:** limite giornaliero dal `.env`, Pro 30 e Free 10, con un messaggio oltre il limite.
- **RunLog:** conteggi (ricevuti, doppioni, seniority, oltre il tetto, valutati) e token dello scoring.
- **Costo:** per ora i tetti restano quelli della scheda; verifiche su Haiku 5.5, descrizione accorciata e cache (sotto); `BEDROCK_SCORING_MODEL` non cambiato.

## Misure del costo dello scoring (2026-12-05)
- **Haiku 5.5 su Bedrock in Europa:** disponibile (`eu.anthropic.claude-haiku-5-5`, profilo di inferenza europeo; anche `global.`).
- **Confronto su 19 job reali** (stesso prompt, profili veri, nulla salvato): Haiku 4.5 in media 4.354 token in ingresso e 775 in uscita, circa 0,8 centesimi per job a listino Anthropic; Haiku 5.5 5.797 in ingresso (tokenizer diverso) e 797 in uscita, circa 0,1 centesimi a listino (circa un decimo; i prezzi Bedrock vanno verificati). Punteggi: Haiku 5.5 in media 0,8 più basso, 8 uguali, 13 su 19 entro ±1, uno oltre ±2 (una "candidatura spontanea" senza requisiti: 6 → 3, più corretto). Spiegazioni più brevi (30 parole contro 44) e più precise sul motivo del punteggio; modalità di lavoro "non indicata" più spesso (6 contro 2), cioè meno dedotta. Un ritentativo per schema con Haiku 4.5, nessuno con 5.5.
- **Descrizione a 6.000 caratteri:** il 16 % degli annunci recenti la supera; si taglia circa l'8 % del testo totale.
- **Cache del prompt:** con Haiku 4.5 non si attiva (prefisso di sistema e profilo di circa 3.000 token, sotto la soglia del modello); con Haiku 5.5 sì (circa 4.100 token letti dalla cache alla seconda chiamata). Il profilo è comunque nel blocco in cache: non costa nulla con 4.5 e aiuta se si passa a 5.5.
- **Stima per un Pro al massimo** (22 giorni, tetti della scheda, circa 60 % dei job sotto 6): fonte circa 10 $ al mese (5 chiamate × (0,02 + 100 × 0,0007)); scoring con Haiku 4.5 circa 21 $ al mese, con Haiku 5.5 circa 1–2 $. L'obiettivo di 10 € al mese si raggiunge solo con Haiku 5.5 o con tetti più bassi: decisione del committente.

## Decisione sul modello di scoring (2026-12-05)
Il committente sceglie **Haiku 5.5** per lo scoring: `BEDROCK_SCORING_MODEL=eu.anthropic.claude-haiku-5-5` (`.env.example`, specifica 02, `.env` del VPS al rilascio). I punteggi escono **in media 0,8 più bassi** rispetto a Haiku 4.5 (misura sopra): lo storico non viene rivalutato, quindi per un po' in lista convivono le due scale.

**Prezzo reale su Bedrock** (listino pubblico AWS, offerta `AmazonBedrockFoundationModels`, `eu-central-1`, profilo europeo "standard", letto il 2026-12-05), per milione di token:

| | Haiku 5.5 | Haiku 4.5 |
|---|---|---|
| ingresso | 0,11 $ | 1,10 $ |
| uscita | 0,55 $ | 5,50 $ |
| letti dalla cache | 0,011 $ | 0,11 $ |
| scritti in cache | 0,1375 $ | 1,375 $ |

Il profilo europeo costa il 10 % più del globale (0,10 / 0,50 $ per Haiku 5.5): in linea con la stima. Costo per job con Haiku 5.5 e la cache del profilo: circa 0,065 centesimi da 6 in su (uscita circa 800 token), circa 0,025 sotto 6 (uscita circa 150 token); per un Pro al massimo (3.300 job al mese) circa 1,2 $ al mese di scoring, più circa 10 $ di fonte.

## Implementazione
**Backend**
- `config/settings.py`: `SEARCH_LIMITS` per piano (salvate, attive, elementi, città, tutto il paese, tetti per tipo, job valutati al giorno, dettagli al giorno), `WISH_MAX_RESULTS`, `WISH_DAILY_SCORED`, `COLLECTION_WEEKEND_PAUSE` (spenta nei test); tutto dal `.env`.
- `SavedSearch`: `name`, `items` (al posto di `keywords`, property di compatibilità), `whole_country`; migrazioni `searches/0005` (campi e copia), `0006` (unione, job e filtri salvati ricollegati), `0007` (via `keywords`). `services.py` con conteggio per ricerca, nessuno spegnimento automatico, `check_search_fits_plan`, `limits_payload`; ricerca nascosta del desiderio unica con le keyword come elementi; il desiderio è in più alle attive. Admin con nome ed elementi.
- Fonte: una chiamata per ricerca (`build_payloads`), `locations`, tutto il paese senza raggio, tetto della ricerca, 24 ore (anche il lunedì, dopo la prova); costanti `ITEMS_STRATEGY`, `LOCATIONS_FIELD`, `country_wide_locations()` per adattarsi alla chiamata di prova; livello ed anni richiesti dell'offerta per lo screening.
- `apps/jobs/screening.py` e `collection.py`: doppioni, seniority, ordine, tetti; solo i job tenuti vengono creati. RunLog con i conteggi e i token (`call_claude_structured(usage=…)`).
- Scoring in due tempi: prompt con una riga di motivazione e liste vuote sotto 6, `Job.score_details_pending`, `POST /api/jobs/<id>/score-details/` con `DailyQuota.score_details_count` (429 oltre il limite, 502 se l'AI non risponde); descrizione accorciata; sistema e profilo in un blocco con `cache_control`.
- Weekend: manuale 409 con `code: "weekend"`, automatica saltata, `usage` con `weekend` e `last_done_at`.
- Novità: `User.news_dismissed_version` (default = versione in vigore, 0 per gli utenti esistenti con la migrazione `accounts/0013`), `news_version` in `/me`, `POST /api/accounts/news/dismiss/`, `apps/accounts/news.py`.
- 11 messaggi nuovi tradotti in inglese.

**Frontend**
- Barra a 4 voci; sezione Ricerche (`pages/searches/`) con riquadro del tetto, raccolta automatica e desiderio (Pro in cima; Free bloccati con l'invito), card, "n di 5 attive", avviso del massimale, pannello con nome, lista ordinata (`ItemsListField`), riquadro del tetto, Dove (Città / Tutto il paese), modalità. Impostazioni senza il gruppo Ricerca job; vecchi indirizzi reindirizzati.
- Lista: weekend con "Raccogli" disattivato, messaggio e ultima raccolta; pannello di raccolta disattivato nel weekend; testi "Dal lunedì al venerdì".
- Dettaglio: corrispondenze e gap preparati all'apertura dei job sotto 6 con l'indicatore.
- Pop-up delle novità (`NewsDialog`) con i testi in it/en.

## Punti da verificare in revisione — risposte
1. **Ordine e tetto alla fonte:** da verificare con la chiamata di prova; le alternative sono già nel codice (una chiamata per elemento con il tetto diviso, una per località, località diverse per il solo paese).
2. **Costo reale:** stima sopra; dopo il rilascio i token e i conteggi sono nel RunLog di ogni raccolta.
3. **Seniority:** regole prudenti, numero di scarti nel RunLog (`scartati_seniority`).
4. **Job oltre il tetto:** contati nel RunLog (`oltre_tetto`).
5. **Fuso e weekend:** vale il giorno locale nel momento in cui parte la raccolta; un'automatica dopo la mezzanotte del venerdì è di sabato e viene saltata.
6. **Unione nella migrazione:** nome vuoto, ordine come sopra; provata sulla copia dei dati di produzione.
7. **Dettaglio sotto 6:** limite giornaliero Pro 30 / Free 10.

## Verifica
- **Migrazione sulla copia del backup di produzione del 2026-12-05** (database usa e getta, poi cancellato): la prima versione falliva su PostgreSQL ("pending trigger events": modifica della tabella nella stessa transazione delle cancellazioni), quindi è stata divisa in tre migrazioni. Risultato: Pro da 65 a 24 ricerche (attive per utente da 0 a 5), Free 9 tutte spente, ricerche nascoste del desiderio da 4 a 2, nessun job collegato a una ricerca cancellata, il pop-up comparirà a tutti i 14 utenti; ritorno indietro alla `searches/0004` riuscito.
- Backend: **544 test OK** (`DJANGO_DEBUG=true`, `REGISTRATION_INVITE_CODE=` vuoto), 20 nuovi in `apps/searches/test_sprint87.py`; i test delle regole superate (città attive, gruppi della fonte, nessun tetto, spegnimento automatico sul Free, liste sotto 6) sono stati aggiornati. `makemigrations --check` senza differenze; catalogo inglese senza voci `fuzzy`.
- Frontend: build OK, `oxlint` 0 errori (9 warning, gli stessi), 707 chiavi presenti in it ed en.
- **E2e** sullo stack usa e getta (`COLLECTION_WEEKEND_PAUSE=false`, un worker, runner limitato). Suite completa (Chromium più `layout.spec.js` su iPhone 13 e iPhone SE): **97 su 99**; dopo le due correzioni sotto `job-list.spec.js` **30 su 30**. I due fallimenti erano veri:
  - "il filtro ricerca è multi-selezione" creava due ricerche per un utente Free, che dallo Sprint 87 ne ha una sola: il test ora usa un Pro;
  - "salvare, applicare e rimuovere un filtro preferito" falliva sempre: React Router passa alla funzione di `setSearchParams` i parametri dell'ultimo render, quindi con più clic ravvicinati nel pannello Filtri l'ultimo cancellava i precedenti (difetto presente da prima, ora visibile a ogni giro). Corretto in `JobListPage` ripartendo dagli ultimi parametri scritti finché il render non li raggiunge.
- **Memoria e produzione:** per la suite completa `web`, `worker` e `beat` di produzione sono stati fermati dalle 16:44:36 alle 17:09:34 UTC (circa 25 minuti, consenso del committente; nessun task Celery né raccolta in corso), poi riavviati da `docker-compose.prod.yml` con home e API a 200. Memoria usata al massimo 2,3 GB su 3,9.

## Chiamata di prova alla fonte (2026-12-05, sabato)
Fatta con un comando una tantum (`docker compose run --rm --no-deps`, chiave dal `.env` del VPS, nessun container attivo toccato, nessun codice dell'app), tre chiamate con `maxItems` 20:
- **A — tre elementi e due località** ("Product Manager", "Data Analyst", "Software Engineer" × Milano, Roma): 20 risultati, ma **l'ordine non è rispettato**. Il tetto si è riempito per lo più con l'ultimo elemento: Software Engineer 14 (12 a Milano), Data Analyst 4, Product Manager (il primo) solo 2. La fonte sembra lanciare le combinazioni in parallelo e fermarsi a chi arriva prima.
- **B — solo "Italy"**: funziona. 20 risultati in 11 città italiane, `searchString` "Product Manager - Italy".
- **C — finestra di 72 ore** (`publishedAt: r259200`): **rifiutata** (400). La fonte accetta solo `""`, `r86400` (24 ore), `r604800` (7 giorni), `r2592000` (30 giorni).
- La fonte restituisce anche `workType`, `sector` e `postedTime`; `experienceLevel` e `yearsOfExperience` ci sono, come previsto.

**Decisioni del committente dopo la prova (2026-12-05):**
- **Priorità: opzione A.** Una sola chiamata per ricerca e nessuna promessa sulla priorità: nel pannello ruoli e aziende diventano **chip semplici** come le città (niente numeri, frecce né "vengono cercati per primi"); il riquadro del tetto dice "Riceverai al massimo N job per raccolta da questa ricerca: scegliamo noi i più adatti a te.". I job più adatti li sceglie lo screening (A24). Le alternative (`ITEMS_STRATEGY = "per_item"`, circa 0,02 $ in più per elemento) restano nel codice, non in uso.
- **Lunedì: opzione A.** 24 ore anche il lunedì; tolta la frase sul recupero del weekend dal messaggio del weekend (app e server) e dal pop-up delle novità (che non la conteneva).
- Annotati SPEC-DELTA A22, A23, A26 e SCREENS (mockup `ricerca-ruolo-pro`, `ricerca-azienda-pro`, `ricerca-ruolo-free` implementati a chip).

## Verifica dopo le decisioni (2026-12-05)
- Backend **544 test OK**, `makemigrations --check` senza differenze; build e lint OK (0 errori), 706 chiavi presenti in it ed en.
- E2e completa (Chromium più `layout.spec.js` su iPhone 13 e iPhone SE): **99 su 99**, con `web`, `worker` e `beat` di produzione fermi dalle 17:52:19 UTC fino al deploy.

## Da fare prima del rilascio
- ~~Credito della fonte e nuova chiave in `.env` del VPS~~: fatto dal committente (senza riavvii).
- ~~Chiamata di prova (Parte 3)~~: fatta il 2026-12-05, vedi sopra.
- Rilascio secondo `DEPLOY.md` §4.12 (backup, migrazioni `accounts/0013`, `jobs/0025`, `searches/0005`–`0007`).

## Da provare dal telefono (dopo il rilascio)
- Barra a 4 voci e sezione Ricerche (Pro e Free); pannello della ricerca con ruoli/aziende a chip, "Tutto il paese", tetto; avviso alla sesta ricerca attiva.
- Pop-up delle novità al primo accesso, "Non mostrare più".
- Sabato o domenica: "Raccogli" disattivato con il messaggio.
- Dettaglio di un job sotto 6: "Stiamo preparando corrispondenze e gap…".

## Rilascio (2026-12-05, sabato)
Procedura di `DEPLOY.md` §4.12:
- `web`, `worker` e `beat` già fermi dalle 17:52:19 UTC per la suite e2e (99 su 99); backup del database con un comando una tantum (dump del giorno nel volume dei backup, 49 MB);
- nel `.env` del VPS `BEDROCK_SCORING_MODEL=eu.anthropic.claude-haiku-5-5` (cambiata solo quella riga; la chiave della fonte l'aveva già messa il committente);
- tag `pre-sprint87` delle immagini, fast-forward di `main` (c75db14), build di `web`, `worker`, `beat` e `frontend-build`, `up -d` alle 18:14:30 UTC. Sito non raggiungibile per circa 22 minuti.

Verifiche dopo il rilascio:
- home e API 200, nuovo frontend servito, tutti i container da `docker-compose.prod.yml`;
- migrazioni `accounts/0013`, `jobs/0025`, `searches/0005`, `0006`, `0007` applicate;
- ricerche migrate con gli **stessi conteggi della prova sulla copia**: Pro 24 ricerche (17 attive; attive per utente 0, 0, 1, 2, 2, 3, 4, 5), Free 9 (0 attive), 2 ricerche nascoste del desiderio, nessun job orfano; il pop-up delle novità comparirà a tutti i 14 utenti;
- `BEDROCK_SCORING_MODEL` = Haiku 5.5, pausa del weekend attiva: oggi e domani è weekend per tutti gli utenti (fusi Europe/Rome ed Europe/Madrid), nessuna raccolta dopo il deploy; i container usano la chiave della fonte del `.env` e la fonte la accetta (0,28 $ usati su 5 $ nel mese: il piano della fonte resta da 5 $ al mese).
