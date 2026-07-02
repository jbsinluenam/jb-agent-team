import os
import re
from datetime import date
from core.parser import parse
from core.sheets import SheetsClient
from core.categories import PAYMENT_TO_ACCOUNT

_client = None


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

    lower = text.lower().strip()

    if lower in ("undo", "delete last", "ลบล่าสุด", "ลบรายการล่าสุด", "ยกเลิกล่าสุด"):
        return _undo_last(client)
    if lower in ("recent", "history", "ล่าสุด", "รายการล่าสุด"):
        return _recent_transactions(client)
    delete_number = _parse_delete_number(lower)
    if delete_number is not None:
        return _delete_recent(delete_number, client)
    if lower in ("categories", "category", "หมวด", "หมวดหมู่"):
        return _list_categories(client)
    if _is_add_category_command(lower):
        return _add_category(text, client)
    if lower in ("summary", "สรุป"):
        return _summary(client)
    if lower in ("balance", "บัญชี"):
        return _balance(client)

    result = parse(text, _get_expense_categories(client))
    if result is None:
        return "ไม่เจอจำนวนเงิน ลองใหม่นะ เช่น กาแฟ 65"

    if result["type"] == "income":
        return _record_income(result, client)
    return _record_expense(result, client)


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


CREDIT_ACCOUNTS = {"KTC ROP", "TTB Absolute", "CardX Installments"}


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


def _is_add_category_command(lower: str) -> bool:
    return lower.startswith((
        "add category ",
        "เพิ่ม category ",
        "เพิ่มหมวด ",
        "เพิ่มหมวดหมู่ ",
    ))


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


def _account_delta_for_transaction(txn: dict) -> tuple[str, float] | None:
    tx_type = str(txn.get("Type", "")).strip()
    try:
        amount = float(txn.get("Amount") or 0)
    except (TypeError, ValueError):
        return None

    if tx_type == "income":
        return "SCB Savings", -amount
    if tx_type == "expense":
        payment = str(txn.get("Payment", "")).strip()
        account = PAYMENT_TO_ACCOUNT.get(payment, "SCB Savings")
        original_delta = amount if account in CREDIT_ACCOUNTS else -amount
        return account, -original_delta
    return None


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
    type_text = "รายรับ" if tx_type == "income" else "รายจ่าย"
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
    account_delta = _account_delta_for_transaction(txn)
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
        return "อัพเดทยอดบัญชีแล้ว แต่ลบ row ไม่สำเร็จ — SheetsClient ไม่มี delete_transaction_row"
    except Exception as e:
        return f"อัพเดทยอดบัญชีแล้ว แต่ลบ row ไม่สำเร็จ — {e}"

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
        return f"อัพเดทยอดบัญชีแล้ว แต่ลบ row ไม่สำเร็จ — {e}"

    description = txn.get("Description", "")
    amount = float(txn.get("Amount") or 0)
    category = txn.get("Category", "")
    return f"ลบรายการล่าสุดแล้ว: {description} {_format_money(amount)} บาท ({category}){balance_line}"


def _record_expense(result: dict, client: SheetsClient) -> str:
    category = result["category"] or "อื่นๆ"
    tx_date = result.get("date") or date.today()
    client.append_transaction(
        tx_date=tx_date,
        tx_type="expense",
        category=category,
        description=result["description"],
        amount=result["amount"],
        note="",
        payment=result["payment"],
    )

    account = PAYMENT_TO_ACCOUNT.get(result["payment"], "SCB Savings")
    delta = result["amount"] if account in CREDIT_ACCOUNTS else -result["amount"]
    direction = "หักจาก" if delta < 0 else "บวกเข้า"
    icon = "📤" if delta < 0 else "📥"
    account_line = f"\n{icon} {direction} {account} {_format_money(abs(delta))} บาท"
    try:
        new_balance = client.update_account_balance(account, delta)
        if new_balance is not None:
            account_line += f" (คงเหลือ {_format_money(new_balance)} บาท)"
        else:
            account_line += f"\n⚠️ ไม่พบบัญชี {account} — ยอดไม่ถูกอัพเดท"
    except Exception as e:
        account_line += f"\n⚠️ อัพเดทยอดไม่สำเร็จ — {e}"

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

    payment_str = f" 💳 {result['payment']}" if result["payment"] else ""
    return (
        f"✅ บันทึกแล้ว: {tx_date.isoformat()} · {result['description']} {_format_money(result['amount'])} บาท "
        f"({category}){payment_str}{account_line}{budget_line}"
    )


def _record_income(result: dict, client: SheetsClient) -> str:
    tx_date = result.get("date") or date.today()
    client.append_transaction(
        tx_date=tx_date,
        tx_type="income",
        category="Income",
        description=result["description"],
        amount=result["amount"],
        note="",
        payment="",
    )
    balance_line = ""
    try:
        new_balance = client.update_account_balance("SCB Savings", result["amount"])
        if new_balance is not None:
            balance_line = f" (คงเหลือ {_format_money(new_balance)} บาท)"
    except Exception as e:
        print(f"[april] warning: {e}")
    return (
        f"✅ บันทึกแล้ว: {tx_date.isoformat()} · {result['description']} {_format_money(result['amount'])} บาท (Income)\n"
        f"📥 บวกเข้า SCB Savings {_format_money(result['amount'])} บาท{balance_line}"
    )
