from datetime import date, timedelta
from unittest.mock import MagicMock
from agents.april import handle


DEFAULT_ACCOUNTS = [
    {"Account": "SCB Savings", "Type": "savings", "Balance": "50000", "Group": "Daily"},
    {"Account": "SCB Dividend", "Type": "savings", "Balance": "22268", "Group": "Passive"},
    {"Account": "KKP FCD", "Type": "savings", "Balance": "3412.45", "Group": "Passive"},
    {"Account": "Dime USD", "Type": "savings", "Balance": "7238.62", "Group": "Passive"},
    {"Account": "Dime Save", "Type": "savings", "Balance": "98", "Group": "Passive"},
    {"Account": "YouTrip", "Type": "savings", "Balance": "11438", "Group": "Passive"},
    {"Account": "US Stocks", "Type": "savings", "Balance": "46112.61", "Group": "Investment"},
    {"Account": "Thai Stocks (Globlex)", "Type": "savings", "Balance": "168765", "Group": "Investment"},
    {"Account": "Thai Stocks (Krungsri)", "Type": "savings", "Balance": "292544", "Group": "Investment"},
    {"Account": "Gold", "Type": "savings", "Balance": "1375", "Group": "Investment"},
    {"Account": "PVD", "Type": "savings", "Balance": "290000", "Group": "Future"},
    {"Account": "Paotung", "Type": "savings", "Balance": "109", "Group": "Daily"},
    {"Account": "KTC ROP", "Type": "credit", "Balance": "397", "Group": "Daily"},
    {"Account": "TTB Absolute", "Type": "credit", "Balance": "1839", "Group": "Daily"},
    {"Account": "CardX Installments", "Type": "credit", "Balance": "88726", "Group": "Debt"},
    {"Account": "Car Loan", "Type": "credit", "Balance": "530564", "Group": "Debt"},
    {"Account": "Cash", "Type": "savings", "Balance": "0", "Group": "Daily"},
    {"Account": "Binance", "Type": "savings", "Balance": "0", "Group": "Investment"},
    {"Account": "Binance TH", "Type": "savings", "Balance": "0", "Group": "Investment"},
]
DEFAULT_NEW_BALANCE = object()


def make_client(transactions=None, accounts=None, budgets=None, spent=None, new_balance=DEFAULT_NEW_BALANCE):
    client = MagicMock()
    client.get_transactions.return_value = transactions or []
    client.get_accounts.return_value = accounts if accounts is not None else DEFAULT_ACCOUNTS
    client.get_account_aliases.return_value = {}
    client.get_budgets.return_value = budgets or []
    client.get_spent_by_category.return_value = spent or {}
    client.get_expense_categories.return_value = {}
    client.get_last_transaction.return_value = None
    client.get_recent_transactions.return_value = []
    client.get_recurring_items.return_value = []
    client.update_account_balance.return_value = 0 if new_balance is DEFAULT_NEW_BALANCE else new_balance
    return client


def test_expense_records_to_sheets():
    client = make_client()
    result = handle("กาแฟ 65", client)
    assert "บันทึกแล้ว" in result
    assert "65" in result
    assert "Food" in result
    client.append_transaction.assert_called_once()
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["tx_type"] == "expense"
    assert kwargs["amount"] == 65.0
    assert kwargs["category"] == "Food"


def test_expense_accepts_two_decimal_amount():
    client = make_client(new_balance=49812.2)
    result = handle("ราดหน้า 187.80", client)
    assert "187.80" in result
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["amount"] == 187.80
    client.update_account_balance.assert_called_once_with("SCB Savings", -187.80)


def test_expense_uses_last_number_as_amount():
    client = make_client()
    result = handle("ซื้อ 2 ชิ้น 100", client)
    assert "100" in result
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["amount"] == 100.0
    assert kwargs["description"] == "ซื้อ 2 ชิ้น"


def test_expense_detects_payment_before_amount():
    client = make_client(new_balance=397.0)
    result = handle("กาแฟ ktc 65", client)
    assert "KTC ROP" in result
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["description"] == "กาแฟ"
    assert kwargs["payment"] == "KTC ROP"
    client.update_account_balance.assert_called_once_with("KTC ROP", 65.0)


