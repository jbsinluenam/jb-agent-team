import os
import re
import calendar
from dataclasses import dataclass, field
from datetime import date
from core.parser import parse
from core.sheets import SheetsClient
from core.categories import PAYMENT_TO_ACCOUNT

_client = None


@dataclass
class AprilContext:
    client: SheetsClient
    _accounts: list[dict] | None = None
    _account_aliases: dict[str, str] | None = None
    _expense_categories: dict[str, list[str]] | None = None
    _budgets: list[dict] | None = None
    _spent_by_month: dict[str, dict[str, float]] = field(default_factory=dict)

    def __getattr__(self, name):
        return getattr(self.client, name)

    def get_accounts(self) -> list[dict]:
        if self._accounts is None:
            self._accounts = self.client.get_accounts()
        return self._accounts

    def get_account_aliases(self) -> dict[str, str]:
        if self._account_aliases is None:
            try:
                self._account_aliases = self.client.get_account_aliases()
            except AttributeError:
                self._account_aliases = {}
        return self._account_aliases

    def get_expense_categories(self) -> dict[str, list[str]]:
        if self._expense_categories is None:
            self._expense_categories = self.client.get_expense_categories()
        return self._expense_categories

    def get_budgets(self) -> list[dict]:
        if self._budgets is None:
            self._budgets = self.client.get_budgets()
        return self._budgets

    def get_spent_by_category(self, month: str) -> dict[str, float]:
        if month not in self._spent_by_month:
            self._spent_by_month[month] = self.client.get_spent_by_category(month)
        return self._spent_by_month[month]


AprilDataSource = SheetsClient | AprilContext


def _get_client() -> SheetsClient:
    global _client
    if _client is None:
        _client = SheetsClient()
    return _client


def _reset_client() -> None:
    global _client
    _client = None


def handle(text: str, client: SheetsClient | None = None) -> str:
    if client is None:
        client = _get_client()
    ctx = AprilContext(client)

    lower = text.lower().strip()

    if lower in ("manual", "help", "commands", "วิธีใช้", "คำสั่ง", "ช่วยเหลือ"):
        return _manual()
    if lower in ("undo", "delete last", "ลบล่าสุด", "ลบรายการล่าสุด", "ยกเลิกล่าสุด"):
        return _undo_last(ctx)
    if lower in ("recent", "history", "ล่าสุด", "รายการล่าสุด"):
        return _recent_transactions(ctx)
    delete_number = _parse_delete_number(lower)
    if delete_number is not None:
        return _delete_recent(delete_number, ctx)
    if lower in ("categories", "category", "หมวด", "หมวดหมู่"):
        return _list_categories(ctx)
    if _is_add_account_alias_command(lower):
        return _add_account_alias(text, ctx)
    if _is_add_category_command(lower):
        return _add_category(text, ctx)
    if lower in ("budget", "budgets", "งบ", "งบประมาณ"):
        return _budget_status(ctx)
    if _is_set_budget_command(lower):
        return _set_budget(text, ctx)
    if lower in ("recurring", "monthly", "รายการประจำ", "รายเดือน"):
        return _list_recurring(ctx)
    if lower in ("run recurring", "apply recurring", "ลงรายการประจำ", "บันทึกรายการประจำ"):
        return _apply_recurring(ctx)
    recurring = _parse_add_recurring(text, ctx)
    if recurring is not None:
        return _add_recurring(recurring, ctx)
    transfer = _parse_transfer(text, ctx)
    if transfer is not None:
        return _record_transfer(transfer, ctx)
    if lower in ("summary", "สรุป"):
        return _summary(ctx)
    if lower in ("balance", "บัญชี"):
        return _balance(ctx)

    result = parse(text, _get_expense_categories(ctx))
    if result is None:
        return "ไม่เจอจำนวนเงิน ลองใหม่นะ เช่น กาแฟ 65"

    result["account"] = _resolve_account_for_result(result, text, ctx)
    result["description"] = _strip_account_from_description(
        result["description"],
        result["account"],
        ctx,
    )

    if result["type"] == "income":
        return _record_income(result, ctx)
    return _record_expense(result, ctx)


def _summary(client: SheetsClient) -> str:
    month = date.today().strftime("%Y-%m")
    txns = client.get_transactions(month=month)
    accounts = client.get_accounts()

    income = sum(t["Amount"] for t in txns if t.get("Type") == "income")
    expense = sum(t["Amount"] for t in txns if t.get("Type") == "expense")
    net = income - expense

    cats: dict[str, float] = {}
    for t in txns:
        if t.get("Type") == "expense":
            c = t["Category"]
            cats[c] = cats.get(c, 0) + t["Amount"]

    lines = [f"📊 Summary — {month}\n"]
    lines.append(f"💰 Income:   {_format_money(income):>10}")
    lines.append(f"💸 Expenses: {_format_money(expense):>10}")
    lines.append(f"📈 Net:      {_format_money(net):>10}\n")

    if cats:
        lines.append("Expenses by category:")
        for cat, amt in sorted(cats.items(), key=lambda x: -x[1]):
            lines.append(f"  {cat}: {_format_money(amt)}")

    daily = [a for a in accounts if a.get("Group") == "Daily"]
    if daily:
        lines.append("\n💳 Daily Accounts:")
        for a in daily:
            bal = float(a.get("Balance") or 0)
            icon = "🏦" if a.get("Type") == "savings" else "💳"
            suffix = " (outstanding)" if a.get("Type") == "credit" else ""
            lines.append(f"  {icon} {a['Account']}{suffix}: {_format_money(bal)}")

    return "\n".join(lines)


