"""Huấn luyện và đánh giá chéo 5-fold bộ hiểu câu tự nhiên & tách vế cục bộ."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "staging" / "release_candidate_20261123_excel_calo"
os.environ.setdefault("CHATBOT_STAGING_BUILD", str(STAGE))
sys.path[:0] = [str(STAGE / "code"), str(ROOT)]

from backend.chatbot.tach_cau_tu_nhien import (  # noqa: E402
    huan_luyen_va_danh_gia_nlu,
    lay_bo_hieu_tu_nhien,
    tach_ve_cau,
)

SAMPLE_PROBES = [
    "Xin chào, hôm nay trời mưa lạnh quá gợi ý giúp mình một số món thịt kho cho ấm bụng nha!",
    "Bữa nay nhà còn thịt ba chỉ với trứng, mần món gì bắt cơm rồi chỉ cách nấu giúp mình với.",
    "Trời oi bức quá muốn đổi món thanh mát, nhưng mình không ăn được tôm cua nhé.",
    "Nhà hết me vắt rồi, nấu canh chua cá lóc thay bằng gì được vậy bếp ơi?",
    "Món thịt kho hột vịt nấu xong cất tủ lạnh được mấy ngày, với lại khoảng bao nhiêu calo một phần?",
    "Cá lóc mua về nhiều nhớt quá, sơ chế khử tanh thế nào trước khi kho?",
]


def main() -> None:
    metrics = huan_luyen_va_danh_gia_nlu(n_splits=5)
    bo = lay_bo_hieu_tu_nhien()
    examples = []
    for q in SAMPLE_PROBES:
        parsed = tach_ve_cau(q)
        pred = bo.du_doan_intent(parsed["cau_hoi_chinh"] or q)
        examples.append({
            "cau_goc": q,
            "chao_hoi": parsed["chao_hoi"],
            "boi_canh": parsed["boi_canh"],
            "cau_hoi_chinh": parsed["cau_hoi_chinh"],
            "ve_cau": parsed["ve_cau"],
            "ve_phu": parsed["ve_phu"],
            "du_doan_intent": pred,
        })

    out = {"metrics": metrics, "sample_analysis": examples}
    report_path = ROOT / "data" / "nlu" / "nlu_eval_report.json"
    report_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f"SAVED_REPORT={report_path}")


if __name__ == "__main__":
    main()
