# 🤖 Guida Dettagliata al Funzionamento di PolyArb Bot

Questo documento fornisce una spiegazione tecnica e operativa approfondita su come il bot PolyArb identifica, esegue e gestisce le opportunità di arbitraggio.

---

## 🎯 1. Strategia di Arbitraggio

Il bot sfrutta le discrepanze di prezzo tra i token `YES` e `NO` dello stesso mercato su **Polymarket**.

### A. Logica Matematica (The Edge)
In un mercato ideale e bilanciato, la somma dei prezzi di `YES` e `NO` dovrebbe essere esattamente **1.0 USDC**. 
- Se `Prezzo YES + Prezzo NO < 1.0`, esiste un'opportunità di arbitraggio teorico.
- Il bot compra contemporaneamente entrambi i token (un "Bundle"). Alla risoluzione del mercato, uno dei due token varrà 1.0 e l'altro 0.0. Avendo pagato meno di 1.0 per la coppia, il profitto è garantito e risk-free (escludendo il rischio piattaforma).

### B. Calcolo dell'Edge Netto
Il bot non si limita a guardare il prezzo lordo, ma calcola il profitto reale sottraendo i costi operativi:
- **Commissioni (Fee Rate):** Di default `0.002` (0.2%).
- **Slippage Buffer:** Di default `0.003` (0.3%) per proteggersi da movimenti rapidi del book.
- **Formula:** `Edge Netto = 1.0 - (Prezzo YES + Prezzo NO) - Commissioni - Slippage`.

### C. Filtri e Risk Management
Prima di segnalare o eseguire un trade, l'opportunità passa attraverso diversi filtri:
- **Liquidità (Depth):** Verifica che ci sia abbastanza volume nel book per comprare la quantità desiderata (`trade_size_usdc`) al prezzo rilevato.
- **Blacklist:** Esclusione di mercati volatili, "broken" o con bassa affidabilità.
- **Stato del Mercato:** Controllo che il mercato non sia sospeso o troppo vicino alla risoluzione (dove la liquidità spesso sparisce).

---

## 🏗️ 2. Layer Architetturali

Il sistema è diviso in 4 layer principali per garantire scalabilità e resilienza:

### 1️⃣ Data & State Layer (Backend)
- **Database (SQLite/PostgreSQL):** Memorizza lo storico delle opportunità, gli ordini eseguiti e le impostazioni.
- **BotState (Singleton):** Mantiene in memoria lo stato "live" (PnL del giorno, numero di scansioni, stato di armamento). È la fonte di verità per le interfacce UI.

### 2️⃣ Scanner Layer (Core Engine)
- **Parallel Scanner:** Utilizza `asyncio` per interrogare simultaneamente oltre 100 mercati. Questo riduce il tempo di scansione da secondi a **< 500ms**.
- **Edge Calculator:** Analizza gli orderbook e genera segnali di trading solo quando l'Edge Netto è positivo.

### 3️⃣ Execution Engine (The Executor)
- **Order Manager:** Si interfaccia con le API L2 di Polymarket. Gestisce la firma crittografica delle transazioni e il piazzamento degli ordini.
- **Bundle Executor:** Gestisce la logica delle "Legs":
    1. Piazza l'ordine per il token YES (Leg 1).
    2. Attende il riempimento (Fill) entro un timeout configurabile (es. 3-5s).
    3. Se fillato, piazza immediatamente l'ordine per il token NO (Leg 2).
    4. Se la Leg 1 fallisce o va in timeout, cancella l'ordine per evitare esposizioni sbilanciate.

### 4️⃣ Interface Layer (User Control)
- **Telegram Bot:** Fornisce notifiche push immediate e controlli remoti (`/arm`, `/disarm`, `/status`, `/cancelall`).
- **Web Dashboard:** Pannello di controllo per configurare parametri, visualizzare grafici di performance e log in tempo reale.

---

## 🚀 3. Ciclo di Esecuzione (Workflow)

Il bot opera in un loop continuo gestito da uno scheduler:

1.  **Monitoraggio:** Lo scanner scarica i prezzi.
2.  **Rilevamento:** Viene identificata una combinazione `YES + NO < 0.99` (ad esempio).
3.  **Decisione:**
    - **Simulation Mode:** Il bot registra il trade nel DB senza impegnare fondi reali.
    - **Real Mode (Armed):** Il bot procede all'esecuzione automatica.
    - **Real Mode (Disarmed):** Il bot invia una notifica e aspetta l'approvazione manuale.
4.  **Esecuzione:** Il `BundleExecutor` esegue le due operazioni d'acquisto.
5.  **Logging:** Il trade viene salvato e il capitale bloccato viene aggiornato nello stato globale.

---

## 💰 4. Gestione del Profitto e Uscita

### Calcolo del Profitto (PnL)
Il profitto viene calcolato in tempo reale. Se compri un bundle a `0.98 USDC` (inclusi costi), il profitto atteso alla chiusura è di `0.02 USDC` per ogni dollaro investito.

### Logica di Uscita Anticipata (Early Exit)
Il bot monitora costantemente le posizioni aperte. Se il mercato si riequilibra prima della scadenza (es. i prezzi salgono e la somma YES+NO diventa `> 0.995`):
- Il bot può decidere di **vendere entrambi i token** immediatamente.
- Questo permette di liberare il capitale e incassare il profitto in anticipo, aumentando il numero di trade possibili nella giornata (velocità di rotazione del capitale).

---

## 🛡️ 5. Sicurezza e Protezione (Circuit Breaker)

Il bot include sistemi di sicurezza per proteggere il capitale:
- **Max Capital Locked:** Limita quanto capitale può essere impegnato contemporaneamente.
- **Daily Loss Limit:** Se il bot subisce una perdita superiore a una soglia impostata (es. a causa di slippage eccessivo), si disarma automaticamente.
- **Timeout Protection:** Se un ordine non viene fillato rapidamente, viene cancellato per evitare di restare con una posizione "zoppa" (solo YES o solo NO).
- **Telegram Admin:** Solo l'utente con l'ID chat autorizzato può impartire comandi al bot.

---

## 📊 6. Parametri Chiave (.env)

| Parametro | Descrizione | Default |
| :--- | :--- | :--- |
| `MIN_EDGE_NET` | Profitto minimo netto richiesto per entrare (es. 0.005 = 0.5%) | 0.003 |
| `TRADE_SIZE_USDC` | Capitale investito per ogni singolo arbitraggio | 50.0 |
| `LEG1_TIMEOUT_SECONDS` | Secondi di attesa per il fill della prima gamba | 3 |
| `SIMULATION_MODE` | Se `true`, non esegue trade reali | `true` |
| `EARLY_EXIT_ENABLED`| Abilita la vendita anticipata per profitto | `true` |

---
*Documentazione aggiornata al: 2026-05-04*