def _balance(client: SheetsClient) -> str:
    accounts = client.get_accounts()
    lines = ["💰 Account Balances\n"]
    savings = [a for a in accounts if a.get("Type") == "savings"]
    credit = [a for a in accounts if a.get("Type") == "credit"]
    for a in savings:
        bal = float(a.get("Balance") or 0)
        lines.append(f"🏦 {a['Account']}: {_format_money(bal)}")
    if credit:
        lines.append("\n💳 Outstanding:")
        for a in credit:
            bal = float(a.get("Balance") or 0)
            lines.append(f"  {a['Account']}: {_format_money(bal)}")
    return "\n".join(lines)


def _manual() -> str:
    return "\n".join([
        "April commands",
        "",
        "บันทึกรายจ่าย:",
        "- กาแฟ 65",
        "- กาแฟ 65 cardx",
        "- coffee 10 Dime Save",
        "- เมื่อวาน ข้าว 120 cash",
        "",
        "บันทึกรายรับ:",
        "- เงินเดือน 50000",
        "- รับเงิน 500 Dime Save",
        "- ได้เงินคืน 500 cardx",
        "",
        "โอนเงิน:",
        "- transfer 1000 from SCB Savings to Dime Save",
        "- โอน 100 จาก SCB Savings ไป cardx",
        "",
        "ดูข้อมูล:",
        "- manual / วิธีใช้ / คำสั่ง",
        "- summary / สรุป",
        "- balance / บัญชี",
        "- recent / history / ล่าสุด",
        "- categories / หมวด",
        "- budget / งบ / งบประมาณ",
        "- recurring / monthly / รายการประจำ / รายเดือน",
        "",
        "จัดการรายการ:",
        "- undo / ลบล่าสุด",
        "- delete 1 / ลบ 1",
        "",
        "ตั้งค่า:",
        "- add category Subscription: openai, netflix",
        "- add alias เงินเก็บ: SCB Dividend",
        "",
        "Budget:",
        "- set budget Food 10000",
        "- budget Food 10000",
        "- ตั้งงบ Food 10000",
        "",
        "รายการประจำรายเดือน:",
        "- monthly expense 5 Food Netflix 420 cardx",
        "- monthly income 30 Income เงินเดือน 50000 scb",
        "- ตั้งรายเดือน รายจ่าย 5 Food Netflix 420 cardx",
        "- recurring / รายการประจำ",
        "- run recurring / apply recurring / ลงรายการประจำ",
        "",
        "บัญชีใช้ได้ทั้งชื่อเต็มและ alias เช่น ktc, ttb, cardx, cash, paotung, เป๋าตังค์, dime save, globlex, krungsri, binance th, ผ่อนรถ",
    ])


CREDIT_ACCOUNT_TYPES = {"credit"}
TRANSFER_PAYMENT_SEPARATOR = " -> "


def _format_money(amount: float) -> str:
    value = float(amount)
    if value.is_integer():
        return f"{value:,.0f}"
    return f"{value:,.2f}"


def _get_expense_categories(client: SheetsClient) -> dict[str, list[str]]:
    try:
        categories = client.get_expense_categories()
    except AttributeError:
        return {}
    return categories if isinstance(categories, dict) else {}


def _get_accounts(client: AprilDataSource) -> list[dict]:
    try:
        accounts = client.get_accounts()
    except AttributeError:
        return []
    return accounts if isinstance(accounts, list) else []


def _account_names(client: AprilDataSource) -> list[str]:
    return [
        str(a.get("Account", "")).strip()
        for a in _get_accounts(client)
        if str(a.get("Account", "")).strip()
    ]


def _normalize_lookup(value: str) -> str:
    return re.sub(r"[^a-z0-9ก-๙]+", " ", value.lower()).strip()


def _sheet_account_aliases(client: AprilDataSource) -> dict[str, str]:
    try:
        aliases = client.get_account_aliases()
    except AttributeError:
        return {}
    return aliases if isinstance(aliases, dict) else {}


def _account_aliases(accounts: list[dict], extra_aliases: dict[str, str] | None = None) -> dict[str, str]:
    aliases = {
        "scb": "SCB Savings",
        "scb savings": "SCB Savings",
        "savings": "SCB Savings",
        "dividend": "SCB Dividend",
        "kkp": "KKP FCD",
        "fcd": "KKP FCD",
        "dime usd": "Dime USD",
        "dime save": "Dime Save",
        "youtrip": "YouTrip",
        "us stocks": "US Stocks",
        "globlex": "Thai Stocks (Globlex)",
        "krungsri": "Thai Stocks (Krungsri)",
        "gold": "Gold",
        "pvd": "PVD",
        "car loan": "Car Loan",
        "loan": "Car Loan",
        "ผ่อนรถ": "Car Loan",
        "binance": "Binance",
        "binance th": "Binance TH",
    }
    for payment, account in PAYMENT_TO_ACCOUNT.items():
        if payment:
            aliases[payment] = account
    for raw_alias, payment in {
        "ktc": "KTC ROP",
        "rop": "KTC ROP",
        "ttb": "TTB Absolute",
        "absolute": "TTB Absolute",
        "cardx": "CardX Installments",
        "cash": "Cash",
        "เงินสด": "Cash",
        "paotang": "Paotung",
        "paotung": "Paotung",
        "เป๋าตัง": "Paotung",
        "เป๋าตังค์": "Paotung",
        "เป่าตัง": "Paotung",
    }.items():
        aliases[raw_alias] = payment

    account_names = {str(a.get("Account", "")).strip() for a in accounts}
    if extra_aliases:
        for alias, account in extra_aliases.items():
            aliases[str(alias).strip()] = str(account).strip()

    for account in account_names:
        if not account:
            continue
        aliases[account] = account
        normalized = _normalize_lookup(account)
        aliases[normalized] = account
        paren_parts = re.findall(r"\(([^)]+)\)", account)
        for part in paren_parts:
            aliases[part] = account

    return {
        _normalize_lookup(alias): account
        for alias, account in aliases.items()
        if alias and account in account_names
    }


