"""Persistent profile preferences for the configured account database."""
import json
import re
from datetime import date

from backend.chatbot import co_so_du_lieu
from backend.chatbot.co_so_du_lieu import ket_noi

_GOALS = ("Ăn uống cân bằng", "Ăn chay", "Ăn ít muối", "Ăn ít dầu")
_HEALTH_OPTIONS = ("Cảm", "Ho", "Sốt", "Đang hành kinh")
_EMAIL_RE = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")
_PHONE_RE = re.compile(r"^[0-9+\-\s().]{6,20}$")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _clean_text(value, max_len=200):
    text = _CTRL_RE.sub("", str(value or "")).strip()
    return text[:max_len]


def _validate_and_sanitize(ten_hien_thi, settings):
    clean_name = _clean_text(ten_hien_thi, 80)
    if not clean_name:
        raise ValueError("Họ và tên cần từ 1 đến 80 ký tự.")

    data = dict(settings or {})
    email = _clean_text(data.get("email", ""), 254)
    if email and not _EMAIL_RE.fullmatch(email):
        raise ValueError("Email không đúng định dạng.")

    phone = _clean_text(data.get("phone", ""), 20)
    if phone and not _PHONE_RE.fullmatch(phone):
        raise ValueError("Số điện thoại không đúng định dạng.")

    birthday = data.get("birthday")
    if isinstance(birthday, date):
        birthday_iso = birthday.isoformat()
    elif isinstance(birthday, str) and birthday.strip():
        birthday_iso = date.fromisoformat(birthday.strip()).isoformat()
    else:
        birthday_iso = None

    goal = data.get("goal")
    if goal not in _GOALS:
        goal = _GOALS[0]

    try:
        servings = int(data.get("servings", 2))
    except (TypeError, ValueError):
        servings = 2
    servings = max(1, min(30, servings))

    raw_health = data.get("health") or []
    health = [item for item in raw_health if item in _HEALTH_OPTIONS] if isinstance(raw_health, (list, tuple)) else []

    raw_alerts = data.get("alerts")
    alerts = {str(k): bool(v) for k, v in raw_alerts.items()} if isinstance(raw_alerts, dict) else {}

    sanitized = {
        "email": email,
        "phone": phone,
        "birthday": birthday_iso,
        "goal": goal,
        "servings": servings,
        "avoid": _clean_text(data.get("avoid", ""), 200),
        "allergies": _clean_text(data.get("allergies", ""), 200),
        "health": health,
        "notes": _clean_text(data.get("notes", ""), 200),
        "alerts": alerts,
    }
    return clean_name, sanitized


def khoi_tao_tuy_chon(con):
    if co_so_du_lieu.BACKEND == "mysql":
        return
    con.execute("""
        CREATE TABLE IF NOT EXISTS tuy_chon_ho_so (
            ten_dang_nhap VARCHAR(384) PRIMARY KEY,
            tuy_chon TEXT NOT NULL,
            FOREIGN KEY (ten_dang_nhap) REFERENCES nguoi_dung(ten_dang_nhap) ON DELETE CASCADE
        )
    """)


def doc_tuy_chon(ten_dang_nhap):
    with ket_noi() as con:
        khoi_tao_tuy_chon(con)
        row = con.execute(
            "SELECT tuy_chon FROM tuy_chon_ho_so WHERE ten_dang_nhap=?",
            (ten_dang_nhap,),
        ).fetchone()
    if row is None:
        return {}
    settings = json.loads(row["tuy_chon"])
    if settings.get("birthday"):
        settings["birthday"] = date.fromisoformat(settings["birthday"])
    return settings


def luu_tuy_chon(ten_dang_nhap, ten_hien_thi, settings):
    clean_name, sanitized = _validate_and_sanitize(ten_hien_thi, settings)
    payload = json.dumps(sanitized, ensure_ascii=False)
    with ket_noi(ghi=True) as con:
        khoi_tao_tuy_chon(con)
        account = con.execute(
            "SELECT ten_dang_nhap FROM nguoi_dung WHERE ten_dang_nhap=? AND kich_hoat=1",
            (ten_dang_nhap,),
        ).fetchone()
        if account is None:
            return False
        con.execute(
            "UPDATE nguoi_dung SET ten_hien_thi=? WHERE ten_dang_nhap=? AND kich_hoat=1",
            (clean_name, ten_dang_nhap),
        )
        con.execute("DELETE FROM tuy_chon_ho_so WHERE ten_dang_nhap=?", (ten_dang_nhap,))
        con.execute(
            "INSERT INTO tuy_chon_ho_so (ten_dang_nhap,tuy_chon) VALUES (?,?)",
            (ten_dang_nhap, payload),
        )
    return True
