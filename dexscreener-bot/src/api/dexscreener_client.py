"""
DexScreener API Client Module
Fetches real-time token data from DexScreener API
"""

import asyncio
import logging
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, asdict
from datetime import datetime

import aiohttp
from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)


@dataclass
class TokenInfo:
    """Represents token information from DexScreener"""
    address: str
    name: str
    symbol: str
    price_usd: float
    price_change_5m: float
    price_change_1h: float
    price_change_24h: float
    volume_24h: float
    liquidity_usd: float
    market_cap: float
    fdv: float
    pair_address: str
    dex_id: str
    chain_id: str
    created_at: Optional[datetime] = None
    txns_24h: Optional[Dict[str, int]] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PairData:
    """Represents pair data from DexScreener"""
    chain_id: str
    dex_id: str
    url: str
    pair_address: str
    base_token: Dict[str, str]
    quote_token: Dict[str, str]
    price_native: str
    price_usd: str
    txns: Dict[str, Dict[str, int]]
    volume: Dict[str, float]
    price_change: Dict[str, float]
    liquidity: Dict[str, float]
    fdv: int
    market_cap: int
    pair_created_at: Optional[int] = None
    
    def to_token_info(self) -> Optional[TokenInfo]:
        """Convert PairData to TokenInfo"""
        try:
            created_at = None
            if self.pair_created_at:
                created_at = datetime.fromtimestamp(self.pair_created_at)
            
            return TokenInfo(
                address=self.base_token['address'],
                name=self.base_token.get('name', 'Unknown'),
                symbol=self.base_token.get('symbol', 'UNKNOWN'),
                price_usd=float(self.price_usd) if self.price_usd else 0.0,
                price_change_5m=self.price_change.get('m5', 0.0),
                price_change_1h=self.price_change.get('h1', 0.0),
                price_change_24h=self.price_change.get('h24', 0.0),
                volume_24h=self.volume.get('h24', 0.0),
                liquidity_usd=self.liquidity.get('usd', 0.0),
                market_cap=self.market_cap,
                fdv=self.fdv,
                pair_address=self.pair_address,
                dex_id=self.dex_id,
                chain_id=self.chain_id,
                created_at=created_at,
                txns_24h=self.txns.get('h24')
            )
        except Exception as e:
            logger.error(f"Error converting PairData to TokenInfo: {e}")
            return None


class DexScreenerClient:
    """Async client for DexScreener API"""
    
    BASE_URL = "https://api.dexscreener.com"
    LATEST_VERSION = "latest"
    
    def __init__(self, session: Optional[aiohttp.ClientSession] = None):
        self.session = session or aiohttp.ClientSession()
        self._request_count = 0
        self._last_request_time = datetime.now()
    
    async def close(self):
        """Close the HTTP session"""
        if self.session and not self.session.closed:
            await self.session.close()
    
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    async def _make_request(self, endpoint: str, params: Optional[Dict] = None) -> Dict[str, Any]:
        """Make HTTP request with rate limiting and retry logic"""
        # Rate limiting: DexScreener allows ~300 requests/minute
        now = datetime.now()
        time_diff = (now - self._last_request_time).total_seconds()
        
        if time_diff < 0.2:  # Minimum 200ms between requests
            await asyncio.sleep(0.2 - time_diff)
        
        url = f"{self.BASE_URL}/{endpoint}"
        
        try:
            async with self.session.get(url, params=params) as response:
                self._request_count += 1
                self._last_request_time = now
                
                if response.status == 429:
                    retry_after = int(response.headers.get('Retry-After', 60))
                    logger.warning(f"Rate limited. Waiting {retry_after} seconds")
                    await asyncio.sleep(retry_after)
                    raise Exception("Rate limited")
                
                response.raise_for_status()
                data = await response.json()
                return data
                
        except aiohttp.ClientError as e:
            logger.error(f"HTTP error: {e}")
            raise
        except Exception as e:
            logger.error(f"Request failed: {e}")
            raise
    
    async def get_token_by_address(self, chain_id: str, token_address: str) -> Optional[TokenInfo]:
        """Get token information by address"""
        try:
            endpoint = f"token/{self.LATEST_VERSION}/{chain_id}/{token_address}"
            data = await self._make_request(endpoint)
            
            if data and 'pairs' in data and len(data['pairs']) > 0:
                pair_data = PairData(**data['pairs'][0])
                return pair_data.to_token_info()
            
            return None
        except Exception as e:
            logger.error(f"Error fetching token {token_address}: {e}")
            return None
    
    async def search_pairs(self, query: str) -> List[TokenInfo]:
        """Search for pairs by query string"""
        try:
            endpoint = f"dex/{self.LATEST_VERSION}/search/{query}"
            data = await self._make_request(endpoint)
            
            tokens = []
            if data and 'pairs' in data:
                for pair_data in data['pairs'][:50]:  # Limit to top 50 results
                    try:
                        pair = PairData(**pair_data)
                        token_info = pair.to_token_info()
                        if token_info:
                            tokens.append(token_info)
                    except Exception as e:
                        logger.warning(f"Error parsing pair data: {e}")
                        continue
            
            return tokens
        except Exception as e:
            logger.error(f"Error searching pairs: {e}")
            return []
    
    async def get_top_pairs(self, chain_id: str, limit: int = 50) -> List[TokenInfo]:
        """Get top pairs by volume for a specific chain"""
        try:
            endpoint = f"dex/{self.LATEST_VERSION}/chains/{chain_id}/top-pairs"
            params = {'limit': limit}
            data = await self._make_request(endpoint, params)
            
            tokens = []
            if data and 'pairs' in data:
                for pair_data in data['pairs']:
                    try:
                        pair = PairData(**pair_data)
                        token_info = pair.to_token_info()
                        if token_info:
                            tokens.append(token_info)
                    except Exception as e:
                        logger.warning(f"Error parsing pair data: {e}")
                        continue
            
            return tokens
        except Exception as e:
            logger.error(f"Error fetching top pairs: {e}")
            return []
    
    async def get_multiple_tokens(self, addresses: List[str], chain_id: str) -> List[TokenInfo]:
        """Get multiple tokens by their addresses"""
        tasks = [self.get_token_by_address(chain_id, addr) for addr in addresses]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        tokens = []
        for result in results:
            if isinstance(result, TokenInfo):
                tokens.append(result)
            elif isinstance(result, Exception):
                logger.error(f"Error fetching token: {result}")
        
        return tokens
    
    def get_stats(self) -> Dict[str, Any]:
        """Get client statistics"""
        return {
            'request_count': self._request_count,
            'last_request_time': self._last_request_time.isoformat()
        }


async def main():
    """Example usage"""
    async with aiohttp.ClientSession() as session:
        client = DexScreenerClient(session)
        
        # Example: Search for tokens
        tokens = await client.search_pairs("PEPE")
        print(f"Found {len(tokens)} tokens")
        
        if tokens:
            print(f"First token: {tokens[0].name} ({tokens[0].symbol})")
            print(f"Price: ${tokens[0].price_usd}")
            print(f"24h Volume: ${tokens[0].volume_24h:,.2f}")
        
        # Get stats
        stats = client.get_stats()
        print(f"\nAPI Stats: {stats}")


if __name__ == "__main__":
    asyncio.run(main())
