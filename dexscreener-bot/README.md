# DexScreener Trading Bot

Модульный торговый бот для работы с DexScreener, включающий анализ токенов, оценку рисков, интеграцию с RugCheck и Bubblemaps, а также автоматическую торговлю.

## Возможности

### 1. **DexScreener API Integration** (`src/api/`)
- Получение данных о токенах в реальном времени
- Поиск пар по запросу
- Отслеживание топ пар по объёму
- Rate limiting и retry logic

### 2. **База Данных** (`src/db/`)
- Асинхронное хранение данных токенов
- История цен
- Оптимизированные индексы для быстрого поиска

### 3. **Аналитический Модуль** (`src/analytics/`)
- Применение пользовательских фильтров
- Обнаружение кошельков инсайдеров
- Чёрный список токенов
- СЕКРЕТНЫЕ метаданные
- Интеграция с RugCheck.xyz для проверки контрактов
- Интеграция с Bubblemaps для анализа держателей

### 4. **RiskDB Microservice** (`src/risk/`)
- Обнаружение кластеров кошельков
- Детекция фиктивных объёмов
- Расчёт процента риска rug pull (0-100)
- Быстрый асинхронный доступ к данным
- Кэширование через Redis

### 5. **Торговый Модуль** (`src/trading/`)
- Интеграция с GMGN AI для торговли
- Лимитные и рыночные ордера
- Настраиваемое проскальзывание
- Автоматическое перекотирование
- Безопасное управление ключами

### 6. **Telegram Уведомления** (`src/notifications/`)
- Уведомления о сделках в реальном времени
- Предупреждения о рисках контрактов
- Обнаружение инсайдерских кошельков
- Ежедневные сводки P&L

## Установка

### Требования
- Python 3.10+
- PostgreSQL 14+
- Redis (опционально, для кэширования)

### 1. Клонирование репозитория

```bash
cd dexscreener-bot
```

### 2. Создание виртуального окружения

```bash
python -m venv venv
source venv/bin/activate  # Linux/Mac
# или
venv\Scripts\activate  # Windows
```

### 3. Установка зависимостей

```bash
pip install -e ".[dev,telegram]"
```

### 4. Настройка переменных окружения

Создайте файл `.env` в корне проекта:

```env
# Database
DATABASE_URL=postgresql://user:password@localhost:5432/dexscreener_bot
REDIS_URL=redis://localhost:6379/0

# DexScreener API (бесплатно, ключ не требуется)
DEXSCREENER_API_KEY=

# RugCheck API
RUGCHECK_API_KEY=

# Bubblemaps API
BUBBLEMAPS_API_KEY=

# GMGN Trading API
GMGN_API_KEY=
GMGN_SECRET_KEY=
GMGN_WALLET_ADDRESS=
GMGN_PRIVATE_KEY=

# Binance API (для спотовой торговли)
BINANCE_API_KEY=your_binance_api_key
BINANCE_API_SECRET=your_binance_api_secret
BINANCE_TESTNET=true  # true для тестовой сети, false для реальной

# Telegram Bot
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id

# Trading Configuration
TRADING_ENABLED=false
MAX_POSITION_SIZE_USD=100
STOP_LOSS_PERCENT=10
TAKE_PROFIT_PERCENT=20
SLIPPAGE_PERCENT=2
GAS_LIMIT=500000

# Risk Configuration
MIN_LIQUIDITY_USD=10000
MIN_VOLUME_24H=50000
MAX_RISK_SCORE=50
```

### 5. Инициализация базы данных

```bash
python src/scripts/init_db.py
```

### 6. Запуск бота

```bash
# Основной цикл бота
python src/main.py

# Или через скрипт запуска
python scripts/bootstrap.py
```

## Архитектура

```
dexscreener-bot/
├── src/
│   ├── api/
│   │   └── dexscreener_client.py    # DexScreener API клиент
│   ├── db/
│   │   └── database.py              # Управление БД
│   ├── analytics/
│   │   ├── analytics_engine.py      # Аналитический движок
│   │   └── external_integrations.py # RugCheck + Bubblemaps
│   ├── risk/
│   │   └── risk_db.py               # RiskDB микросервис
│   ├── trading/
│   │   └── gmgn_client.py           # GMGN торговля (TODO)
│   ├── notifications/
│   │   └── telegram_bot.py          # Telegram уведомления (TODO)
│   └── main.py                      # Точка входа
├── config/
│   └── settings.py                  # Конфигурация
├── tests/                           # Тесты
├── scripts/
│   ├── bootstrap.py                 # Скрипт запуска
│   └── init_db.py                   # Инициализация БД
├── .env                             # Переменные окружения
├── .env.example                     # Пример переменных
├── pyproject.toml                   # Зависимости
└── README.md                        # Документация
```

## Использование

### Пример: Анализ токена

```python
from src.api.dexscreener_client import DexScreenerClient
from src.analytics.analytics_engine import AnalyticsEngine
from src.analytics.external_integrations import IntegrationService

async def analyze_token():
    async with aiohttp.ClientSession() as session:
        # Получить данные из DexScreener
        dex_client = DexScreenerClient(session)
        tokens = await dex_client.search_pairs("PEPE")
        
        # Проанализировать токен
        analytics = AnalyticsEngine()
        analysis = await analytics.analyze_token(tokens[0].to_dict())
        
        # Проверить через RugCheck и Bubblemaps
        integration = IntegrationService()
        validation = await integration.validate_token(
            tokens[0].address, 
            tokens[0].chain_id
        )
        
        print(f"Risk Score: {analysis.risk_score}")
        print(f"Contract Safe: {validation['contract_safe']}")
        print(f"Holders Safe: {validation['holders_safe']}")
```

### Пример: Получение уведомлений в Telegram

Бот автоматически отправляет уведомления при:
- Обнаружении новых токенов с низким риском
- Изменении статуса риска
- Совершении сделок
- Обнаружении инсайдерской активности

## Конфигурация фильтров

Вы можете настроить фильтры в `src/analytics/analytics_engine.py`:

```python
self.config = {
    'min_liquidity_usd': 10000,      # Минимальная ликвидность
    'min_volume_24h': 50000,         # Минимальный объём за 24ч
    'max_price_change_24h': 500.0,   # Макс. изменение цены
    'min_market_cap': 50000,         # Мин. рыночная капитализация
    'min_token_age_hours': 1,        # Мин. возраст токена
}
```

## Меры безопасности

⚠️ **ВАЖНО**: 
- Никогда не коммитьте файл `.env` с реальными ключами
- Используйте отдельные кошельки для тестирования
- Начинайте с минимальных сумм
- Включите `TRADING_ENABLED=false` для режима только анализа

## Лицензия

MIT

## Отказ от ответственности

Этот бот предоставляется "как есть" без каких-либо гарантий. Торговля криптовалютой сопряжена с высоким риском. Используйте на свой страх и риск. Авторы не несут ответственности за любые финансовые потери.
