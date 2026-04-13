"""
RiskDB Microservice
Stores enriched token metrics, detects wallet clusters and fake volumes,
assigns continuously updated rug pull risk percentage, provides fast async read/write access
"""

import asyncio
import logging
import hashlib
from typing import Optional, List, Dict, Any, Tuple, Set
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from collections import defaultdict
import statistics

import asyncpg
from pydantic import BaseModel
from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)


@dataclass
class WalletCluster:
    """Represents a cluster of related wallets"""
    cluster_id: str
    wallets: List[str]
    total_balance_usd: float
    first_transaction: datetime
    last_transaction: datetime
    common_transactions: int
    suspicion_score: float  # 0-100
    cluster_type: str  # 'new_funded', 'wash_trading', 'insider', 'unknown'
    created_at: datetime = field(default_factory=datetime.now)


@dataclass 
class VolumeAnomaly:
    """Represents detected volume anomaly"""
    token_address: str
    chain_id: str
    anomaly_type: str  # 'fake_volume', 'wash_trading', 'unusual_spike'
    detected_volume: float
    expected_volume: float
    deviation_percent: float
    confidence_score: float  # 0-100
    evidence: List[str] = field(default_factory=list)
    detected_at: datetime = field(default_factory=datetime.now)


@dataclass
class RiskMetrics:
    """Complete risk metrics for a token"""
    token_address: str
    chain_id: str
    
    # Rug pull risk (0-100)
    rug_pull_risk: float
    
    # Component scores
    liquidity_risk: float
    volume_risk: float
    holder_risk: float
    contract_risk: float
    age_risk: float
    
    # Detected issues
    wallet_clusters: List[WalletCluster] = field(default_factory=list)
    volume_anomalies: List[VolumeAnomaly] = field(default_factory=list)
    
    # Flags
    is_high_risk: bool = False
    risk_factors: List[str] = field(default_factory=list)
    
    # Metadata
    calculated_at: datetime = field(default_factory=datetime.now)
    expires_at: Optional[datetime] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'token_address': self.token_address,
            'chain_id': self.chain_id,
            'rug_pull_risk': self.rug_pull_risk,
            'liquidity_risk': self.liquidity_risk,
            'volume_risk': self.volume_risk,
            'holder_risk': self.holder_risk,
            'contract_risk': self.contract_risk,
            'age_risk': self.age_risk,
            'wallet_clusters_count': len(self.wallet_clusters),
            'volume_anomalies_count': len(self.volume_anomalies),
            'is_high_risk': self.is_high_risk,
            'risk_factors': self.risk_factors,
            'calculated_at': self.calculated_at.isoformat(),
            'expires_at': self.expires_at.isoformat() if self.expires_at else None
        }


