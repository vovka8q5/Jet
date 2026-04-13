"""
Analytics Module with Hidden Data Detection
Uses DexScreener hidden fields for custom filters, insider wallet detection, 
blacklist enforcement, and SECRET metadata display
"""

import asyncio
import logging
from typing import Optional, List, Dict, Any, Set
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

logger = logging.getLogger(__name__)


class RiskLevel(Enum):
    """Risk level enumeration"""
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


@dataclass
class InsiderWallet:
    """Represents a suspected insider wallet"""
    address: str
    first_transaction: datetime
    total_transactions: int
    total_volume_usd: float
    profit_loss_usd: float
    suspicion_score: float  # 0-100
    reasons: List[str] = field(default_factory=list)


@dataclass
class TokenAnalysis:
    """Complete token analysis result"""
    address: str
    chain_id: str
    symbol: str
    name: str
    
    # Basic metrics
    price_usd: float
    market_cap: float
    liquidity_usd: float
    volume_24h: float
    
    # Risk assessment
    risk_level: RiskLevel
    risk_score: float  # 0-100
    risk_factors: List[str] = field(default_factory=list)
    
    # Insider detection
    insider_wallets: List[InsiderWallet] = field(default_factory=list)
    insider_holdings_percent: float = 0.0
    
    # Blacklist status
    is_blacklisted: bool = False
    blacklist_reasons: List[str] = field(default_factory=list)
    
    # Secret metadata
    secret_metadata: Dict[str, Any] = field(default_factory=dict)
    
    # Filters applied
    filters_passed: Dict[str, bool] = field(default_factory=dict)
    
    # Timestamp
    analyzed_at: datetime = field(default_factory=datetime.now)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            'address': self.address,
            'chain_id': self.chain_id,
            'symbol': self.symbol,
            'name': self.name,
            'price_usd': self.price_usd,
            'market_cap': self.market_cap,
            'liquidity_usd': self.liquidity_usd,
            'volume_24h': self.volume_24h,
            'risk_level': self.risk_level.value,
            'risk_score': self.risk_score,
            'risk_factors': self.risk_factors,
            'insider_wallets_count': len(self.insider_wallets),
            'insider_holdings_percent': self.insider_holdings_percent,
            'is_blacklisted': self.is_blacklisted,
            'blacklist_reasons': self.blacklist_reasons,
            'secret_metadata': self.secret_metadata,
            'filters_passed': self.filters_passed,
            'analyzed_at': self.analyzed_at.isoformat()
        }


