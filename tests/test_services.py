import pytest

from src.services import cashback_analysis
from src.services import investment_bank
from src.services import search_by_phone
from src.services import search_person_transfers
from src.services import simple_search


@pytest.fixture
def sample_transactions():
    return [
        {
            "date": "2023-05-10T12:00:00",
            "description": "Перевод организации",
            "operationAmount": {"amount": "1000"},
        },
        {
            "date": "2023-05-15T10:00:00",
            "description": "Оплата в магазине",
            "operationAmount": {"amount": "250"},
        },
        {
            "date": "2023-06-01T09:00:00",
            "description": "Перевод Валерий А.",
            "operationAmount": {"amount": "500"},
        },
        {
            "date": "2023-05-20T15:30:00",
            "description": "Наличные +7 921 11-22-33",
            "operationAmount": {"amount": "300"},
        },
    ]


def test_cashback_analysis(sample_transactions):
    result = cashback_analysis(sample_transactions, 2023, 5)
    assert "Переводы" in result
    assert "Покупки" in result
    assert result["Переводы"] == 1000 / 100  # 10.0
    assert result["Покупки"] == 250 / 100  # 2.5


def test_investment_bank(sample_transactions):
    # Транзакция за май на 1000 -> округление до 1000 (шаг 100) -> 0
    # Транзакция за май на 250 -> округление до 300 -> разница 50
    result = investment_bank("2023-05", sample_transactions, 100)
    assert result == 50.0


def test_simple_search(sample_transactions):
    result = simple_search(sample_transactions, "перевод")
    assert len(result) == 2  # две транзакции со словом "перевод"
    assert result[0]["description"] == "Перевод организации"


def test_search_by_phone(sample_transactions):
    result = search_by_phone(sample_transactions)
    assert len(result) == 1
    assert "+7 921 11-22-33" in result[0]["description"]


def test_search_person_transfers(sample_transactions):
    result = search_person_transfers(sample_transactions)
    assert len(result) == 1
    assert "Валерий А." in result[0]["description"]