def _resolve_account_from_text(text: str, client: AprilDataSource) -> str | None:
    accounts = _get_accounts(client)
    aliases = _account_aliases(accounts, _sheet_account_aliases(client))
    normalized = f" {_normalize_lookup(text)} "
    matches = [
        (alias, account)
        for alias, account in aliases.items()
        if alias and f" {alias} " in normalized
    ]
    if not matches:
        return None
    return max(matches, key=lambda item: len(item[0]))[1]


def _account_for_payment(payment: str, client: SheetsClient) -> str:
    account = PAYMENT_TO_ACCOUNT.get(payment, payment)
    return account if account in set(_account_names(client)) else "SCB Savings"


def _resolve_account_for_result(result: dict, text: str, client: SheetsClient) -> str:
    account = _resolve_account_from_text(text, client)
    if account:
        return account
    return _account_for_payment(str(result.get("payment", "")), client)


def _strip_account_from_description(description: str, account: str, client: AprilDataSource) -> str:
    stripped = description
    aliases = [
        alias
        for alias, alias_account in _account_aliases(
            _get_accounts(client),
            _sheet_account_aliases(client),
        ).items()
        if alias_account == account
    ]
    for alias in sorted(aliases, key=len, reverse=True):
        pattern = re.escape(alias).replace(r"\ ", r"\s+")
        stripped = re.sub(rf"(?<!\w){pattern}(?!\w)", " ", stripped, flags=re.IGNORECASE)
    return " ".join(stripped.split())


def _account_type(account: str, client: SheetsClient) -> str:
    for row in _get_accounts(client):
        if str(row.get("Account", "")).strip() == account:
            return str(row.get("Type", "")).strip().lower()
    return ""


def _is_credit_account(account: str, client: SheetsClient) -> bool:
    return _account_type(account, client) in CREDIT_ACCOUNT_TYPES


def _delta_for_account(account: str, amount: float, tx_type: str, client: SheetsClient) -> float:
    is_credit = _is_credit_account(account, client)
    if tx_type == "expense":
        return amount if is_credit else -amount
    if tx_type == "income":
        return -amount if is_credit else amount
    raise ValueError(f"unsupported tx_type: {tx_type}")


def _clean_account_segment(segment: str) -> str:
    tokens = []
    for token in segment.strip().split():
        lower = token.lower()
        if lower in ("บาท", "today", "วันนี้", "yesterday", "เมื่อวาน"):
            continue
        if re.fullmatch(r"\d+(?:,\d{3})*(?:\.\d{1,2})?", token):
            continue
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", token):
            continue
        tokens.append(token)
    return " ".join(tokens)


def _parse_transfer(text: str, client: SheetsClient) -> dict | None:
    lower = text.lower().strip()
    if not (lower.startswith("transfer ") or lower.startswith("โอน")):
        return None

    parsed = parse(text, _get_expense_categories(client))
    if parsed is None:
        return None

    match = re.search(r"\bfrom\b(.+?)\bto\b(.+)$", text, flags=re.IGNORECASE)
    if match is None:
        match = re.search(r"จาก(.+?)ไป(.+)$", text, flags=re.IGNORECASE)
    if match is None:
        return {"error": "ใช้แบบนี้: transfer 1000 from SCB Savings to Dime Save"}

    from_text = _clean_account_segment(match.group(1))
    to_text = _clean_account_segment(match.group(2))
    from_account = _resolve_account_from_text(from_text, client)
    to_account = _resolve_account_from_text(to_text, client)
    if from_account is None or to_account is None:
        return {"error": "ไม่พบบัญชีต้นทางหรือปลายทาง"}
    if from_account == to_account:
        return {"error": "บัญชีต้นทางและปลายทางต้องไม่ใช่บัญชีเดียวกัน"}

    return {
        "from_account": from_account,
        "to_account": to_account,
        "amount": parsed["amount"],
        "date": parsed.get("date") or date.today(),
    }


def _amount_matches(text: str) -> list[re.Match]:
    return list(re.finditer(r"(?<!\w)\d+(?:,\d{3})*(?:\.\d{1,2})?(?!\w)", text))


def _last_amount(text: str) -> tuple[float, re.Match] | None:
    matches = _amount_matches(text)
    if not matches:
        return None
    match = matches[-1]
    return float(match.group(0).replace(",", "")), match