def test_expense_detects_payment_after_baht_word():
    client = make_client(new_balance=397.0)
    result = handle("กาแฟ 65 บาท ktc", client)
    assert "KTC ROP" in result
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["description"] == "กาแฟ"
    assert kwargs["payment"] == "KTC ROP"


def test_expense_accepts_yesterday_date_thai():
    client = make_client()
    result = handle("เมื่อวาน กาแฟ 65", client)
    expected = date.today() - timedelta(days=1)
    assert expected.isoformat() in result
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["tx_date"] == expected
    assert kwargs["description"] == "กาแฟ"


def test_expense_accepts_yesterday_date_english():
    client = make_client()
    result = handle("กาแฟ 65 yesterday", client)
    expected = date.today() - timedelta(days=1)
    assert expected.isoformat() in result
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["tx_date"] == expected
    assert kwargs["description"] == "กาแฟ"


def test_expense_accepts_iso_date():
    client = make_client()
    result = handle("2026-06-30 ราดหน้า 187.80", client)
    assert "2026-06-30" in result
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["tx_date"] == date(2026, 6, 30)
    assert kwargs["description"] == "ราดหน้า"


def test_expense_rejects_more_than_two_decimal_places():
    client = make_client()
    result = handle("ราดหน้า 187.899", client)
    assert "ไม่เจอ" in result
    client.append_transaction.assert_not_called()


def test_expense_uses_added_category_keywords():
    client = make_client()
    client.get_expense_categories.return_value = {
        "Subscription": ["openai", "netflix"],
    }
    result = handle("openai 699 ttb", client)
    assert "Subscription" in result
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["category"] == "Subscription"


def test_add_category_records_keywords():
    client = make_client()
    result = handle("add category Subscription: openai, netflix", client)
    assert "เพิ่ม category แล้ว" in result
    client.add_expense_category.assert_called_once_with(
        "Subscription",
        ["Subscription", "openai", "netflix"],
    )


def test_add_category_requires_colon():
    client = make_client()
    result = handle("add category Subscription openai netflix", client)
    assert "ใช้แบบนี้" in result
    client.add_expense_category.assert_not_called()


def test_add_account_alias_records_resolved_account():
    client = make_client()
    result = handle("add alias เงินเก็บ: SCB Dividend", client)
    assert "เพิ่ม alias แล้ว" in result
    client.add_account_alias.assert_called_once_with("เงินเก็บ", "SCB Dividend")


def test_add_account_alias_rejects_unknown_account():
    client = make_client()
    result = handle("add alias unknown: Not Real", client)
    assert "ไม่พบบัญชี" in result
    client.add_account_alias.assert_not_called()


def test_list_added_categories():
    client = make_client()
    client.get_expense_categories.return_value = {
        "Subscription": ["openai", "netflix"],
    }
    result = handle("categories", client)
    assert "Subscription" in result
    assert "openai" in result


def test_expense_with_payment_method():
    client = make_client(new_balance=397.0)
    result = handle("กาแฟ 65 ktc", client)
    assert "KTC ROP" in result
    client.update_account_balance.assert_called_once_with("KTC ROP", 65.0)


def test_expense_with_cardx_uses_installments_account():
    client = make_client(new_balance=1065.0)
    result = handle("กาแฟ 65 cardx", client)
    assert "CardX" in result
    client.update_account_balance.assert_called_once_with("CardX Installments", 65.0)


def test_expense_can_use_full_account_name():
    client = make_client(new_balance=88.0)
    result = handle("กาแฟ 10 Dime Save", client)
    assert "Dime Save" in result
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["description"] == "กาแฟ"
    assert kwargs["payment"] == "Dime Save"
    client.update_account_balance.assert_called_once_with("Dime Save", -10.0)


def test_expense_can_use_investment_account_alias():
    client = make_client(new_balance=168755.0)
    result = handle("coffee 10 globlex", client)
    assert "Thai Stocks (Globlex)" in result
    client.update_account_balance.assert_called_once_with("Thai Stocks (Globlex)", -10.0)


