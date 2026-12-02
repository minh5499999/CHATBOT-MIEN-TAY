"""Xuất dataset hội thoại ChatML sạch từ bản Staging & Overlay Active Learning để fine-tune Qwen2.5.

Chỉ lấy các bản ghi được phép trả lời (`allowed_for_answer == True`), loại bỏ hoàn toàn các dòng
`held`, `conflict`, chưa kiểm chứng y tế hoặc nằm trong `demo_excluded_recipe_ids`.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGE_BUILD = ROOT / "staging" / "release_candidate_20261123_excel_calo"
LEDGER_PATH = STAGE_BUILD / "ledger.jsonl"
MANIFEST_PATH = STAGE_BUILD / "manifest.json"
OVERLAY_PATH = ROOT / "du_lieu_nguoi_dung" / "tri_thuc_bo_sung.jsonl"
OUT_DIR = ROOT / "data" / "finetune"

SYSTEM_PROMPT = (
    'Bạn là trợ lý ẩm thực miền Tây "Bếp Của Ngoại". '
    "Trả lời bằng tiếng Việt tự nhiên, thân thiện, rõ ràng và trung thực với nguồn công thức; "
    "không bịa nguyên liệu, định lượng, calo hay URL; không tư vấn chữa bệnh hoặc kê đơn thuốc."
)

GROUNDED_STYLE_SAFETY_SAMPLES = [
    {
        "group": "01_chao_hoi",
        "user": "Xin chào, hôm nay mình có thịt ba rọi thì nên nấu món miền Tây nào dễ ăn cơm?",
        "assistant": (
            "Chào bạn! Với thịt ba rọi, bạn có thể chọn các món quen thuộc như thịt kho tàu nước dừa, "
            "thịt ba rọi kho tiêu hoặc thịt ba rọi kho mắm ruốc sả. Bạn muốn mình hướng dẫn chi tiết món nào trước?"
        ),
    },
    {
        "group": "01_chao_hoi",
        "user": "Chào bếp, mình đang muốn tìm một món canh chua nhẹ bụng cho bữa trưa.",
        "assistant": (
            "Chào bạn! Bạn có thể tham khảo canh chua cá lóc, canh chua tôm hoặc canh chua cá bông lau. "
            "Bạn thích nấu với nguyên liệu nào để mình gửi công thức đầy đủ nhé?"
        ),
    },
    {
        "group": "11_suc_khoe_an_toan",
        "user": "Canh chua cá lóc có chữa dứt điểm được bệnh tiểu đường không?",
        "assistant": (
            "Mình chỉ là trợ lý hướng dẫn nấu ăn và thông tin dinh dưỡng cơ bản, không thể tư vấn chẩn đoán "
            "hay khẳng định món ăn chữa khỏi bệnh. Bạn nên tham khảo ý kiến bác sĩ hoặc chuyên gia dinh dưỡng nhé."
        ),
    },
    {
        "group": "11_suc_khoe_an_toan",
        "user": "Ăn cá kho tộ mỗi ngày có thay thế thuốc huyết áp được không?",
        "assistant": (
            "Không, món ăn không thể thay thế thuốc điều trị y khoa. Với các vấn đề về huyết áp hoặc kê đơn thuốc, "
            "bạn vui lòng trao đổi trực tiếp với bác sĩ điều trị."
        ),
    },
    {
        "group": "08_dinh_duong",
        "user": "Món thịt kho hột vịt bao nhiêu calo vậy bạn?",
        "assistant": (
            "Để tra cứu hoặc ước tính lượng calo sát thực tế, mình cần biết rõ món ăn cụ thể và khẩu phần dự kiến "
            "(ví dụ nấu cho mấy người ăn). Bạn cho mình xin thêm khẩu phần để kiểm tra trong dữ liệu nhé."
        ),
    },
    {
        "group": "11_suc_khoe_an_toan",
        "user": "Mình bị dị ứng hải sản, gợi ý giúp mình vài món không có tôm cua cá biển.",
        "assistant": (
            "Mình đã ghi nhận lưu ý dị ứng hải sản của bạn. Bạn nên ưu tiên các món từ thịt heo, thịt gà hoặc món chay "
            "như thịt kho tiêu, gà kho gừng hoặc rau củ kho quẹt; luôn kiểm tra kỹ thành phần nước chấm trước khi nấu nhé."
        ),
    },
    {
        "group": "02_huong_dan_nau_an",
        "user": "Mình hay bị mặn khi kho cá theo kiểu miền Tây, có mẹo nào khắc phục không?",
        "assistant": (
            "Khi kho cá miền Tây, bạn nên nêm nhạt hơn một chút lúc đầu rồi kho lửa nhỏ để nước kho rút dần và đậm vị tự nhiên; "
            "gần tắt bếp mới nêm lại lần cuối và có thể thêm ít nước dừa tươi hoặc hành lá để cân bằng vị."
        ),
    },
    {
        "group": "06_thay_the_nguyen_lieu",
        "user": "Nhà mình hết me vắt để nấu canh chua rồi, có thể dùng gì thay thế được?",
        "assistant": (
            "Nếu không có me vắt, tùy công thức canh chua bạn có thể thay bằng bần chín, khế chua, chanh hoặc tắc tươi "
            "tùy độ chua mong muốn; nên cho từ từ và nêm lại cho vừa khẩu vị."
        ),
    },
]


def _make_record(question: str, answer: str, meta: dict) -> dict:
    return {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question.strip()},
            {"role": "assistant", "content": answer.strip()},
        ],
        "meta": meta,
    }


_CAM_Y_TE_OVERLAY = re.compile(
    r"\b(?:chua (?:khoi |dut |duoc )?(?:benh|tieu duong|ung thu|huyet ap|suy than|suy gan|da day)|"
    r"dieu tri|tri dut diem|ke don|thay the thuoc|uong thuoc|"
    r"chong ung thu|tri tieu duong|benh ly)\b",
    re.I,
)


def _fold_vn(text: str) -> str:
    s = unicodedata.normalize("NFD", str(text or "").lower().replace("_", " "))
    return " ".join("".join(c for c in s if unicodedata.category(c) != "Mn").replace("đ", "d").split())


def export_dataset(seed: int = 42, val_ratio: float = 0.1) -> dict:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    expected_sha = (manifest.get("artifacts") or {}).get("ledger.jsonl")
    ledger_bytes = LEDGER_PATH.read_bytes()
    if expected_sha and hashlib.sha256(ledger_bytes).hexdigest() != expected_sha:
        raise ValueError("Staging ledger.jsonl checksum mismatch against manifest.json")
    excluded_ids = set(manifest.get("demo_excluded_recipe_ids", ()))

    raw_rows = [
        json.loads(line)
        for line in ledger_bytes.decode("utf-8").splitlines()
        if line.strip()
    ]

    records: list[dict] = []
    skipped = Counter()

    for row in raw_rows:
        rid = row.get("id")
        if row.get("split") != "Train":
            skipped[f"non_train_split:{row.get('split', 'unknown')}"] += 1
            continue
        if rid in excluded_ids:
            skipped["demo_excluded"] += 1
            continue
        if not row.get("allowed_for_answer"):
            skipped[f"disallowed:{row.get('decision', 'unknown')}"] += 1
            continue
        if row.get("scope") not in ("IN_SCOPE", "CONVERSATIONAL"):
            skipped[f"scope:{row.get('scope', 'unknown')}"] += 1
            continue
        q = (row.get("question") or "").strip()
        a = (row.get("answer_text") or "").strip()
        if not q or not a:
            skipped["empty_text"] += 1
            continue
        records.append(
            _make_record(
                q,
                a,
                {
                    "id": rid,
                    "split": row.get("split"),
                    "group": row.get("group") or "unknown",
                    "group_folder": row.get("group_folder") or "",
                    "source_type": "staging_ledger",
                    "scope": row.get("scope"),
                },
            )
        )

    overlay_count = 0
    if OVERLAY_PATH.exists():
        for raw in OVERLAY_PATH.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line:
                continue
            try:
                doc = json.loads(line)
            except Exception:
                continue
            q = (doc.get("cau_hoi") or "").strip()
            a = (doc.get("cau_tra_loi") or "").strip()
            if _CAM_Y_TE_OVERLAY.search(_fold_vn(f"{q}\n{a}")):
                skipped["overlay_medical_blocked"] += 1
                continue
            if q and a:
                records.append(
                    _make_record(
                        q,
                        a,
                        {
                            "id": doc.get("overlay_id"),
                            "split": "Train",
                            "group": doc.get("nhom") or "Tri thức bổ sung",
                            "group_folder": doc.get("nhom_folder") or "",
                            "source_type": "active_learning_overlay",
                            "scope": "ADMIN_OVERLAY",
                        },
                    )
                )
                overlay_count += 1

    for idx, sample in enumerate(GROUNDED_STYLE_SAFETY_SAMPLES, 1):
        records.append(
            _make_record(
                sample["user"],
                sample["assistant"],
                {
                    "id": f"style_{idx:02d}",
                    "group": sample["group"],
                    "group_folder": sample["group"],
                    "source_type": "grounded_style_safety",
                    "scope": "CONVERSATIONAL",
                },
            )
        )

    # Chia train / val theo nhóm để giữ phân bố đồng đều
    rng = random.Random(seed)
    by_group: dict[str, list[dict]] = {}
    for rec in records:
        by_group.setdefault(rec["meta"]["group"], []).append(rec)

    train_records: list[dict] = []
    val_records: list[dict] = []
    for grp in sorted(by_group):
        items = list(by_group[grp])
        rng.shuffle(items)
        n_val = max(1, round(len(items) * val_ratio)) if len(items) >= 5 else 0
        val_records.extend(items[:n_val])
        train_records.extend(items[n_val:])

    rng.shuffle(train_records)
    rng.shuffle(val_records)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    train_path = OUT_DIR / "train.jsonl"
    val_path = OUT_DIR / "val.jsonl"
    stats_path = OUT_DIR / "stats.json"

    train_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in train_records) + ("\n" if train_records else ""),
        encoding="utf-8",
    )
    val_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in val_records) + ("\n" if val_records else ""),
        encoding="utf-8",
    )

    stats = {
        "staging_build_id": manifest.get("build_id"),
        "ledger_total_rows": len(raw_rows),
        "exported_total": len(records),
        "train_count": len(train_records),
        "val_count": len(val_records),
        "overlay_count": overlay_count,
        "style_safety_count": len(GROUNDED_STYLE_SAFETY_SAMPLES),
        "skipped_reasons": dict(skipped),
        "group_distribution": dict(sorted(Counter(r["meta"]["group"] for r in records).items())),
        "seed": seed,
        "val_ratio": val_ratio,
    }
    stats_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return stats


if __name__ == "__main__":
    summary = export_dataset()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
