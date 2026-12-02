"""Read pending question statistics without importing the embedding stack."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from backend.chatbot import co_so_du_lieu
from backend.chatbot.cau_hinh import ROOT

CHO_HOC_PATH = ROOT / "du_lieu_nguoi_dung/cau_hoi_cho_hoc.jsonl"
_DEFAULT_SQLITE_DB = ROOT / "du_lieu_nguoi_dung/chatbot.sqlite3"
SQLITE_DB = _DEFAULT_SQLITE_DB


def _tai_tin_nhan_db() -> list[tuple[str, str]]:
    """Đọc du_lieu_json và thời gian cuộc trò chuyện từ DB (SQLite hoặc MySQL)."""
    sql = """
        SELECT m.du_lieu_json, COALESCE(c.cap_nhat, c.tao_luc, '') AS tao_luc
        FROM tin_nhan m
        LEFT JOIN cuoc_tro_chuyen c
            ON c.ten_dang_nhap = m.ten_dang_nhap AND c.ma = m.ma_cuoc
        ORDER BY m.id DESC
        LIMIT 400
    """
    sqlite_path = Path(SQLITE_DB)
    if sqlite_path != _DEFAULT_SQLITE_DB and sqlite_path.exists():
        conn = sqlite3.connect(sqlite_path)
        try:
            return [(row[0], row[1]) for row in conn.execute(sql).fetchall()]
        finally:
            conn.close()

    with co_so_du_lieu.ket_noi() as con:
        rows = con.execute(sql).fetchall()
        return [(row["du_lieu_json"], row["tao_luc"]) for row in rows]


def lay_danh_sach_cau_hoi_chua_biet() -> list[dict[str, Any]]:
    """Tổng hợp danh sách các câu hỏi người dùng hỏi nhưng bot chưa đáp ứng được."""
    ds: list[dict[str, Any]] = []
    da_gap = set()

    # 1. Từ file cau_hoi_cho_hoc.jsonl
    if CHO_HOC_PATH.exists():
        for line in CHO_HOC_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                q = str(obj.get("cau_hoi", "")).strip()
                if q and q.lower() not in da_gap:
                    da_gap.add(q.lower())
                    ds.append(obj)
            except Exception:
                pass

    # 2. Từ bảng tin_nhan trên DB đang cấu hình (SQLite hoặc MySQL)
    try:
        rows = _tai_tin_nhan_db()
    except Exception:
        rows = []

    answered = set()
    candidates: list[dict[str, Any]] = []
    for raw_json, created_at in rows:
        try:
            msg = json.loads(raw_json)
        except Exception:
            continue
        if not isinstance(msg, dict) or msg.get("vai") != "assistant":
            continue
        q = str(msg.get("cau_hoi") or "").strip()
        if not q or len(q.split()) < 3:
            continue
        kq = msg.get("ket_qua") if isinstance(msg.get("ket_qua"), dict) else {}
        loai = str(kq.get("loai") or "")
        if loai == "tra_loi":
            answered.add(q.lower())
            continue
        score = (kq.get("giai_thich") or {}).get("diem_cao_nhat")
        low_conf = isinstance(score, (int, float)) and score < 0.40 and not kq.get("chu_de")
        if loai in ("khong_chac", "ngoai_pham_vi") or low_conf:
            candidates.append({
                "thoi_gian": str(created_at or ""),
                "cau_hoi": q,
                "loai": loai or "diem_thap",
                "diem": round(float(score), 4) if isinstance(score, (int, float)) else 0.0,
                "kho": str((kq.get("giai_thich") or {}).get("kho") or ""),
            })

    for item in candidates:
        key = item["cau_hoi"].lower()
        if key not in da_gap and key not in answered:
            da_gap.add(key)
            ds.append(item)

    return ds
