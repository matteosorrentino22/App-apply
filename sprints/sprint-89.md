# Sprint 89 — Observability delle chiamate AI su Langfuse

> **Periodo:** 2026-12-06 · **Branch:** `main` · **Stato:** **rilasciato in produzione il 2026-12-06**.

## Input
Il committente vuole fare monitoring e observability dell'uso dell'AI nell'app con Langfuse (cloud), dopo un'analisi dei costi Bedrock: costo per funzione, per utente, token, tentativi falliti.

Numero: `git log` e `ls sprints/` arrivano a 88.

## Decisioni prese col committente
- **Langfuse Cloud, regione UE** (`https://cloud.langfuse.com`), chiavi nel `.env` di produzione (mai nel repository).
- **Si inviano prompt e risposte completi**, compresi i dati del profilo e dei CV, non solo le metriche. Il committente ha scelto di non occuparsi per ora della gestione dei dati: **l'informativa non è stata aggiornata** (vedi "Cosa manca").

## Implementazione
- Dipendenza `langfuse>=5.3,<6.0` (SDK basato su OpenTelemetry) in `backend/requirements.txt`.
- `config/settings.py`: `LANGFUSE_ENABLED`, vero solo con `LANGFUSE_PUBLIC_KEY` e `LANGFUSE_SECRET_KEY` valorizzate e mai nei test. `LANGFUSE_BASE_URL` è letto dall'SDK.
- `apps/common/ai.py` (unico punto delle chiamate AI): `call_claude_structured` accetta `name` (funzione dell'app) e `user_id`. Ogni chiamata è una trace: una span con quel nome e l'id utente, e sotto una generation per tentativo (`<nome> · tentativo N`) con prompt di sistema e utente, risposta, modello, `max_tokens`/`effort`, token (input, output, letti e scritti in cache), costo e latenza. `WARNING` per un output fuori schema, `ERROR` per un errore di Bedrock o per l'esaurimento dei tentativi.
- Costo calcolato in `ai.py` dal listino Bedrock (`_BEDROCK_PRICES`, listino AWS del 2026-12-03, +10 % per i profili `eu.`/`us.`): Langfuse non conosce gli id dei modelli Bedrock.
- Client Langfuse creato alla prima chiamata, non all'import: i processi di gunicorn e Celery nascono da un fork e i thread di invio dell'SDK non lo superano.
- Nomi delle trace: `scoring`, `score_details`, `wish_keywords`, `cv_import`, `cv_generation`, `cover_letter`, `referral_message`, `cv_chat`, `cover_letter_chat`. `structure_with_claude` e `derive_wish_keywords` ricevono ora anche l'id utente.

## Verifica
- Backend: 556/556 test OK (nuovo `apps/common/test_sprint89.py`, 6 test). Al primo giro due test di scoring fallivano perché lo scoring legge `profile.user_id` e il profilo può mancare: si usa `job.user_id`.
- Produzione: `web`, `worker` e `beat` ricostruiti e riavviati, `auth_check()` vero. Una chiamata reale di `derive_wish_keywords`, con un testo di prova senza dati di utenti, è arrivata su Langfuse con la span `wish_keywords` e la generation `wish_keywords · tentativo 1`: 876 token in input, 53 in output, costo 0,000126 $, uguale al listino.
- Le trace dal worker (raccolte automatiche) non sono ancora state viste: si vedranno alla prima raccolta di lunedì.

## Cosa manca
- **Informativa privacy:** Langfuse è un nuovo fornitore che riceve dati personali (prompt con profili e CV). Va aggiunto all'informativa (`frontend/src/legal/`, `Docs/legal/`) con un aumento di versione in `apps/accounts/legal.py`, come prevedono le regole fisse in `CLAUDE.md`. Rimandato su decisione del committente.
- Le trace su Langfuse restano dopo la cancellazione di un account: non rientrano in export e cancellazione dei dati.
- `RunLog` delle raccolte: la riga dei token dello Sprint 87 resta; Langfuse la affianca, non la sostituisce.