def test_expense_can_use_sheet_account_alias():
    client = make_client(new_balance=22258.0)
    client.get_account_aliases.return_value = {"เงินเก็บ": "SCB Dividend"}
    result = handle("coffee 10 เงินเก็บ", client)
    assert "SCB Dividend" in result
    client.update_account_balance.assert_called_once_with("SCB Dividend", -10.0)


def test_expense_supports_all_account_aliases():
    cases = [
        ("scb dividend", "SCB Dividend", -10.0),
        ("kkp", "KKP FCD", -10.0),
        ("dime usd", "Dime USD", -10.0),
        ("dime save", "Dime Save", -10.0),
        ("youtrip", "YouTrip", -10.0),
        ("us stocks", "US Stocks", -10.0),
        ("globlex", "Thai Stocks (Globlex)", -10.0),
        ("krungsri", "Thai Stocks (Krungsri)", -10.0),
        ("gold", "Gold", -10.0),
        ("pvd", "PVD", -10.0),
        ("paotung", "Paotung", -10.0),
        ("เป๋าตังค์", "Paotung", -10.0),
        ("ktc", "KTC ROP", 10.0),
        ("ttb", "TTB Absolute", 10.0),
        ("cardx", "CardX Installments", 10.0),
        ("loan", "Car Loan", 10.0),
        ("ผ่อนรถ", "Car Loan", 10.0),
        ("cash", "Cash", -10.0),
        ("binance", "Binance", -10.0),
        ("binance th", "Binance TH", -10.0),
    ]
    for alias, account, delta in cases:
        client = make_client(new_balance=100.0)
        handle(f"coffee 10 {alias}", client)
        client.update_account_balance.assert_called_once_with(account, delta)


def test_expense_deducts_scb_by_default():
    client = make_client(new_balance=49935.0)
    handle("กาแฟ 65", client)
    client.update_account_balance.assert_called_once_with("SCB Savings", -65.0)


def test_income_records_to_sheets():
    client = make_client(new_balance=154000.0)
    result = handle("เงินเดือน 50000", client)
    assert "บันทึกแล้ว" in result
    assert "50,000" in result
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["tx_type"] == "income"
    assert kwargs["amount"] == 50000.0


def test_income_can_use_full_account_name():
    client = make_client(new_balance=598.0)
    result = handle("รับเงิน 500 Dime Save", client)
    assert "Dime Save" in result
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["description"] == "รับเงิน"
    assert kwargs["payment"] == "Dime Save"
    client.update_account_balance.assert_called_once_with("Dime Save", 500.0)


def test_income_to_credit_account_reduces_outstanding():
    client = make_client(new_balance=88226.0)
    result = handle("ได้เงินคืน 500 cardx", client)
    assert "CardX Installments" in result
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["payment"] == "CardX Installments"
    client.update_account_balance.assert_called_once_with("CardX Installments", -500.0)


def test_expense_does_not_append_when_balance_account_missing():
    client = make_client(new_balance=None)
    result = handle("กาแฟ 65 เป๋าตัง", client)
    assert "ไม่พบบัญชี" in result
    client.append_transaction.assert_not_called()


def test_expense_rolls_back_balance_when_append_fails():
    client = make_client()
    client.update_account_balance.side_effect = [49935.0, 50000.0]
    client.append_transaction.side_effect = RuntimeError("append boom")
    result = handle("กาแฟ 65", client)
    assert "บันทึกไม่สำเร็จ" in result
    assert client.update_account_balance.call_args_list[0].args == ("SCB Savings", -65.0)
    assert client.update_account_balance.call_args_list[1].args == ("SCB Savings", 65.0)


def test_income_rolls_back_balance_when_append_fails():
    client = make_client()
    client.update_account_balance.side_effect = [154000.0, 104000.0]
    client.append_transaction.side_effect = RuntimeError("append boom")
    result = handle("เงินเดือน 50000", client)
    assert "บันทึกไม่สำเร็จ" in result
    assert client.update_account_balance.call_args_list[0].args == ("SCB Savings", 50000.0)
    assert client.update_account_balance.call_args_list[1].args == ("SCB Savings", -50000.0)


