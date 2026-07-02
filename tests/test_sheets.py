from unittest.mock import MagicMock

from core.sheets import SheetsClient


def test_get_last_transaction_returns_last_record():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    worksheet.get_all_records.return_value = [
        {"Description": "กาแฟ", "Amount": 65},
        {"Description": "ข้าว", "Amount": 100},
    ]
    client._transactions = worksheet

    assert client.get_last_transaction() == {"Description": "ข้าว", "Amount": 100}


def test_get_recent_transactions_returns_reverse_chronological_with_rows():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    worksheet.get_all_records.return_value = [
        {"Description": "กาแฟ", "Amount": 65},
        {"Description": "ข้าว", "Amount": 100},
        {"Description": "ชา", "Amount": 50},
    ]
    client._transactions = worksheet

    assert client.get_recent_transactions(limit=2) == [
        {"Description": "ชา", "Amount": 50, "_row": 4},
        {"Description": "ข้าว", "Amount": 100, "_row": 3},
    ]


def test_delete_last_transaction_deletes_last_data_row():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    worksheet.get_all_records.return_value = [
        {"Description": "กาแฟ", "Amount": 65},
        {"Description": "ข้าว", "Amount": 100},
    ]
    client._transactions = worksheet

    assert client.delete_last_transaction() == {"Description": "ข้าว", "Amount": 100}
    worksheet.delete_rows.assert_called_once_with(3)


def test_delete_transaction_row_deletes_exact_row():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    client._transactions = worksheet

    client.delete_transaction_row(4)

    worksheet.delete_rows.assert_called_once_with(4)


def test_add_expense_category_merges_existing_keywords():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    worksheet.get_all_records.return_value = [
        {"Category": "Subscription", "Keywords": "Subscription, openai, netflix"},
    ]
    client._categories = worksheet

    client.add_expense_category("Subscription", ["Subscription", "youtube member", "openai"])

    worksheet.update_cell.assert_called_once_with(
        2,
        2,
        "Subscription, openai, netflix, youtube member",
    )
    worksheet.append_row.assert_not_called()


def test_add_expense_category_merges_case_insensitively():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    worksheet.get_all_records.return_value = [
        {"Category": "Subscription", "Keywords": "Subscription, OpenAI, netflix"},
    ]
    client._categories = worksheet

    client.add_expense_category("subscription", ["subscription", "youtube member", "openai"])

    worksheet.update_cell.assert_called_once_with(
        2,
        2,
        "Subscription, OpenAI, netflix, youtube member",
    )
    worksheet.append_row.assert_not_called()


def test_add_expense_category_appends_new_category_with_case_insensitive_dedupe():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    worksheet.get_all_records.return_value = []
    client._categories = worksheet

    client.add_expense_category("Investment", ["investment", "หุ้น", "Investment"])

    worksheet.append_row.assert_called_once_with(["Investment", "Investment, หุ้น"])
