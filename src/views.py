"""
Модуль веб-представлений для банковского аналитического приложения.
Содержит эндпоинты FastAPI:
- /main – главная страница с приветствием, данными по картам, топ-5 транзакций, курсами валют и акциями.
- /events – страница событий с расходами/поступлениями по категориям, топ-7 категорий, курсами валют и акциями.
- /transactions – список транзакций за период с фильтрацией по статусу и поиску.
- /currencies – текущие курсы валют (из user_settings.json).
- /stocks – текущие цены акций (из user_settings.json).
- /cashback_categories – анализ кешбэка за указанный месяц (через services.cashback_analysis).
"""

import json
import logging
import os
import re
from collections import defaultdict
from datetime import date
from datetime import datetime
from pathlib import Path
from typing import Any
from typing import Dict
from typing import List
from typing import Optional

import pandas as pd
import requests
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi import Query

from src.processing import filter_by_state
from src.processing import search_transactions
from src.processing import sort_by_date

# Импорты из других модулей проекта
from src.readers import read_xlsx
from src.services import cashback_analysis
from src.widget import get_date
from src.widget import mask_account_card

load_dotenv()

# Настройка логгера
logger = logging.getLogger("views")
logger.setLevel(logging.INFO)
if not logger.handlers:
    ch = logging.StreamHandler()
    ch.setFormatter(
        logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    )
    logger.addHandler(ch)

app = FastAPI(title="Bank Transaction Analyzer API")

# Пути к файлам
BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data"
TRANSACTIONS_FILE = DATA_DIR / "operations.xlsx"  # или другой файл по умолчанию
SETTINGS_FILE = BASE_DIR / "user_settings.json"


# Загрузка пользовательских настроек
def load_user_settings() -> Dict:
    if SETTINGS_FILE.exists():
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "user_currencies": ["USD", "EUR"],
        "user_stocks": ["AAPL", "AMZN", "GOOGL", "MSFT", "TSLA"],
    }


USER_SETTINGS = load_user_settings()
CURRENCIES = USER_SETTINGS.get("user_currencies", ["USD", "EUR"])
STOCKS = USER_SETTINGS.get("user_stocks", ["AAPL", "AMZN", "GOOGL", "MSFT", "TSLA"])

# ============================
# Вспомогательные функции
# ============================


def load_transactions_since_month_start(until_date: str) -> List[Dict[str, Any]]:
    """
    Загружает транзакции из Excel-файла и фильтрует их по дате:
    с первого числа месяца, в который попадает until_date, по until_date включительно.
    until_date: строка в формате "YYYY-MM-DD".
    """
    end_date = datetime.strptime(until_date, "%Y-%m-%d").date()
    start_date = end_date.replace(day=1)
    transactions = read_xlsx(str(TRANSACTIONS_FILE))
    filtered = []
    for tx in transactions:
        date_str = tx.get("date", "")
        if not date_str:
            continue
        # Предполагаем формат даты "YYYY-MM-DDThh:mm:ss" или "YYYY-MM-DD"
        tx_date = datetime.fromisoformat(date_str.split("T")[0]).date()
        if start_date <= tx_date <= end_date:
            filtered.append(tx)
    return filtered


def get_greeting(date_time_str: str) -> str:
    """
    Определяет приветствие по времени из строки "YYYY-MM-DD HH:MM:SS".
    """
    try:
        dt = datetime.strptime(date_time_str, "%Y-%m-%d %H:%M:%S")
        hour = dt.hour
        if 6 <= hour <= 11:
            return "Доброе утро"
        elif 12 <= hour <= 17:
            return "Добрый день"
        elif 18 <= hour <= 22:
            return "Добрый вечер"
        else:
            return "Доброй ночи"
    except ValueError:
        return "Здравствуйте"


