# Architettura del Bot PolyArb

Questo documento descrive l'architettura tecnica e i vari livelli (layer) del bot PolyArb, progettato per l'arbitraggio intramarket su Polymarket.

---

## 🏗️ Panoramica del Sistema

Il bot è strutturato seguendo un'architettura a livelli modulari, dove ogni componente ha una responsabilità specifica. Il centro nevralgico è il **Backend**, che funge da "hub" per lo stato globale, la persistenza dei dati e la comunicazione tra i vari moduli.

```mermaid
graph TD
    subgraph "Interfaccia Utente"
        UI[Dashboard Web - Frontend]
        TG[Telegram Bot]
    end

    subgraph "Core System (Backend)"
        API[FastAPI Server]
        State[BotState - Singleton]
        DB[(SQLite / SQLAlchemy)]
    end

    subgraph "Trading Engine (Bot)"
        SCH[Scheduler]
        SCN[Scanner / Calculator]
        EXE[Execution Engine]
        RSK[Risk Manager]
    end

    %% Relazioni
    UI <--> API
    TG <--> API
    API <--> State
    API <--> DB
    SCH --> SCN
    SCN --> EXE
    EXE --> RSK
    EXE <--> API
    RSK --> API
```

---

## 📂 I 4 Livelli (Layers) dell'Architettura

### 1. Livello Dati e Stato (Persistence & State Layer)
Questo è il "cuore" del sistema che mantiene la memoria del bot.
*   **Database (SQLite)**: Utilizza SQLAlchemy per gestire la persistenza di:
    *   **Opportunità**: Scoperte durante lo scanning.
    *   **Ordini e Posizioni**: Tracciamento delle operazioni a mercato.
    *   **Settings**: Parametri operativi (soglie, limiti) salvati su DB per essere persistenti ai riavvii.
    *   **Logs**: Registrazione di ogni evento critico per debug e monitoraggio.
*   **Global State (Singleton)**: Una classe `BotState` condivisa in memoria che contiene i contatori "live" (PnL giornaliero, ordini aperti, stato di armamento) per una risposta immediata alle API.

### 2. Livello di Monitoraggio (Scanner Layer)
Questo livello è il "cervello" analitico che osserva il mercato.
*   **Market Fetcher**: Interroga le API di Polymarket per identificare mercati attivi.
*   **Orderbook Reader**: Legge in tempo reale i libri d'ordine (YES/NO) per calcolare i prezzi.
*   **Edge Calculator**: La logica matematica che calcola se la somma YES+NO è inferiore a 1.0 (arbitraggio teorico), sottraendo commissioni e slippage per determinare l'**Edge Netto**.

### 3. Livello Operativo (Execution & Risk Layer)
Il "braccio" che esegue le operazioni e i "freni" di sicurezza.
*   **Execution Engine**: Gestisce il ciclo di vita di un trade:
    1.  Inserimento ordine Leg 1 (YES).
    2.  Verifica del fill.
    3.  Inserimento ordine Leg 2 (NO).
    4.  Gestione dei fill parziali e degli errori.
*   **Risk Manager & Circuit Breaker**: Controlla ogni secondo se i limiti sono rispettati (es. perdita massima giornaliera, capitale totale bloccato). Se un limite viene superato, il bot viene "disarmato" automaticamente per prevenire perdite.

### 4. Livello Interfaccia (UI & Notification Layer)
Come l'utente interagisce con il bot.
*   **Web Dashboard**: Un'interfaccia HTML5/JS moderna che visualizza le opportunità in tempo reale, i grafici di performance e permette di modificare i parametri.
*   **Telegram Bot**: Un canale di controllo remoto per:
    *   Ricevere avvisi immediati su nuovi trade.
    *   Armare/Disarmare il bot con un comando (`/arm`, `/disarm`).
    *   Monitorare lo stato di salute (`/status`).

---

## 🔄 Flusso di Lavoro (Data Flow)

1.  **Scanning**: Lo `Scheduler` avvia un ciclo di scansione ogni X secondi.
2.  **Detection**: Lo `Scanner` trova un'opportunità con un Edge Netto > Soglia.
3.  **Filtraggio**: L'opportunità passa per i filtri di volume, tempo alla scadenza e blacklist.
4.  **Notifica**: L'opportunità viene salvata nel DB e inviata alla Dashboard e a Telegram.
5.  **Esecuzione**:
    *   In modalità **Semi-Auto**: Il bot aspetta l'approvazione dell'utente via Dashboard o Telegram.
    *   In modalità **Auto**: Se "Armato", il bot procede autonomamente all'esecuzione delle due "Legs".
6.  **Update**: Lo stato dell'ordine viene aggiornato nel DB e riflesso in tempo reale sulla Dashboard.

---

## 🛡️ Affidabilità e Sicurezza

*   **Isolamento degli Errori**: Ogni chiamata API esterna è gestita singolarmente; un errore di rete su Polymarket non blocca il resto del sistema.
*   **Graceful Shutdown**: Il bot può essere fermato in qualsiasi momento, mantenendo lo stato degli ordini aperti nel database per una gestione manuale successiva.
*   **Configurazione Dinamica**: I parametri (es. `TRADE_SIZE_USDC`) possono essere modificati "a caldo" senza riavviare il bot.
