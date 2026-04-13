"""
External Integrations Module
Integrates RugCheck.xyz and Bubblemaps APIs for contract verification 
and holder cluster analysis
"""

import asyncio
import logging
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

import aiohttp
from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)


class ContractRating(Enum):
    """Contract safety rating"""
    GOOD = "GOOD"
    WARNING = "WARNING"
    DANGER = "DANGER"
    UNKNOWN = "UNKNOWN"


@dataclass
class RugCheckResult:
    """Result from RugCheck.xyz API"""
    token_address: str
    chain_id: str
    rating: ContractRating
    score: int  # 0-100
    risks: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[Dict[str, Any]] = field(default_factory=list)
    is_verified: bool = False
    is_honeypot: bool = False
    can_sell: bool = True
    buy_tax: float = 0.0
    sell_tax: float = 0.0
    liquidity_locked: bool = False
    liquidity_lock_percent: float = 0.0
    ownership_renounced: bool = False
    mint_function: bool = False
    proxy_contract: bool = False
    hidden_owner: bool = False
    selfdestruct: bool = False
    external_call: bool = False
    analyzed_at: datetime = field(default_factory=datetime.now)
    
    def is_safe(self) -> bool:
        """Check if contract is safe to trade"""
        return (
            self.rating == ContractRating.GOOD and
            not self.is_honeypot and
            self.can_sell and
            self.score >= 70
        )
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'token_address': self.token_address,
            'chain_id': self.chain_id,
            'rating': self.rating.value,
            'score': self.score,
            'risks_count': len(self.risks),
            'warnings_count': len(self.warnings),
            'is_verified': self.is_verified,
            'is_honeypot': self.is_honeypot,
            'can_sell': self.can_sell,
            'buy_tax': self.buy_tax,
            'sell_tax': self.sell_tax,
            'liquidity_locked': self.liquidity_locked,
            'liquidity_lock_percent': self.liquidity_lock_percent,
            'ownership_renounced': self.ownership_renounced,
            'mint_function': self.mint_function,
            'proxy_contract': self.proxy_contract,
            'hidden_owner': self.hidden_owner,
            'selfdestruct': self.selfdestruct,
            'external_call': self.external_call,
            'is_safe': self.is_safe(),
            'analyzed_at': self.analyzed_at.isoformat()
        }


@dataclass
class BubblemapsHolder:
    """Represents a token holder from Bubblemaps"""
    address: str
    balance: float
    percentage: float
    is_contract: bool
    label: Optional[str] = None
    tags: List[str] = field(default_factory=list)
    cluster_id: Optional[str] = None


@dataclass
class BubblemapsCluster:
    """Represents a cluster of connected wallets"""
    cluster_id: str
    holders: List[str]
    total_balance: float
    total_percentage: float
    connections: int
    suspicion_level: str  # 'low', 'medium', 'high'
    risk_score: float  # 0-100
    flags: List[str] = field(default_factory=list)


@dataclass
class BubblemapsResult:
    """Result from Bubblemaps API"""
    token_address: str
    chain_id: str
    total_holders: int
    top_holders: List[BubblemapsHolder] = field(default_factory=list)
    clusters: List[BubblemapsCluster] = field(default_factory=list)
    concentration_risk: float = 0.0  # 0-100
    top_10_concentration: float = 0.0
    top_50_concentration: float = 0.0
    suspicious_clusters: int = 0
    flags: List[str] = field(default_factory=list)
    analyzed_at: datetime = field(default_factory=datetime.now)
    
    def has_high_concentration(self, threshold: float = 30.0) -> bool:
        """Check if top holders have high concentration"""
        return self.top_10_concentration > threshold
    
    def has_suspicious_clusters(self) -> bool:
        """Check if there are suspicious clusters"""
        return self.suspicious_clusters > 0
    
    def is_safe(self) -> bool:
        """Check if holder distribution is safe"""
        return (
            not self.has_high_concentration(40.0) and
            not self.has_suspicious_clusters() and
            self.concentration_risk < 50
        )
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'token_address': self.token_address,
            'chain_id': self.chain_id,
            'total_holders': self.total_holders,
            'top_holders_count': len(self.top_holders),
            'clusters_count': len(self.clusters),
            'concentration_risk': self.concentration_risk,
            'top_10_concentration': self.top_10_concentration,
            'top_50_concentration': self.top_50_concentration,
            'suspicious_clusters': self.suspicious_clusters,
            'flags': self.flags,
            'has_high_concentration': self.has_high_concentration(),
            'has_suspicious_clusters': self.has_suspicious_clusters(),
            'is_safe': self.is_safe(),
            'analyzed_at': self.analyzed_at.isoformat()
        }


