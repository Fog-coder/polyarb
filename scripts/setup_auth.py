import os
import sys
from py_clob_client_v2 import ClobClient
from dotenv import load_dotenv

# Add the project root to sys.path so `backend` can be imported
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def setup_polymarket_auth():
    load_dotenv()
    
    private_key = os.getenv("POLYMARKET_PRIVATE_KEY")
    if not private_key:
        print("ERROR: POLYMARKET_PRIVATE_KEY not found in .env")
        return

    print("Connecting to the Polymarket CLOB...")
    try:
        client = ClobClient(
            host="https://clob.polymarket.com",
            chain_id=137,
            key=private_key
        )

        print("Creating or deriving L2 API credentials...")
        creds = client.create_or_derive_api_key()
        
        print("\n--- COPY THESE VALUES INTO YOUR .env FILE ---\n")
        print(f"POLYMARKET_API_KEY={creds.api_key}")
        print(f"POLYMARKET_API_SECRET={creds.api_secret}")
        print(f"POLYMARKET_API_PASSPHRASE={creds.api_passphrase}")
        print("\n--------------------------------------------\n")
        
        print("NOTE: set POLYMARKET_FUNDER_ADDRESS to your Polymarket proxy wallet address.")
        print("You can find it in your profile settings on polymarket.com")

    except Exception as e:
        print("\n--- ERROR DETAILS ---")
        print(f"Type: {type(e).__name__}")
        print(f"Message: {e}")
        if hasattr(e, 'status_code'):
            print(f"Status Code: {e.status_code}")
        if hasattr(e, 'error_message'):
            print(f"Error Message: {e.error_message}")
        print("--------------------------\n")

if __name__ == "__main__":
    setup_polymarket_auth()
