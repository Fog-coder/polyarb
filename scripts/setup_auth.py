import os
import sys
from py_clob_client.client import ClobClient
from dotenv import load_dotenv

# Aggiunge il root al path per importare backend
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def setup_polymarket_auth():
    load_dotenv()
    
    private_key = os.getenv("POLYMARKET_PRIVATE_KEY")
    if not private_key:
        print("ERRORE: POLYMARKET_PRIVATE_KEY non trovata nel file .env")
        return

    print("Connessione a Polymarket CLOB...")
    try:
        client = ClobClient(
            host="https://clob.polymarket.com",
            chain_id=137,
            key=private_key
        )

        print("Generazione/Recupero credenziali API L2...")
        creds = client.create_or_derive_api_creds()
        
        print("\n--- COPIA QUESTI VALORI NEL TUO FILE .env ---\n")
        print(f"POLYMARKET_API_KEY={creds.api_key}")
        print(f"POLYMARKET_API_SECRET={creds.api_secret}")
        print(f"POLYMARKET_API_PASSPHRASE={creds.api_passphrase}")
        print("\n--------------------------------------------\n")
        
        print("NOTA: Assicurati che POLYMARKET_FUNDER_ADDRESS sia impostato sul tuo indirizzo proxy di Polymarket.")
        print("Puoi trovarlo nelle impostazioni del profilo su polymarket.com")

    except Exception as e:
        print(f"\n--- ERRORE DETTAGLIATO ---")
        print(f"Tipo errore: {type(e).__name__}")
        print(f"Messaggio: {str(e)}")
        if hasattr(e, 'status_code'):
            print(f"Status Code: {e.status_code}")
        if hasattr(e, 'error_message'):
            print(f"Error Message: {e.error_message}")
        print("--------------------------\n")

if __name__ == "__main__":
    setup_polymarket_auth()
