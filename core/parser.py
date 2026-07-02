from datetime import date, timedelta

from core.categories import EXPENSE_KEYWORDS, INCOME_KEYWORDS, PAYMENT_MAP


def parse(text: str, expense_keywords: dict[str, list[str]] | None = None) -> dict | None:
    tokens, tx_date = _extract_date(text.strip().split())

    amount = None
    amount_idx = None
    for i in range(len(tokens) - 1, -1, -1):
        token = tokens[i]
        amount = _parse_amount_token(token)
        if amount is not None:
            amount_idx = i
            break

    if amount is None:
        return None

    payment = ""
    payment_idx = None
    for i, token in enumerate(tokens):
        candidate = token.lower()
        if candidate in PAYMENT_MAP:
            payment = PAYMENT_MAP[candidate]
            payment_idx = i
            break

    description_tokens = [
        token
        for i, token in enumerate(tokens)
        if i != amount_idx and i != payment_idx and token.lower() != "บาท"
    ]
    description = " ".join(description_tokens)

    text_lower = text.lower()
    for kw in INCOME_KEYWORDS:
        if kw in text_lower:
            return {
                "type": "income",
                "description": description,
                "amount": amount,
                "category": "Income",
                "payment": payment,
                "date": tx_date,
            }

    category = None
    categories = dict(EXPENSE_KEYWORDS)
    if expense_keywords:
        for cat, keywords in expense_keywords.items():
            categories[cat] = list(dict.fromkeys([cat, *keywords]))

    for cat, keywords in categories.items():
        for kw in keywords:
            if kw.lower() in text_lower:
                category = cat
                break
        if category:
            break

    return {
        "type": "expense",
        "description": description,
        "amount": amount,
        "category": category,
        "payment": payment,
        "date": tx_date,
    }


def _extract_date(tokens: list[str]) -> tuple[list[str], date]:
    tx_date = date.today()
    remaining = []
    for token in tokens:
        lower = token.lower()
        if lower in ("วันนี้", "today"):
            tx_date = date.today()
            continue
        if lower in ("เมื่อวาน", "yesterday"):
            tx_date = date.today() - timedelta(days=1)
            continue
        parsed = _parse_date_token(token)
        if parsed is not None:
            tx_date = parsed
            continue
        remaining.append(token)
    return remaining, tx_date


def _parse_date_token(token: str) -> date | None:
    try:
        return date.fromisoformat(token)
    except ValueError:
        return None


def _parse_amount_token(token: str) -> float | None:
    cleaned = token.replace(",", "")
    if not cleaned:
        return None
    if "." in cleaned:
        whole, decimal = cleaned.split(".", 1)
        if len(decimal) > 2:
            return None
        if not whole or not decimal:
            return None
    try:
        return float(cleaned)
    except ValueError:
        return None
