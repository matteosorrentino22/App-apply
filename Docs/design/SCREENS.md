# SCREENS — mockup → route → codice → cosa cambia

> **Stato (Sprint 80): tutte le schermate sono implementate** (sprint 72–79). Le tabelle §1–7 sono la mappa di partenza (file React dello **Sprint 71**); file attuali, differenze rimaste dai mockup e stati aggiunti sono in §8.
>
> Mappa schermata per schermata. Il nome nella prima colonna è il file in `mockups/html/<nome>.html` (immagine in `mockups/png/<nome>.png`). I file React sono quelli presenti in `frontend/src/` all'**Sprint 71**. "Nuovo" = da creare. Le voci **[decisione]** rimandano a `SPEC-DELTA.md`.

## 1. Jobs (route `/list`, oggi `JobListPage.jsx` + `HomePage.jsx`)
| Mockup | Cosa mostra | Codice | Cosa cambia |
|---|---|---|---|
| `jobs-lista` | Titolo, pulsante Raccogli, ricerca testo, riepilogo (nuovi oggi / settimana), pillole Raccolti · Importati · Preferiti · Archiviati, filtri attivi, card | `JobListPage.jsx`, `JobCard.jsx` | Card ridotta (badge, titolo, azienda·località + icona recruiter, **2 gap**, data, ♥), tutta cliccabile; niente bottoni Dettagli/Archivia/Genera CV; swipe = archivia |
| `jobs-stats` | Riepilogo espanso | `HomePage.jsx` (statistiche) | Le statistiche di Home entrano in Jobs come `StatsSummary` espandibile; stessa API |
| `jobs-card-desiderio`, `jobs-filtri-desiderio-modalita` (Sprint 84, implementato) | Card con etichetta Desiderio; pannello Filtri | `JobCard.jsx`, `JobFiltersSheet.jsx`, `utils/jobFilters.js` | Etichetta "Desiderio" con stellina tra le etichette della card; nei Filtri "Lavoro dei desideri" primo chip del gruppo Ricerca; nuovo gruppo **Modalità** (Remoto, Ibrido, In sede, Non indicata) |
| `jobs-filtri-contratto`, `jobs-filtri-contratto-attivi` (Sprint 82, implementato) | Pannello Filtri con i due nuovi gruppi, senza e con selezione | `JobFiltersSheet.jsx`, `utils/jobFilters.js` | Nuovi gruppi **Contratto** (pillole a selezione multipla: Full-time, Part-time, Temporaneo) e **Stipendio** (segmenti Tutti / Con stipendio / Senza stipendio, come Recruiter) |
| `jobs-filtri` | Pannello filtri (stato, punteggio, ricerca, ordinamento, ecc.) + salva filtro | `JobListPage.jsx`, `MultiSelectFilter.jsx` | `Sheet` dal basso; filtri **in URL** (Sprint 68) restano; badge con numero filtri attivi |
| `save-filter` | Salva filtri attuali | `JobListPage.jsx` | `Modal` con nome; filtri salvati come pillole |
| `toast-archived` | Job archiviato · Annulla | `ToastProvider.jsx`, `SwipeToArchive.jsx` | Toast con azione |
| `jobs-importati` | Scheda Importati | `JobListPage.jsx` | Stessa card; pulsante "Aggiungi" |
| `jobs-vuoto` | Nessun job | `JobListPage.jsx` | `EmptyState` con CTA "Raccogli" (e invito Pro) |
| `add-manual` / `add-manual-cost` / `add-manual-blocked` | Aggiungi job da link o a mano; a credito; bloccato (saldo insufficiente) | `JobListPage.jsx` (dialog) | `Sheet`; 3 stati di costo (Sprint 69–70) |
| `jobs-avvisi` | Banner "Profilo incompleto" e "Nuova versione disponibile" | `ProfileCompletionBanner.jsx`, `AppUpdateBanner.jsx` | Restyling `Banner`; priorità: versione, poi profilo |
| `confirm-cost` | Conferma costo oltre il massimale | `ActionCost.jsx` + `window.confirm` in `JobListPage`/`JobDetailPage`/editor | **`CostConfirmDialog`** al posto di `window.confirm` |
| `collect-pro` / `collect-free` / `collect-running` | Raccolta: Pro con orario automatico, Free solo manuale (1/giorno) con opzione bloccata, attesa sincrona | oggi `HomePage.jsx` ("Raccogli ora") | `Sheet` da Jobs. **[decisione]** raccolta automatica Pro (backend) |

