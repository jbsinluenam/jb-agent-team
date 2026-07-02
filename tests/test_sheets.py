from unittest.mock import MagicMock, patch

from gspread.exceptions import WorksheetNotFound
from core.sheets import SheetsClient


def test_init_allows_missing_budget_tab(monkeypatch):
    monkeypatch.setenv("GOOGLE_SHEETS_CREDENTIALS_JSON", "{}")
    spreadsheet = MagicMock()
    transactions = MagicMock()
    accounts = MagicMock()

    def worksheet(title):
        if title == "Transactions":
            return transactions
        if title == "Accounts":
            return accounts
        raise WorksheetNotFound

    spreadsheet.worksheet.side_effect = worksheet
    gc = MagicMock()
    gc.open_by_key.return_value = spreadsheet

    with patch("core.sheets.Credentials.from_service_account_info", return_value=object()):
        with patch("core.sheets.gspread.authorize", return_value=gc):
            client = SheetsClient()

    assert client._budget is None
    assert client._transactions is transactions
    assert client._accounts is accounts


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


def test_set_budget_creates_header_and_appends_new_category():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    worksheet.get_all_values.return_value = [[]]
    worksheet.get_all_records.return_value = []
    client._budget = worksheet

    client.set_budget("Food", 10000)

    worksheet.update.assert_called_once_with([["Category", "Monthly Limit"]], "A1")
    worksheet.append_row.assert_called_once_with(["Food", 10000])


def test_get_budgets_returns_empty_when_tab_missing():
    client = SheetsClient.__new__(SheetsClient)
    client._budget = None

    assert client.get_budgets() == []


def test_set_budget_creates_tab_when_missing():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    worksheet.get_all_values.return_value = []
    worksheet.get_all_records.return_value = []
    spreadsheet = MagicMock()
    spreadsheet.add_worksheet.return_value = worksheet
    client._spreadsheet = spreadsheet
    client._budget = None

    client.set_budget("Food", 10000)

    spreadsheet.add_worksheet.assert_called_once_with(title="Budget", rows=100, cols=2)
    worksheet.update.assert_called_once_with([["Category", "Monthly Limit"]], "A1")
    worksheet.append_row.assert_called_once_with(["Food", 10000])


def test_set_budget_updates_existing_category_case_insensitively():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    worksheet.get_all_values.return_value = [["Category", "Monthly Limit"]]
    worksheet.get_all_records.return_value = [
        {"Category": "Food", "Monthly Limit": 8000},
    ]
    client._budget = worksheet

    client.set_budget("food", 10000)

    worksheet.update_cell.assert_any_call(2, 1, "Food")
    worksheet.update_cell.assert_any_call(2, 2, 10000)
    worksheet.append_row.assert_not_called()


def test_get_account_aliases_returns_alias_mapping():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    worksheet.get_all_records.return_value = [
        {"Alias": "เงินเก็บ", "Account": "SCB Dividend"},
        {"Alias": "", "Account": "SCB Savings"},
        {"Alias": "bad", "Account": ""},
    ]
    client._account_aliases = worksheet

    assert client.get_account_aliases() == {"เงินเก็บ": "SCB Dividend"}


def test_get_account_aliases_returns_empty_when_tab_missing():
    client = SheetsClient.__new__(SheetsClient)
    client._account_aliases = None

    assert client.get_account_aliases() == {}


def test_add_account_alias_creates_tab_when_missing():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    worksheet.get_all_values.return_value = []
    worksheet.get_all_records.return_value = []
    spreadsheet = MagicMock()
    spreadsheet.add_worksheet.return_value = worksheet
    client._spreadsheet = spreadsheet
    client._account_aliases = None

    client.add_account_alias("เงินเก็บ", "SCB Dividend")

    spreadsheet.add_worksheet.assert_called_once_with(title="AccountAliases", rows=100, cols=2)
    worksheet.update.assert_called_once_with([["Alias", "Account"]], "A1")
    worksheet.append_row.assert_called_once_with(["เงินเก็บ", "SCB Dividend"])


def test_add_account_alias_updates_existing_alias_case_insensitively():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    worksheet.get_all_values.return_value = [["Alias", "Account"]]
    worksheet.get_all_records.return_value = [
        {"Alias": "DIME", "Account": "Dime Save"},
    ]
    client._account_aliases = worksheet

    client.add_account_alias("dime", "Dime USD")

    worksheet.update_cell.assert_any_call(2, 1, "DIME")
    worksheet.update_cell.assert_any_call(2, 2, "Dime USD")
    worksheet.append_row.assert_not_called()


def test_get_recurring_items_returns_active_items_with_rows():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    worksheet.get_all_records.return_value = [
        {"Active": "TRUE", "Description": "Netflix"},
        {"Active": "FALSE", "Description": "Old"},
    ]
    client._recurring = worksheet

    assert client.get_recurring_items() == [
        {"Active": "TRUE", "Description": "Netflix", "_row": 2},
    ]


def test_add_recurring_item_creates_tab_when_missing():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    worksheet.get_all_values.return_value = []
    spreadsheet = MagicMock()
    spreadsheet.add_worksheet.return_value = worksheet
    client._spreadsheet = spreadsheet
    client._recurring = None

    client.add_recurring_item(5, "expense", "Food", "Netflix", 420, "CardX Installments")

    spreadsheet.add_worksheet.assert_called_once_with(title="Recurring", rows=100, cols=8)
    worksheet.update.assert_called_once_with(
        [["Active", "Day", "Type", "Category", "Description", "Amount", "Account", "LastRunMonth"]],
        "A1",
    )
    worksheet.append_row.assert_called_once_with([
        "TRUE",
        5,
        "expense",
        "Food",
        "Netflix",
        420,
        "CardX Installments",
        "",
    ])


def test_mark_recurring_item_run_updates_last_run_month():
    client = SheetsClient.__new__(SheetsClient)
    worksheet = MagicMock()
    client._recurring = worksheet

    client.mark_recurring_item_run(4, "2026-07")

    worksheet.update_cell.assert_called_once_with(4, 8, "2026-07")