def test_undo_last_expense_deletes_row_and_reverses_balance():
    client = make_client(new_balance=50000.0)
    client.get_last_transaction.return_value = {
        "Type": "expense",
        "Category": "Food",
        "Description": "กาแฟ",
        "Amount": 65,
        "Payment": "",
    }
    result = handle("undo", client)
    assert "ลบรายการล่าสุดแล้ว" in result
    client.get_last_transaction.assert_called_once()
    client.delete_last_transaction.assert_called_once()
    client.update_account_balance.assert_called_once_with("SCB Savings", 65.0)


def test_undo_last_credit_expense_reverses_outstanding():
    client = make_client(new_balance=332.0)
    client.get_last_transaction.return_value = {
        "Type": "expense",
        "Category": "Food",
        "Description": "กาแฟ",
        "Amount": 65,
        "Payment": "KTC ROP",
    }
    handle("ลบล่าสุด", client)
    client.update_account_balance.assert_called_once_with("KTC ROP", -65.0)


def test_undo_last_cardx_expense_reverses_installments_account():
    client = make_client(new_balance=1000.0)
    client.get_last_transaction.return_value = {
        "Type": "expense",
        "Category": "Food",
        "Description": "กาแฟ",
        "Amount": 65,
        "Payment": "CardX",
    }
    handle("ลบล่าสุด", client)
    client.update_account_balance.assert_called_once_with("CardX Installments", -65.0)


def test_undo_last_income_reverses_scb_balance():
    client = make_client(new_balance=100000.0)
    client.get_last_transaction.return_value = {
        "Type": "income",
        "Category": "Income",
        "Description": "เงินเดือน",
        "Amount": 50000,
        "Payment": "",
    }
    handle("delete last", client)
    client.update_account_balance.assert_called_once_with("SCB Savings", -50000.0)


def test_undo_last_income_to_named_account_reverses_that_account():
    client = make_client(new_balance=98.0)
    client.get_last_transaction.return_value = {
        "Type": "income",
        "Category": "Income",
        "Description": "รับเงิน",
        "Amount": 500,
        "Payment": "Dime Save",
    }
    handle("delete last", client)
    client.update_account_balance.assert_called_once_with("Dime Save", -500.0)


def test_undo_does_not_delete_when_balance_update_fails():
    client = make_client()
    client.get_last_transaction.return_value = {
        "Type": "expense",
        "Category": "Food",
        "Description": "กาแฟ",
        "Amount": 65,
        "Payment": "",
    }
    client.update_account_balance.side_effect = RuntimeError("boom")
    result = handle("undo", client)
    assert "ยังไม่ลบรายการ" in result
    client.delete_last_transaction.assert_not_called()


def test_undo_rolls_back_reverse_when_delete_fails():
    client = make_client()
    client.get_last_transaction.return_value = {
        "Type": "expense",
        "Category": "Food",
        "Description": "กาแฟ",
        "Amount": 65,
        "Payment": "",
    }
    client.update_account_balance.side_effect = [50000.0, 49935.0]
    client.delete_last_transaction.side_effect = RuntimeError("delete boom")
    result = handle("undo", client)
    assert "rollback ยอดบัญชีแล้ว" in result
    assert client.update_account_balance.call_args_list[0].args == ("SCB Savings", 65.0)
    assert client.update_account_balance.call_args_list[1].args == ("SCB Savings", -65.0)


def test_recent_transactions_lists_numbered_items():
    client = make_client()
    client.get_recent_transactions.return_value = [
        {
            "_row": 4,
            "Date": "2026-07-01",
            "Type": "expense",
            "Category": "Food",
            "Description": "กาแฟ",
            "Amount": 65,
            "Payment": "KTC ROP",
        },
        {
            "_row": 3,
            "Date": "2026-07-01",
            "Type": "income",
            "Category": "Income",
            "Description": "เงินเดือน",
            "Amount": 50000,
            "Payment": "",
        },
    ]
    result = handle("recent", client)
    assert "1. 2026-07-01" in result
    assert "กาแฟ 65 บาท" in result
    assert "2. 2026-07-01" in result
    assert "เงินเดือน 50,000 บาท" in result


