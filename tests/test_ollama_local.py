"""Unit tests for frontend/ollama_local.py without requiring a live Ollama binary."""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from frontend import ollama_local as ol


class OllamaLocalTests(unittest.TestCase):
    def test_cache_key_survives_missing_config_file(self):
        with patch.object(ol, "CONFIG", Path("Z:/nonexistent_dir_xyz/ollama.json")):
            key1 = ol.cache_key("Canh chua?", {"cau_tra_loi": "Nấu với me.", "nguon": []})
            key2 = ol.cache_key("Canh chua?", {"cau_tra_loi": "Nấu với me.", "nguon": []})
        self.assertEqual(len(key1), 64)
        self.assertEqual(key1, key2)

    def test_passages_splits_long_blocks_and_expands_budget(self):
        long_steps = "\n".join(f"Bước {i}: xào thơm hành tỏi và nêm gia vị vừa ăn cho nồi canh." for i in range(1, 25))
        self.assertGreater(len(long_steps), 650)
        text = "Nguyên liệu: cá lóc 500g.\n\n" + long_steps
        blocks = ol.passages(text)
        self.assertGreaterEqual(len(blocks), 3)
        self.assertTrue(all(len(b) <= 650 for b in blocks))
        self.assertIn("Bước 1:", "\n".join(blocks))
        self.assertIn("Bước 24:", "\n".join(blocks))

        long_all = "\n\n".join(f"Đoạn {i}: " + ("abc " * 70) for i in range(12))
        expanded = ol.passages(long_all)
        total = sum(len(b) for b in expanded)
        self.assertGreater(total, 1800)
        self.assertLessEqual(total, 3600)

    def test_summarize_strict_schema_and_eligibility(self):
        # Skipped for calorie/nutrition/health/off-topic branches
        self.assertEqual(ol.summarize("Calo?", {"loai": "tra_loi", "nguon": [1], "excel_calo_request": True})["status"], "skipped")
        self.assertEqual(ol.summarize("Lạ?", {"loai": "khong_chac", "nguon": []})["status"], "skipped")

        result = {"loai": "tra_loi", "nguon": [{"id_goc": 1}], "cau_tra_loi": "Đoạn A.\n\nĐoạn B.\n\nĐoạn C."}

        # Valid selection returns verbatim joined text
        fake_ok = {"done": True, "done_reason": "stop", "message": {"content": json.dumps({"passage_ids": [2, 0]})}, "eval_count": 12}
        with patch.object(ol, "_request", return_value=fake_ok):
            out = ol.summarize("Cách nấu?", result)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["text"], "Đoạn A.\n\nĐoạn C.")

        # Injection / extra keys / out-of-range / duplicates must be rejected safely
        for bad_payload in (
            {"passage_ids": [0], "injected": "<script>"},
            {"passage_ids": [0, 0]},
            {"passage_ids": [-1]},
            {"passage_ids": [99]},
            {"passage_ids": [0, 1, 2, 0]},
            {"passage_ids": ["0"]},
        ):
            bad_resp = {"done": True, "done_reason": "stop", "message": {"content": json.dumps(bad_payload)}}
            with patch.object(ol, "_request", return_value=bad_resp):
                self.assertEqual(ol.summarize("Cách nấu?", result)["status"], "unavailable")

    def test_suggest_draft_handles_ok_and_unavailable(self):
        fake_draft = {"done": True, "message": {"content": "Nguyên liệu: gạo nếp, chuối sáp..."}}
        with patch.object(ol, "_request", return_value=fake_draft):
            res = ol.suggest_draft("Cách làm bánh tét chuối?")
        self.assertEqual(res["status"], "ok")
        self.assertIn("chuối sáp", res["text"])

        with patch.object(ol, "_request", return_value={"done": False, "message": {"content": "Dở dang"}}):
            self.assertEqual(ol.suggest_draft("Cách làm bánh tét chuối?")["status"], "unavailable")

        with patch.object(ol, "_request", side_effect=OSError("connection refused")):
            res_err = ol.suggest_draft("Cách làm bánh tét chuối?")
        self.assertEqual(res_err["status"], "unavailable")

    def test_rewrite_query_valid_and_invalid(self):
        ok_resp = {"message": {"content": json.dumps({"search_query": "Gợi ý món thịt kho"})}}
        with patch.object(ol, "_request", return_value=ok_resp):
            out = ol.rewrite_query("Trời mưa lạnh ăn gì hao cơm?")
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["query"], "Gợi ý món thịt kho")

        bad_resp = {"message": {"content": json.dumps({"search_query": "x", "extra": 1})}}
        with patch.object(ol, "_request", return_value=bad_resp):
            self.assertEqual(ol.rewrite_query("Món gì?")["status"], "unavailable")

    def test_ask_reference_blocks_medical_and_returns_ok(self):
        self.assertEqual(ol.ask_reference("Ăn canh chua có chữa khỏi tiểu đường không?")["status"], "blocked")
        ok_resp = {"done": True, "message": {"content": "Bạn có thể thử cá lóc kho tiêu hoặc thịt kho tàu."}}
        with patch.object(ol, "_request", return_value=ok_resp):
            out = ol.ask_reference("Trời mưa lạnh ăn gì cho ấm bụng?")
        self.assertEqual(out["status"], "ok")
        self.assertIn("thịt kho tàu", out["text"])
        with patch.object(ol, "_request", return_value={"done": False, "message": {"content": "Dở dang"}}):
            self.assertEqual(ol.ask_reference("Trời mưa lạnh ăn gì?")["status"], "unavailable")

    def test_is_mild_comfort_query_and_compose_comfort_answer(self):
        self.assertTrue(ol.is_mild_comfort_query("Bị ho nên ăn gì"))
        self.assertTrue(ol.is_mild_comfort_query("tôi đang bị ho thì nên ăn món gì"))
        self.assertTrue(ol.is_mild_comfort_query("Bị cảm lạnh ăn gì cho dễ chịu"))

        for blocked_q in (
            "Ăn cháo có chữa khỏi ho không?",
            "Bị tiểu đường đang ho ăn gì",
            "Trẻ nhỏ bị ho ăn gì cho đỡ",
            "Bà bầu bị ho nên ăn gì",
            "Tôi dị ứng tôm và đang bị ho",
        ):
            self.assertFalse(ol.is_mild_comfort_query(blocked_q), blocked_q)
            self.assertEqual(ol.compose_comfort_answer(blocked_q, ["Cháo cá lóc"])["status"], "blocked")

        dishes = [{"title": "Cháo cá khoai", "summary": "Cháo nóng mềm dễ ăn"}]
        with patch.object(
            ol,
            "_request",
            return_value={"done": True, "message": {"content": "Khi bị ho nhẹ bạn nên ăn món ấm mềm như Cháo cá khoai. Nếu ho kéo dài hãy đi khám bác sĩ."}},
        ):
            ok = ol.compose_comfort_answer("Bị ho nên ăn gì", dishes)
        self.assertEqual(ok["status"], "ok")
        self.assertIn("Cháo cá khoai", ok["text"])

        with patch.object(
            ol,
            "_request",
            return_value={"done": True, "message": {"content": "Món này chữa khỏi ho hoàn toàn, hãy uống thuốc kháng sinh."}},
        ):
            self.assertEqual(ol.compose_comfort_answer("Bị ho nên ăn gì", dishes)["status"], "blocked")

        with patch.object(ol, "_request", return_value={"done": False, "message": {"content": "Dở dang"}}):
            self.assertEqual(ol.compose_comfort_answer("Bị ho nên ăn gì", dishes)["status"], "unavailable")

    def test_low_quality_generation_filter_and_repeat_penalty_options(self):
        loop_text = "Để thịt kho, cần chuẩn bị ớt chuông, " + ", ".join(["nước hầm xương"] * 12) + ","
        self.assertTrue(ol._is_low_quality_generation(loop_text, "length"))
        self.assertTrue(ol._is_low_quality_generation("Thêm hành lá thái nhỏ để点缀 cho đẹp mắt.", "stop"))
        self.assertTrue(ol._is_low_quality_generation("Bạn nên nấu với thịt ba chỉ,", "length"))
        self.assertFalse(
            ol._is_low_quality_generation(
                "Để ấm bụng khi trời mưa lạnh, bạn có thể chọn thịt kho tàu hoặc cá lóc kho tộ.",
                "stop",
            )
        )

        captured = []

        def fake_req(path, payload=None, timeout=3):
            captured.append(payload)
            return {"done": True, "done_reason": "length", "message": {"content": loop_text}}

        with patch.object(ol, "_request", side_effect=fake_req):
            self.assertEqual(ol.ask_reference("Trời mưa lạnh ăn gì?")["status"], "unavailable")
            self.assertEqual(ol.suggest_draft("Cách làm bánh bò")["status"], "unavailable")
            self.assertEqual(ol.compose_comfort_answer("Bị ho nên ăn gì", ["Cháo cá khoai"])["status"], "unavailable")

        self.assertEqual(len(captured), 3)
        for payload in captured:
            opts = payload.get("options") or {}
            self.assertGreaterEqual(opts.get("repeat_penalty", 0), 1.2)
            self.assertGreaterEqual(opts.get("repeat_last_n", 0), 32)


if __name__ == "__main__":
    unittest.main()
