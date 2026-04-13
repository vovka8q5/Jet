"""
Binance Trading Client Module
Прямая интеграция с Binance API для торговли токенами
"""

import hashlib
import hmac
import time
from typing import Dict, List, Optional, Any
from urllib.parse import urlencode
import aiohttp
from loguru import logger


class BinanceClient:
    """Асинхронный клиент для Binance API"""
    
    def __init__(self, api_key: str, api_secret: str, testnet: bool = False):
        self.api_key = api_key
        self.api_secret = api_secret
        self.testnet = testnet
        
        if testnet:
            self.base_url = "https://testnet.binance.vision"
        else:
            self.base_url = "https://api.binance.com"
        
        self.session: Optional[aiohttp.ClientSession] = None
    
    async def _init_session(self):
        """Инициализация HTTP сессии"""
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession(
                headers={"X-MBX-APIKEY": self.api_key},
                timeout=aiohttp.ClientTimeout(total=30)
            )
    
    async def close(self):
        """Закрытие сессии"""
        if self.session and not self.session.closed:
            await self.session.close()
    
    def _generate_signature(self, params: Dict[str, Any]) -> str:
        """Генерация подписи HMAC SHA256"""
        query_string = urlencode(params)
        signature = hmac.new(
            self.api_secret.encode('utf-8'),
            query_string.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
        return signature
    
    def _get_timestamp(self) -> int:
        """Получение текущего времени в миллисекундах"""
        return int(time.time() * 1000)
    
    async def _request(
        self, 
        method: str, 
        endpoint: str, 
        params: Optional[Dict[str, Any]] = None,
        signed: bool = False
    ) -> Dict[str, Any]:
        """Выполнение HTTP запроса к Binance API"""
        await self._init_session()
        
        if params is None:
            params = {}
        
        if signed:
            params['timestamp'] = self._get_timestamp()
            params['signature'] = self._generate_signature(params)
        
        url = f"{self.base_url}{endpoint}"
        
        try:
            async with self.session.request(
                method=method,
                url=url,
                params=params if method == 'GET' else None,
                data=params if method == 'POST' else None
            ) as response:
                result = await response.json()
                
                if response.status != 200:
                    logger.error(f"Binance API Error: {result}")
                    raise Exception(f"Binance API Error: {result}")
                
                return result
                
        except Exception as e:
            logger.error(f"Request failed: {e}")
            raise
    
    # ==================== PUBLIC ENDPOINTS ====================
    
    async def get_exchange_info(self) -> Dict[str, Any]:
        """Получение информации о бирже"""
        return await self._request('GET', '/api/v3/exchangeInfo')
    
    async def get_ticker_price(self, symbol: str) -> Dict[str, Any]:
        """Получение текущей цены токена"""
        return await self._request('GET', '/api/v3/ticker/price', {'symbol': symbol})
    
    async def get_order_book(self, symbol: str, limit: int = 100) -> Dict[str, Any]:
        """Получение стакана заказов"""
        return await self._request('GET', '/api/v3/depth', {'symbol': symbol, 'limit': limit})
    
    async def get_klines(
        self, 
        symbol: str, 
        interval: str = '1m', 
        limit: int = 100
    ) -> List[List[Any]]:
        """Получение свечных данных"""
        params = {'symbol': symbol, 'interval': interval, 'limit': limit}
        return await self._request('GET', '/api/v3/klines', params)
    
    # ==================== ACCOUNT ENDPOINTS ====================
    
    async def get_account(self) -> Dict[str, Any]:
        """Получение информации об аккаунте"""
        return await self._request('GET', '/api/v3/account', signed=True)
    
    async def get_balance(self, asset: str) -> Dict[str, Any]:
        """Получение баланса конкретного актива"""
        account = await self.get_account()
        for balance in account['balances']:
            if balance['asset'] == asset:
                return {
                    'asset': asset,
                    'free': float(balance['free']),
                    'locked': float(balance['locked']),
                    'total': float(balance['free']) + float(balance['locked'])
                }
        return {'asset': asset, 'free': 0, 'locked': 0, 'total': 0}
    
    async def get_open_orders(self, symbol: Optional[str] = None) -> List[Dict[str, Any]]:
        """Получение открытых ордеров"""
        params = {}
        if symbol:
            params['symbol'] = symbol
        return await self._request('GET', '/api/v3/openOrders', params, signed=True)
    
    # ==================== TRADING ENDPOINTS ====================
    
    async def place_market_order(
        self,
        symbol: str,
        side: str,
        quantity: Optional[float] = None,
        quote_order_qty: Optional[float] = None
    ) -> Dict[str, Any]:
        """
        Размещение рыночного ордера
        
        Args:
            symbol: Торговая пара (например, 'BTCUSDT')
            side: 'BUY' или 'SELL'
            quantity: Количество базового актива
            quote_order_qty: Количество котируемого актива (для покупки на сумму)
        """
        params = {
            'symbol': symbol,
            'side': side,
            'type': 'MARKET',
            'newOrderRespType': 'FULL'
        }
        
        if quantity:
            params['quantity'] = quantity
        elif quote_order_qty:
            params['quoteOrderQty'] = quote_order_qty
        else:
            raise ValueError("Must specify either quantity or quote_order_qty")
        
        logger.info(f"Placing market order: {side} {symbol} qty={quantity or quote_order_qty}")
        result = await self._request('POST', '/api/v3/order', params, signed=True)
        
        logger.success(f"Order placed successfully: {result['orderId']}")
        return result
    
    async def place_limit_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        price: float,
        time_in_force: str = 'GTC'
    ) -> Dict[str, Any]:
        """
        Размещение лимитного ордера
        
        Args:
            symbol: Торговая пара
            side: 'BUY' или 'SELL'
            quantity: Количество
            price: Цена
            time_in_force: GTC (Good Till Cancel), IOC, FOK
        """
        params = {
            'symbol': symbol,
            'side': side,
            'type': 'LIMIT',
            'quantity': quantity,
            'price': price,
            'timeInForce': time_in_force,
            'newOrderRespType': 'FULL'
        }
        
        logger.info(f"Placing limit order: {side} {symbol} qty={quantity} price={price}")
        result = await self._request('POST', '/api/v3/order', params, signed=True)
        
        logger.success(f"Limit order placed: {result['orderId']}")
        return result
    
    async def cancel_order(self, symbol: str, order_id: int) -> Dict[str, Any]:
        """Отмена ордера"""
        params = {'symbol': symbol, 'orderId': order_id}
        logger.info(f"Cancelling order {order_id} for {symbol}")
        return await self._request('DELETE', '/api/v3/order', params, signed=True)
    
    async def cancel_all_orders(self, symbol: str) -> List[Dict[str, Any]]:
        """Отмена всех открытых ордеров для пары"""
        params = {'symbol': symbol}
        logger.info(f"Cancelling all orders for {symbol}")
        return await self._request('DELETE', '/api/v3/openOrders', params, signed=True)
    
    async def get_order_status(self, symbol: str, order_id: int) -> Dict[str, Any]:
        """Получение статуса ордера"""
        params = {'symbol': symbol, 'orderId': order_id}
        return await self._request('GET', '/api/v3/order', params, signed=True)
    
    # ==================== ADVANCED TRADING ====================
    
    async def place_oco_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        price: float,
        stop_price: float,
        stop_limit_price: Optional[float] = None,
        stop_limit_time_in_force: str = 'GTC'
    ) -> Dict[str, Any]:
        """
        Размещение OCO (One Cancels Other) ордера
        Полезно для установки тейк-профита и стоп-лосса одновременно
        """
        params = {
            'symbol': symbol,
            'side': side,
            'quantity': quantity,
            'price': price,
            'stopPrice': stop_price,
            'stopLimitTimeInForce': stop_limit_time_in_force,
            'newOrderRespType': 'FULL'
        }
        
        if stop_limit_price:
            params['stopLimitPrice'] = stop_limit_price
        
        logger.info(f"Placing OCO order for {symbol}")
        return await self._request('POST', '/api/v3/order/oco', params, signed=True)
    
    async def get_my_trades(
        self, 
        symbol: str, 
        limit: int = 100,
        start_time: Optional[int] = None,
        end_time: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """Получение истории торговых сделок"""
        params = {'symbol': symbol, 'limit': limit}
        if start_time:
            params['startTime'] = start_time
        if end_time:
            params['endTime'] = end_time
        return await self._request('GET', '/api/v3/myTrades', params, signed=True)
    
    # ==================== UTILITY FUNCTIONS ====================
    
    async def calculate_position_size(
        self,
        symbol: str,
        usdt_amount: float,
        slippage_percent: float = 0.5
    ) -> float:
        """
        Расчёт размера позиции с учётом проскальзывания
        
        Args:
            symbol: Торговая пара
            usdt_amount: Сумма в USDT для инвестиции
            slippage_percent: Допустимое проскальзывание в процентах
        
        Returns:
            Количество базового актива для покупки
        """
        ticker = await self.get_ticker_price(symbol)
        price = float(ticker['price'])
        
        # Учитываем проскальзывание
        adjusted_price = price * (1 + slippage_percent / 100)
        quantity = usdt_amount / adjusted_price
        
        # Округляем до допустимого количества знаков
        exchange_info = await self.get_exchange_info()
        for s in exchange_info['symbols']:
            if s['symbol'] == symbol:
                lot_size_filter = next(
                    (f for f in s['filters'] if f['filterType'] == 'LOT_SIZE'), 
                    None
                )
                if lot_size_filter:
                    step_size = float(lot_size_filter['stepSize'])
                    quantity = round(quantity // step_size * step_size, 8)
                break
        
        return quantity
    
    async def check_trading_enabled(self, symbol: str) -> bool:
        """Проверка, доступна ли торговля для данной пары"""
        exchange_info = await self.get_exchange_info()
        for s in exchange_info['symbols']:
            if s['symbol'] == symbol:
                return s['status'] == 'TRADING'
        return False


class BinanceTradingManager:
    """Менеджер торговли через Binance с управлением рисками"""
    
    def __init__(self, client: BinanceClient, db_connection):
        self.client = client
        self.db = db_connection
        self.max_position_size_usdt = 1000  # Максимальный размер позиции
        self.max_daily_loss_usdt = 500  # Максимальный дневной убыток
        self.daily_pnl = 0.0
    
    async def execute_buy(
        self,
        symbol: str,
        usdt_amount: float,
        token_data: Dict[str, Any],
        risk_score: float
    ) -> Optional[Dict[str, Any]]:
        """
        Выполнение покупки с проверкой рисков
        
        Args:
            symbol: Торговая пара
            usdt_amount: Сумма покупки в USDT
            token_data: Данные токена из аналитики
            risk_score: Оценка риска (0-100)
        
        Returns:
            Информация о сделке или None если отказано
        """
        # Проверка рисков
        if risk_score > 70:
            logger.warning(f"Trade rejected: Risk score {risk_score} too high")
            return None
        
        if usdt_amount > self.max_position_size_usdt:
            logger.warning(f"Trade rejected: Amount {usdt_amount} exceeds max position")
            return None
        
        if self.daily_pnl < -self.max_daily_loss_usdt:
            logger.warning("Trade rejected: Daily loss limit reached")
            return None
        
        # Проверка доступности торговли
        if not await self.client.check_trading_enabled(symbol):
            logger.warning(f"Trading not enabled for {symbol}")
            return None
        
        try:
            # Расчёт размера позиции
            quantity = await self.client.calculate_position_size(symbol, usdt_amount)
            
            # Размещение ордера
            order = await self.client.place_market_order(
                symbol=symbol,
                side='BUY',
                quantity=quantity
            )
            
            # Логирование сделки в БД
            trade_record = {
                'symbol': symbol,
                'type': 'BUY',
                'quantity': quantity,
                'price': float(order['fills'][0]['price']),
                'total_value': usdt_amount,
                'risk_score': risk_score,
                'order_id': order['orderId'],
                'timestamp': order['transactTime'],
                'token_data': token_data
            }
            
            await self._log_trade_to_db(trade_record)
            
            logger.success(f"Buy executed: {quantity} {symbol} @ {trade_record['price']}")
            return trade_record
            
        except Exception as e:
            logger.error(f"Buy execution failed: {e}")
            return None
    
    async def execute_sell(
        self,
        symbol: str,
        quantity: Optional[float] = None,
        percentage: Optional[float] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Выполнение продажи
        
        Args:
            symbol: Торговая пара
            quantity: Количество для продажи
            percentage: Процент от позиции для продажи
        """
        try:
            # Если не указано количество, продаём всё
            if quantity is None and percentage is None:
                balance = await self.client.get_balance(symbol.replace('USDT', ''))
                quantity = balance['free']
            elif percentage:
                balance = await self.client.get_balance(symbol.replace('USDT', ''))
                quantity = balance['free'] * (percentage / 100)
            
            if quantity <= 0:
                logger.warning(f"No balance to sell for {symbol}")
                return None
            
            order = await self.client.place_market_order(
                symbol=symbol,
                side='SELL',
                quantity=quantity
            )
            
            trade_record = {
                'symbol': symbol,
                'type': 'SELL',
                'quantity': quantity,
                'price': float(order['fills'][0]['price']),
                'total_value': quantity * float(order['fills'][0]['price']),
                'order_id': order['orderId'],
                'timestamp': order['transactTime']
            }
            
            await self._log_trade_to_db(trade_record)
            
            # Обновление дневного PnL
            await self._update_daily_pnl(trade_record)
            
            logger.success(f"Sell executed: {quantity} {symbol} @ {trade_record['price']}")
            return trade_record
            
        except Exception as e:
            logger.error(f"Sell execution failed: {e}")
            return None
    
    async def _log_trade_to_db(self, trade_record: Dict[str, Any]):
        """Логирование сделки в базу данных"""
        # Здесь будет интеграция с вашей БД
        logger.info(f"Logging trade to DB: {trade_record['order_id']}")
        # Пример: await self.db.trades.insert_one(trade_record)
    
    async def _update_daily_pnl(self, trade_record: Dict[str, Any]):
        """Обновление дневного PnL"""
        if trade_record['type'] == 'SELL':
            # Здесь нужна логика расчёта прибыли на основе средней цены покупки
            pass