## 2. Dettaglio job (route `/jobs/:id`, `JobDetailPage.jsx`)
| Mockup | Cosa mostra | Cosa cambia |
|---|---|---|
| `detail-desiderio-modalita` (Sprint 84, implementato) | Chip della modalità accanto ad azienda · località; etichetta "Lavoro dei desideri" prima delle altre etichette | Senza modalità nota il chip non compare ("Non indicata" solo nei filtri) |
| `detail-stipendio-contratto`, `detail-solo-contratto` (Sprint 82, implementato) | Riga di chip sotto "azienda · località": stipendio (evidenziato, icona banconote) e tipo di contratto (neutro, icona valigetta), stesse dimensioni dei chip dei candidati; con un solo dato, solo quello; senza dati la riga non c'è | Cosa cambia: la card di lista **non** cambia |
| `detail-nuovo` | Stato, titolo, punteggio, azienda·località, recruiter, "Perché questo punteggio" (troncato, Leggi tutto), contatori "7 corrispondenze" / "1 gap" espandibili, descrizione annuncio a fisarmonica, barra con **Genera CV ▾** | Un solo punto di generazione; il chip stato è solo indicativo |
| `detail-menu` | Menu del ▾: Genera cover letter, Genera messaggio | `SplitButton` + `Menu` |
| `detail-gap` | "Colma i gap" prima di generare il CV (facoltativo) | `Sheet`; il testo libero ha `max_length` lato server (CLAUDE.md) |
| `detail-cover-letter`, `detail-message` | Genera cover letter / messaggio di networking | `Sheet` con parametri; avviso AI; "Incluso nel piano: ne restano X su Y oggi" |
| `generazione-in-corso` | Attesa sincrona (minuti) | Spinner + testo, pulsante disattivato |
| `detail-cv-generato` | Sezione Documenti (CV, cover letter, messaggio), barra "Segna candidatura fatta" | `DocumentRow` |
| `detail-docs-pages` | Avvisi multipagina e link firmati (Sprint 66–70) | Avviso `Banner` sotto la riga del CV |
| `detail-applied`, `undo-application` | Candidatura fatta; annulla con conferma | `Modal` di conferma; l'azione "Annulla candidatura" (Sprint 69–70) sta nel menu ⋯ |

## 3. Editor (routes `/jobs/:id/cv-editor`, `/jobs/:id/cover-letter-editor`)
| Mockup | Codice | Cosa cambia |
|---|---|---|
| `cv-editor`, `cv-preview` | `CvDraftEditorPage.jsx` | Sezioni a fisarmonica (Sommario, Qualifica, Aree, Esperienze…) + segmento Modifica/Anteprima; barra "Genera PDF finale" |
| `cv-assistant`, `cv-assistant-warn`, `cv-assistant-credit` | `CvDraftChatPanel.jsx`, `AiNotice.jsx`, `ActionCost.jsx` | Su mobile `Sheet` dal basso; bolle proposta con Rifiuta/Accetta; costo per messaggio e saldo in calce; credito insufficiente disattiva il campo |
| `cv-outdated` | `CvDraftEditorPage.jsx` | `Modal` "bozza superata" (Sprint 69–70) |
| `cover-editor` | `CoverLetterDraftEditorPage.jsx`, `CoverLetterChatPanel.jsx` | Stesso schema del CV, un solo campo di testo |
| `profile-exp` (anche nel profilo) | `ExperienceGroupEditor.jsx`, `RichBulletInput.jsx` | Limiti punti elenco (15 × 400) e avvisi in linea |
| `profile-act-chip`, `profile-act-modifica`, `profile-act-errore`, `profile-act-vuoto`, `profile-act-limite`, `desk-profile-act` (Sprint 82, implementato) | `ExperienceGroupEditor.jsx`, `ChipInput.jsx` | Le **attività** di un ruolo come chip a angoli ridotti (raggio 10 px): tocco sul testo = modifica nel riquadro con contatore e Annulla / Fatto; ✕ da 44 px per eliminare; testo lungo troncato a 3 righe. Le tecnologie restano come sono (pillole attuali) |

