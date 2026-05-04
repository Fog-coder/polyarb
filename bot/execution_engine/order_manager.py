import logging
import time
from typing import Optional
from py_clob_client.client import ClobClient

logger = logging.getLogger(__name__)


class OrderManager:
    def __init__(self, client: ClobClient, simulation: bool = False):
        self.client = client
        self.simulation = simulation

    @staticmethod
    def from_settings(settings) -> 'OrderManager':
        simulation = getattr(settings, 'simulation', True)
        if simulation:
            logger.info("Simulation mode: no real orders will be placed")
            return OrderManager(client=None, simulation=True)

        if not settings.polymarket_api_key or not settings.polymarket_api_secret or not settings.polymarket_api_passphrase:
            raise ValueError("Mancano le credenziali API L2 (Key, Secret o Passphrase) nei settings")

        client = ClobClient(
            host="https://clob.polymarket.com",
            chain_id=settings.chain_id,
            key=settings.polymarket_private_key,
            creds={
                "apiKey": settings.polymarket_api_key,
                "secret": settings.polymarket_api_secret,
                "passphrase": settings.polymarket_api_passphrase
            },
            signature_type=settings.polymarket_signature_type,
            funder=settings.polymarket_funder_address
        )
        return OrderManager(client, simulation=False)

    def place_limit_order(self, token_id: str, side: str, price: float, size: float,
                          tick_size: str = "0.01", neg_risk: bool = False) -> Optional[dict]:
        if self.simulation:
            fake_order = {
                "orderID": f"sim_{int(time.time()*1000)}",
                "tokenID": token_id,
                "price": str(price),
                "size": str(size),
                "side": side,
                "status": "FILLED",
            }
            logger.info("[SIM] Fake order placed: %s", fake_order)
            return fake_order

        try:
            order = self.client.create_and_post_order(
                {"token_id": token_id, "price": price, "size": size, "side": side},
                {"tick_size": tick_size, "neg_risk": neg_risk}
            )
            logger.info("Order placed: %s", order)
            return order
        except Exception as e:
            logger.error("Failed to place order: %s", e)
            return None

    def cancel_order(self, order_id: str) -> bool:
        if self.simulation:
            logger.info("[SIM] Fake cancel: %s", order_id)
            return True

        try:
            self.client.cancel_order(order_id)
            logger.info("Order cancelled: %s", order_id)
            return True
        except Exception as e:
            logger.error("Failed to cancel order %s: %s", order_id, e)
            return False

    def get_open_orders(self) -> list:
        if self.simulation:
            return []

        try:
            return self.client.get_open_orders()
        except Exception as e:
            logger.error("Failed to get open orders: %s", e)
            return []

    def get_wallet_balance(self, address: str) -> float:
        if self.simulation:
            return 1000.0
            
        from web3 import Web3
        from backend.config import settings
        
        # Try multiple public RPCs if one fails
        rpcs = [
            settings.polygon_rpc_url,
            "https://polygon-bor-rpc.publicnode.com",
            "https://1rpc.io/matic",
            "https://rpc-mainnet.maticvigil.com/"
        ]
        
        for rpc in rpcs:
            if not rpc: continue
            try:
                w3 = Web3(Web3.HTTPProvider(rpc))
                if not w3.is_connected():
                    continue
                    
                # USDC.e on Polygon
                usdc_address = "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174"
                abi = [{"constant":True,"inputs":[{"name":"_owner","type":"address"}],"name":"balanceOf","outputs":[{"name":"balance","type":"uint256"}],"type":"function"}]
                
                contract = w3.eth.contract(address=Web3.to_checksum_address(usdc_address), abi=abi)
                balance = contract.functions.balanceOf(Web3.to_checksum_address(address)).call()
                
                return float(balance) / 1e6
            except Exception as e:
                logger.warning(f"Failed to fetch balance from {rpc}: {e}")
                continue
                
        logger.error("All RPCs failed for wallet balance")
        return 0.0

    def approve_ctf_exchange(self) -> bool:
        if self.simulation:
            logger.info("[SIM] Skipping CTF approval")
            return True

        from web3 import Web3
        from backend.config import settings

        try:
            exchange_address = self.client.get_exchange_address()
            ctf_address = "0x4D97DCd97eC945f40cF65F87097ACe5EA0476045"
            wallet_address = Web3.to_checksum_address(settings.polymarket_wallet_address)
            exchange_checksum = Web3.to_checksum_address(exchange_address)
            ctf_checksum = Web3.to_checksum_address(ctf_address)

            rpcs = [
                settings.polygon_rpc_url,
                "https://polygon-bor-rpc.publicnode.com",
                "https://1rpc.io/matic"
            ]
            
            w3 = None
            for rpc in rpcs:
                if not rpc: continue
                try:
                    temp_w3 = Web3(Web3.HTTPProvider(rpc))
                    if temp_w3.is_connected():
                        w3 = temp_w3
                        break
                except:
                    pass

            if not w3:
                logger.error("Failed to connect to Polygon RPC for CTF approval")
                return False

            abi = [
                {"constant":True,"inputs":[{"name":"account","type":"address"},{"name":"operator","type":"address"}],"name":"isApprovedForAll","outputs":[{"name":"","type":"bool"}],"type":"function"},
                {"constant":False,"inputs":[{"name":"operator","type":"address"},{"name":"approved","type":"bool"}],"name":"setApprovalForAll","outputs":[],"type":"function"}
            ]

            contract = w3.eth.contract(address=ctf_checksum, abi=abi)
            is_approved = contract.functions.isApprovedForAll(wallet_address, exchange_checksum).call()

            if is_approved:
                logger.info("CTF exchange already approved")
                return True

            logger.info("Approving CTF exchange...")
            private_key = settings.polymarket_private_key
            if not private_key:
                logger.error("No private key found for CTF approval")
                return False

            nonce = w3.eth.get_transaction_count(wallet_address)
            gas_price = w3.eth.gas_price
            tx = contract.functions.setApprovalForAll(exchange_checksum, True).build_transaction({
                'chainId': settings.chain_id,
                'gas': 100000,
                'maxFeePerGas': int(gas_price * 1.5),
                'maxPriorityFeePerGas': int(gas_price * 1.5),
                'nonce': nonce,
            })
            
            signed_tx = w3.eth.account.sign_transaction(tx, private_key=private_key)
            tx_hash = w3.eth.send_raw_transaction(signed_tx.rawTransaction)
            logger.info(f"CTF exchange approval tx sent: {tx_hash.hex()}. Waiting for receipt...")
            w3.eth.wait_for_transaction_receipt(tx_hash)
            logger.info("CTF exchange approved successfully!")
            return True

        except Exception as e:
            logger.error(f"Failed to approve CTF exchange: {e}")
            return False

