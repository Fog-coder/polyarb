# 🤖 PolyArb Bot — Guida Utente Completa

PolyArb è un bot automatizzato per il rilevamento e l'esecuzione di **arbitraggi intramarket** su Polymarket. 
Il principio è semplice: il bot cerca mercati YES/NO dove la somma dei prezzi (`Best Ask YES` + `Best Ask NO`) è inferiore a **$1.00**. Comprando entrambi i token (il "bundle"), il profitto è garantito alla risoluzione del mercato (Profitto = $1.00 - costo bundle).

---

## 🚀 Come Avviarlo (Metodo Sincronizzato)

Per garantire che la Dashboard e il Bot Telegram siano perfettamente sincronizzati e condividano lo stesso stato, usa il nuovo script di avvio unificato:

### 1. Avvio Rapido (Consigliato)
Apri un terminale nella cartella principale del progetto e lancia:
```bash
python3 run_all.py
```
Questo comando avvierà contemporaneamente:
*   **L'API Server** (per la Dashboard su http://localhost:8000/ui/polyarb-dashboard.html)
*   **Il Bot Telegram** (per il controllo remoto)

### 2. Attivazione dello Scanner
Una volta avviato lo script, il bot è in attesa. Puoi attivare la scansione delle opportunità in due modi:
*   **Da Telegram:** Invia `/start` e clicca sul pulsante **🚀 Start Bot**.
*   **Dalla Dashboard:** Clicca sul tasto **Start Bot** in alto a destra.

---

---

## 🖥️ La Dashboard
La dashboard è il modo più semplice per monitorare il bot. **Importante:** Non aprire il file `.html` direttamente dal Finder, ma usa sempre l'indirizzo:
👉 **[http://localhost:8000/ui/polyarb-dashboard.html](http://localhost:8000/ui/polyarb-dashboard.html)**

### Cosa trovi nella Dashboard:
*   **KPI**: Bilancio attuale, capitale bloccato e opportunità trovate oggi.
*   **Opportunità**: Elenco dei mercati con profitto potenziale. In modalità `semi_auto`, devi cliccare su **Approve** per eseguire l'ordine.
*   **Log**: Tutto quello che il bot sta facendo in tempo reale.

---

## ⚙️ Configurazione (.env)

Il file `.env` controlla il comportamento del bot. I parametri più importanti sono:

*   `SIMULATION=true`: Gli ordini sono "finti" (solo nel database). Utile per testare senza rischi.
*   `SIMULATION=false`: Ordini **REALI** su Polymarket (richiede API Key e fondi).
*   `MIN_EDGE_NET=0.02`: Il profitto minimo netto richiesto (es. 2%) per segnalare un'opportunità.
*   `BOT_MODE=semi_auto`: Il bot ti chiede conferma prima di comprare.
*   `BOT_MODE=auto`: Il bot compra istantaneamente appena trova un profitto sopra la soglia.

---

## 📱 Comandi Telegram veloci
*   `/status`: Vedi subito se il bot sta guadagnando.
*   `/arm`: Passa alla modalità trading reale.
*   `/disarm`: Torna alla modalità solo scansione.
*   `/cancelall`: Emergenza: annulla tutti gli ordini pendenti.

---

## 🛠️ Risoluzione Problemi
*   **"Dati finti nella dashboard"**: Assicurati di aver aperto il link `http://localhost:8000...` e non il file locale.
*   **"Nessuna opportunità trovata"**: È normale. L'arbitraggio reale è raro. Usa `SIMULATION=true` per vedere come si comporta il bot con dati di test.
*   **"Errore modulo telegram"**: Assicurati di aver installato i requisiti con `pip install -r requirements.txt`.
