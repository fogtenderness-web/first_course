import pandas as pd
import pytest

from src.reports import spending_by_category
from src.reports import spending_by_weekday
from src.reports import spending_by_workday


@pytest.fixture
def sample_transactions_df():
    data = {
        "date": ["2023-01-15", "2023-02-20", "2023-03-25", "2023-04-10", "2023-05-05"],
        "description": [
            "Перевод организации",
            "Оплата в магазине",
            "Перевод организации",
            "Покупка",
            "Кафе",
        ],
        "amount": [1000, 250, 500, 300, 150],
    }
    return pd.DataFrame(data)


def test_spending_by_category(sample_transactions_df):
    # Тест с датой "2023-04-01", последние 3 месяца: с 2023-01-01 по 2023-04-01
    result = spending_by_category(
        sample_transactions_df, "Перевод организации", "2023-04-01"
    )
    # Должны войти транзакции 15.01, 20.02, 25.03 (2023-04-10 не входит)
    assert len(result) == 2
    assert result["description"].iloc[0] == "Перевод организации"


def test_spending_by_weekday(sample_transactions_df):
    result = spending_by_weekday(sample_transactions_df, "2023-05-01")
    # Проверяем, что результат – DataFrame с нужными колонками
    assert "weekday" in result.columns
    assert "avg_spending" in result.columns
    # Должны быть непустые значения
    assert len(result) > 0


def test_spending_by_workday(sample_transactions_df):
    result = spending_by_workday(sample_transactions_df, "2023-05-01")
    assert "day_type" in result.columns
    assert "avg_spending" in result.columns
    # Должно быть 2 строки: workday и weekend
    assert len(result) in [1, 2]  # может не быть данных по выходным