class RugCheckClient:
    """Client for RugCheck.xyz API"""
    
    BASE_URL = "https://api.rugcheck.xyz"
    
    def __init__(self, session: Optional[aiohttp.ClientSession] = None):
        self.session = session or aiohttp.ClientSession()
    
    async def close(self):
        """Close HTTP session"""
        if self.session and not self.session.closed:
            await self.session.close()
    
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    async def analyze_token(self, token_address: str, chain_id: str = 'solana') -> Optional[RugCheckResult]:
        """
        Analyze token contract using RugCheck
        
        Args:
            token_address: Token contract address
            chain_id: Blockchain ID (solana, ethereum, bsc, etc.)
            
        Returns:
            RugCheckResult with analysis
        """
        try:
            # RugCheck API endpoint varies by chain
            if chain_id.lower() == 'solana':
                url = f"{self.BASE_URL}/v1/tokens/{token_address}/report"
            else:
                # For EVM chains, use appropriate endpoint
                url = f"{self.BASE_URL}/v1/tokens/{chain_id}/{token_address}/report"
            
            async with self.session.get(url) as response:
                if response.status == 404:
                    logger.warning(f"No report found for {token_address}")
                    return RugCheckResult(
                        token_address=token_address,
                        chain_id=chain_id,
                        rating=ContractRating.UNKNOWN,
                        score=50
                    )
                
                response.raise_for_status()
                data = await response.json()
                
                # Parse response
                result = self._parse_response(data, token_address, chain_id)
                logger.info(f"RugCheck analysis for {token_address}: {result.rating.value} (score: {result.score})")
                return result
                
        except Exception as e:
            logger.error(f"RugCheck analysis failed for {token_address}: {e}")
            return RugCheckResult(
                token_address=token_address,
                chain_id=chain_id,
                rating=ContractRating.UNKNOWN,
                score=50
            )
    
    def _parse_response(self, data: Dict[str, Any], token_address: str, chain_id: str) -> RugCheckResult:
        """Parse RugCheck API response"""
        # Extract score and rating
        score = data.get('score', 50)
        
        if score >= 70:
            rating = ContractRating.GOOD
        elif score >= 40:
            rating = ContractRating.WARNING
        else:
            rating = ContractRating.DANGER
        
        # Extract risks and warnings
        risks = data.get('risks', [])
        warnings = data.get('warnings', [])
        
        # Extract token info
        token_info = data.get('tokenMetadata', {})
        
        # Check for specific risk factors
        is_honeypot = any(r.get('name') == 'Honeypot' for r in risks)
        can_sell = not is_honeypot and not any(r.get('name') == 'Cannot Sell' for r in risks)
        
        # Extract tax information
        buy_tax = 0.0
        sell_tax = 0.0
        for risk in risks + warnings:
            if 'tax' in risk.get('name', '').lower():
                # Parse tax values
                pass
        
        # Liquidity lock status
        liquidity_locked = False
        liquidity_lock_percent = 0.0
        lp_info = data.get('lp', {})
        if lp_info:
            liquidity_locked = lp_info.get('locked', False)
            liquidity_lock_percent = lp_info.get('lockPercent', 0.0)
        
        # Ownership status
        ownership_data = data.get('ownership', {})
        ownership_renounced = ownership_data.get('renounced', False)
        hidden_owner = ownership_data.get('hiddenOwner', False)
        
        # Mint function
        mint_function = any(r.get('name') == 'Mint Function' for r in risks)
        
        # Proxy contract
        proxy_contract = any(r.get('name') == 'Proxy' for r in risks)
        
        # Selfdestruct
        selfdestruct = any(r.get('name') == 'Selfdestruct' for r in risks)
        
        # External calls
        external_call = any(r.get('name') == 'External Call' for r in risks)
        
        return RugCheckResult(
            token_address=token_address,
            chain_id=chain_id,
            rating=rating,
            score=score,
            risks=risks,
            warnings=warnings,
            is_verified=token_info.get('verified', False),
            is_honeypot=is_honeypot,
            can_sell=can_sell,
            buy_tax=buy_tax,
            sell_tax=sell_tax,
            liquidity_locked=liquidity_locked,
            liquidity_lock_percent=liquidity_lock_percent,
            ownership_renounced=ownership_renounced,
            mint_function=mint_function,
            proxy_contract=proxy_contract,
            hidden_owner=hidden_owner,
            selfdestruct=selfdestruct,
            external_call=external_call
        )


