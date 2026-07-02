from core.parser import parse
import router.layer3 as layer3

_AGENT_PREFIXES = ["april", "lexie", "george", "arizona"]

_APRIL_EXACT_KEYWORDS = {
    "manual", "help", "commands", "วิธีใช้", "คำสั่ง", "ช่วยเหลือ",
    "summary", "สรุป", "balance", "บัญชี",
    "budget", "budgets", "งบ", "งบประมาณ",
    "recurring", "monthly", "รายการประจำ", "รายเดือน", "run recurring", "apply recurring",
    "ลงรายการประจำ", "บันทึกรายการประจำ",
    "undo", "delete last", "ลบล่าสุด", "ลบรายการล่าสุด", "ยกเลิกล่าสุด",
    "recent", "history", "ล่าสุด", "รายการล่าสุด",
    "categories", "category", "หมวด", "หมวดหมู่",
}
_APRIL_PREFIXES = (
    "add category ",
    "add alias ",
    "เพิ่ม category ",
    "เพิ่ม alias ",
    "เพิ่มชื่อบัญชี ",
    "เพิ่มหมวด ",
    "เพิ่มหมวดหมู่ ",
    "set budget ",
    "budget ",
    "ตั้งงบ ",
    "ตั้ง budget ",
    "monthly ",
    "recurring ",
    "ตั้งรายเดือน ",
    "ตั้งประจำ ",
    "transfer ",
    "โอน ",
    "delete ",
    "ลบ ",
)
_GEORGE_KEYWORDS = ["เที่ยว", "ทริป", "จอง", "บิน", "นัด", "ตั๋ว", "โรงแรม", "passport", "วีซ่า", "checklist"]
_ARIZONA_KEYWORDS = [
    # negative
    "เครียด", "เหนื่อย", "กังวล", "stuck", "overwhelmed", "tired",
    "เศร้า", "ท้อ", "หนักใจ", "อยากคุย", "หดหู่", "เบื่อ", "โกรธ", "กลัว",
    # positive
    "สบายใจ", "มีความสุข", "ดีใจ", "ภูมิใจ", "ตื่นเต้น", "ปลื้ม", "happy", "excited",
    # general emotional
    "รู้สึก", "feel", "อารมณ์", "ความรู้สึก", "อยากระบาย",
]
_LEXIE_KEYWORDS = ["ไอเดีย", "จด", "จำไว้", "โน้ต", "note", "idea", "เพิ่งคิด", "บันทึกไว้"]


def strip_prefix(text: str) -> tuple[str | None, str]:
    lower = text.lower().strip()
    for name in _AGENT_PREFIXES:
        if lower.startswith(name + ":"):
            return name, text[len(name) + 1:].strip()
    return None, text


def route(text: str) -> str:
    lower = text.lower().strip()

    if lower in _APRIL_EXACT_KEYWORDS:
        return "april"
    if lower.startswith(_APRIL_PREFIXES):
        return "april"
    if parse(text) is not None:
        return "april"
    if any(w in lower for w in _ARIZONA_KEYWORDS):
        return "arizona"
    if any(w in lower for w in _GEORGE_KEYWORDS):
        return "george"
    if any(w in lower for w in _LEXIE_KEYWORDS):
        return "lexie"

    return "unknown"


def dispatch(raw: str) -> tuple[str, str]:
    agent_name, text = strip_prefix(raw)
    if agent_name is None:
        agent_name = route(raw)
        text = raw
    if agent_name == "unknown":
        agent_name, layer3_reply = layer3.classify(raw)
        text = layer3_reply if agent_name == "direct" else raw
    return agent_name, text
