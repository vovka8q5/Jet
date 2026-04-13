"""
Пример использования Binance Client для торговли через API Binance

Этот скрипт демонстрирует:
1. Подключение к Binance API
2. Проверку баланса
3. Размещение рыночных и лимитных ордеров
4. Отмену ордеров
5. Получение информации о сделках
"""

import asyncio
import os
from dotenv import load_dotenv
from loguru import logger
from src.trading.binance_client import BinanceClient, BinanceTradingManager

# Загрузка переменных окружения
load_dotenv()


async def main():
    # Инициализация клиента Binance
    api_key = os.getenv("BINANCE_API_KEY")
    api_secret = os.getenv("BINANCE_API_SECRET")
    testnet = os.getenv("BINANCE_TESTNET", "true").lower() == "true"
    
    if not api_key or not api_secret:
        logger.error("Binance API ключи не найдены! Проверьте .env файл")
        return
    
    client = BinanceClient(
        api_key=api_key,
        api_secret=api_secret,
        testnet=testnet
    )
    
    try:
        # ==================== 1. ПРОВЕРКА СОСТОЯНИЯ АККАУНТА ====================
        logger.info("=" * 60)
        logger.info("1. ПОЛУЧЕНИЕ ИНФОРМАЦИИ ОБ АККАУНТЕ")
        logger.info("=" * 60)
        
        account = await client.get_account()
        logger.success(f"Аккаунт получен! Время сервера: {account['updateTime']}")
        
        # ==================== 2. ПРОВЕРКА БАЛАНСОВ ====================
        logger.info("\n" + "=" * 60)
        logger.info("2. ПРОВЕРКА БАЛАНСОВ")
        logger.info("=" * 60)
        
        # Проверка баланса USDT
        usdt_balance = await client.get_balance('USDT')
        logger.info(f"USDT баланс: {usdt_balance['free']} (доступно: {usdt_balance['free']}, заблокировано: {usdt_balance['locked']})")
        
        # Проверка баланса BTC
        btc_balance = await client.get_balance('BTC')
        logger.info(f"BTC баланс: {btc_balance['free']} (доступно: {btc_balance['free']}, заблокировано: {btc_balance['locked']})")
        
        # ==================== 3. ПОЛУЧЕНИЕ ТЕКУЩЕЙ ЦЕНЫ ====================
        logger.info("\n" + "=" * 60)
        logger.info("3. ПОЛУЧЕНИЕ ТЕКУЩИХ ЦЕН")
        logger.info("=" * 60)
        
        btc_price = await client.get_ticker_price('BTCUSDT')
        logger.info(f"BTC/USDT: ${btc_price['price']}")
        
        eth_price = await client.get_ticker_price('ETHUSDT')
        logger.info(f"ETH/USDT: ${eth_price['price']}")
        
        # ==================== 4. ПОЛУЧЕНИЕ СТАКАНА ====================
        logger.info("\n" + "=" * 60)
        logger.info("4. ПОЛУЧЕНИЕ СТАКАНА ЗАКАЗОВ (BTCUSDT)")
        logger.info("=" * 60)
        
        order_book = await client.get_order_book('BTCUSDT', limit=5)
        logger.info(f"Лучший bid: {order_book['bids'][0]}")
        logger.info(f"Лучший ask: {order_book['asks'][0]}")
        
        # ==================== 5. РАСЧЁТ РАЗМЕРА ПОЗИЦИИ ====================
        logger.info("\n" + "=" * 60)
        logger.info("5. РАСЧЁТ РАЗМЕРА ПОЗИЦИИ")
        logger.info("=" * 60)
        
        investment_amount = 100  # USD
        quantity = await client.calculate_position_size('BTCUSDT', investment_amount)
        logger.info(f"За ${investment_amount} можно купить: {quantity} BTC")
        
        # ==================== 6. ПРОВЕРКА ДОСТУПНОСТИ ТОРГОВЛИ ====================
        logger.info("\n" + "=" * 60)
        logger.info("6. ПРОВЕРКА ДОСТУПНОСТИ ТОРГОВЛИ")
        logger.info("=" * 60)
        
        is_trading_enabled = await client.check_trading_enabled('BTCUSDT')
        logger.info(f"Торговля BTCUSDT: {'ДОСТУПНА' if is_trading_enabled else 'НЕДОСТУПНА'}")
        
        # ==================== 7. ПОЛУЧЕНИЕ ОТКРЫТЫХ ОРДЕРОВ ====================
        logger.info("\n" + "=" * 60)
        logger.info("7. ПОЛУЧЕНИЕ ОТКРЫТЫХ ОРДЕРОВ")
        logger.info("=" * 60)
        
        open_orders = await client.get_open_orders()
        logger.info(f"Открытые ордеры: {len(open_orders)}")
        for order in open_orders[:5]:  # Показать первые 5
            logger.info(f"  - {order['symbol']}: {order['side']} {order['type']} @ {order['price']} (qty: {order['origQty']})")
        
        # ==================== 8. ПРИМЕР ТОРГОВЛИ (ТОЛЬКО ДЛЯ ТЕСТНЕТА!) ====================
        if testnet:
            logger.info("\n" + "=" * 60)
            logger.info("8. ТЕСТОВАЯ ТОРГОВЛЯ (TESTNET)")
            logger.info("=" * 60)
            
            # Пример размещения рыночного ордера на покупку
            logger.info("Размещение тестового рыночного ордера на покупку ETH...")
            
            try:
                # Покупка ETH на $50
                buy_order = await client.place_market_order(
                    symbol='ETHUSDT',
                    side='BUY',
                    quote_order_qty=50  # Покупка на $50
                )
                logger.success(f"✅ Ордер размещён! ID: {buy_order['orderId']}")
                logger.info(f"Куплено: {buy_order['executedQty']} ETH по средней цене: {buy_order['cummulativeQuoteQty'] / float(buy_order['executedQty']) if float(buy_order['executedQty']) > 0 else 'N/A'}")
                
                # Пример размещения лимитного ордера на продажу
                current_price = float((await client.get_ticker_price('ETHUSDT'))['price'])
                sell_price = current_price * 1.02  # На 2% выше текущей цены
                
                logger.info(f"\nРазмещение тестового лимитного ордера на продажу ETH по ${sell_price:.2f}...")
                
                sell_order = await client.place_limit_order(
                    symbol='ETHUSDT',
                    side='SELL',
                    quantity=float(buy_order['executedQty']),
                    price=sell_price
                )
                logger.success(f"✅ Лимитный ордер размещён! ID: {sell_order['orderId']}")
                
                # Отмена лимитного ордера
                logger.info("\nОтмена лимитного ордера...")
                cancelled = await client.cancel_order('ETHUSDT', sell_order['orderId'])
                logger.success(f"✅ Ордер отменён! Статус: {cancelled['status']}")
                
            except Exception as e:
                logger.error(f"Ошибка при выполнении торгового ордера: {e}")
        else:
            logger.warning("\n⚠️  ТОРГОВЛЯ НЕ ВЫПОЛНЯЕТСЯ: Используется реальный аккаунт (не testnet)")
            logger.warning("Для тестирования установите BINANCE_TESTNET=true в .env файле")
        
        # ==================== 9. ИСТОРИЯ СДЕЛОК ====================
        logger.info("\n" + "=" * 60)
        logger.info("9. ИСТОРИЯ СДЕЛОК (последние 5)")
        logger.info("=" * 60)
        
        try:
            trades = await client.get_my_trades('BTCUSDT', limit=5)
            for trade in trades:
                logger.info(f"  - {trade['time']}: {trade['side']} {trade['qty']} @ {trade['price']} (комиссия: {trade['commission']} {trade['commissionAsset']})")
        except Exception as e:
            logger.warning(f"Не удалось получить историю сделок: {e}")
        
        logger.info("\n" + "=" * 60)
        logger.success("✅ ВСЕ ОПЕРАЦИИ ЗАВЕРШЕНЫ!")
        logger.info("=" * 60)
        
    except Exception as e:
        logger.error(f"Критическая ошибка: {e}")
        import traceback
        traceback.print_exc()
    
    finally:
        await client.close()


if __name__ == "__main__":
    # Настройка логгирования
    logger.add("logs/binance_example.log", rotation="1 day", level="INFO")
    
    print("\n🚀 Запуск примера использования Binance Client...\n")
    asyncio.run(main())
