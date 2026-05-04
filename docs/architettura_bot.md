# Architettura e Funzionamento di PolyArb Bot

Questo documento descrive dettagliatamente i layer architetturali, i flussi di esecuzione e le tempistiche dell'ecosistema PolyArb.

---

## 🏗️ 1. Layer Architetturali

Il sistema è suddiviso in componenti modulari e indipendenti che comunicano tramite un Database condiviso e lo stato globale.

### A. Core Engine (Il "Motore")
Il cuore del sistema, responsabile dell'analisi matematica e finanziaria.
- **Market Scanner:** Effettua richieste API parallele per scaricare i prezzi (Orderbook) di oltre 100 mercati di Polymarket simultaneamente.
- **Edge Calculator (Arbitraggio):** Cerca discrepanze di prezzo tra il token `YES` e `NO` dello stesso mercato (se `Prezzo YES + Prezzo NO < 1 USDC`, c'è un'opportunità di guadagno risk-free).
- **Risk & Filter Manager:** Filtra i mercati non idonei (bassa liquidità, mercati bloccati o troppo vicini alla scadenza).

### B. Execution Engine (Esecutore di Ordini)
Si occupa dell'esecuzione sicura dei trade sulla Layer 2 di Polygon (Polymarket CLOB).
- **Order Manager:** Firma criptograficamente le transazioni e gestisce le connessioni API con le credenziali L2. Possiede una modalità `Simulation` per testare senza rischio finanziario.
- **Bundle Executor:** Dato che Polymarket tratta i token `YES` e `NO` come entità separate, il Bundle Executor si assicura di comprare entrambe le 'gambe' (Legs) dell'arbitraggio. Se la Leg 1 (es. YES) entra nel mercato, aspetta che venga fillata prima di lanciare la Leg 2 (NO) per coprire la posizione.

### C. Telegram Bot (L'Interfaccia Mobile)
Un'applicazione asincrona basata su `python-telegram-bot` per il controllo completo in tempo reale.
- **Controllo di Stato:** Permette di armare (`/arm`), disarmare (`/disarm`) o fermare il bot.
- **Notifiche Push:** Avvisa l'utente non appena viene individuata un'opportunità di arbitraggio.
- **Delegazione Asincrona:** Utilizza thread paralleli (`asyncio.to_thread`) per eseguire fisicamente i trade e interagire con il DB, in modo da non bloccare la ricezione di altri comandi o notifiche push.

### D. Web Dashboard e Backend API
Il pannello di controllo per le impostazioni e la visualizzazione dello storico.
- Mantiene sincronizzato lo stato dell'app (attraverso `backend.core.bot_state`).
- Serve un'interfaccia frontend (via `backend/` e `frontend/`) dove l'utente può cambiare il capitale per trade (`trade_size_usdc`), i timeout (`leg1_timeout_seconds`), le API key e consultare le chart dei rendimenti.

---

## ⏱️ 2. Flusso Logico e Tempistiche di Esecuzione

Il sistema è ottimizzato per minimizzare la latenza (latency-sensitive).

### Step 1: Market Scanning & Rilevamento (Durata: < 500 ms)
- Il Core Engine scarica i prezzi di tutti i mercati monitorati. Grazie all'architettura **parallela/multithread**, il tempo per scansionare 100 mercati è ridotto da ~3 secondi (approccio sequenziale) a **meno di 500 millisecondi**.
- Non appena il `Prezzo Complessivo < 1.0 - (Commissioni/Slippage)`, l'opportunità viene taggata come `detected` e salvata nel DB.

### Step 2: Notifica / Decisione (Durata: Immediata)
- Il Telegram Bot riceve l'alert.
- Se la modalità è **Auto/Armed**, il bot salta il controllo utente e procede direttamente all'esecuzione.
- Se la modalità è **Semi-Auto/Disarmed**, il bot attende il clic sul bottone "Approve" (o "Arm & Execute").

### Step 3: Esecuzione Bundle (Durata: ~100 ms fino a N secondi)
Il Bundle Executor entra in gioco:
1. **Piazzamento Leg 1:** Invia un limit order per comprare il token YES. (Latenza API: **~50-100 ms**)
2. **Attesa Fill (Leg 1 Timeout):** Il sistema aspetta che un venditore "mangi" il nostro ordine limite.
   - *Se viene fillato istantaneamente:* passa al punto 3.
   - *Se non viene fillato:* aspetta un tempo massimo impostato dall'utente (`leg1_timeout_seconds`, es. 3 secondi). Se il tempo scade senza fill, l'ordine viene **cancellato** dal CLOB per evitare perdite, e la transazione fallisce (nessun fondo perso).
3. **Piazzamento Leg 2:** Immediatamente dopo la conferma di esecuzione della Leg 1, il bot spara il limit order per la Leg 2 (token NO), coprendo il 100% dell'esposizione.
4. **Scrittura a DB:** Salva l'Order e crea la "Position" bloccando logicamente il capitale tracciato dal bot.

---

## 🛡️ 3. Tolleranza agli Errori e Sicurezza

- **Cancel All Universale:** Se il mercato impazzisce o si preme `/cancelall` su Telegram, il bot interroga direttamente l'OrderManager per cancellare dal server Polymarket ogni singolo trade "pending", ripristinando il capitale su DB.
- **State Machine Resiliente:** Tutti i passaggi sono coperti dai "Context Manager" (`with SessionLocal() as db:`), per garantire che non vengano mai lasciate porte aperte verso il Database in caso di errori di connessione API esterne (es. Polymarket down).
- **Protezione Telegram:** C'è un controllo di autorizzazione stretto su `TELEGRAM_ADMIN_CHAT_ID`. Anche se qualcuno trovasse il bot, ogni comando e interazione verrebbero istantaneamente respinti se l'ID non corrisponde al proprietario.
