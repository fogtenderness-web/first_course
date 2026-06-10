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
            "id": 1,
            "date": "2023-05-10T12:00:00",
            "description": "Перевод организации",
            "operationAmount": {"amount": "1000"},
        },
        {
            "id": 2,
            "date": "2023-06-01T09:00:00",
            "description": "Перевод Валерий А.",
            "operationAmount": {"amount": "500"},
        },
        {
            "id": 3,
            "date": "2023-05-20T15:30:00",
            "description": "Наличные +7 921 111-22-33",
            "operationAmount": {"amount": "300"},
        },
    ]


def test_cashback_analysis(sample_transactions):
    result = cashback_analysis(sample_transactions, 2023, 5)
    # Проверяем, что кешбэк для переводов = 1000/100 = 10, для наличных = 300/100 = 3
    assert result.get("Переводы") == 10.0
    assert result.get("Наличные") == 3.0


def test_investment_bank(sample_transactions):
    result = investment_bank("2023-05", sample_transactions, 100)
    # 1000 -> округление до 1000 (разница 0), 300 -> округление до 300 (разница 0)
    assert result == 0.0


def test_simple_search(sample_transactions):
    result = simple_search(sample_transactions, "перевод")
    assert len(result) == 2  # две транзакции со словом "перевод"


def test_search_by_phone(sample_transactions):
    result = search_by_phone(sample_transactions)
    assert len(result) == 1
    assert "+7 921" in result[0]["description"]


def test_search_person_transfers(sample_transactions):
    result = search_person_transfers(sample_transactions)
    assert len(result) == 1
    assert "Валерий А." in result[0]["description"]