def _is_set_budget_command(lower: str) -> bool:
    return lower.startswith((
        "set budget ",
        "budget ",
        "ตั้งงบ ",
        "ตั้ง budget ",
    )) and lower not in ("budget", "budgets")


def _parse_set_budget(text: str) -> tuple[str, float] | None:
    cleaned = re.sub(
        r"^(set budget|budget|ตั้ง budget|ตั้งงบ)\s+",
        "",
        text.strip(),
        flags=re.IGNORECASE,
    ).strip()
    amount = _last_amount(cleaned)
    if amount is None:
        return None

    monthly_limit, match = amount
    category = (cleaned[:match.start()] + cleaned[match.end():]).strip(" :,-")
    if not category:
        return None
    return category, monthly_limit


def _set_budget(text: str, client: SheetsClient) -> str:
    parsed = _parse_set_budget(text)
    if parsed is None:
        return "ใช้แบบนี้: set budget Food 10000"

    category, monthly_limit = parsed
    try:
        client.set_budget(category, monthly_limit)
    except AttributeError:
        return "ตั้ง budget ไม่สำเร็จ — SheetsClient ไม่มี set_budget"
    except Exception as e:
        return f"ตั้ง budget ไม่สำเร็จ — {e}"
    return f"ตั้ง budget แล้ว: {category} {_format_money(monthly_limit)} บาท/เดือน"


def _budget_status(client: SheetsClient) -> str:
    budgets = client.get_budgets()
    if not budgets:
        return "ยังไม่มี budget ใช้: set budget Food 10000"

    month = date.today().strftime("%Y-%m")
    spent = client.get_spent_by_category(month)
    lines = [f"Budget — {month}"]
    for budget in budgets:
        category = str(budget.get("Category", "")).strip()
        if not category:
            continue
        limit = float(budget.get("Monthly Limit") or 0)
        used = float(spent.get(category, 0))
        pct = (used / limit * 100) if limit else 0
        lines.append(
            f"- {category}: {_format_money(used)}/{_format_money(limit)} ({pct:.0f}%)"
        )
    return "\n".join(lines) if len(lines) > 1 else "ยังไม่มี budget ใช้: set budget Food 10000"


def _parse_add_recurring(text: str, client: SheetsClient) -> dict | None:
    lower = text.lower().strip()
    prefixes = (
        "monthly ",
        "recurring ",
        "ตั้งรายเดือน ",
        "ตั้งประจำ ",
    )
    if not lower.startswith(prefixes):
        return None

    cleaned = re.sub(
        r"^(monthly|recurring|ตั้งรายเดือน|ตั้งประจำ)\s+",
        "",
        text.strip(),
        flags=re.IGNORECASE,
    ).strip()
    match = re.match(r"(income|expense|รายรับ|รายจ่าย)\s+(\d{1,2})\s+(.+)$", cleaned, flags=re.IGNORECASE)
    if not match:
        return {"error": "ใช้แบบนี้: monthly expense 5 Food Netflix 420 cardx"}

    tx_type = match.group(1).lower()
    tx_type = "income" if tx_type in ("income", "รายรับ") else "expense"
    day = int(match.group(2))
    if day < 1 or day > 31:
        return {"error": "วันที่ของรายการประจำต้องอยู่ระหว่าง 1-31"}

    rest = match.group(3).strip()
    amount = _last_amount(rest)
    if amount is None:
        return {"error": "ไม่เจอจำนวนเงิน ใช้แบบนี้: monthly expense 5 Food Netflix 420 cardx"}
    value, amount_match = amount

    before_amount = rest[:amount_match.start()].strip()
    after_amount = rest[amount_match.end():].strip()
    account = _resolve_account_from_text(after_amount, client) or _resolve_account_from_text(rest, client)
    if account is None:
        account = "SCB Savings"

    parts = before_amount.split(maxsplit=1)
    if tx_type == "income":
        category = "Income"
        description = before_amount or "Income"
        if parts and parts[0].lower() == "income":
            description = parts[1] if len(parts) > 1 else "Income"
    else:
        if not parts:
            return {"error": "ไม่เจอหมวดรายจ่าย ใช้แบบนี้: monthly expense 5 Food Netflix 420 cardx"}
        category = parts[0]
        description = parts[1] if len(parts) > 1 else category

    description = _strip_account_from_description(description, account, client) or description
    return {
        "day": day,
        "type": tx_type,
        "category": category,
        "description": description,
        "amount": value,
        "account": account,
    }


def _add_recurring(parsed: dict, client: SheetsClient) -> str:
    if "error" in parsed:
        return parsed["error"]
    try:
        client.add_recurring_item(
            parsed["day"],
            parsed["type"],
            parsed["category"],
            parsed["description"],
            parsed["amount"],
            parsed["account"],
        )
    except AttributeError:
        return "เพิ่มรายการประจำไม่สำเร็จ — SheetsClient ไม่มี add_recurring_item"
    except Exception as e:
        return f"เพิ่มรายการประจำไม่สำเร็จ — {e}"

    return (
        f"เพิ่มรายการประจำแล้ว: ทุกวันที่ {parsed['day']} · {parsed['type']} · "
        f"{parsed['description']} {_format_money(parsed['amount'])} บาท · {parsed['account']}"
    )