## 4. Profilo, impostazioni, ricerche (routes `/profile`, `/settings`)
| Mockup | Codice | Cosa cambia |
|---|---|---|
| `profilo`, `profile-exp` | `ProfilePage.jsx` | Sezioni a fisarmonica, barra "Salva modifiche"; banner profilo incompleto; rimozione foto |
| `impostazioni` | `AccountPage.jsx` (677 righe, da spezzare) | Elenco a gruppi: Ricerche, Notifiche, Account (email, fuso, limiti, privacy), Lingua, Esci |
| `ricerca-nuova-citta-pro`, `ricerca-nuova-citta-free`, `ricerche-citta` (Sprint 84, implementato) | `pages/settings/*` (Ricerche salvate) | Paese (elenco) poi città come chip (Free 1, Pro 5, raggio ~40 km); conteggio "Città attive n di 50"; modalità a segmenti (Qualsiasi / Remoto / Ibrido / In sede) solo Pro, bloccata con badge PRO per i Free; nella scheda della ricerca le città e la modalità |
| `desiderio-pro`, `desiderio-free`, `impostazioni-voci-nuove` (Sprint 84, implementato) | `pages/settings/*` (nuova sottopagina Lavoro dei desideri) | Descrizione (max 1000), paese, fino a 5 città, interruttore Attivo; **nessuna keyword mostrata**; Free bloccato con "Scopri Pro" (porta a `/settings/limits`). In Impostazioni: voce "Lavoro dei desideri" in Ricerca job, gruppo **Aspetto** con "Dimensione del testo" |
| `settings-dimensione-testo`, `jobs-lista-testo-grande` (Sprint 84, implementato) | `pages/settings/*` (nuova sottopagina), `index.css` | Come il telefono / Normale / Grande con anteprima; con Grande tutta l'app è più grande e si ridispone |
| `ricerche`, `ricerca-nuova`, `delete-search`, `search-deactivated` | `AccountPage.jsx` (ricerche) | Sottopagina Ricerche; `Sheet` nuova ricerca; `Modal` elimina; avviso all'attivazione |
| `settings-limiti` | `UsageLimitsCard.jsx` | Sottopagina "I tuoi limiti di oggi" |
| `settings-email`, `settings-email-sent`, `confirm-email` | `EmailChangeForm.jsx`, `ConfirmEmailChangePage.jsx` | Sottopagina + schermata di esito |
| `settings-fuso` | `TimezoneSelect.jsx` | Sottopagina |
| `settings-privacy`, `settings-password`, `settings-delete` | `AccountDataActions.jsx` | Export ZIP, notifiche, cambio password, eliminazione account con `Modal` |
| `notifications-ios` | `AccountPage.jsx` (push) | Istruzioni per iPhone/iPad (Home → notifiche) |
| *(logout)* | `App.jsx` `Topbar` | **[decisione]** Logout in Impostazioni (finestra di conferma), non più nella barra |

### Sprint 87 e Sprint 88 (implementati)

