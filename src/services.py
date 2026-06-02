python
"""
Сервисы для анализа банковских транзакций:
- Выгодные категории кешбэка
- Инвесткопилка
- Простой поиск
- Поиск по телефонным номерам
- Поиск переводов физическим лицам
"""

import re
import json
import logging
from datetime import datetime
from typing import List, Dict, Any, Callable
from collections import defaultdict

# Настройка логгера
logger = logging.getLogger("services")
logger.setLevel(logging.INFO)
if not logger.handlers:
    ch = logging.StreamHandler()
    ch.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
    logger.addHandler(ch)


# ---------------------- Вспомогательные функции ----------------------
def _filter_by_month(transactions: List[Dict[str, Any]], year: int, month: int) -> List[Dict[str, Any]]:
    """Возвращает транзакции за указанный год и месяц."""
    def _is_in_month(tx):
        date_str = tx.get("date", "")
        try:
            dt = datetime.fromisoformat(date_str.split("T")[0])
            return dt.year == year and dt.month == month
        except (ValueError, AttributeError):
            return False
    return list(filter(_is_in_month, transactions))


def _get_category(description: str) -> str:
    """Определяет категорию по описанию транзакции (упрощённая классификация)."""
    desc_lower = description.lower()
    if any(word in desc_lower for word in ["перевод организации", "перевод со счета на счет", "перевод с карты на карту"]):
        return "Переводы"
    if any(word in desc_lower for word in ["открытие вклада", "вклад"]):
        return "Вклады"
    if any(word in desc_lower for word in ["оплата", "покупка", "магазин"]):
        return "Покупки"
    if "наличные" in desc_lower:
        return "Наличные"
    if any(word in desc_lower for word in ["зачисление", "поступление"]):
        return "Поступления"
    return "Прочее"


# ---------------------- 1. Выгодные категории повышенного кешбэка ----------------------
def cashback_analysis(transactions: List[Dict[str, Any]], year: int, month: int) -> Dict[str, float]:
    """
    Анализирует, сколько кешбэка можно заработать в указанном месяце по каждой категории.
    Кешбэк = сумма расходов в категории / 100 (1 рубль на каждые 100 рублей).
    """
    logger.info(f"Запуск анализа кешбэка за {year}-{month:02d}")
    monthly = _filter_by_month(transactions, year, month)
    if not monthly:
        logger.warning("Нет транзакций за указанный месяц")
        return {}

    # Группировка расходов по категориям (сумма только отрицательных/расходных транзакций)
    expenses_by_category = defaultdict(float)
    for tx in monthly:
        amount_str = tx.get("operationAmount", {}).get("amount", "0")
        try:
            amount = float(amount_str)
        except (ValueError, TypeError):
            continue
        # Считаем только расходы (отрицательные суммы или специальное поле, упрощённо: если amount > 0 – расход? Лучше полагаться на знак)
        # В наших данных суммы положительные, расход определяем по описанию. Упростим: считаем все операции, кроме "Поступления" и "Возвраты"
        category = _get_category(tx.get("description", ""))
        if category not in ["Поступления"]:
            expenses_by_category[category] += amount

    # Вычисляем кешбэк (1 рубль на каждые 100 рублей)
    cashback = {cat: round(amount / 100, 2) for cat, amount in expenses_by_category.items()}
    logger.info(f"Анализ завершён, получено {len(cashback)} категорий")
    return cashback


# ---------------------- 2. Инвесткопилка ----------------------
def investment_bank(month: str, transactions: List[Dict[str, Any]], limit: int) -> float:
    """
    Рассчитывает сумму, накопленную в инвесткопилке за указанный месяц.
    month: строка формата 'YYYY-MM'
    limit: шаг округления (10, 50, 100)
    """
    logger.info(f"Расчёт инвесткопилки за {month} с округлением {limit}")
    try:
        year, month_num = map(int, month.split('-'))
    except ValueError:
        logger.error(f"Неверный формат месяца: {month}")
        return 0.0

    def _round_up(amount: float, step: int) -> float:
        """Округление вверх до ближайшего кратного step."""
        return ((amount + step - 1) // step) * step

    def _saved_for_transaction(tx):
        # Проверяем дату
        date_str = tx.get("date", "")
        try:
            dt = datetime.fromisoformat(date_str.split("T")[0])
            if dt.year != year or dt.month != month_num:
                return 0.0
        except (ValueError, AttributeError):
            return 0.0
        # Получаем сумму операции
        amount_str = tx.get("operationAmount", {}).get("amount", "0")
        try:
            amount = float(amount_str)
        except (ValueError, TypeError):
            return 0.0
        # Округляем и считаем разницу
        rounded = _round_up(amount, limit)
        return rounded - amount

    saved = sum(map(_saved_for_transaction, transactions))
    logger.info(f"Накоплено: {saved}")
    return saved


# ---------------------- 3. Простой поиск ----------------------
def simple_search(transactions: List[Dict[str, Any]], search_query: str) -> List[Dict[str, Any]]:
    """Возвращает транзакции, содержащие search_query в описании или категории."""
    logger.info(f"Поиск по запросу '{search_query}'")
    query_lower = search_query.lower()
    def _matches(tx):
        desc = tx.get("description", "").lower()
        category = _get_category(tx.get("description", "")).lower()
        return query_lower in desc or query_lower in category
    result = list(filter(_matches, transactions))
    logger.info(f"Найдено {len(result)} транзакций")
    return result


# ---------------------- 4. Поиск по телефонным номерам ----------------------
def search_by_phone(transactions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Возвращает транзакции, содержащие мобильные номера в формате +7 xxx xxx-xx-xx
    в полях description, from, to.
    """
    logger.info("Поиск транзакций с телефонными номерами")
    # Регулярное выражение для мобильных номеров РФ: +7 (пробелы, дефисы, группы цифр)
    phone_pattern = re.compile(r'\+7[\s\-]?\(?\d{3}\)?[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}')
    def _has_phone(tx):
        text = " ".join([
            tx.get("description", ""),
            tx.get("from", ""),
            tx.get("to", "")
        ])
        return bool(phone_pattern.search(text))
    result = list(filter(_has_phone, transactions))
    logger.info(f"Найдено {len(result)} транзакций с номерами")
    return result


# ---------------------- 5. Поиск переводов физическим лицам ----------------------
def search_person_transfers(transactions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Возвращает транзакции, относящиеся к переводам физлицам:
    - категория "Переводы"
    - в описании есть имя и первая буква фамилии с точкой (пример: "Валерий А.")
    """
    logger.info("Поиск переводов физическим лицам")
    # Шаблон: слово (имя) + пробел + заглавная буква + точка
    name_pattern = re.compile(r'\b[А-ЯЁ][а-яё]+\s+[А-ЯЁ]\.\b')
    def _is_person_transfer(tx):
        desc = tx.get("description", "")
        category = _get_category(desc)
        if category != "Переводы":
            return False
        return bool(name_pattern.search(desc))
    result = list(filter(_is_person_transfer, transactions))
    logger.info(f"Найдено {len(result)} переводов физлицам")
    return result