def test_delete_recent_reverses_balance_and_deletes_row():
    client = make_client(new_balance=50000.0)
    client.get_recent_transactions.return_value = [
        {
            "_row": 4,
            "Type": "expense",
            "Category": "Food",
            "Description": "กาแฟ",
            "Amount": 65,
            "Payment": "",
        },
    ]
    result = handle("delete 1", client)
    assert "ลบรายการแล้ว" in result
    client.update_account_balance.assert_called_once_with("SCB Savings", 65.0)
    client.delete_transaction_row.assert_called_once_with(4)


def test_delete_recent_credit_expense_reverses_outstanding():
    client = make_client(new_balance=332.0)
    client.get_recent_transactions.return_value = [
        {
            "_row": 4,
            "Type": "expense",
            "Category": "Food",
            "Description": "กาแฟ",
            "Amount": 65,
            "Payment": "KTC ROP",
        },
    ]
    handle("ลบ 1", client)
    client.update_account_balance.assert_called_once_with("KTC ROP", -65.0)
    client.delete_transaction_row.assert_called_once_with(4)


def test_transfer_between_savings_accounts():
    client = make_client()
    client.update_account_balance.side_effect = [49000.0, 1098.0]
    result = handle("transfer 1000 from SCB Savings to Dime Save", client)
    assert "โอนแล้ว" in result
    assert "SCB Savings" in result
    assert "Dime Save" in result
    assert client.update_account_balance.call_args_list[0].args == ("SCB Savings", -1000.0)
    assert client.update_account_balance.call_args_list[1].args == ("Dime Save", 1000.0)
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["tx_type"] == "transfer"
    assert kwargs["payment"] == "SCB Savings -> Dime Save"


def test_transfer_to_credit_account_reduces_outstanding():
    client = make_client()
    client.update_account_balance.side_effect = [49000.0, 88626.0]
    handle("โอน 100 จาก SCB Savings ไป cardx", client)
    assert client.update_account_balance.call_args_list[0].args == ("SCB Savings", -100.0)
    assert client.update_account_balance.call_args_list[1].args == ("CardX Installments", -100.0)


def test_transfer_rolls_back_both_balances_when_append_fails():
    client = make_client()
    client.update_account_balance.side_effect = [49000.0, 1098.0, 50000.0, 98.0]
    client.append_transaction.side_effect = RuntimeError("append boom")
    result = handle("transfer 1000 from SCB Savings to Dime Save", client)
    assert "โอนไม่สำเร็จ" in result
    assert "rollback ยอดบัญชีแล้ว" in result
    assert client.update_account_balance.call_args_list[0].args == ("SCB Savings", -1000.0)
    assert client.update_account_balance.call_args_list[1].args == ("Dime Save", 1000.0)
    assert client.update_account_balance.call_args_list[2].args == ("SCB Savings", 1000.0)
    assert client.update_account_balance.call_args_list[3].args == ("Dime Save", -1000.0)


def test_undo_transfer_reverses_both_accounts():
    client = make_client()
    client.get_last_transaction.return_value = {
        "Type": "transfer",
        "Category": "Transfer",
        "Description": "SCB Savings to Dime Save",
        "Amount": 1000,
        "Payment": "SCB Savings -> Dime Save",
    }
    client.update_account_balance.side_effect = [50000.0, 98.0]
    result = handle("undo", client)
    assert "ย้อนโอน" in result
    assert client.update_account_balance.call_args_list[0].args == ("SCB Savings", 1000.0)
    assert client.update_account_balance.call_args_list[1].args == ("Dime Save", -1000.0)
    client.delete_last_transaction.assert_called_once()


def test_undo_transfer_rolls_back_source_when_destination_reverse_fails():
    client = make_client()
    client.get_last_transaction.return_value = {
        "Type": "transfer",
        "Category": "Transfer",
        "Description": "SCB Savings to Dime Save",
        "Amount": 1000,
        "Payment": "SCB Savings -> Dime Save",
    }
    client.update_account_balance.side_effect = [50000.0, None, 49000.0]
    result = handle("undo", client)
    assert "ยังไม่ลบรายการ" in result
    assert client.update_account_balance.call_args_list[0].args == ("SCB Savings", 1000.0)
    assert client.update_account_balance.call_args_list[1].args == ("Dime Save", -1000.0)
    assert client.update_account_balance.call_args_list[2].args == ("SCB Savings", -1000.0)
    client.delete_last_transaction.assert_not_called()


