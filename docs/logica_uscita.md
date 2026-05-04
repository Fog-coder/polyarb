# Logica di Uscita Arbitraggio (Early Exit)

Il bot PolyArb implementa una strategia di uscita anticipata per bloccare i profitti non appena il mercato si riequilibra, senza attendere la risoluzione naturale dell'evento.

## Criteri di Uscita
Il monitoraggio delle posizioni avviene nel file `bot/scanner/position_monitor.py`. Un'uscita viene triggerata quando:

1.  **Configurazione**: `early_exit_enabled` è impostato su `true`.
2.  **Stato**: Il bot è in `mode=auto` e `armed=true`.
3.  **Profitto Target (Edge)**: Il profitto potenziale calcolato sui *best bids* attuali, **al netto di commissioni e slippage**, deve superare la soglia definita.
    *   Nuova Soglia: `min_early_exit_profit_percent = 0.02` (2% di edge netto).
4.  **Liquidità**: Entrambi i lati del mercato (YES e NO) hanno ordini di acquisto attivi.

## Processo di Esecuzione
L'uscita è gestita dall' `ExitExecutor` in `bot/execution_engine/exit_executor.py`:

- **Ordine SELL YES**: Viene piazzato un ordine limit al miglior bid corrente.
- **Verifica Esecuzione**: Il bot attende il riempimento dell'ordine per evitare di rimanere sbilanciato (unhedged).
- **Ordine SELL NO**: Viene eseguito solo dopo la conferma della vendita dei token YES.
- **Finalizzazione**: 
    - Il capitale viene sbloccato (`capital_locked` decresce).
    - Il profitto viene aggiunto al `daily_pnl`.
    - Viene inviata una notifica Telegram con il profitto netto in percentuale e USD.

## Parametri Correlati (.env)
- `EARLY_EXIT_ENABLED`: Abilita/disabilita questa logica.
- `MIN_EARLY_EXIT_PROFIT_PERCENT`: La soglia minima di profitto per uscire (es. 0.005 per 0.5%).
- `LEG1_TIMEOUT_SECONDS`: Tempo di attesa per l'esecuzione del primo ordine di vendita.