def _list_recurring(client: SheetsClient) -> str:
    try:
        items = client.get_recurring_items()
    except AttributeError:
        return "ยังไม่มีรายการประจำ"
    if not items:
        return "ยังไม่มีรายการประจำ ใช้: monthly expense 5 Food Netflix 420 cardx"

    lines = ["รายการประจำรายเดือน:"]
    for item in items:
        lines.append(
            f"- วันที่ {item.get('Day')} · {item.get('Type')} · "
            f"{item.get('Description')} {_format_money(float(item.get('Amount') or 0))} บาท · "
            f"{item.get('Account')} · last {item.get('LastRunMonth') or '-'}"
        )
    return "\n".join(lines)


def _recurring_due_date(day: int, month: date) -> date:
    last_day = calendar.monthrange(month.year, month.month)[1]
    return date(month.year, month.month, min(day, last_day))


def _apply_recurring(client: SheetsClient) -> str:
    try:
        items = client.get_recurring_items()
    except AttributeError:
        return "ยังไม่มีรายการประจำ"
    if not items:
        return "ยังไม่มีรายการประจำ"

    month = date.today().strftime("%Y-%m")
    applied = []
    skipped = 0
    for item in items:
        if str(item.get("LastRunMonth", "")).strip() == month:
            skipped += 1
            continue

        tx_type = str(item.get("Type", "")).strip().lower()
        if tx_type not in ("income", "expense"):
            skipped += 1
            continue

        account = str(item.get("Account", "")).strip() or "SCB Savings"
        amount = float(item.get("Amount") or 0)
        tx_date = _recurring_due_date(int(item.get("Day") or 1), date.today())
        delta = _delta_for_account(account, amount, tx_type, client)
        new_balance = client.update_account_balance(account, delta)
        if new_balance is None:
            return f"ลงรายการประจำไม่สำเร็จ — ไม่พบบัญชี {account}"

        try:
            client.append_transaction(
                tx_date=tx_date,
                tx_type=tx_type,
                category=str(item.get("Category", "")).strip() or ("Income" if tx_type == "income" else "อื่นๆ"),
                description=str(item.get("Description", "")).strip(),
                amount=amount,
                note="recurring",
                payment=account,
            )
        except Exception as e:
            rollback_line = _rollback_balance(client, account, delta)
            return f"ลงรายการประจำไม่สำเร็จ — เพิ่ม transaction ไม่สำเร็จ: {e}\n{rollback_line}"

        client.mark_recurring_item_run(int(item.get("_row")), month)
        applied.append(
            f"- {item.get('Description')} {_format_money(amount)} บาท · {account} "
            f"(คงเหลือ {_format_money(new_balance)} บาท)"
        )

    if not applied:
        return f"ไม่มีรายการประจำที่ต้องลงสำหรับ {month} ({skipped} รายการลงแล้ว/ข้าม)"
    lines = [f"ลงรายการประจำแล้ว — {month}", *applied]
    if skipped:
        lines.append(f"ข้าม {skipped} รายการ")
    return "\n".join(lines)


def _is_add_category_command(lower: str) -> bool:
    return lower.startswith((
        "add category ",
        "เพิ่ม category ",
        "เพิ่มหมวด ",
        "เพิ่มหมวดหมู่ ",
    ))


def _is_add_account_alias_command(lower: str) -> bool:
    return lower.startswith((
        "add alias ",
        "เพิ่ม alias ",
        "เพิ่มชื่อบัญชี ",
    ))


def _parse_add_account_alias(text: str) -> tuple[str, str] | None:
    cleaned = re.sub(
        r"^(add alias|เพิ่ม alias|เพิ่มชื่อบัญชี)\s+",
        "",
        text.strip(),
        flags=re.IGNORECASE,
    ).strip()
    if ":" not in cleaned:
        return None
    alias, account = cleaned.split(":", 1)
    alias = alias.strip()
    account = account.strip()
    if not alias or not account:
        return None
    return alias, account


def _add_account_alias(text: str, client: AprilDataSource) -> str:
    parsed = _parse_add_account_alias(text)
    if parsed is None:
        return "ใช้แบบนี้: add alias เงินเก็บ: SCB Dividend"

    alias, account_text = parsed
    account = _resolve_account_from_text(account_text, client)
    if account is None:
        return f"เพิ่ม alias ไม่สำเร็จ — ไม่พบบัญชี {account_text}"
    try:
        client.add_account_alias(alias, account)
    except AttributeError:
        return "เพิ่ม alias ไม่สำเร็จ — SheetsClient ไม่มี add_account_alias"
    except Exception as e:
        return f"เพิ่ม alias ไม่สำเร็จ — {e}"
    return f"เพิ่ม alias แล้ว: {alias} -> {account}"


def _parse_add_category(text: str) -> tuple[str, list[str]] | None:
    cleaned = re.sub(
        r"^(add category|เพิ่ม category|เพิ่มหมวดหมู่|เพิ่มหมวด)\s+",
        "",
        text.strip(),
        flags=re.IGNORECASE,
    ).strip()
    if not cleaned:
        return None

    if ":" not in cleaned:
        return None

    category, raw_keywords = cleaned.split(":", 1)
    category = category.strip()
    keywords = [k.strip() for k in raw_keywords.split(",") if k.strip()]

    if not category or not keywords:
        return None
    return category, list(dict.fromkeys([category, *keywords]))