I mockup sono stati aggiornati il 2026-12-05 all'as-is dello Sprint 87 (ruoli e aziende a chip, testo del tetto) e alle modifiche dello Sprint 88.

| Mockup | Cosa mostra | Cosa cambia |
|---|---|---|
| `ricerche-sezione-pro`, `ricerche-sezione-free`, `ricerche-limite-5` | Sezione Ricerche (4ª voce della barra) | Raccolta automatica (Pro) e Lavoro dei desideri in cima; ricerche con elementi, località, tetto e interruttore; "n di 5 attive"; Free con invito al Pro ("Più job a ogni raccolta") e voci bloccate; avviso al superamento delle 5 attive. **Sprint 88:** tolto il riquadro "Ogni giorno valutiamo al massimo N job" |
| `ricerca-ruolo-pro`, `ricerca-azienda-pro`, `ricerca-ruolo-free` | Pannello della ricerca | Nome facoltativo; ruoli o aziende **a chip** come le città (contatore n / max); riquadro "Riceverai al massimo N job per raccolta da questa ricerca: scegliamo noi i più adatti a te."; Dove: Città o Tutto il paese (Pro); modalità (Pro) |
| `jobs-weekend` | Jobs nel weekend (**solo sabato e domenica**) | **Sprint 88:** un solo riquadro compatto, senza titolo né riga "ultima raccolta": "Nel weekend non vengono raccolti job, lavora su quelli raccolti nell'ultima settimana. Consiglio: raccogli la sera, quando gli annunci del giorno sono già online." "Raccogli" disattivato |
| `jobs-prima-raccolta` (**Sprint 88**) | Jobs subito dopo la registrazione completata nel weekend | Riquadro con indicatore di attesa: "Stiamo raccogliendo i tuoi primi job, tra gli annunci degli ultimi 7 giorni. Ci vuole qualche minuto." e lista vuota "I job compariranno qui appena pronti." |
| `novita-popup` | Pop-up delle novità | Punti brevi, "Da fare", pulsante verso la sezione, "Non mostrare più". **Sprint 88:** terzo punto senza numeri: "Ti mostriamo i job più adatti a te, già ordinati." |
| `detail-sotto-6` | Dettaglio con punteggio sotto 6 | Una riga di spiegazione; corrispondenze e gap preparati all'apertura con indicatore di attesa |

### Sprint 90–91 — Candidature (Sprint 90 **implementato** il 2026-12-07; Sprint 91 **implementato** il 2026-12-07, da rilasciare)