class BubblemapsClient:
    """Client for Bubblemaps API"""
    
    BASE_URL = "https://api.bubblemaps.io"
    
    def __init__(self, api_key: Optional[str] = None, session: Optional[aiohttp.ClientSession] = None):
        self.session = session or aiohttp.ClientSession()
        self.api_key = api_key
        self._headers = {}
        if api_key:
            self._headers['Authorization'] = f"Bearer {api_key}"
    
    async def close(self):
        """Close HTTP session"""
        if self.session and not self.session.closed:
            await self.session.close()
    
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    async def analyze_holders(self, token_address: str, chain_id: str = 'eth') -> Optional[BubblemapsResult]:
        """
        Analyze token holders using Bubblemaps
        
        Args:
            token_address: Token contract address
            chain_id: Blockchain ID (eth, bsc, sol, etc.)
            
        Returns:
            BubblemapsResult with holder analysis
        """
        try:
            # Map chain IDs
            chain_map = {
                'ethereum': 'eth',
                'bsc': 'bsc',
                'solana': 'sol',
                'polygon': 'matic',
                'arbitrum': 'arb'
            }
            chain = chain_map.get(chain_id.lower(), chain_id.lower())
            
            url = f"{self.BASE_URL}/v2/{chain}/token/{token_address}/holders"
            
            async with self.session.get(url, headers=self._headers) as response:
                if response.status == 404:
                    logger.warning(f"No data found for {token_address} on {chain}")
                    return None
                
                response.raise_for_status()
                data = await response.json()
                
                result = self._parse_response(data, token_address, chain_id)
                logger.info(
                    f"Bubblemaps analysis for {token_address}: "
                    f"{result.total_holders} holders, {len(result.clusters)} clusters"
                )
                return result
                
        except Exception as e:
            logger.error(f"Bubblemaps analysis failed for {token_address}: {e}")
            return None
    
    def _parse_response(self, data: Dict[str, Any], token_address: str, chain_id: str) -> BubblemapsResult:
        """Parse Bubblemaps API response"""
        # Extract holders
        holders_data = data.get('holders', [])
        top_holders = []
        
        for holder in holders_data[:50]:  # Top 50 holders
            h = BubblemapsHolder(
                address=holder.get('address', ''),
                balance=float(holder.get('balance', 0)),
                percentage=float(holder.get('percent', 0)),
                is_contract=holder.get('isContract', False),
                label=holder.get('label'),
                tags=holder.get('tags', []),
                cluster_id=holder.get('clusterId')
            )
            top_holders.append(h)
        
        # Calculate concentrations
        top_10_concentration = sum(h.percentage for h in top_holders[:10])
        top_50_concentration = sum(h.percentage for h in top_holders)
        
        # Extract clusters
        clusters_data = data.get('clusters', [])
        clusters = []
        suspicious_clusters = 0
        
        for cluster in clusters_data:
            cluster_holders = cluster.get('holders', [])
            total_percentage = sum(h.get('percent', 0) for h in cluster_holders)
            
            # Determine suspicion level
            suspicion_level = 'low'
            risk_score = 20.0
            flags = []
            
            if total_percentage > 20:
                suspicion_level = 'high'
                risk_score = 80.0
                flags.append('High concentration')
                suspicious_clusters += 1
            elif total_percentage > 10:
                suspicion_level = 'medium'
                risk_score = 50.0
                flags.append('Medium concentration')
            
            # Check for suspicious patterns
            if len(cluster_holders) > 5:
                flags.append('Large cluster')
                risk_score += 10
            
            c = BubblemapsCluster(
                cluster_id=cluster.get('id', ''),
                holders=[h.get('address') for h in cluster_holders],
                total_balance=sum(float(h.get('balance', 0)) for h in cluster_holders),
                total_percentage=total_percentage,
                connections=cluster.get('connections', 0),
                suspicion_level=suspicion_level,
                risk_score=min(100, risk_score),
                flags=flags
            )
            clusters.append(c)
        
        # Calculate overall concentration risk
        concentration_risk = min(100, top_10_concentration * 2 + suspicious_clusters * 10)
        
        # Generate flags
        flags = []
        if top_10_concentration > 50:
            flags.append('Very high top 10 concentration')
        if top_10_concentration > 30:
            flags.append('High top 10 concentration')
        if suspicious_clusters > 0:
            flags.append(f'{suspicious_clusters} suspicious clusters detected')
        
        return BubblemapsResult(
            token_address=token_address,
            chain_id=chain_id,
            total_holders=data.get('totalHolders', len(holders_data)),
            top_holders=top_holders,
            clusters=clusters,
            concentration_risk=concentration_risk,
            top_10_concentration=top_10_concentration,
            top_50_concentration=top_50_concentration,
            suspicious_clusters=suspicious_clusters,
            flags=flags
        )