def _parse_delete_number(lower: str) -> int | None:
    match = re.fullmatch(r"(?:delete|ลบ)\s+(\d+)", lower)
    if not match:
        return None
    return int(match.group(1))


def _add_category(text: str, client: SheetsClient) -> str:
    parsed = _parse_add_category(text)
    if parsed is None:
        return "ใช้แบบนี้: add category Subscription: openai, netflix"

    category, keywords = parsed
    try:
        client.add_expense_category(category, keywords)
    except Exception as e:
        return f"เพิ่ม category ไม่สำเร็จ — {e}"
    return f"เพิ่ม category แล้ว: {category} ({', '.join(keywords)})"


def _list_categories(client: SheetsClient) -> str:
    categories = _get_expense_categories(client)
    if not categories:
        return "ยังไม่มี Categories tab สำหรับ category ที่เพิ่มเอง"

    lines = ["Categories ที่เพิ่มเอง:"]
    for category, keywords in sorted(categories.items()):
        suffix = f": {', '.join(keywords)}" if keywords else ""
        lines.append(f"- {category}{suffix}")
    return "\n".join(lines)


def _account_delta_for_transaction(txn: dict, client: SheetsClient) -> tuple[str, float] | None:
    tx_type = str(txn.get("Type", "")).strip()
    try:
        amount = float(txn.get("Amount") or 0)
    except (TypeError, ValueError):
        return None

    if tx_type in ("income", "expense"):
        payment = str(txn.get("Payment", "")).strip()
        account = _account_for_payment(payment, client)
        original_delta = _delta_for_account(account, amount, tx_type, client)
        return account, -original_delta
    return None


def _transfer_accounts_for_transaction(txn: dict, client: SheetsClient) -> tuple[str, str] | None:
    if str(txn.get("Type", "")).strip() != "transfer":
        return None
    payment = str(txn.get("Payment", "")).strip()
    if TRANSFER_PAYMENT_SEPARATOR not in payment:
        return None
    from_account, to_account = payment.split(TRANSFER_PAYMENT_SEPARATOR, 1)
    account_names = set(_account_names(client))
    if from_account not in account_names or to_account not in account_names:
        return None
    return from_account, to_account


def _get_recent_transactions(client: SheetsClient, limit: int = 5) -> list[dict]:
    try:
        recent = client.get_recent_transactions(limit=limit)
    except AttributeError:
        return []
    return recent if isinstance(recent, list) else []


def _format_transaction_line(index: int, txn: dict) -> str:
    date_text = txn.get("Date", "")
    tx_type = txn.get("Type", "")
    category = txn.get("Category", "")
    description = txn.get("Description", "")
    amount = float(txn.get("Amount") or 0)
    payment = str(txn.get("Payment", "") or "").strip()
    payment_text = f" · {payment}" if payment else ""
    type_text = {
        "income": "รายรับ",
        "expense": "รายจ่าย",
        "transfer": "โอน",
    }.get(tx_type, tx_type)
    return (
        f"{index}. {date_text} · {type_text} · {description} "
        f"{_format_money(amount)} บาท ({category}){payment_text}"
    )


def _recent_transactions(client: SheetsClient) -> str:
    recent = _get_recent_transactions(client, limit=5)
    if not recent:
        return "ยังไม่มีรายการล่าสุด"

    lines = ["รายการล่าสุด:"]
    for i, txn in enumerate(recent, start=1):
        lines.append(_format_transaction_line(i, txn))
    lines.append("\nลบรายการด้วย: delete 1 หรือ ลบ 1")
    return "\n".join(lines)


def _reverse_transaction_balance(txn: dict, client: SheetsClient) -> str:
    transfer_accounts = _transfer_accounts_for_transaction(txn, client)
    if transfer_accounts is not None:
        from_account, to_account = transfer_accounts
        amount = float(txn.get("Amount") or 0)
        from_delta = _delta_for_account(from_account, amount, "expense", client)
        to_delta = _delta_for_account(to_account, amount, "income", client)
        try:
            from_balance = client.update_account_balance(from_account, -from_delta)
            if from_balance is None:
                raise RuntimeError(f"ไม่พบบัญชี {from_account}")
            to_balance = client.update_account_balance(to_account, -to_delta)
            if to_balance is None:
                raise RuntimeError(f"ไม่พบบัญชี {to_account}")
        except Exception:
            if from_balance is not None:
                try:
                    client.update_account_balance(from_account, from_delta)
                except Exception:
                    pass
            raise
        return (
            f"\n↩️ ย้อนโอน {to_account} -> {from_account} {_format_money(amount)} บาท"
            f"\n  {from_account}: {_format_money(from_balance)} บาท"
            f"\n  {to_account}: {_format_money(to_balance)} บาท"
        )

    account_delta = _account_delta_for_transaction(txn, client)
    if account_delta is None:
        return ""

    account, delta = account_delta
    new_balance = client.update_account_balance(account, delta)
    if new_balance is None:
        return f"\n⚠️ ไม่พบบัญชี {account} — ยอดไม่ถูกอัพเดท"

    direction = "คืนเข้า" if delta > 0 else "หักออก"
    return (
        f"\n↩️ {direction} {account} {_format_money(abs(delta))} บาท "
        f"(คงเหลือ {_format_money(new_balance)} บาท)"
    )