Codice dello Sprint 90: `pages/applications/` (`ApplicationsPage`, `ApplicationPage`, `AnswersPage`), `components/ExecutiveUpsellSheet.jsx`, swipe a destra in `SwipeToArchive.jsx`/`JobCard.jsx`, "Candidati" in `JobDetailPage.jsx`, barra in `AppShell.jsx`. Differenze rispetto ai mockup: niente "Sito azienda" in `detail-candidati` (la fonte dà solo il link LinkedIn, Parte 5 tolta); nella lista niente filtro "In corso" (arriva con gli stati dell'agente, Sprint 91); il passo 4 di `candidatura-azioni` è "Invio" a mano invece di "Compilazione automatica".

Codice dello Sprint 91: `pages/applications/AgentViews.jsx` (`AgentProgress`, `QuestionsView`, `ReadyView`), stati in `applicationStatus.js`, rami per stato in `ApplicationPage.jsx`, filtro "In corso" e numero staccato in `ApplicationsPage.jsx`, "Segna candidatura fatta" nel menu ⋯ di `JobDetailPage.jsx`. Differenze rispetto ai mockup: in `candidatura-in-compilazione` la pagina del modulo è "pagina N" senza il totale (il numero di pagine si conosce solo alla fine) e la frase "Se il server è occupato…" compare solo mentre è In coda; in `candidatura-servono-risposte` sotto ogni domanda c'è "Obbligatoria nel modulo" senza "non è nel tuo profilo"; con l'agente le azioni sono tre (risposte standard, CV, Compilazione automatica) e la cover letter si chiede solo se il modulo la vuole; "Da fare a mano" con il CV e l'invio a mano restano quelli dello Sprint 90, con il motivo.

| Mockup | Cosa mostra | Sprint |
|---|---|---|
| `candidature-jobs-swipe` | Swipe a destra su un job = Candidati, avviso "Aggiunta alle candidature · N azioni da fare" con Annulla; barra a 5 voci | 90 |
| `candidature-swipe-upsell` | Invito a Executive quando Free o Pro fanno lo swipe a destra | 90 |
| `detail-candidati` | Dettaglio con pulsante **Candidati** accanto a "Genera CV" (che diventa secondario) e "Sito azienda" al posto di "Annuncio" (**"Sito azienda" non fatto**: la fonte non dà il link). Con il CV solo "Candidati"; "Segna candidatura fatta" nel menu ⋯ (Sprint 91) | 90–91 |
| `candidature-lista` | Sezione Candidature: Risposte standard in cima, filtri (numero staccato dall'etichetta dallo Sprint 91), card piccole con stato e "N azioni" | 90 (stati automatici e filtro In corso: 91) |
| `candidatura-azioni`, `candidatura-cv-in-generazione` | Azioni numerate con avanzamento; CV "Generalo tu" / "Lo genero e lo modifico"; generazione in background | 90 |
| `candidatura-in-compilazione`, `candidature-notifiche`, `candidatura-servono-risposte`, `candidatura-pronta` | Compilazione automatica, notifiche, risposte mancanti, conferma prima dell'invio con riepilogo e fonti | 91 |
| `candidatura-inviata` | Dopo l'invio: stato Inviata / Colloquio / Offerta / Rifiutata e documenti usati | 90 |
| `candidatura-a-mano-pacchetto`, `candidatura-a-mano-conferma` | Riserva "Da fare a mano": pacchetto pronto e "Hai inviato la candidatura?" (nello Sprint 90 è il flusso di tutte le candidature) | 90 |
| `risposte-standard` | Questionario delle risposte standard con dati sensibili solo su consenso | 90 |
| `candidature-bloccata` | Sezione bloccata per Free e Pro con invito a Executive | 90 |

### Sprint 92 — Link al modulo dell'azienda (**implementato** nello Sprint 92)

| Mockup | Cosa mostra | Sprint |
|---|---|---|
| `candidatura-link-swipe` | Avviso dello swipe "Aggiunta alle candidature · cerchiamo il modulo dell'azienda" | 92 |
| `candidature-lista-automatica` | Lista con bollino **⚡ Automatica**, stato "Serve il link" e motivo del "Da fare a mano" (anche "Easy Apply di LinkedIn") | 92 |
| `candidatura-cerco-modulo`, `candidatura-modulo-trovato` | Nuovo primo passo "Modulo sul sito dell'azienda": in ricerca, poi trovato con sistema e sito | 92 |
| `candidatura-serve-link`, `candidatura-serve-link-errore`, `candidatura-controllo-link` | Modulo non trovato: guida, link incollato dall'utente, errore per i link di LinkedIn, controllo del link | 92 |
| `candidatura-a-mano-link-diretto`, `candidatura-a-mano-pacchetto-azienda`, `candidatura-a-mano-motivi` | "Da fare a mano" con motivo e "Apri il modulo sul sito dell'azienda"; testi dei motivi | 92 |
| `candidature-notifiche-link` | Notifiche "Serve il link" e "Da fare a mano" | 92 |

**Differenze dell'implementazione dai mockup** (Sprint 92):
- i passi della candidatura restano nella **card unica** con l'elenco numerato dello Sprint 91 (non card separate per passo); il passo "Modulo sul sito dell'azienda" / "Modulo trovato" / "Link del modulo" è il primo, con lo spinner durante la ricerca e il controllo;
- nel **Da fare a mano** con link diretto (`candidatura-a-mano-link-diretto`) restano le azioni dell'invio a mano dello Sprint 90 (risposte standard, CV, cover letter, invio: "N di 4") invece dei tre passi del mockup (CV, "Invia dal sito dell'azienda", "Segna come inviata"); il pulsante **"Apri il modulo"** sta nel passo d'invio accanto a "Prepara l'invio", e "Segna come inviata" è il "Hai inviato la candidatura?" già esistente al ritorno nell'app;
- con il motivo "Sito non raggiungibile" il pulsante apre la pagina del sito che ha bloccato l'assistente (etichetta "Apri il modulo sul sito dell'azienda"), non distingue "sito carriere" e "annuncio su LinkedIn" come in `candidatura-a-mano-motivi`; senza link apre l'annuncio su LinkedIn;
- il bollino **Automatica** è uno span con i colori della scheda (`#2b2317` / `#f3e1b8`) e l'icona Zap di lucide, non un nuovo componente del design system;
- in **Serve il link** l'errore dei link di LinkedIn si mostra subito nell'app (controllo anche lato server); per un link non valido c'è un secondo messaggio ("copia l'indirizzo completo… https://…") non disegnato nel mockup;
- nella card della lista, con un nome d'azienda lungo, il motivo ("Easy Apply di LinkedIn", "modulo non trovato", …) va su una riga a sé invece di essere tagliato insieme all'azienda (nel mockup le aziende sono corte e tutto sta su una riga);
- le notifiche (`candidature-notifiche-link`) hanno i testi del mockup; per i motivi senza testo breve resta la notifica generica "da fare a mano" dello Sprint 91.

### Sprint 93 — Correzioni delle candidature (**implementato** nello Sprint 93)

| Mockup | Cosa mostra | Sprint |
|---|---|---|
| `candidature-aggiorna`, `candidature-aggiorna-in-corso` | Pulsante **Aggiorna** accanto al titolo (rotellina mentre aggiorna) e riga "Aggiornata alle HH:MM · si aggiorna da sola mentre cerchiamo i moduli" | 93 |
| `candidatura-serve-link-sito` | "Serve il link" con il riquadro **Sito dell'azienda** ("Apri il sito dell'azienda", "oppure apri l'annuncio su LinkedIn") e campo per il link dell'annuncio o del modulo | 93 |

**Differenze dell'implementazione dai mockup** (Sprint 93):
- **Aggiorna** è il `Button` secondario del design system (44 px, bordo, icona `RefreshCw` di lucide); la rotellina è lo `Spinner` dell'app al posto dell'icona, non il cerchio del mockup. Il pulsante c'è anche durante il primo caricamento (disattivato) e con l'errore di rete (la lista già caricata resta visibile sotto l'avviso); nella pagina bloccata di Free e Pro non c'è;
- la riga "Aggiornata alle HH:MM" usa l'ora del dispositivo nel formato della lingua (24 ore anche in inglese); la nota " · si aggiorna da sola mentre cerchiamo i moduli" compare con una ricerca o un controllo del link, In coda, In compilazione o Invio in corso; il CV "Generalo tu" in background fa ricaricare la lista ma non mostra la nota;
- in **Serve il link** senza sito carriere noto restano i tre passi "Come trovarlo" dello Sprint 92, con i testi nuovi in alto e sul campo ("Link dell'annuncio o del modulo" e la riga "Va bene sia la pagina dell'annuncio…"); l'icona del riquadro **Sito dell'azienda** è `Building2` di lucide; "oppure apri l'annuncio su LinkedIn" è un pulsante di testo piccolo, visibile solo se c'è il link dell'annuncio;
- **senza mockup:** "Da fare a mano" con il link all'annuncio (sito che blocca dopo averlo trovato) usa la schermata dello Sprint 92 con il testo "Abbiamo trovato l'annuncio: aprilo e copia da qui quello che ti chiede" e il pulsante "Apri l'annuncio sul sito dell'azienda"; stesso schema per i motivi nuovi "annuncio non leggibile" e "certificato del sito non verificabile" e per Workday con account ("Abbiamo trovato l'annuncio: aprilo e tocca Candidati").

### Sprint 94 — Doppio invio dopo un invio non confermato (**implementato** nello Sprint 94, senza mockup)

- **senza mockup:** nella candidatura Da fare a mano con motivo "invio non confermato" (`submit_unverified`) un `Banner` `note` (`data-testid="application-confirm-email"`) sostituisce il riquadro del motivo, le azioni dell'invio a mano e "Rimuovi": titolo in grassetto **"È arrivata l'email di conferma?"**, il testo "Abbiamo premuto Invia, ma il sito non ha mostrato una conferma. Controlla la tua email (anche lo spam): finché non rispondi, questa candidatura non viene compilata né inviata di nuovo.", i pulsanti **"Sì, è arrivata"** (primario) e **"No, non è arrivata"** (secondario) e il link "Vedi la pagina dopo l'invio" allo screenshot. Dopo "No" la candidatura è Non riuscita con il testo "l'email di conferma non è arrivata. Puoi riprovare…" e i pulsanti di sempre (Riprova, La faccio a mano); toast "Ok: puoi riprovare o farla a mano.";
- nella lista il suggerimento della card è "è arrivata l'email di conferma?" e lo swipe "Rimuovi" non toglie la card ma mostra il toast "Prima dicci se è arrivata l'email di conferma.".

## 5. Accesso, onboarding, legale
| Mockup | Codice | Cosa cambia |
|---|---|---|
| `login`, `login-err`, `login-not-verified` | `LoginPage.jsx` | Logo + wordmark; **nessun pulsante Google** (non configurato in produzione, **[decisione]**); "Password dimenticata?"; stato email non verificata con "Reinvia" |
| `register`, `register-err`, `register-email` | `RegisterPage.jsx`, `LegalConsents.jsx` | Codice invito, 3 consensi (privacy, termini, età ≥ 16); errori di campo; schermata "Controlla la tua email" |
| `verify-ok`, `verify-expired` | `VerifyEmailPage.jsx` | Esito + "Reinvia link" |
| `forgot`, `forgot-sent`, `reset`, `reset-invalid`, `reset-done` | `ForgotPasswordPage.jsx`, `ResetPasswordPage.jsx` | Restyling dei passi |
| `onboarding1`, `onboarding2`, `onboarding2-err`, `onboarding3` | `onboarding/OnboardingPage.jsx` | Stepper; fuso orario nel passo 1; errore di import CV con riprova |
| `legal-gate` | `LegalAcceptancePage.jsx` | Accettazione informativa e termini al primo accesso/cambio versione |
| `legal-privacy`, `legal-terms` | `LegalPage.jsx` | Sezioni a fisarmonica (12 + 11 titoli reali) |

## 6. Desktop (≥ 1024 px)
| Mockup | Cosa mostra |
|---|---|
| `desk-jobs` | Barra in alto (logo, Jobs · Profilo · Impostazioni, lingua), colonna 640 px |
| `desk-detail` | Stessa colonna; barra azione larga quanto la colonna |
| `desk-editor` | Editor a sinistra + chat AI fissa a destra (400 px), barra "Genera PDF finale" |

## 7. Logo
`logo1…5`, `logo-confronto`: proposte; **scelta la 1**. Asset in `../logo/`.

## 8. Stato di implementazione e differenze rimaste (as-is Sprint 80)
| Area | Sprint | File attuali | Differenze rimaste dai mockup (e perché) |
|---|---|---|---|
| Fondamenta | 72 | `index.css`, `components/ui/*`, `public/` (icone) | Tema scuro solo adattato (B8); scala storica dei raggi tenuta accanto a quella per ruolo |
| Navigazione | 73 | `AppShell.jsx`, `LogoutButton.jsx` | Finestra "Esci" senza mockup (modello di `delete-search`); barra di navigazione anche nell'onboarding |
| Jobs | 74, 77 | `JobListPage.jsx`, `JobCard.jsx`, `StatsSummary.jsx`, `JobFiltersSheet.jsx`, `CollectJobsSheet.jsx`, `ManualJobSheet.jsx` | Statistiche: "di cui manuali" oggi/settimana/totale; inserimento manuale anche per i Free (regola reale); `collect-pro` mostra due limiti, vale la **quota unica** di una raccolta al giorno; segnaposto della ricerca accorciato (Sprint 80: "Titolo, azienda o luogo") |
| Dettaglio | 75 | `JobDetailPage.jsx`, `components/job-detail/*` | Chip di stato senza ▾ (indicativo, B7); "Colma i gap" si apre a ogni "Genera CV"; contatori impilati a 360–390 px; messaggi generati elencati sotto la riga "Messaggio"; nessun testo "nessun link di candidatura" |
| Editor | 76 | `CvDraftEditorPage.jsx`, `CoverLetterDraftEditorPage.jsx`, `components/editor/*`, `DraftChatPanel.jsx`, `lib/useDraftChat.js` | Nelle proposte da decidere resta il "prima" barrato; "bozza superata" sopra una pagina vuota; nessuna conferma di costo (non c'era) |
| Profilo, impostazioni | 78 | `ProfilePage.jsx`, `pages/settings/*`, `components/settings/*`, `UsageLimitsCard.jsx` | Nome e cognome in "Dati di contatto"; notifiche su due livelli (preferenza e dispositivo); elenco completo dei fusi; `settings-limiti` con "Raccolta giornaliera 0/1"; nessun acquisto di piano |
| Accesso, onboarding, legale | 79 | `components/auth/AuthPage.jsx`, pagine di accesso, `onboarding/OnboardingPage.jsx`, `LegalPage.jsx`, `LegalAcceptancePage.jsx`, `legal/shared.jsx` | Pulsante Google solo se configurato (oggi mai); form del profilo sempre visibile nel passo 2; prima sezione legale aperta; termini alla versione 1.0 (testo non cambiato) |
| Desktop | 73–76 | come sopra | Nessun layout tablet (768–1023 px usa quello mobile) |

**Stati senza mockup aggiunti nello Sprint 80** (soluzioni minime, nessuna API nuova):
- **Errore di rete all'avvio** (`ProtectedRoute`): con una sessione salvata ma il server irraggiungibile, "Nessuna connessione" con "Riprova" invece del rimando al login; in tutte le pagine un errore di rete ha il testo "Connessione non riuscita: controlla la rete e riprova." al posto del messaggio generico (`api/client.js`, `ApiError` con status 0).
- **Pagine legali senza risposta da `/api/legal/`**: "Impossibile caricare la pagina" con "Riprova" (prima restavano in caricamento).
- **Pagina non trovata** (`NotFoundPage.jsx`, route `*`): prima un indirizzo sconosciuto mostrava una pagina vuota.
- **Notifiche disattivate** (B10): nel pannello di raccolta, per un Pro con l'automatica attiva e le notifiche spente, un avviso con il link a Impostazioni.

## Punti da verificare in revisione
1. I nomi dei file React sono quelli dell'Sprint 71: se nel frattempo ne cambiano, aggiornare la mappa.
2. `AccountPage.jsx` contiene oggi ricerche, notifiche, account e dati: va spezzato in sottopagine; verificare che i test e2e (`account.spec.js`) continuino a coprire gli stessi flussi.
3. Il mockup `notifications-ios` e `collect-*` dipendono dalle decisioni su notifiche e raccolta automatica (`SPEC-DELTA.md`).
