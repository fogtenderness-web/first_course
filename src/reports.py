"""
Модуль генерации отчётов по банковским транзакциям.
Содержит декоратор для сохранения отчётов в JSON-файлы и функции:
- траты по категории за последние 3 месяца,
- средние траты по дням недели,
- средние траты в рабочие/выходные дни.
"""

import json
import logging
from datetime import datetime
from datetime import timedelta
from functools import wraps
from pathlib import Path
from typing import Any
from typing import Callable
from typing import Optional

import pandas as pd

# Настройка логгера
logger = logging.getLogger("reports")
logger.setLevel(logging.INFO)
if not logger.handlers:
    ch = logging.StreamHandler()
    ch.setFormatter(
        logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    )
    logger.addHandler(ch)


def save_report_to_file(filename: Optional[str] = None) -> Callable:
    """
    Декоратор, сохраняющий результат функции отчёта в JSON-файл.
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            result = func(*args, **kwargs)
            # Определяем имя файла
            if filename is None:
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                out_filename = f"report_{func.__name__}_{timestamp}.json"
            else:
                out_filename = filename
            # Преобразуем результат в JSON-совместимый формат
            if isinstance(result, pd.DataFrame):
                # Для DataFrame используем orient='records'
                data_to_save = result.to_dict(orient="records")
            else:
                data_to_save = result
            # Записываем в файл
            output_path = Path(__file__).parent.parent / "reports" / out_filename
            output_path.parent.mkdir(exist_ok=True)
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(data_to_save, f, ensure_ascii=False, indent=2, default=str)
            logger.info(f"Отчёт сохранён в {output_path}")
            return result

        return wrapper

    return decorator


# ---------------------- Отчёт: траты по категории ----------------------
@save_report_to_file()
def spending_by_category(
    transactions: pd.DataFrame, category: str, date: Optional[str] = None
) -> pd.DataFrame:
    """
    Возвращает транзакции за последние 3 месяца (до указанной даты),
    отфильтрованные по категории (поиск подстроки в поле 'description').
    """
    logger.info(
        f"Формирование отчёта 'Траты по категории' для категории '{category}', дата: {date}"
    )
    if transactions.empty:
        logger.warning("Получен пустой DataFrame")
        return pd.DataFrame()

    # Определяем конечную дату
    if date is None:
        end_date = datetime.now().date()
    else:
        try:
            end_date = datetime.strptime(date, "%Y-%m-%d").date()
        except ValueError:
            logger.error(f"Неверный формат даты: {date}. Используется текущая дата.")
            end_date = datetime.now().date()

    start_date = end_date - timedelta(days=3 * 30)  # приблизительно 3 месяца
    # Приводим даты транзакций к типу date
    transactions = transactions.copy()
    transactions["date"] = pd.to_datetime(transactions["date"]).dt.date

    # Фильтрация по дате и категории
    mask = (transactions["date"] >= start_date) & (transactions["date"] <= end_date)
    mask &= transactions["description"].str.contains(category, case=False, na=False)
    result = transactions[mask]
    logger.info(f"Найдено {len(result)} транзакций")
    return result


# ---------------------- Отчёт: траты по дням недели ----------------------
@save_report_to_file()
def spending_by_weekday(
    transactions: pd.DataFrame, date: Optional[str] = None
) -> pd.DataFrame:
    """
    Возвращает средние траты по дням недели за последние 3 месяца (до указанной даты).
    DataFrame с колонками 'weekday' (пн=0 ... вс=6) и 'avg_spending'.
    """
    logger.info(f"Формирование отчёта 'Средние траты по дням недели', дата: {date}")
    if transactions.empty:
        return pd.DataFrame(columns=["weekday", "avg_spending"])

    # Определяем конечную дату
    if date is None:
        end_date = datetime.now().date()
    else:
        try:
            end_date = datetime.strptime(date, "%Y-%m-%d").date()
        except ValueError:
            logger.error(f"Неверный формат даты: {date}. Используется текущая дата.")
            end_date = datetime.now().date()

    start_date = end_date - timedelta(days=3 * 30)
    df = transactions.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.date
    mask = (df["date"] >= start_date) & (df["date"] <= end_date)
    df_filtered = df[mask].copy()
    if df_filtered.empty:
        logger.warning("Нет транзакций за последние 3 месяца")
        return pd.DataFrame(columns=["weekday", "avg_spending"])

    # Вычисляем сумму трат (расходы) – предполагаем, что поле 'amount' есть
    # Для простоты берём сумму операции
    df_filtered["amount"] = pd.to_numeric(df_filtered["amount"], errors="coerce")
    # Группируем по дню недели
    df_filtered["weekday"] = pd.to_datetime(df_filtered["date"]).dt.weekday
    avg_spending = df_filtered.groupby("weekday")["amount"].mean().reset_index()
    avg_spending.columns = ["weekday", "avg_spending"]
    logger.info("Отчёт по дням недели сформирован")
    return avg_spending


# ---------------------- Отчёт: траты в рабочий/выходной день ----------------------
@save_report_to_file()
def spending_by_workday(
    transactions: pd.DataFrame, date: Optional[str] = None
) -> pd.DataFrame:
    """
    Возвращает средние траты в рабочие и выходные дни за последние 3 месяца.
    """
    logger.info(f"Формирование отчёта 'Траты в рабочий/выходной день', дата: {date}")
    if transactions.empty:
        return pd.DataFrame(columns=["day_type", "avg_spending"])

    # Определяем конечную дату
    if date is None:
        end_date = datetime.now().date()
    else:
        try:
            end_date = datetime.strptime(date, "%Y-%m-%d").date()
        except ValueError:
            logger.error(f"Неверный формат даты: {date}. Используется текущая дата.")
            end_date = datetime.now().date()

    start_date = end_date - timedelta(days=3 * 30)
    df = transactions.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.date
    mask = (df["date"] >= start_date) & (df["date"] <= end_date)
    df_filtered = df[mask].copy()
    if df_filtered.empty:
        return pd.DataFrame(columns=["day_type", "avg_spending"])

    df_filtered["amount"] = pd.to_numeric(df_filtered["amount"], errors="coerce")
    df_filtered["weekday"] = pd.to_datetime(df_filtered["date"]).dt.weekday
    # Определяем тип дня
    df_filtered["day_type"] = df_filtered["weekday"].apply(
        lambda x: "workday" if x < 5 else "weekend"
    )
    avg_spending = df_filtered.groupby("day_type")["amount"].mean().reset_index()
    avg_spending.columns = ["day_type", "avg_spending"]
    logger.info("Отчёт по рабочим/выходным дням сформирован")
    return avg_spending