def _restore_transaction_balance(txn: dict, client: SheetsClient) -> None:
    transfer_accounts = _transfer_accounts_for_transaction(txn, client)
    if transfer_accounts is not None:
        from_account, to_account = transfer_accounts
        amount = float(txn.get("Amount") or 0)
        from_delta = _delta_for_account(from_account, amount, "expense", client)
        to_delta = _delta_for_account(to_account, amount, "income", client)
        client.update_account_balance(from_account, from_delta)
        client.update_account_balance(to_account, to_delta)
        return

    account_delta = _account_delta_for_transaction(txn, client)
    if account_delta is None:
        return
    account, reverse_delta = account_delta
    client.update_account_balance(account, -reverse_delta)


def _rollback_balance(client: SheetsClient, account: str, applied_delta: float) -> str:
    try:
        client.update_account_balance(account, -applied_delta)
        return "rollback ยอดบัญชีแล้ว"
    except Exception as rollback_error:
        return f"rollback ยอดบัญชีไม่สำเร็จ — {rollback_error}"


def _rollback_transfer_balance(
    client: SheetsClient,
    from_account: str,
    from_delta: float,
    to_account: str,
    to_delta: float,
) -> str:
    errors = []
    try:
        client.update_account_balance(from_account, -from_delta)
    except Exception as e:
        errors.append(f"{from_account}: {e}")
    try:
        client.update_account_balance(to_account, -to_delta)
    except Exception as e:
        errors.append(f"{to_account}: {e}")
    if errors:
        return f"rollback ยอดบัญชีไม่สำเร็จ — {'; '.join(errors)}"
    return "rollback ยอดบัญชีแล้ว"


def _delete_recent(index: int, client: SheetsClient) -> str:
    recent = _get_recent_transactions(client, limit=5)
    if not recent:
        return "ยังไม่มีรายการให้ลบ"
    if index < 1 or index > len(recent):
        return f"เลขรายการไม่ถูกต้อง เลือก 1-{len(recent)} จาก recent"

    txn = recent[index - 1]
    row_number = txn.get("_row")
    if not row_number:
        return "ลบไม่ได้ — ไม่เจอ row number ของรายการ"

    try:
        balance_line = _reverse_transaction_balance(txn, client)
    except Exception as e:
        return f"ยังไม่ลบรายการ — อัพเดทยอดบัญชีไม่สำเร็จ: {e}"

    try:
        client.delete_transaction_row(int(row_number))
    except AttributeError:
        try:
            _restore_transaction_balance(txn, client)
            rollback_line = "rollback ยอดบัญชีแล้ว"
        except Exception as rollback_error:
            rollback_line = f"rollback ยอดบัญชีไม่สำเร็จ — {rollback_error}"
        return (
            "อัพเดทยอดบัญชีแล้ว แต่ลบ row ไม่สำเร็จ — SheetsClient ไม่มี delete_transaction_row"
            f"\n{rollback_line}"
        )
    except Exception as e:
        try:
            _restore_transaction_balance(txn, client)
            rollback_line = "rollback ยอดบัญชีแล้ว"
        except Exception as rollback_error:
            rollback_line = f"rollback ยอดบัญชีไม่สำเร็จ — {rollback_error}"
        return f"อัพเดทยอดบัญชีแล้ว แต่ลบ row ไม่สำเร็จ — {e}\n{rollback_line}"

    description = txn.get("Description", "")
    amount = float(txn.get("Amount") or 0)
    category = txn.get("Category", "")
    return f"ลบรายการแล้ว: {description} {_format_money(amount)} บาท ({category}){balance_line}"


def _undo_last(client: SheetsClient) -> str:
    try:
        txn = client.get_last_transaction()
    except AttributeError:
        try:
            txn = client.delete_last_transaction()
        except AttributeError:
            return "ยังลบรายการล่าสุดไม่ได้ — SheetsClient ไม่มี get_last_transaction"
        except Exception as e:
            return f"ลบรายการล่าสุดไม่สำเร็จ — {e}"
    except Exception as e:
        return f"อ่านรายการล่าสุดไม่สำเร็จ — {e}"

    if not txn:
        return "ไม่มีรายการให้ลบ"

    balance_line = ""
    try:
        balance_line = _reverse_transaction_balance(txn, client)
    except Exception as e:
        return f"ยังไม่ลบรายการ — อัพเดทยอดบัญชีไม่สำเร็จ: {e}"

    try:
        client.delete_last_transaction()
    except Exception as e:
        try:
            _restore_transaction_balance(txn, client)
            rollback_line = "rollback ยอดบัญชีแล้ว"
        except Exception as rollback_error:
            rollback_line = f"rollback ยอดบัญชีไม่สำเร็จ — {rollback_error}"
        return f"อัพเดทยอดบัญชีแล้ว แต่ลบ row ไม่สำเร็จ — {e}\n{rollback_line}"

    description = txn.get("Description", "")
    amount = float(txn.get("Amount") or 0)
    category = txn.get("Category", "")
    return f"ลบรายการล่าสุดแล้ว: {description} {_format_money(amount)} บาท ({category}){balance_line}"