def test_delete_recent_rejects_out_of_range_number():
    client = make_client()
    client.get_recent_transactions.return_value = [
        {
            "_row": 4,
            "Type": "expense",
            "Category": "Food",
            "Description": "กาแฟ",
            "Amount": 65,
            "Payment": "",
        },
    ]
    result = handle("delete 2", client)
    assert "เลขรายการไม่ถูกต้อง" in result
    client.update_account_balance.assert_not_called()
    client.delete_transaction_row.assert_not_called()


def test_delete_recent_does_not_delete_when_balance_update_fails():
    client = make_client()
    client.get_recent_transactions.return_value = [
        {
            "_row": 4,
            "Type": "expense",
            "Category": "Food",
            "Description": "กาแฟ",
            "Amount": 65,
            "Payment": "",
        },
    ]
    client.update_account_balance.side_effect = RuntimeError("boom")
    result = handle("delete 1", client)
    assert "ยังไม่ลบรายการ" in result
    client.delete_transaction_row.assert_not_called()


def test_delete_recent_rolls_back_reverse_when_delete_row_fails():
    client = make_client()
    client.get_recent_transactions.return_value = [
        {
            "_row": 4,
            "Type": "expense",
            "Category": "Food",
            "Description": "กาแฟ",
            "Amount": 65,
            "Payment": "",
        },
    ]
    client.update_account_balance.side_effect = [50000.0, 49935.0]
    client.delete_transaction_row.side_effect = RuntimeError("delete boom")
    result = handle("delete 1", client)
    assert "rollback ยอดบัญชีแล้ว" in result
    assert client.update_account_balance.call_args_list[0].args == ("SCB Savings", 65.0)
    assert client.update_account_balance.call_args_list[1].args == ("SCB Savings", -65.0)


def test_summary_keyword():
    client = make_client(
        transactions=[
            {"Type": "income", "Amount": 1000, "Category": "Income"},
            {"Type": "expense", "Amount": 200, "Category": "Food"},
        ],
        accounts=[
            {"Account": "SCB Savings", "Type": "savings", "Balance": "50000", "Group": "Daily"},
        ],
    )
    result = handle("summary", client)
    assert "Summary" in result
    assert "1,000" in result
    assert "200" in result
    assert "SCB Savings" in result


def test_summary_preserves_decimal_amounts():
    client = make_client(
        transactions=[
            {"Type": "expense", "Amount": 187.8, "Category": "Food"},
        ],
        accounts=[],
    )
    result = handle("summary", client)
    assert "187.80" in result


def test_summary_thai_keyword():
    client = make_client()
    result = handle("สรุป", client)
    assert "Summary" in result


def test_balance_keyword():
    client = make_client(
        accounts=[
            {"Account": "SCB Savings", "Type": "savings", "Balance": "50000", "Group": "Daily"},
            {"Account": "KTC ROP", "Type": "credit", "Balance": "397", "Group": "Daily"},
        ]
    )
    result = handle("balance", client)
    assert "SCB Savings" in result
    assert "50,000" in result
    assert "KTC ROP" in result


def test_manual_keyword_lists_core_commands():
    client = make_client()
    result = handle("manual", client)
    assert "April commands" in result
    assert "กาแฟ 65 cardx" in result
    assert "รับเงิน 500 Dime Save" in result
    assert "transfer 1000 from SCB Savings to Dime Save" in result
    assert "summary / สรุป" in result
    assert "delete 1 / ลบ 1" in result
    assert "budget Food 10000" in result
    assert "add alias เงินเก็บ: SCB Dividend" in result
    assert "ตั้งรายเดือน รายจ่าย 5 Food Netflix 420 cardx" in result
    assert "apply recurring" in result
    assert "เป๋าตังค์" in result
    assert "ผ่อนรถ" in result
    client.append_transaction.assert_not_called()


def test_set_budget_records_monthly_limit():
    client = make_client()
    result = handle("set budget Food 10000", client)
    assert "ตั้ง budget แล้ว" in result
    client.set_budget.assert_called_once_with("Food", 10000.0)