class RiskDB:
    """
    Risk Database Microservice
    Provides fast async read/write access for risk metrics
    """
    
    def __init__(self, connection_string: str, redis_url: Optional[str] = None):
        self.connection_string = connection_string
        self.redis_url = redis_url
        self.db_pool: Optional[asyncpg.Pool] = None
        self.redis_client = None
        self._initialized = False
        
        # In-memory cache for hot data
        self._risk_cache: Dict[str, RiskMetrics] = {}
        self._cluster_cache: Dict[str, WalletCluster] = {}
        
        # Configuration
        self.config = {
            'cache_ttl_seconds': 300,  # 5 minutes
            'max_wallets_per_cluster': 10,
            'min_cluster_suspicion_score': 50.0,
            'volume_deviation_threshold': 300.0,  # 300%
            'new_wallet_funding_threshold_usd': 1000,
            'high_risk_threshold': 70.0,
        }
    
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    async def initialize(self, pool_size: int = 20):
        """Initialize database connections"""
        if self._initialized:
            return
        
        try:
            # Initialize PostgreSQL pool
            self.db_pool = await asyncpg.create_pool(
                self.connection_string,
                min_size=5,
                max_size=pool_size,
                command_timeout=60
            )
            
            # Create tables
            await self._create_tables()
            
            # Initialize Redis if available
            if self.redis_url:
                try:
                    import redis.asyncio as redis
                    self.redis_client = redis.from_url(
                        self.redis_url,
                        encoding="utf-8",
                        decode_responses=True
                    )
                    logger.info("Redis connection established")
                except Exception as e:
                    logger.warning(f"Redis not available: {e}")
            
            self._initialized = True
            logger.info("RiskDB initialized successfully")
            
        except Exception as e:
            logger.error(f"Failed to initialize RiskDB: {e}")
            raise
    
    async def close(self):
        """Close database connections"""
        if self.db_pool:
            await self.db_pool.close()
        if self.redis_client:
            await self.redis_client.close()
        self._initialized = False
        logger.info("RiskDB connections closed")
    
    async def _create_tables(self):
        """Create necessary database tables"""
        async with self.db_pool.acquire() as conn:
            # Risk metrics table
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS risk_metrics (
                    id SERIAL PRIMARY KEY,
                    token_address VARCHAR(255) NOT NULL,
                    chain_id VARCHAR(50) NOT NULL,
                    rug_pull_risk DECIMAL(5, 2) NOT NULL,
                    liquidity_risk DECIMAL(5, 2),
                    volume_risk DECIMAL(5, 2),
                    holder_risk DECIMAL(5, 2),
                    contract_risk DECIMAL(5, 2),
                    age_risk DECIMAL(5, 2),
                    is_high_risk BOOLEAN DEFAULT FALSE,
                    risk_factors TEXT[],
                    calculated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    expires_at TIMESTAMP,
                    UNIQUE(token_address, chain_id)
                )
            """)
            
            # Wallet clusters table
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS wallet_clusters (
                    id SERIAL PRIMARY KEY,
                    cluster_id VARCHAR(100) NOT NULL,
                    token_address VARCHAR(255) NOT NULL,
                    chain_id VARCHAR(50) NOT NULL,
                    wallets TEXT[] NOT NULL,
                    total_balance_usd DECIMAL(32, 18),
                    first_transaction TIMESTAMP,
                    last_transaction TIMESTAMP,
                    common_transactions INTEGER,
                    suspicion_score DECIMAL(5, 2),
                    cluster_type VARCHAR(50),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(cluster_id)
                )
            """)
            
            # Volume anomalies table
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS volume_anomalies (
                    id SERIAL PRIMARY KEY,
                    token_address VARCHAR(255) NOT NULL,
                    chain_id VARCHAR(50) NOT NULL,
                    anomaly_type VARCHAR(50) NOT NULL,
                    detected_volume DECIMAL(32, 18),
                    expected_volume DECIMAL(32, 18),
                    deviation_percent DECIMAL(10, 2),
                    confidence_score DECIMAL(5, 2),
                    evidence TEXT[],
                    detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Transaction history for cluster detection
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS wallet_transactions (
                    id SERIAL PRIMARY KEY,
                    wallet_address VARCHAR(255) NOT NULL,
                    token_address VARCHAR(255) NOT NULL,
                    chain_id VARCHAR(50) NOT NULL,
                    transaction_hash VARCHAR(255) NOT NULL,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    amount_usd DECIMAL(32, 18),
                    transaction_type VARCHAR(50),
                    funding_source VARCHAR(255)
                )
            """)
            
            # Create indexes
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_risk_metrics_token 
                ON risk_metrics(token_address, chain_id)
            """)
            
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_risk_metrics_risk 
                ON risk_metrics(rug_pull_risk DESC)
            """)
            
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_wallet_clusters_token 
                ON wallet_clusters(token_address, chain_id)
            """)
            
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_volume_anomalies_token 
                ON volume_anomalies(token_address, chain_id, detected_at DESC)
            """)
            
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_wallet_txns_address 
                ON wallet_transactions(wallet_address, token_address)
            """)
            
            logger.info("RiskDB tables created")
    
    async def store_risk_metrics(self, metrics: RiskMetrics) -> bool:
        """Store or update risk metrics for a token"""
        async with self.db_pool.acquire() as conn:
            try:
                risk_factors_str = "{" + ",".join(metrics.risk_factors) + "}" if metrics.risk_factors else "{}"
                
                await conn.execute("""
                    INSERT INTO risk_metrics (
                        token_address, chain_id, rug_pull_risk,
                        liquidity_risk, volume_risk, holder_risk,
                        contract_risk, age_risk, is_high_risk,
                        risk_factors, calculated_at, expires_at
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
                    ON CONFLICT (token_address, chain_id) DO UPDATE SET
                        rug_pull_risk = EXCLUDED.rug_pull_risk,
                        liquidity_risk = EXCLUDED.liquidity_risk,
                        volume_risk = EXCLUDED.volume_risk,
                        holder_risk = EXCLUDED.holder_risk,
                        contract_risk = EXCLUDED.contract_risk,
                        age_risk = EXCLUDED.age_risk,
                        is_high_risk = EXCLUDED.is_high_risk,
                        risk_factors = EXCLUDED.risk_factors,
                        calculated_at = EXCLUDED.calculated_at,
                        expires_at = EXCLUDED.expires_at
                """,
                    metrics.token_address,
                    metrics.chain_id,
                    metrics.rug_pull_risk,
                    metrics.liquidity_risk,
                    metrics.volume_risk,
                    metrics.holder_risk,
                    metrics.contract_risk,
                    metrics.age_risk,
                    metrics.is_high_risk,
                    risk_factors_str,
                    metrics.calculated_at,
                    metrics.expires_at
                )
                
                # Update cache
                cache_key = f"{metrics.token_address}:{metrics.chain_id}"
                self._risk_cache[cache_key] = metrics
                
                # Cache in Redis
                if self.redis_client:
                    await self.redis_client.setex(
                        f"risk:{cache_key}",
                        self.config['cache_ttl_seconds'],
                        str(metrics.to_dict())
                    )
                
                return True
                
            except Exception as e:
                logger.error(f"Error storing risk metrics: {e}")
                return False
    
    async def get_risk_metrics(self, address: str, chain_id: str) -> Optional[RiskMetrics]:
        """Get risk metrics for a token"""
        cache_key = f"{address}:{chain_id}"
        
        # Check memory cache first
        if cache_key in self._risk_cache:
            metrics = self._risk_cache[cache_key]
            if not metrics.expires_at or metrics.expires_at > datetime.now():
                return metrics
        
        # Check Redis
        if self.redis_client:
            try:
                cached = await self.redis_client.get(f"risk:{cache_key}")
                if cached:
                    # Parse cached data (simplified - in production use proper serialization)
                    logger.debug(f"Cache hit for {cache_key}")
            except Exception as e:
                logger.warning(f"Redis error: {e}")
        
        # Query database
        async with self.db_pool.acquire() as conn:
            row = await conn.fetchrow("""
                SELECT * FROM risk_metrics 
                WHERE token_address = $1 AND chain_id = $2
            """, address, chain_id)
            
            if row:
                metrics = RiskMetrics(
                    token_address=row['token_address'],
                    chain_id=row['chain_id'],
                    rug_pull_risk=float(row['rug_pull_risk']),
                    liquidity_risk=float(row.get('liquidity_risk') or 0),
                    volume_risk=float(row.get('volume_risk') or 0),
                    holder_risk=float(row.get('holder_risk') or 0),
                    contract_risk=float(row.get('contract_risk') or 0),
                    age_risk=float(row.get('age_risk') or 0),
                    is_high_risk=row.get('is_high_risk', False),
                    risk_factors=list(row.get('risk_factors', [])),
                    calculated_at=row['calculated_at'],
                    expires_at=row.get('expires_at')
                )
                
                # Update cache
                self._risk_cache[cache_key] = metrics
                return metrics
            
            return None
    
    async def detect_wallet_clusters(
        self, 
        token_address: str, 
        chain_id: str,
        transactions: List[Dict[str, Any]]
    ) -> List[WalletCluster]:
        """
        Detect clusters of newly funded wallets
        
        Args:
            token_address: Token address
            chain_id: Chain ID
            transactions: List of transaction data
            
        Returns:
            List of detected wallet clusters
        """
        clusters = []
        
        # Group wallets by funding source and timing
        wallet_data: Dict[str, Dict[str, Any]] = {}
        
        for txn in transactions:
            wallet = txn.get('buyer', '').lower()
            if not wallet:
                continue
            
            if wallet not in wallet_data:
                wallet_data[wallet] = {
                    'transactions': [],
                    'funding_sources': set(),
                    'total_volume': 0,
                    'first_txn': txn.get('timestamp'),
                    'last_txn': txn.get('timestamp')
                }
            
            wallet_data[wallet]['transactions'].append(txn)
            wallet_data[wallet]['total_volume'] += txn.get('amount_usd', 0)
            
            if txn.get('funding_source'):
                wallet_data[wallet]['funding_sources'].add(txn['funding_source'])
        
        # Find wallets with common characteristics
        wallet_list = list(wallet_data.keys())
        visited = set()
        
        for i, wallet1 in enumerate(wallet_list):
            if wallet1 in visited:
                continue
            
            cluster_wallets = [wallet1]
            visited.add(wallet1)
            
            for wallet2 in wallet_list[i+1:]:
                if wallet2 in visited:
                    continue
                
                # Check for common funding sources
                common_sources = wallet_data[wallet1]['funding_sources'].intersection(
                    wallet_data[wallet2]['funding_sources']
                )
                
                # Check for similar timing
                time_diff = abs(
                    (wallet_data[wallet1]['first_txn'] - wallet_data[wallet2]['first_txn']).total_seconds()
                    if wallet_data[wallet1]['first_txn'] and wallet_data[wallet2]['first_txn']
                    else float('inf')
                )
                
                # Cluster if common funding or very close timing
                if common_sources or (time_diff < 300 and wallet_data[wallet2]['total_volume'] > 100):
                    cluster_wallets.append(wallet2)
                    visited.add(wallet2)
            
            # Create cluster if more than one wallet
            if len(cluster_wallets) > 1:
                total_balance = sum(wallet_data[w]['total_volume'] for w in cluster_wallets)
                
                # Calculate suspicion score
                suspicion_score = min(100, len(cluster_wallets) * 20 + (total_balance / 1000))
                
                cluster_type = 'unknown'
                if len(common_sources) > 0 if 'common_sources' in dir() else False:
                    cluster_type = 'new_funded'
                if total_balance > 10000:
                    cluster_type = 'whale_cluster'
                
                cluster = WalletCluster(
                    cluster_id=hashlib.md5(','.join(sorted(cluster_wallets)).encode()).hexdigest()[:16],
                    wallets=cluster_wallets,
                    total_balance_usd=total_balance,
                    first_transaction=min(wallet_data[w]['first_txn'] for w in cluster_wallets if wallet_data[w]['first_txn']),
                    last_transaction=max(wallet_data[w]['last_txn'] for w in cluster_wallets if wallet_data[w]['last_txn']),
                    common_transactions=len(cluster_wallets),
                    suspicion_score=suspicion_score,
                    cluster_type=cluster_type
                )
                
                if suspicion_score >= self.config['min_cluster_suspicion_score']:
                    clusters.append(cluster)
                    await self._store_cluster(cluster, token_address, chain_id)
        
        return clusters
    
    async def _store_cluster(self, cluster: WalletCluster, token_address: str, chain_id: str):
        """Store wallet cluster in database"""
        async with self.db_pool.acquire() as conn:
            await conn.execute("""
                INSERT INTO wallet_clusters (
                    cluster_id, token_address, chain_id, wallets,
                    total_balance_usd, first_transaction, last_transaction,
                    common_transactions, suspicion_score, cluster_type
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                ON CONFLICT (cluster_id) DO UPDATE SET
                    suspicion_score = EXCLUDED.suspicion_score,
                    total_balance_usd = EXCLUDED.total_balance_usd
            """,
                cluster.cluster_id,
                token_address,
                chain_id,
                cluster.wallets,
                cluster.total_balance_usd,
                cluster.first_transaction,
                cluster.last_transaction,
                cluster.common_transactions,
                cluster.suspicion_score,
                cluster.cluster_type
            )
    
    async def detect_fake_volume(
        self,
        token_address: str,
        chain_id: str,
        current_volume: float,
        historical_volumes: List[float],
        liquidity: float
    ) -> Optional[VolumeAnomaly]:
        """Detect fake/wash trading volume"""
        if not historical_volumes or len(historical_volumes) < 3:
            return None
        
        # Calculate expected volume
        avg_volume = statistics.mean(historical_volumes)
        std_volume = statistics.stdev(historical_volumes) if len(historical_volumes) > 1 else avg_volume * 0.5
        
        # Check for unusual spike
        deviation = ((current_volume - avg_volume) / avg_volume * 100) if avg_volume > 0 else 0
        
        evidence = []
        anomaly_type = 'unusual_spike'
        confidence = 50.0
        
        # Very high deviation
        if deviation > self.config['volume_deviation_threshold']:
            evidence.append(f"Volume {deviation:.0f}% above average")
            confidence += 20
        
        # Volume much higher than liquidity (potential wash trading)
        if liquidity > 0:
            vol_liq_ratio = current_volume / liquidity
            if vol_liq_ratio > 10:
                evidence.append(f"Volume/Liquidity ratio too high: {vol_liq_ratio:.1f}")
                anomaly_type = 'wash_trading'
                confidence += 25
        
        # Check for round number patterns (common in fake volume)
        if current_volume > 0:
            # Simplified pattern detection
            if str(current_volume).endswith('000') or str(current_volume).endswith('0000'):
                evidence.append("Suspicious round number volume")
                confidence += 15
        
        if confidence >= 70:
            anomaly = VolumeAnomaly(
                token_address=token_address,
                chain_id=chain_id,
                anomaly_type=anomaly_type,
                detected_volume=current_volume,
                expected_volume=avg_volume,
                deviation_percent=deviation,
                confidence_score=min(100, confidence),
                evidence=evidence
            )
            
            await self._store_volume_anomaly(anomaly)
            return anomaly
        
        return None
    
    async def _store_volume_anomaly(self, anomaly: VolumeAnomaly):
        """Store volume anomaly in database"""
        async with self.db_pool.acquire() as conn:
            evidence_str = "{" + ",".join(anomaly.evidence) + "}" if anomaly.evidence else "{}"
            
            await conn.execute("""
                INSERT INTO volume_anomalies (
                    token_address, chain_id, anomaly_type,
                    detected_volume, expected_volume, deviation_percent,
                    confidence_score, evidence
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            """,
                anomaly.token_address,
                anomaly.chain_id,
                anomaly.anomaly_type,
                anomaly.detected_volume,
                anomaly.expected_volume,
                anomaly.deviation_percent,
                anomaly.confidence_score,
                evidence_str
            )
    
    async def calculate_rug_pull_risk(
        self,
        token_address: str,
        chain_id: str,
        token_data: Dict[str, Any],
        wallet_clusters: List[WalletCluster],
        volume_anomalies: List[VolumeAnomaly]
    ) -> RiskMetrics:
        """
        Calculate comprehensive rug pull risk score
        
        Args:
            token_address: Token address
            chain_id: Chain ID  
            token_data: Token information
            wallet_clusters: Detected wallet clusters
            volume_anomalies: Detected volume anomalies
            
        Returns:
            RiskMetrics with calculated risk scores
        """
        risk_factors = []
        
        # Liquidity risk (0-25)
        liquidity = token_data.get('liquidity_usd', 0)
        liquidity_risk = 25.0
        if liquidity > 100000:
            liquidity_risk = 5
        elif liquidity > 50000:
            liquidity_risk = 10
        elif liquidity > 10000:
            liquidity_risk = 15
        else:
            liquidity_risk = 25
            risk_factors.append("Very low liquidity")
        
        # Volume risk (0-25)
        volume_risk = min(25, len(volume_anomalies) * 10)
        if volume_anomalies:
            risk_factors.append(f"{len(volume_anomalies)} volume anomalies detected")
        
        # Holder risk (0-25)
        holder_risk = min(25, sum(c.suspicion_score for c in wallet_clusters) / max(len(wallet_clusters), 1))
        if wallet_clusters:
            risk_factors.append(f"{len(wallet_clusters)} suspicious wallet clusters")
        
        # Contract risk (placeholder - integrate with RugCheck)
        contract_risk = token_data.get('contract_risk', 10.0)
        
        # Age risk (0-25)
        created_at = token_data.get('created_at')
        age_risk = 25.0
        if created_at:
            age_hours = (datetime.now() - created_at).total_seconds() / 3600
            if age_hours > 168:  # > 1 week
                age_risk = 5
            elif age_hours > 24:
                age_risk = 10
            elif age_hours > 1:
                age_risk = 20
            else:
                age_risk = 25
                risk_factors.append("Very new token")
        else:
            age_risk = 15
        
        # Calculate total rug pull risk (weighted average)
        rug_pull_risk = (
            liquidity_risk * 0.25 +
            volume_risk * 0.25 +
            holder_risk * 0.25 +
            contract_risk * 0.15 +
            age_risk * 0.10
        )
        
        # Determine if high risk
        is_high_risk = rug_pull_risk >= self.config['high_risk_threshold']
        
        metrics = RiskMetrics(
            token_address=token_address,
            chain_id=chain_id,
            rug_pull_risk=rug_pull_risk,
            liquidity_risk=liquidity_risk,
            volume_risk=volume_risk,
            holder_risk=holder_risk,
            contract_risk=contract_risk,
            age_risk=age_risk,
            wallet_clusters=wallet_clusters,
            volume_anomalies=volume_anomalies,
            is_high_risk=is_high_risk,
            risk_factors=risk_factors,
            calculated_at=datetime.now(),
            expires_at=datetime.now() + timedelta(minutes=5)
        )
        
        # Store in database
        await self.store_risk_metrics(metrics)
        
        return metrics
    
    async def get_high_risk_tokens(self, limit: int = 100) -> List[RiskMetrics]:
        """Get tokens with high rug pull risk"""
        async with self.db_pool.acquire() as conn:
            rows = await conn.fetch("""
                SELECT * FROM risk_metrics 
                WHERE is_high_risk = TRUE 
                ORDER BY rug_pull_risk DESC
                LIMIT $1
            """, limit)
            
            return [
                RiskMetrics(
                    token_address=row['token_address'],
                    chain_id=row['chain_id'],
                    rug_pull_risk=float(row['rug_pull_risk']),
                    liquidity_risk=float(row.get('liquidity_risk') or 0),
                    volume_risk=float(row.get('volume_risk') or 0),
                    holder_risk=float(row.get('holder_risk') or 0),
                    contract_risk=float(row.get('contract_risk') or 0),
                    age_risk=float(row.get('age_risk') or 0),
                    is_high_risk=True,
                    risk_factors=list(row.get('risk_factors', [])),
                    calculated_at=row['calculated_at'],
                    expires_at=row.get('expires_at')
                )
                for row in rows
            ]
    
    async def cleanup_old_data(self, days: int = 7):
        """Clean up old data"""
        cutoff = datetime.now() - timedelta(days=days)
        
        async with self.db_pool.acquire() as conn:
            # Clean old volume anomalies
            await conn.execute("""
                DELETE FROM volume_anomalies WHERE detected_at < $1
            """, cutoff)
            
            # Clean expired risk metrics
            await conn.execute("""
                DELETE FROM risk_metrics WHERE expires_at < $1
            """, cutoff)
            
            logger.info(f"Cleaned up data older than {days} days")
    
    async def get_stats(self) -> Dict[str, Any]:
        """Get RiskDB statistics"""
        async with self.db_pool.acquire() as conn:
            total_metrics = await conn.fetchval("SELECT COUNT(*) FROM risk_metrics")
            high_risk_count = await conn.fetchval(
                "SELECT COUNT(*) FROM risk_metrics WHERE is_high_risk = TRUE"
            )
            total_clusters = await conn.fetchval("SELECT COUNT(*) FROM wallet_clusters")
            total_anomalies = await conn.fetchval("SELECT COUNT(*) FROM volume_anomalies")
            
            return {
                'total_metrics': total_metrics,
                'high_risk_tokens': high_risk_count,
                'wallet_clusters': total_clusters,
                'volume_anomalies': total_anomalies,
                'cache_size': len(self._risk_cache),
                'initialized': self._initialized
            }


async def main():
    """Example usage"""
    print("RiskDB module ready. Configure your database connection to use.")
    print("Requires PostgreSQL and optionally Redis for caching.")


if __name__ == "__main__":
    asyncio.run(main())