def get_card_data(transactions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Агрегирует данные по банковским картам:
    - последние 4 цифры карты,
    - общая сумма расходов,
    - кешбэк (1 рубль на каждые 100 рублей).
    """
    card_expenses = defaultdict(float)
    for tx in transactions:
        from_account = tx.get("from", "")
        # Определяем, является ли счёт картой (по наличию ключевых слов)
        if any(
            keyword in from_account.lower()
            for keyword in ["visa", "mastercard", "maestro", "мир"]
        ):
            digits = "".join(filter(str.isdigit, from_account))
            if len(digits) >= 4:
                last4 = digits[-4:]
            else:
                continue
            amount_str = tx.get("operationAmount", {}).get("amount", "0")
            try:
                amount = float(amount_str)
            except (ValueError, TypeError):
                amount = 0.0
            card_expenses[last4] += amount
    result = []
    for last4, total in card_expenses.items():
        result.append(
            {
                "last4": last4,
                "total_spent": total,
                "cashback": total / 100,  # 1 рубль на каждые 100 рублей
            }
        )
    return result


def get_top_transactions(
    transactions: List[Dict[str, Any]], limit: int = 5
) -> List[Dict[str, Any]]:
    """
    Возвращает топ-N транзакций по убыванию суммы (поле operationAmount.amount).
    """
    # Сортировка по убыванию суммы
    sorted_tx = sorted(
        transactions,
        key=lambda x: float(x.get("operationAmount", {}).get("amount", 0)),
        reverse=True,
    )
    top = sorted_tx[:limit]
    result = []
    for tx in top:
        amount = float(tx.get("operationAmount", {}).get("amount", 0))
        description = tx.get("description", "")
        date_display = get_date(tx.get("date", ""))
        category = "Расход"  # упрощённо
        result.append(
            {
                "date": date_display,
                "amount": amount,
                "category": category,
                "description": description,
            }
        )
    return result


def get_currency_rates() -> Dict[str, Optional[float]]:
    """
    Получает текущие курсы валют (из списка CURRENCIES) к рублю через API.
    Возвращает словарь {currency: rate} или None, если курс не получен.
    """
    api_key = os.getenv("API_KEY")
    if not api_key:
        logger.warning("API_KEY не задан, курсы валют не будут получены")
        return {}
    rates = {}
    base_url = "https://api.exchangeratesapi.io/v1/latest"
    for currency in CURRENCIES:
        params = {"access_key": api_key, "base": currency, "symbols": "RUB"}
        try:
            response = requests.get(base_url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            if data.get("success"):
                rub_rate = data.get("rates", {}).get("RUB")
                if rub_rate:
                    rates[currency] = rub_rate
                else:
                    rates[currency] = None
            else:
                rates[currency] = None
        except Exception as e:
            logger.error(f"Ошибка получения курса {currency}: {e}")
            rates[currency] = None
    return rates


def get_stock_prices() -> Dict[str, Optional[float]]:
    """
    Получает текущие цены акций (из списка STOCKS) через Alpha Vantage API.
    Возвращает словарь {stock: price}.
    """
    api_key = os.getenv("ALPHA_VANTAGE_API_KEY")
    if not api_key:
        logger.warning("ALPHA_VANTAGE_API_KEY не задан, цены акций не будут получены")
        return {stock: None for stock in STOCKS}
    prices = {}
    base_url = "https://www.alphavantage.co/query"
    for stock in STOCKS:
        params = {"function": "GLOBAL_QUOTE", "symbol": stock, "apikey": api_key}
        try:
            response = requests.get(base_url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            price = data.get("Global Quote", {}).get("05. price")
            prices[stock] = float(price) if price else None
        except Exception as e:
            logger.error(f"Ошибка получения цены {stock}: {e}")
            prices[stock] = None
    return prices


def get_date_range(date_str: str, range_type: str = "M") -> (date, date):
    """
    Возвращает начальную и конечную даты для заданного диапазона.
    range_type: 'W' (неделя), 'M' (месяц), 'Y' (год), 'ALL' (все данные до указанной даты)
    """
    end_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    if range_type == "W":
        # неделя с понедельника по воскресенье
        start_date = end_date - timedelta(days=end_date.weekday())
        return start_date, end_date
    elif range_type == "M":
        start_date = end_date.replace(day=1)
        return start_date, end_date
    elif range_type == "Y":
        start_date = end_date.replace(month=1, day=1)
        return start_date, end_date
    elif range_type == "ALL":
        return date(1970, 1, 1), end_date
    else:
        # по умолчанию месяц
        return end_date.replace(day=1), end_date


def categorize_transactions(transactions: List[Dict]) -> Dict[str, List[Dict]]:
    """
    Классифицирует транзакции на расходы и поступления (по знаку суммы).
    Возвращает словарь {"expenses": [...], "income": [...]}.
    """
    expenses = []
    income = []
    for tx in transactions:
        amount_str = tx.get("operationAmount", {}).get("amount", "0")
        try:
            amount = float(amount_str)
        except (ValueError, TypeError):
            continue
        if amount < 0:
            expenses.append(tx)
        else:
            income.append(tx)
    return {"expenses": expenses, "income": income}


def aggregate_by_category(transactions: List[Dict]) -> Dict[str, float]:
    """
    Агрегирует суммы транзакций по категориям (упрощённо: категория из description).
    Возвращает словарь {category: total}.
    """
    from src.services import _get_category  # вспомогательная функция

    result = defaultdict(float)
    for tx in transactions:
        desc = tx.get("description", "")
        category = _get_category(desc)
        amount_str = tx.get("operationAmount", {}).get("amount", "0")
        try:
            amount = float(amount_str)
        except (ValueError, TypeError):
            continue
        result[category] += amount
    return dict(result)


def get_top_categories(agg: Dict[str, float], top_n: int = 7) -> Dict[str, float]:
    """
    Возвращает топ-N категорий по убыванию, остальные суммирует в "Остальное".
    """
    sorted_items = sorted(agg.items(), key=lambda x: x[1], reverse=True)
    top = dict(sorted_items[:top_n])
    other_sum = sum(v for k, v in sorted_items[top_n:])
    if other_sum > 0:
        top["Остальное"] = other_sum
    return top


def get_cash_and_transfers(transactions: List[Dict]) -> Dict[str, float]:
    """
    Возвращает суммы по категориям "Наличные" и "Переводы".
    """
    from src.services import _get_category

    total = {"Наличные": 0.0, "Переводы": 0.0}
    for tx in transactions:
        desc = tx.get("description", "")
        category = _get_category(desc)
        if category not in total:
            continue
        amount_str = tx.get("operationAmount", {}).get("amount", "0")
        try:
            amount = float(amount_str)
        except (ValueError, TypeError):
            continue
        total[category] += amount
    return total


# ============================
# Эндпоинты
# ============================


@app.get("/")
def root():
    return {
        "message": "Bank Transaction Analyzer API. Используйте /docs для документации."
    }


@app.get("/main")
def main_page(
    date_time: str = Query(
        ..., description="Дата и время в формате YYYY-MM-DD HH:MM:SS"
    )
):
    """
    Главная страница аналитики.
    """
    date_part = date_time.split()[0]
    transactions = load_transactions_since_month_start(date_part)
    greeting = get_greeting(date_time)
    cards = get_card_data(transactions)
    top_tx = get_top_transactions(transactions, 5)
    currencies = get_currency_rates()
    stocks = get_stock_prices()
    return {
        "greeting": greeting,
        "cards": cards,
        "top_transactions": top_tx,
        "currency_rates": currencies,
        "stock_prices": stocks,
    }


@app.get("/events")
def events_page(
    date: str = Query(..., description="Дата в формате YYYY-MM-DD"),
    range_type: str = Query("M", regex="^(W|M|Y|ALL)$"),
):
    """
    Страница событий: расходы и поступления по категориям, топ-7, курсы валют, акции.
    """
    start_date, end_date = get_date_range(date, range_type)
    # Загружаем все транзакции, затем фильтруем по диапазону
    all_transactions = read_xlsx(str(TRANSACTIONS_FILE))
    filtered = []
    for tx in all_transactions:
        tx_date_str = tx.get("date", "")
        if not tx_date_str:
            continue
        tx_date = datetime.fromisoformat(tx_date_str.split("T")[0]).date()
        if start_date <= tx_date <= end_date:
            filtered.append(tx)

    classified = categorize_transactions(filtered)
    expenses_agg = aggregate_by_category(classified["expenses"])
    income_agg = aggregate_by_category(classified["income"])
    top_expenses = get_top_categories(expenses_agg, 7)
    top_income = get_top_categories(income_agg, 7)
    cash_transfers = get_cash_and_transfers(classified["expenses"])

    total_expenses = sum(expenses_agg.values())
    total_income = sum(income_agg.values())
    currencies = get_currency_rates()
    stocks = get_stock_prices()

    return {
        "expenses": {
            "total": total_expenses,
            "main_categories": top_expenses,
            "cash_and_transfers": cash_transfers,
        },
        "income": {"total": total_income, "main_categories": top_income},
        "currency_rates": currencies,
        "stock_prices": stocks,
    }


@app.get("/transactions")
def get_transactions(
    date: str = Query(..., description="Дата в формате YYYY-MM-DD"),
    status: str = Query("EXECUTED", regex="^(EXECUTED|PENDING|CANCELED)$"),
    search: str = "",
):
    """
    Возвращает список транзакций за период с начала месяца до указанной даты,
    отфильтрованных по статусу и (опционально) по строке поиска в описании.
    """
    transactions = load_transactions_since_month_start(date)
    filtered = filter_by_state(transactions, status)
    if search:
        filtered = search_transactions(filtered, search)
    for tx in filtered:
        tx["date_display"] = get_date(tx.get("date", ""))
        tx["from_masked"] = mask_account_card(tx.get("from", ""))
        tx["to_masked"] = mask_account_card(tx.get("to", ""))
    return filtered


@app.get("/currencies")
def currencies():
    return {"rates": get_currency_rates(), "date": date.today().isoformat()}


@app.get("/stocks")
def stocks():
    return {"prices": get_stock_prices(), "date": date.today().isoformat()}


@app.get("/cashback_categories")
def cashback_categories(year: int, month: int):
    """
    Анализ кешбэка за указанный месяц. Требует параметры year и month.
    """
    # Загружаем все транзакции (можно за весь год, но для простоты – все)
    all_transactions = read_xlsx(str(TRANSACTIONS_FILE))
    result = cashback_analysis(all_transactions, year, month)
    return result