class IntegrationService:
    """
    Service that combines RugCheck and Bubblemaps analysis
    Validates tokens before they enter trading queue
    """
    
    def __init__(
        self,
        rugcheck_api_key: Optional[str] = None,
        bubblemaps_api_key: Optional[str] = None
    ):
        self.rugcheck_client = RugCheckClient()
        self.bubblemaps_client = BubblemapsClient(api_key=bubblemaps_api_key)
        
        # Configuration
        self.config = {
            'min_rugcheck_score': 70,
            'max_top10_concentration': 40.0,
            'max_cluster_risk': 50.0,
            'require_good_rating': True,
        }
    
    async def validate_token(
        self,
        token_address: str,
        chain_id: str = 'solana'
    ) -> Dict[str, Any]:
        """
        Comprehensive token validation
        
        Args:
            token_address: Token contract address
            chain_id: Blockchain ID
            
        Returns:
            Validation result with both RugCheck and Bubblemaps analysis
        """
        logger.info(f"Validating token {token_address} on {chain_id}")
        
        # Run both analyses in parallel
        rugcheck_task = self.rugcheck_client.analyze_token(token_address, chain_id)
        bubblemaps_task = self.bubblemaps_client.analyze_holders(token_address, chain_id)
        
        rugcheck_result, bubblemaps_result = await asyncio.gather(
            rugcheck_task,
            bubblemaps_task,
            return_exceptions=True
        )
        
        # Handle exceptions
        if isinstance(rugcheck_result, Exception):
            logger.error(f"RugCheck failed: {rugcheck_result}")
            rugcheck_result = None
        
        if isinstance(bubblemaps_result, Exception):
            logger.error(f"Bubblemaps failed: {bubblemaps_result}")
            bubblemaps_result = None
        
        # Determine overall safety
        contract_safe = False
        holders_safe = False
        overall_safe = False
        rejection_reasons = []
        
        if rugcheck_result:
            contract_safe = rugcheck_result.is_safe()
            if not contract_safe:
                rejection_reasons.append(f"Contract risk: {rugcheck_result.rating.value}")
                if rugcheck_result.is_honeypot:
                    rejection_reasons.append("Honeypot detected")
                if not rugcheck_result.can_sell:
                    rejection_reasons.append("Cannot sell token")
        
        if bubblemaps_result:
            holders_safe = bubblemaps_result.is_safe()
            if not holders_safe:
                rejection_reasons.append(f"Holder concentration risk: {bubblemaps_result.concentration_risk:.1f}%")
                if bubblemaps_result.has_suspicious_clusters():
                    rejection_reasons.append(f"{bubblemaps_result.suspicious_clusters} suspicious clusters")
        
        # Overall safety check
        overall_safe = contract_safe and holders_safe
        
        result = {
            'token_address': token_address,
            'chain_id': chain_id,
            'contract_safe': contract_safe,
            'holders_safe': holders_safe,
            'overall_safe': overall_safe,
            'rejection_reasons': rejection_reasons,
            'rugcheck': rugcheck_result.to_dict() if rugcheck_result else None,
            'bubblemaps': bubblemaps_result.to_dict() if bubblemaps_result else None,
            'validated_at': datetime.now().isoformat()
        }
        
        if overall_safe:
            logger.info(f"✓ Token {token_address} PASSED validation")
        else:
            logger.warning(f"✗ Token {token_address} FAILED validation: {rejection_reasons}")
        
        return result
    
    async def validate_multiple_tokens(
        self,
        tokens: List[Dict[str, str]]
    ) -> List[Dict[str, Any]]:
        """Validate multiple tokens in parallel"""
        tasks = [
            self.validate_token(token['address'], token.get('chain_id', 'solana'))
            for token in tokens
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        validated = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error(f"Validation failed for token {i}: {result}")
                continue
            validated.append(result)
        
        return validated
    
    def filter_safe_tokens(self, validations: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Filter only safe tokens from validation results"""
        return [v for v in validations if v.get('overall_safe', False)]
    
    async def close(self):
        """Close HTTP sessions"""
        await self.rugcheck_client.close()
        await self.bubblemaps_client.close()


async def main():
    """Example usage"""
    service = IntegrationService()
    
    # Example validation
    result = await service.validate_token(
        token_address="DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",  # Bonk token
        chain_id="solana"
    )
    
    print(f"\nValidation Result:")
    print(f"Contract Safe: {result['contract_safe']}")
    print(f"Holders Safe: {result['holders_safe']}")
    print(f"Overall Safe: {result['overall_safe']}")
    
    if result['rejection_reasons']:
        print(f"Rejection Reasons: {result['rejection_reasons']}")
    
    await service.close()


if __name__ == "__main__":
    asyncio.run(main())
