# 🤖 PolyArb Bot

Bot di arbitraggio intramarket per Polymarket (L2 Polygon).

## 🚀 Funzionalità
- **Scansione Parallela**: Monitoraggio di oltre 100 mercati in sub-500ms.
- **Esecuzione Bundle**: Acquisto simultaneo di token YES e NO per bloccare il profitto.
- **Controllo Telegram**: Gestione remota, notifiche push e comandi (`/arm`, `/disarm`, `/status`).
- **Dashboard Web**: Visualizzazione real-time delle opportunità e performance.
- **Early Exit**: Uscita anticipata per massimizzare la rotazione del capitale.

## 🛠️ Setup rapido

1. **Clona il repository**:
   ```bash
   git clone <repository_url>
   cd arb_bot
   ```

2. **Installa le dipendenze**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Configura le variabili d'ambiente**:
   Copia il file `.env.example` in `.env` e inserisci le tue chiavi API e credenziali.
   ```bash
   cp .env.example .env
   ```

4. **Avvia il sistema**:
   Il modo più semplice per avviare tutto (backend, bot, telegram) è usare lo script `run_all.py`:
   ```bash
   python run_all.py
   ```

## 💾 Persistenza (importante per Raspberry Pi)

Il database è diviso in due per allungare la vita della SD card:

- **cold** (`Position`, `Order`, `Setting`) — resta su SD in SQLite WAL mode.
- **hot** (`Log`, `Opportunity`, `Market`) — vive su tmpfs/RAM e si azzera al reboot (previsto).

`COLD_DATABASE_URL` ha come default lo stesso path storico di `DATABASE_URL`,
quindi gli installi esistenti non richiedono migrazione. Dettagli, setup della
tmpfs e riga di `/etc/fstab` opzionale: vedi [`docs/tmpfs-setup.md`](docs/tmpfs-setup.md).

## 📂 Struttura del Progetto
- `bot/`: Core logic, scanner ed execution engine.
- `backend/`: API FastAPI e gestione dello stato.
- `tg_bot/`: Interfaccia Telegram.
- `frontend/`: Dashboard web.
- `docs/`: Documentazione dettagliata (vedi `docs/GUIDA_DETTAGLIATA_BOT.md`).

## 🛡️ Sicurezza
- Non committare mai il file `.env`.
- Assicurati che `TELEGRAM_ADMIN_CHAT_ID` sia corretto per evitare accessi non autorizzati.
- Inizia sempre in `SIMULATION=true` per testare la configurazione.

---
*Sviluppato per Polymarket Arbitrage.*