def _record_expense(result: dict, client: SheetsClient) -> str:
    category = result["category"] or "อื่นๆ"
    tx_date = result.get("date") or date.today()
    account = result["account"]
    delta = _delta_for_account(account, result["amount"], "expense", client)
    direction = "หักจาก" if delta < 0 else "บวกเข้า"
    icon = "📤" if delta < 0 else "📥"
    account_line = f"\n{icon} {direction} {account} {_format_money(abs(delta))} บาท"

    try:
        new_balance = client.update_account_balance(account, delta)
        if new_balance is not None:
            account_line += f" (คงเหลือ {_format_money(new_balance)} บาท)"
        else:
            return f"บันทึกไม่สำเร็จ — ไม่พบบัญชี {account}"
    except Exception as e:
        return f"บันทึกไม่สำเร็จ — อัพเดทยอดไม่สำเร็จ: {e}"

    try:
        client.append_transaction(
            tx_date=tx_date,
            tx_type="expense",
            category=category,
            description=result["description"],
            amount=result["amount"],
            note="",
            payment=account,
        )
    except Exception as e:
        rollback_line = _rollback_balance(client, account, delta)
        return f"บันทึกไม่สำเร็จ — เพิ่ม transaction ไม่สำเร็จ: {e}\n{rollback_line}"

    budget_line = ""
    try:
        month = tx_date.strftime("%Y-%m")
        spent = client.get_spent_by_category(month)
        budgets = {b["Category"]: b["Monthly Limit"] for b in client.get_budgets()}
        if category in budgets:
            used = spent.get(category, 0)
            limit = budgets[category]
            pct = (used / limit * 100) if limit else 0
            budget_line = f"\n📊 Budget {category}: {_format_money(used)}/{_format_money(limit)} ({pct:.0f}%)"
            if pct >= 100:
                budget_line += "\n🚨 เกิน budget แล้ว!"
            elif pct >= 80:
                budget_line += "\n⚠️ ใช้ไปเกิน 80% แล้ว"
    except Exception as e:
        print(f"[april] warning: {e}")

    return (
        f"✅ บันทึกแล้ว: {tx_date.isoformat()} · {result['description']} {_format_money(result['amount'])} บาท "
        f"({category}) · {account}{account_line}{budget_line}"
    )


def _record_income(result: dict, client: SheetsClient) -> str:
    tx_date = result.get("date") or date.today()
    account = result["account"]
    balance_line = ""
    delta = _delta_for_account(account, result["amount"], "income", client)
    try:
        new_balance = client.update_account_balance(account, delta)
        if new_balance is not None:
            balance_line = f" (คงเหลือ {_format_money(new_balance)} บาท)"
        else:
            return f"บันทึกไม่สำเร็จ — ไม่พบบัญชี {account}"
    except Exception as e:
        return f"บันทึกไม่สำเร็จ — อัพเดทยอดไม่สำเร็จ: {e}"

    try:
        client.append_transaction(
            tx_date=tx_date,
            tx_type="income",
            category="Income",
            description=result["description"],
            amount=result["amount"],
            note="",
            payment=account,
        )
    except Exception as e:
        rollback_line = _rollback_balance(client, account, delta)
        return f"บันทึกไม่สำเร็จ — เพิ่ม transaction ไม่สำเร็จ: {e}\n{rollback_line}"

    direction = "หักออกจาก" if _is_credit_account(account, client) else "บวกเข้า"
    return (
        f"✅ บันทึกแล้ว: {tx_date.isoformat()} · {result['description']} {_format_money(result['amount'])} บาท (Income)\n"
        f"📥 {direction} {account} {_format_money(result['amount'])} บาท{balance_line}"
    )


def _record_transfer(result: dict, client: SheetsClient) -> str:
    if "error" in result:
        return result["error"]

    from_account = result["from_account"]
    to_account = result["to_account"]
    amount = result["amount"]
    tx_date = result.get("date") or date.today()

    from_balance = None
    to_balance = None
    from_delta = _delta_for_account(from_account, amount, "expense", client)
    to_delta = _delta_for_account(to_account, amount, "income", client)
    try:
        from_balance = client.update_account_balance(from_account, from_delta)
        if from_balance is None:
            return f"โอนไม่สำเร็จ — ไม่พบบัญชี {from_account}"
        to_balance = client.update_account_balance(to_account, to_delta)
        if to_balance is None:
            client.update_account_balance(from_account, -from_delta)
            return f"โอนไม่สำเร็จ — ไม่พบบัญชี {to_account}"
    except Exception as e:
        if from_balance is not None and to_balance is None:
            try:
                client.update_account_balance(from_account, -from_delta)
            except Exception:
                pass
        return f"โอนไม่สำเร็จ — {e}"

    try:
        client.append_transaction(
            tx_date=tx_date,
            tx_type="transfer",
            category="Transfer",
            description=f"{from_account} to {to_account}",
            amount=amount,
            note="",
            payment=f"{from_account}{TRANSFER_PAYMENT_SEPARATOR}{to_account}",
        )
    except Exception as e:
        rollback_line = _rollback_transfer_balance(
            client,
            from_account,
            from_delta,
            to_account,
            to_delta,
        )
        return f"โอนไม่สำเร็จ — เพิ่ม transaction ไม่สำเร็จ: {e}\n{rollback_line}"

    return (
        f"✅ โอนแล้ว: {tx_date.isoformat()} · {_format_money(amount)} บาท\n"
        f"📤 {from_account}: {_format_money(from_balance)} บาท\n"
        f"📥 {to_account}: {_format_money(to_balance)} บาท"
    )
