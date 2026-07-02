import json
import os
from datetime import date

import gspread
from gspread.exceptions import WorksheetNotFound
from google.oauth2.service_account import Credentials

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


class SheetsClient:
    def __init__(self):
        creds_json = os.environ.get("GOOGLE_SHEETS_CREDENTIALS_JSON", "")
        spreadsheet_id = os.environ["GOOGLE_SHEETS_SPREADSHEET_ID"]

        if creds_json:
            creds_dict = json.loads(creds_json)
            creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
        else:
            creds = Credentials.from_service_account_file("credentials.json", scopes=SCOPES)

        gc = gspread.authorize(creds)
        self._spreadsheet = gc.open_by_key(spreadsheet_id)
        self._transactions = self._spreadsheet.worksheet("Transactions")
        self._accounts = self._spreadsheet.worksheet("Accounts")
        try:
            self._budget = self._spreadsheet.worksheet("Budget")
        except WorksheetNotFound:
            self._budget = None
        try:
            self._categories = self._spreadsheet.worksheet("Categories")
        except WorksheetNotFound:
            self._categories = None
        try:
            self._recurring = self._spreadsheet.worksheet("Recurring")
        except WorksheetNotFound:
            self._recurring = None
        try:
            self._account_aliases = self._spreadsheet.worksheet("AccountAliases")
        except WorksheetNotFound:
            self._account_aliases = None

    def append_transaction(self, tx_date: date, tx_type: str, category: str,
                           description: str, amount: float, note: str = "",
                           payment: str = "") -> None:
        row = [tx_date.isoformat(), tx_type, category, description, amount, note, payment]
        self._transactions.append_row(row)

    def get_last_transaction(self) -> dict | None:
        records = self._transactions.get_all_records()
        if not records:
            return None
        return records[-1]

    def get_recent_transactions(self, limit: int = 5) -> list[dict]:
        records = self._transactions.get_all_records()
        indexed = []
        for row_number, record in enumerate(records, start=2):
            indexed.append({**record, "_row": row_number})
        return list(reversed(indexed[-limit:]))

    def delete_last_transaction(self) -> dict | None:
        txn = self.get_last_transaction()
        if txn is None:
            return None
        records = self._transactions.get_all_records()
        self._transactions.delete_rows(len(records) + 1)
        return txn

    def delete_transaction_row(self, row_number: int) -> None:
        self._transactions.delete_rows(row_number)

    def get_transactions(self, month: str = "") -> list[dict]:
        records = self._transactions.get_all_records()
        if month:
            records = [r for r in records if str(r.get("Date", "")).startswith(month)]
        return records

    def get_budgets(self) -> list[dict]:
        if self._budget is None:
            return []
        return self._budget.get_all_records()

    def set_budget(self, category: str, monthly_limit: float) -> None:
        if self._budget is None:
            self._budget = self._spreadsheet.add_worksheet(
                title="Budget",
                rows=100,
                cols=2,
            )
        _ensure_header(self._budget, ["Category", "Monthly Limit"])
        records = self._budget.get_all_records()
        for i, row in enumerate(records, start=2):
            existing_category = str(row.get("Category", "")).strip()
            if existing_category.lower() == category.lower():
                self._budget.update_cell(i, 1, existing_category or category)
                self._budget.update_cell(i, 2, monthly_limit)
                return
        self._budget.append_row([category, monthly_limit])

    def get_accounts(self) -> list[dict]:
        return self._accounts.get_all_records()

    def get_account_aliases(self) -> dict[str, str]:
        if self._account_aliases is None:
            return {}
        records = self._account_aliases.get_all_records()
        aliases: dict[str, str] = {}
        for row in records:
            alias = str(row.get("Alias", "")).strip()
            account = str(row.get("Account", "")).strip()
            if alias and account:
                aliases[alias] = account
        return aliases

    def add_account_alias(self, alias: str, account: str) -> None:
        if self._account_aliases is None:
            self._account_aliases = self._spreadsheet.add_worksheet(
                title="AccountAliases",
                rows=100,
                cols=2,
            )
        _ensure_header(self._account_aliases, ["Alias", "Account"])

        records = self._account_aliases.get_all_records()
        for i, row in enumerate(records, start=2):
            existing_alias = str(row.get("Alias", "")).strip()
            if existing_alias.lower() == alias.lower():
                self._account_aliases.update_cell(i, 1, existing_alias or alias)
                self._account_aliases.update_cell(i, 2, account)
                return
        self._account_aliases.append_row([alias, account])

    def get_expense_categories(self) -> dict[str, list[str]]:
        if self._categories is None:
            return {}
        records = self._categories.get_all_records()
        categories: dict[str, list[str]] = {}
        for row in records:
            category = str(row.get("Category", "")).strip()
            raw_keywords = str(row.get("Keywords", "")).strip()
            if not category:
                continue
            keywords = [k.strip() for k in raw_keywords.split(",") if k.strip()]
            categories[category] = keywords
        return categories

    def add_expense_category(self, category: str, keywords: list[str]) -> None:
        if self._categories is None:
            self._categories = self._spreadsheet.add_worksheet(
                title="Categories",
                rows=100,
                cols=2,
            )
            self._categories.append_row(["Category", "Keywords"])

        records = self._categories.get_all_records()
        for i, row in enumerate(records, start=2):
            existing_category = str(row.get("Category", "")).strip()
            if existing_category.lower() == category.lower():
                existing = str(row.get("Keywords", "")).strip()
                existing_keywords = [k.strip() for k in existing.split(",") if k.strip()]
                merged = _dedupe_case_insensitive([existing_category, *existing_keywords, *keywords])
                keyword_text = ", ".join(merged)
                self._categories.update_cell(i, 2, keyword_text)
                return
        deduped = _dedupe_case_insensitive([category, *keywords])
        keyword_text = ", ".join(deduped)
        self._categories.append_row([category, keyword_text])

    def get_recurring_items(self) -> list[dict]:
        if self._recurring is None:
            return []
        records = self._recurring.get_all_records()
        indexed = []
        for row_number, record in enumerate(records, start=2):
            active = str(record.get("Active", "TRUE")).strip().lower()
            if active in ("false", "no", "0", "inactive"):
                continue
            indexed.append({**record, "_row": row_number})
        return indexed

    def add_recurring_item(self, day: int, tx_type: str, category: str,
                           description: str, amount: float, account: str) -> None:
        if self._recurring is None:
            self._recurring = self._spreadsheet.add_worksheet(
                title="Recurring",
                rows=100,
                cols=8,
            )
        _ensure_header(
            self._recurring,
            ["Active", "Day", "Type", "Category", "Description", "Amount", "Account", "LastRunMonth"],
        )
        self._recurring.append_row([
            "TRUE",
            day,
            tx_type,
            category,
            description,
            amount,
            account,
            "",
        ])

    def mark_recurring_item_run(self, row_number: int, month: str) -> None:
        if self._recurring is not None:
            self._recurring.update_cell(row_number, 8, month)

    def update_account_balance(self, account: str, delta: float) -> float | None:
        records = self._accounts.get_all_records()
        for i, row in enumerate(records, start=2):
            if row["Account"] == account:
                new_balance = float(row["Balance"]) + delta
                self._accounts.update_cell(i, 3, round(new_balance, 2))
                return round(new_balance, 2)
        return None

    def get_spent_by_category(self, month: str) -> dict[str, float]:
        records = self.get_transactions(month)
        spent: dict[str, float] = {}
        for r in records:
            if r.get("Type") == "expense":
                cat = r["Category"]
                spent[cat] = spent.get(cat, 0) + r["Amount"]
        return spent


def _dedupe_case_insensitive(values: list[str]) -> list[str]:
    seen = set()
    deduped = []
    for value in values:
        cleaned = value.strip()
        key = cleaned.lower()
        if not cleaned or key in seen:
            continue
        seen.add(key)
        deduped.append(cleaned)
    return deduped


def _worksheet_is_empty(worksheet) -> bool:
    values = worksheet.get_all_values()
    return not values or all(not any(str(cell).strip() for cell in row) for row in values)


def _ensure_header(worksheet, headers: list[str]) -> None:
    if _worksheet_is_empty(worksheet):
        worksheet.update([headers], "A1")