class AnalyticsEngine:
    """
    Analytics engine for token analysis with hidden data detection
    """
    
    def __init__(self):
        # Configuration thresholds
        self.config = {
            # Liquidity thresholds
            'min_liquidity_usd': 10000,
            'max_liquidity_concentration': 0.5,  # 50%
            
            # Volume thresholds
            'min_volume_24h': 50000,
            'volume_liquidity_ratio_max': 10.0,
            
            # Price change thresholds
            'max_price_change_24h': 500.0,  # 500%
            
            # Market cap thresholds
            'min_market_cap': 50000,
            'max_fdv_market_cap_ratio': 3.0,
            
            # Insider detection
            'insider_profit_threshold_usd': 10000,
            'insider_transaction_min': 5,
            'insider_suspicion_threshold': 70.0,
            
            # Age thresholds
            'min_token_age_hours': 1,
            'new_token_risk_multiplier': 2.0,
        }
        
        # Blacklist storage (in production, use database)
        self._blacklist: Set[str] = set()
        self._blacklist_reasons: Dict[str, List[str]] = {}
        
        # Known insider wallets (in production, use database)
        self._known_insiders: Set[str] = set()
        
        # Secret metadata cache
        self._secret_metadata_cache: Dict[str, Dict[str, Any]] = {}
    
    def add_to_blacklist(self, address: str, reason: str):
        """Add address to blacklist"""
        self._blacklist.add(address.lower())
        if address.lower() not in self._blacklist_reasons:
            self._blacklist_reasons[address.lower()] = []
        self._blacklist_reasons[address.lower()].append(reason)
        logger.warning(f"Added {address} to blacklist: {reason}")
    
    def remove_from_blacklist(self, address: str):
        """Remove address from blacklist"""
        self._blacklist.discard(address.lower())
        self._blacklist_reasons.pop(address.lower(), None)
        logger.info(f"Removed {address} from blacklist")
    
    def add_known_insider(self, address: str):
        """Mark address as known insider"""
        self._known_insiders.add(address.lower())
        logger.info(f"Marked {address} as known insider")
    
    def set_secret_metadata(self, address: str, metadata: Dict[str, Any]):
        """Set secret metadata for a token"""
        self._secret_metadata_cache[address.lower()] = metadata
        logger.debug(f"Set secret metadata for {address}")
    
    async def analyze_token(self, token_data: Dict[str, Any]) -> TokenAnalysis:
        """
        Perform comprehensive token analysis
        
        Args:
            token_data: Token data from DexScreener API
            
        Returns:
            TokenAnalysis object with complete analysis
        """
        address = token_data.get('address', '').lower()
        chain_id = token_data.get('chain_id', '')
        
        # Initialize analysis
        analysis = TokenAnalysis(
            address=address,
            chain_id=chain_id,
            symbol=token_data.get('symbol', 'UNKNOWN'),
            name=token_data.get('name', 'Unknown'),
            price_usd=token_data.get('price_usd', 0.0),
            market_cap=token_data.get('market_cap', 0.0),
            liquidity_usd=token_data.get('liquidity_usd', 0.0),
            volume_24h=token_data.get('volume_24h', 0.0),
            risk_level=RiskLevel.LOW,
            risk_score=0.0
        )
        
        # Apply filters
        await self._apply_filters(analysis, token_data)
        
        # Check blacklist
        self._check_blacklist(analysis)
        
        # Detect insider wallets (simplified - needs on-chain data)
        await self._detect_insiders(analysis, token_data)
        
        # Calculate risk score
        self._calculate_risk_score(analysis, token_data)
        
        # Add secret metadata
        self._add_secret_metadata(analysis)
        
        return analysis
    
    async def _apply_filters(self, analysis: TokenAnalysis, token_data: Dict[str, Any]):
        """Apply custom filters to token"""
        config = self.config
        
        # Liquidity filter
        analysis.filters_passed['min_liquidity'] = (
            analysis.liquidity_usd >= config['min_liquidity_usd']
        )
        
        # Volume filter
        analysis.filters_passed['min_volume'] = (
            analysis.volume_24h >= config['min_volume_24h']
        )
        
        # Market cap filter
        analysis.filters_passed['min_market_cap'] = (
            analysis.market_cap >= config['min_market_cap']
        )
        
        # FDV/MC ratio filter
        fdv = token_data.get('fdv', 0)
        if fdv > 0 and analysis.market_cap > 0:
            ratio = fdv / analysis.market_cap
            analysis.filters_passed['fdv_mc_ratio'] = (
                ratio <= config['max_fdv_market_cap_ratio']
            )
        else:
            analysis.filters_passed['fdv_mc_ratio'] = True
        
        # Price change filter
        price_change_24h = abs(token_data.get('price_change_24h', 0))
        analysis.filters_passed['price_change'] = (
            price_change_24h <= config['max_price_change_24h']
        )
        
        # Volume/Liquidity ratio filter
        if analysis.liquidity_usd > 0:
            vol_liq_ratio = analysis.volume_24h / analysis.liquidity_usd
            analysis.filters_passed['volume_liquidity_ratio'] = (
                vol_liq_ratio <= config['volume_liquidity_ratio_max']
            )
        else:
            analysis.filters_passed['volume_liquidity_ratio'] = False
        
        # Token age filter
        created_at = token_data.get('created_at')
        if created_at:
            age_hours = (datetime.now() - created_at).total_seconds() / 3600
            analysis.filters_passed['min_age'] = (
                age_hours >= config['min_token_age_hours']
            )
        else:
            analysis.filters_passed['min_age'] = True
        
        logger.debug(f"Filters applied for {analysis.symbol}: {analysis.filters_passed}")
    
    def _check_blacklist(self, analysis: TokenAnalysis):
        """Check if token is blacklisted"""
        if analysis.address in self._blacklist:
            analysis.is_blacklisted = True
            analysis.blacklist_reasons = self._blacklist_reasons.get(
                analysis.address, ['Unknown reason']
            )
            analysis.risk_level = RiskLevel.CRITICAL
            logger.warning(f"Token {analysis.address} is blacklisted")
    
    async def _detect_insiders(self, analysis: TokenAnalysis, token_data: Dict[str, Any]):
        """
        Detect potential insider wallets
        
        Note: This is a simplified implementation. Real insider detection
        requires on-chain transaction analysis which should be implemented
        separately with blockchain RPC access.
        """
        # Check if any known insiders are associated with this token
        # In production, this would query on-chain data
        
        holder_data = token_data.get('holders', [])
        insider_count = 0
        total_insider_holdings = 0
        
        for holder in holder_data:
            holder_address = holder.get('address', '').lower()
            
            # Check against known insiders
            if holder_address in self._known_insiders:
                insider_count += 1
                total_insider_holdings += holder.get('percentage', 0)
                
                insider_wallet = InsiderWallet(
                    address=holder_address,
                    first_transaction=datetime.now(),
                    total_transactions=holder.get('transactions', 0),
                    total_volume_usd=holder.get('volume_usd', 0),
                    profit_loss_usd=0,
                    suspicion_score=100.0,
                    reasons=['Known insider wallet']
                )
                analysis.insider_wallets.append(insider_wallet)
        
        # Calculate insider holdings percentage
        if holder_data:
            analysis.insider_holdings_percent = total_insider_holdings
        
        # Flag high insider concentration
        if analysis.insider_holdings_percent > 20:  # More than 20% held by insiders
            analysis.risk_factors.append(
                f"High insider concentration: {analysis.insider_holdings_percent:.1f}%"
            )
    
    def _calculate_risk_score(self, analysis: TokenAnalysis, token_data: Dict[str, Any]):
        """Calculate overall risk score (0-100)"""
        risk_score = 0.0
        risk_factors = []
        
        config = self.config
        
        # Low liquidity risk
        if analysis.liquidity_usd < config['min_liquidity_usd']:
            risk_score += 20
            risk_factors.append("Low liquidity")
        elif analysis.liquidity_usd < config['min_liquidity_usd'] * 5:
            risk_score += 10
            risk_factors.append("Moderate liquidity")
        
        # High volume/liquidity ratio (potential wash trading)
        if analysis.liquidity_usd > 0:
            vol_liq_ratio = analysis.volume_24h / analysis.liquidity_usd
            if vol_liq_ratio > config['volume_liquidity_ratio_max']:
                risk_score += 25
                risk_factors.append("Suspicious volume/liquidity ratio")
            elif vol_liq_ratio > config['volume_liquidity_ratio_max'] / 2:
                risk_score += 10
                risk_factors.append("Elevated volume/liquidity ratio")
        
        # Extreme price changes
        price_change_24h = abs(token_data.get('price_change_24h', 0))
        if price_change_24h > 200:
            risk_score += 15
            risk_factors.append("Extreme price volatility")
        elif price_change_24h > 100:
            risk_score += 8
            risk_factors.append("High price volatility")
        
        # High FDV/MC ratio
        fdv = token_data.get('fdv', 0)
        if fdv > 0 and analysis.market_cap > 0:
            ratio = fdv / analysis.market_cap
            if ratio > config['max_fdv_market_cap_ratio']:
                risk_score += 15
                risk_factors.append("High FDV/MC ratio (potential dump)")
        
        # New token risk
        created_at = token_data.get('created_at')
        if created_at:
            age_hours = (datetime.now() - created_at).total_seconds() / 3600
            if age_hours < 1:
                risk_score *= config['new_token_risk_multiplier']
                risk_factors.append("Very new token (< 1 hour)")
            elif age_hours < 24:
                risk_score += 10
                risk_factors.append("New token (< 24 hours)")
        
        # Insider concentration
        if analysis.insider_holdings_percent > 20:
            risk_score += 20
        elif analysis.insider_holdings_percent > 10:
            risk_score += 10
        
        # Filter failures
        failed_filters = sum(1 for passed in analysis.filters_passed.values() if not passed)
        risk_score += failed_filters * 5
        
        # Blacklist (already handled, but ensure max risk)
        if analysis.is_blacklisted:
            risk_score = 100
        
        # Cap at 100
        risk_score = min(100, risk_score)
        analysis.risk_score = risk_score
        analysis.risk_factors = risk_factors
        
        # Determine risk level
        if risk_score >= 75:
            analysis.risk_level = RiskLevel.CRITICAL
        elif risk_score >= 50:
            analysis.risk_level = RiskLevel.HIGH
        elif risk_score >= 25:
            analysis.risk_level = RiskLevel.MEDIUM
        else:
            analysis.risk_level = RiskLevel.LOW
        
        logger.info(
            f"Risk assessment for {analysis.symbol}: "
            f"Score={risk_score:.1f}, Level={analysis.risk_level.value}"
        )
    
    def _add_secret_metadata(self, analysis: TokenAnalysis):
        """Add secret metadata if available"""
        if analysis.address in self._secret_metadata_cache:
            analysis.secret_metadata = self._secret_metadata_cache[analysis.address]
    
    def get_tokens_passing_filters(
        self, 
        analyses: List[TokenAnalysis],
        require_all: bool = True
    ) -> List[TokenAnalysis]:
        """
        Filter tokens that pass all or any filters
        
        Args:
            analyses: List of token analyses
            require_all: If True, require all filters to pass. If False, any filter pass.
            
        Returns:
            Filtered list of analyses
        """
        filtered = []
        
        for analysis in analyses:
            if analysis.is_blacklisted:
                continue
            
            passed_count = sum(1 for v in analysis.filters_passed.values() if v)
            total_count = len(analysis.filters_passed)
            
            if require_all:
                if passed_count == total_count:
                    filtered.append(analysis)
            else:
                if passed_count > 0:
                    filtered.append(analysis)
        
        return filtered
    
    def get_high_risk_tokens(self, analyses: List[TokenAnalysis]) -> List[TokenAnalysis]:
        """Get tokens with HIGH or CRITICAL risk level"""
        return [
            a for a in analyses 
            if a.risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL)
        ]
    
    def get_safe_tokens(
        self, 
        analyses: List[TokenAnalysis],
        max_risk_score: float = 30.0
    ) -> List[TokenAnalysis]:
        """Get tokens with risk score below threshold"""
        return [
            a for a in analyses 
            if a.risk_score <= max_risk_score and not a.is_blacklisted
        ]


async def main():
    """Example usage"""
    engine = AnalyticsEngine()
    
    # Example token data
    token_data = {
        'address': '0x1234567890abcdef1234567890abcdef12345678',
        'chain_id': 'ethereum',
        'symbol': 'EXAMPLE',
        'name': 'Example Token',
        'price_usd': 0.001,
        'market_cap': 100000,
        'liquidity_usd': 50000,
        'volume_24h': 200000,
        'fdv': 500000,
        'price_change_24h': 50.0,
        'created_at': datetime.now() - timedelta(hours=2),
        'holders': []
    }
    
    # Analyze token
    analysis = await engine.analyze_token(token_data)
    
    print(f"\nToken Analysis: {analysis.symbol}")
    print(f"Risk Score: {analysis.risk_score:.1f}")
    print(f"Risk Level: {analysis.risk_level.value}")
    print(f"Filters Passed: {analysis.filters_passed}")
    print(f"Risk Factors: {analysis.risk_factors}")
    print(f"Is Blacklisted: {analysis.is_blacklisted}")


if __name__ == "__main__":
    asyncio.run(main())
