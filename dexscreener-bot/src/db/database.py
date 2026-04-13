"""
Database Module for Token Storage
Handles PostgreSQL database operations with async support
"""

import asyncio
import logging
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
from contextlib import asynccontextmanager

import asyncpg
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class TokenRecord(BaseModel):
    """Token record model for database storage"""
    address: str
    chain_id: str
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
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    first_seen: Optional[datetime] = None
    is_active: bool = True
    
    class Config:
        arbitrary_types_allowed = True


class DatabaseManager:
    """Async database manager for token data"""
    
    def __init__(self, connection_string: str):
        self.connection_string = connection_string
        self.pool: Optional[asyncpg.Pool] = None
        self._initialized = False
    
    async def initialize(self, pool_size: int = 10):
        """Initialize database connection pool"""
        if self._initialized:
            return
        
        try:
            self.pool = await asyncpg.create_pool(
                self.connection_string,
                min_size=5,
                max_size=pool_size,
                command_timeout=60
            )
            
            # Create tables
            await self._create_tables()
            self._initialized = True
            logger.info("Database initialized successfully")
            
        except Exception as e:
            logger.error(f"Failed to initialize database: {e}")
            raise
    
    async def close(self):
        """Close database connections"""
        if self.pool:
            await self.pool.close()
            self._initialized = False
            logger.info("Database connections closed")
    
    @asynccontextmanager
    async def get_connection(self):
        """Get database connection from pool"""
        if not self._initialized:
            raise RuntimeError("Database not initialized")
        
        async with self.pool.acquire() as conn:
            yield conn
    
    async def _create_tables(self):
        """Create necessary database tables"""
        async with self.get_connection() as conn:
            # Tokens table
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS tokens (
                    id SERIAL PRIMARY KEY,
                    address VARCHAR(255) NOT NULL,
                    chain_id VARCHAR(50) NOT NULL,
                    name VARCHAR(255),
                    symbol VARCHAR(50),
                    price_usd DECIMAL(32, 18),
                    price_change_5m DECIMAL(10, 6),
                    price_change_1h DECIMAL(10, 6),
                    price_change_24h DECIMAL(10, 6),
                    volume_24h DECIMAL(32, 18),
                    liquidity_usd DECIMAL(32, 18),
                    market_cap DECIMAL(32, 18),
                    fdv DECIMAL(32, 18),
                    pair_address VARCHAR(255),
                    dex_id VARCHAR(100),
                    created_at TIMESTAMP,
                    first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    is_active BOOLEAN DEFAULT TRUE,
                    UNIQUE(address, chain_id)
                )
            """)
            
            # Price history table
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS price_history (
                    id SERIAL PRIMARY KEY,
                    token_address VARCHAR(255) NOT NULL,
                    chain_id VARCHAR(50) NOT NULL,
                    price_usd DECIMAL(32, 18) NOT NULL,
                    volume_24h DECIMAL(32, 18),
                    liquidity_usd DECIMAL(32, 18),
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (token_address, chain_id) 
                        REFERENCES tokens(address, chain_id) ON DELETE CASCADE
                )
            """)
            
            # Create indexes for performance
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_tokens_address_chain 
                ON tokens(address, chain_id)
            """)
            
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_tokens_symbol 
                ON tokens(symbol)
            """)
            
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_price_history_timestamp 
                ON price_history(timestamp DESC)
            """)
            
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_price_history_token 
                ON price_history(token_address, chain_id, timestamp DESC)
            """)
            
            logger.info("Database tables created successfully")
    
    async def upsert_token(self, token: TokenRecord) -> bool:
        """Insert or update token record"""
        async with self.get_connection() as conn:
            try:
                await conn.execute("""
                    INSERT INTO tokens (
                        address, chain_id, name, symbol, price_usd,
                        price_change_5m, price_change_1h, price_change_24h,
                        volume_24h, liquidity_usd, market_cap, fdv,
                        pair_address, dex_id, created_at, updated_at, is_active
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, CURRENT_TIMESTAMP, $16)
                    ON CONFLICT (address, chain_id) DO UPDATE SET
                        price_usd = EXCLUDED.price_usd,
                        price_change_5m = EXCLUDED.price_change_5m,
                        price_change_1h = EXCLUDED.price_change_1h,
                        price_change_24h = EXCLUDED.price_change_24h,
                        volume_24h = EXCLUDED.volume_24h,
                        liquidity_usd = EXCLUDED.liquidity_usd,
                        market_cap = EXCLUDED.market_cap,
                        fdv = EXCLUDED.fdv,
                        pair_address = EXCLUDED.pair_address,
                        dex_id = EXCLUDED.dex_id,
                        updated_at = CURRENT_TIMESTAMP,
                        is_active = EXCLUDED.is_active
                """,
                    token.address,
                    token.chain_id,
                    token.name,
                    token.symbol,
                    token.price_usd,
                    token.price_change_5m,
                    token.price_change_1h,
                    token.price_change_24h,
                    token.volume_24h,
                    token.liquidity_usd,
                    token.market_cap,
                    token.fdv,
                    token.pair_address,
                    token.dex_id,
                    token.created_at,
                    token.is_active
                )
                return True
            except Exception as e:
                logger.error(f"Error upserting token: {e}")
                return False
    
    async def record_price(self, address: str, chain_id: str, 
                          price_usd: float, volume_24h: float, 
                          liquidity_usd: float) -> bool:
        """Record price history for a token"""
        async with self.get_connection() as conn:
            try:
                await conn.execute("""
                    INSERT INTO price_history (
                        token_address, chain_id, price_usd, volume_24h, liquidity_usd
                    )
                    VALUES ($1, $2, $3, $4, $5)
                """, address, chain_id, price_usd, volume_24h, liquidity_usd)
                return True
            except Exception as e:
                logger.error(f"Error recording price: {e}")
                return False
    
    async def get_token(self, address: str, chain_id: str) -> Optional[Dict[str, Any]]:
        """Get token by address and chain"""
        async with self.get_connection() as conn:
            row = await conn.fetchrow("""
                SELECT * FROM tokens 
                WHERE address = $1 AND chain_id = $2
            """, address, chain_id)
            
            return dict(row) if row else None
    
    async def get_all_active_tokens(self) -> List[Dict[str, Any]]:
        """Get all active tokens"""
        async with self.get_connection() as conn:
            rows = await conn.fetch("""
                SELECT * FROM tokens 
                WHERE is_active = TRUE 
                ORDER BY updated_at DESC
            """)
            return [dict(row) for row in rows]
    
    async def get_recent_tokens(self, hours: int = 24) -> List[Dict[str, Any]]:
        """Get tokens first seen in the last N hours"""
        async with self.get_connection() as conn:
            cutoff = datetime.now() - timedelta(hours=hours)
            rows = await conn.fetch("""
                SELECT * FROM tokens 
                WHERE first_seen >= $1 AND is_active = TRUE
                ORDER BY first_seen DESC
            """, cutoff)
            return [dict(row) for row in rows]
    
    async def get_price_history(self, address: str, chain_id: str, 
                               limit: int = 100) -> List[Dict[str, Any]]:
        """Get price history for a token"""
        async with self.get_connection() as conn:
            rows = await conn.fetch("""
                SELECT * FROM price_history 
                WHERE token_address = $1 AND chain_id = $2
                ORDER BY timestamp DESC
                LIMIT $3
            """, address, chain_id, limit)
            return [dict(row) for row in rows]
    
    async def cleanup_old_price_data(self, days: int = 30) -> int:
        """Remove price data older than N days"""
        async with self.get_connection() as conn:
            cutoff = datetime.now() - timedelta(days=days)
            result = await conn.execute("""
                DELETE FROM price_history 
                WHERE timestamp < $1
            """, cutoff)
            
            deleted_count = int(result.split()[-1]) if result else 0
            logger.info(f"Cleaned up {deleted_count} old price records")
            return deleted_count
    
    async def get_stats(self) -> Dict[str, Any]:
        """Get database statistics"""
        async with self.get_connection() as conn:
            token_count = await conn.fetchval("SELECT COUNT(*) FROM tokens")
            active_count = await conn.fetchval(
                "SELECT COUNT(*) FROM tokens WHERE is_active = TRUE"
            )
            price_records = await conn.fetchval("SELECT COUNT(*) FROM price_history")
            
            return {
                'total_tokens': token_count,
                'active_tokens': active_count,
                'price_records': price_records,
                'initialized': self._initialized
            }


async def main():
    """Example usage"""
    # This requires a running PostgreSQL instance
    # db_url = "postgresql://user:password@localhost:5432/dexscreener_bot"
    
    print("Database module ready. Configure your PostgreSQL connection string to use.")
    print("Example: postgresql://user:password@localhost:5432/dexscreener_bot")


if __name__ == "__main__":
    asyncio.run(main())