def test_budget_status_lists_spent_against_limits():
    client = make_client(
        budgets=[
            {"Category": "Food", "Monthly Limit": 10000},
            {"Category": "Transportation", "Monthly Limit": 3000},
        ],
        spent={"Food": 2500},
    )
    result = handle("budget", client)
    assert "Budget" in result
    assert "Food: 2,500/10,000" in result
    assert "Transportation: 0/3,000" in result


def test_add_recurring_expense_records_item():
    client = make_client()
    result = handle("monthly expense 5 Food Netflix 420 cardx", client)
    assert "เพิ่มรายการประจำแล้ว" in result
    client.add_recurring_item.assert_called_once_with(
        5,
        "expense",
        "Food",
        "Netflix",
        420.0,
        "CardX Installments",
    )


def test_add_recurring_income_records_item():
    client = make_client()
    result = handle("monthly income 30 Income เงินเดือน 50000 scb", client)
    assert "เพิ่มรายการประจำแล้ว" in result
    client.add_recurring_item.assert_called_once_with(
        30,
        "income",
        "Income",
        "เงินเดือน",
        50000.0,
        "SCB Savings",
    )


def test_list_recurring_items():
    client = make_client()
    client.get_recurring_items.return_value = [
        {
            "Day": 5,
            "Type": "expense",
            "Category": "Food",
            "Description": "Netflix",
            "Amount": 420,
            "Account": "CardX Installments",
            "LastRunMonth": "",
        }
    ]
    result = handle("recurring", client)
    assert "รายการประจำรายเดือน" in result
    assert "Netflix 420 บาท" in result
    assert "CardX Installments" in result


def test_apply_recurring_posts_due_items_once_per_month():
    client = make_client()
    month = date.today().strftime("%Y-%m")
    client.get_recurring_items.return_value = [
        {
            "_row": 2,
            "Day": 5,
            "Type": "expense",
            "Category": "Food",
            "Description": "Netflix",
            "Amount": 420,
            "Account": "CardX Installments",
            "LastRunMonth": "",
        },
        {
            "_row": 3,
            "Day": 30,
            "Type": "income",
            "Category": "Income",
            "Description": "เงินเดือน",
            "Amount": 50000,
            "Account": "SCB Savings",
            "LastRunMonth": month,
        },
    ]
    client.update_account_balance.return_value = 89146.0
    result = handle("run recurring", client)
    assert "ลงรายการประจำแล้ว" in result
    client.update_account_balance.assert_called_once_with("CardX Installments", 420.0)
    kwargs = client.append_transaction.call_args[1]
    assert kwargs["tx_type"] == "expense"
    assert kwargs["category"] == "Food"
    assert kwargs["description"] == "Netflix"
    assert kwargs["note"] == "recurring"
    assert kwargs["payment"] == "CardX Installments"
    client.mark_recurring_item_run.assert_called_once_with(2, month)


def test_apply_recurring_rolls_back_balance_when_append_fails():
    client = make_client()
    client.get_recurring_items.return_value = [
        {
            "_row": 2,
            "Day": 5,
            "Type": "expense",
            "Category": "Food",
            "Description": "Netflix",
            "Amount": 420,
            "Account": "CardX Installments",
            "LastRunMonth": "",
        },
    ]
    client.update_account_balance.side_effect = [89146.0, 88726.0]
    client.append_transaction.side_effect = RuntimeError("append boom")
    result = handle("run recurring", client)
    assert "ลงรายการประจำไม่สำเร็จ" in result
    assert client.update_account_balance.call_args_list[0].args == ("CardX Installments", 420.0)
    assert client.update_account_balance.call_args_list[1].args == ("CardX Installments", -420.0)
    client.mark_recurring_item_run.assert_not_called()


def test_expense_deducts_paotung():
    client = make_client(new_balance=381.0)
    result = handle("ข้าว 91 เป๋าตัง", client)
    assert "Paotung" in result
    assert "381" in result
    client.update_account_balance.assert_called_once_with("Paotung", -91.0)


def test_unrecognized_returns_help():
    client = make_client()
    result = handle("สวัสดี", client)
    assert "ไม่เจอ" in result
    client.append_transaction.assert_not_called()
