"""
Модуль веб для банковского аналитического приложения.
Содержит эндпоинты для получения транзакций, курсов валют, цен акций и других данных.
"""

import json
from datetime import date
from datetime import datetime
from pathlib import Path
from typing import Any
from typing import Dict
from typing import List
from typing import Optional

import requests
from fastapi import FastAPI
from fastapi import Query

from src.processing import search_transactions

# Импорты из других модулей проекта (старые наработки)
from src.readers import read_xlsx
from src.widget import get_date
from src.widget import mask_account_card

# Загрузка пользовательских настроек
SETTINGS_PATH = Path(__file__).parent.parent / "user_settings.json"
with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
    user_settings = json.load(f)

CURRENCIES = user_settings.get("user_currencies", ["USD", "EUR"])
STOCKS = user_settings.get("user_stocks", ["AAPL", "AMZN", "GOOGL", "MSFT", "TSLA"])

# Путь к файлу с транзакциями
TRANSACTIONS_PATH = Path(__file__).parent.parent / "data" / "operations.xlsx"

app = FastAPI(title="Bank Transaction Analyzer API")


# ============================
# Вспомогательные функции
# ============================
def load_transactions_since_month_start(until_date: str) -> List[Dict[str, Any]]:
    """
    Загружает транзакции из Excel-файла и фильтрует их по дате:
    с первого числа месяца, в который попадает until_date, по until_date включительно.
    """
    # Преобразуем входную дату в объект datetime
    end_date = datetime.strptime(until_date, "%d.%m.%Y").date()
    start_date = end_date.replace(day=1)

    # Загружаем все транзакции
    transactions = read_xlsx(str(TRANSACTIONS_PATH))
    filtered = []
    for tx in transactions:
        date_str = tx.get("date", "")
        if not date_str:
            continue
        # Дата в файле может быть в формате "2023-09-05T11:30:32Z"
        # Извлекаем только дату (до символа T)
        tx_date_str = date_str.split("T")[0]
        tx_date = datetime.fromisoformat(tx_date_str).date()
        if start_date <= tx_date <= end_date:
            filtered.append(tx)
    return filtered


def get_currency_rates() -> Dict[str, float]:
    """
    Получает текущие курсы валют (к рублю) для списка валют из настроек.
    Используется API: https://api.exchangeratesapi.io/v1/latest?access_key=...
    API-ключ берётся из переменной окружения API_KEY.
    """
    import os

    from dotenv import load_dotenv

    load_dotenv()
    api_key = os.getenv("API_KEY")
    if not api_key:
        return {}

    rates = {}
    base_url = "https://api.exchangeratesapi.io/v1/latest"
    for currency in CURRENCIES:
        params = {"access_key": api_key, "base": currency, "symbols": "RUB"}
        try:
            response = requests.get(base_url, params=params, timeout=5)
            response.raise_for_status()
            data = response.json()
            if data.get("success"):
                rub_rate = data.get("rates", {}).get("RUB")
                if rub_rate:
                    rates[currency] = rub_rate
        except requests.RequestException:
            rates[currency] = None
    return rates


def get_stock_prices() -> Dict[str, Optional[float]]:
    """
    Получает текущие цены акций для списка тикеров из настроек.
    Используется бесплатное API Alpha Vantage
    """
    import os

    from dotenv import load_dotenv

    load_dotenv()
    api_key = os.getenv("ALPHA_VANTAGE_API_KEY")  # заведите отдельный ключ
    if not api_key:
        # Демо-режим: возвращаем заглушки
        return {stock: 100.0 for stock in STOCKS}

    prices = {}
    base_url = "https://www.alphavantage.co/query"
    for stock in STOCKS:
        params = {"function": "GLOBAL_QUOTE", "symbol": stock, "apikey": api_key}
        try:
            response = requests.get(base_url, params=params, timeout=5)
            response.raise_for_status()
            data = response.json()
            price = data.get("Global Quote", {}).get("05. price")
            prices[stock] = float(price) if price else None
        except requests.RequestException:
            prices[stock] = None
    return prices


# ============================
# Эндпоинты (веб-страницы)
# ============================
@app.get("/")
def root():
    """Главная страница – приветствие."""
    return {"message": "Добро пожаловать в банковский аналитический сервис"}


@app.get("/transactions")
def get_transactions(
    date: str = Query(..., description="Дата в формате ДД.ММ.ГГГГ"),
    status: str = Query("EXECUTED", regex="^(EXECUTED|PENDING|CANCELED)$"),
    search: str = "",
) -> List[Dict[str, Any]]:
    """
    Возвращает список транзакций за период с начала месяца по указанную дату,
    отфильтрованных по статусу и (опционально) по строке в описании.
    """
    data = load_transactions_since_month_start(date)
    from src.processing import filter_by_state

    filtered = filter_by_state(data, status)
    if search:
        filtered = search_transactions(filtered, search)

    # Преобразуем даты в читаемый формат и маскируем счета
    for tx in filtered:
        tx["date_display"] = get_date(tx.get("date", ""))
        tx["from_masked"] = mask_account_card(tx.get("from", ""))
        tx["to_masked"] = mask_account_card(tx.get("to", ""))
    return filtered


@app.get("/currencies")
def currencies_rates() -> Dict[str, Any]:
    """Текущие курсы валют (выбранных пользователем) к рублю."""
    return {"rates": get_currency_rates(), "date": date.today().isoformat()}


@app.get("/stocks")
def stocks_prices() -> Dict[str, Any]:
    """Текущие цены акций (выбранных пользователем)."""
    return {"prices": get_stock_prices(), "date": date.today().isoformat()}


@app.get("/events")
def events() -> Dict[str, List[str]]:
    """
    Возвращает список событий (например, акции, праздники) – заглушка.
    Может быть расширена позже.
    """
    return {
        "events": [
            "Сегодня повышенный кешбэк на такси",
            "Акция: 5% на супермаркеты по выходным",
        ]
    }


@app.get("/cashback_categories")
def cashback_info() -> Dict[str, int]:
    """
    Возвращает категории повышенного кешбэка из настроек пользователя.
    """
    return user_settings.get("cashback_categories", {})
