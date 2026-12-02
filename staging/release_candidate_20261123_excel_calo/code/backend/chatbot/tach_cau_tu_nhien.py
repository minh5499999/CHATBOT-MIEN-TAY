"""Bộ tách câu tiếng Việt tự nhiên, chuẩn hóa hiển thị nguyên liệu và phân loại ý định NLU cục bộ.

Không sử dụng API bên ngoài; xử lý thuần cục bộ bằng luật cú pháp kết hợp TF-IDF + LogisticRegression.
"""
from __future__ import annotations

import csv
import json
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from backend.chatbot.cau_hinh import ROOT
from backend.chatbot.ngon_ngu import chuan_hoa, chuan_hoa_dia_phuong

NLU_DATASET_PATH = ROOT / "data" / "nlu" / "cau_tu_nhien_train.jsonl"
DATASET_CSV = ROOT / "data" / "merged" / "dataset.csv"

NHOM_SANG_INTENT = {
    "Món ăn miền Tây": "goi_y_mon",
    "Gợi ý món ăn theo nhu cầu dinh dưỡng": "goi_y_mon",
    "Hướng dẫn nấu món ăn miền Tây": "cong_thuc",
    "Hướng dẫn nấu ăn": "che_bien",
    "Giải thích nguyên liệu, gia vị": "thong_tin",
    "Nguyên liệu và gia vị": "thong_tin",
    "Thay thế nguyên liệu": "thay_the",
    "Dinh dưỡng, lượng calo, chất đạm, chất béo": "dinh_duong",
    "Dinh dưỡng trong ăn uống": "dinh_duong",
    "Bảo quản và chế biến thực phẩm": "bao_quan",
    "An toàn thực phẩm": "bao_quan",
    "Phân tích và điều chỉnh công thức": "thong_tin",
}

_NGUYEN_LIEU_CO_DAU = {
    "thit": "thịt",
    "thit heo": "thịt heo",
    "thit lon": "thịt heo",
    "thit bo": "thịt bò",
    "thit ga": "thịt gà",
    "thit vit": "thịt vịt",
    "thit bam": "thịt băm",
    "ba chi": "ba chỉ",
    "ba roi": "ba rọi",
    "suon": "sườn",
    "suon non": "sườn non",
    "ca": "cá",
    "ca loc": "cá lóc",
    "ca tre": "cá trê",
    "ca dieu hong": "cá diêu hồng",
    "ca bong lau": "cá bông lau",
    "ca ro": "cá rô",
    "ca hu": "cá hú",
    "ca ke": "cá kèo",
    "ca keo": "cá kèo",
    "ca linh": "cá linh",
    "ca sac": "cá sặc",
    "ca thu": "cá thu",
    "ca basa": "cá basa",
    "tom": "tôm",
    "tep": "tép",
    "cua": "cua",
    "ghe": "ghẹ",
    "muc": "mực",
    "trung": "trứng",
    "trung vit": "trứng vịt",
    "trung ga": "trứng gà",
    "trung cut": "trứng cút",
    "dau hu": "đậu hũ",
    "dau phu": "đậu hũ",
    "nam": "nấm",
    "nam rom": "nấm rơm",
    "rau muong": "rau muống",
    "rau ngot": "rau ngót",
    "rau den": "rau dền",
    "rau dang": "rau đắng",
    "kho qua": "khổ qua",
    "ca chua": "cà chua",
    "dua chua": "dưa chua",
    "me": "me",
    "nuoc dua": "nước dừa",
    "nuoc cot dua": "nước cốt dừa",
    "nuoc mam": "nước mắm",
    "mam": "mắm",
    "mam ruoc": "mắm ruốc",
    "hanh": "hành",
    "hanh la": "hành lá",
    "hanh tim": "hành tím",
    "toi": "tỏi",
    "tieu": "tiêu",
    "ot": "ớt",
    "gung": "gừng",
    "sa": "sả",
    "nghe": "nghệ",
    "hai san": "hải sản",
    "dau phong": "đậu phộng",
    "sua": "sữa",
    "bun": "bún",
    "com": "cơm",
    "gao": "gạo",
    "bot mi": "bột mì",
    "bot gao": "bột gạo",
    "bot nang": "bột năng",
    "khoai mo": "khoai mỡ",
    "bi do": "bí đỏ",
    "bau": "bầu",
    "muop": "mướp",
    "luon": "lươn",
    "ech": "ếch",
    "oc": "ốc",
    "oc buou": "ốc bươu",
    "bo": "bơ",
}

_GREETING_RE = re.compile(
    r"^\s*((?:xin\s+)?(?:chao|chào|hello|hi|alo)"
    r"(?:\s+(?:ban|bạn|bot|bep|bếp|ngoai|ngoại|anh|chi|chị|em))*"
    r"(?:\s+(?:oi|ơi|nha|nhe|nhé|a|ạ))*)\s*(?:[,!.:-]+\s*|\s+(?=\S))",
    re.I,
)
_POLITE_OPEN_RE = re.compile(
    r"^(?:(?:ban|bạn|bep|bếp|ngoai|ngoại)\s+(?:oi|ơi)|"
    r"(?:cho\s+(?:minh|mình|toi|tôi|tui|em)\s+(?:hoi|hỏi)(?:\s+(?:chut|chút|ti|tí|nhe|nhé))?)|"
    r"(?:xin\s+(?:hoi|hỏi))|"
    r"(?:minh|mình|toi|tôi|tui|em)\s+(?:muon|muốn|can|cần)\s+(?:hoi|hỏi))\s*[,!.:-]?\s+",
    re.I,
)
_TRAILING_FILLER_RE = re.compile(
    r"(?:\s+(?:giup|giúp|dum|dùm|gium|giùm|ho|hộ)\s+(?:minh|mình|toi|tôi|tui|em))?"
    r"(?:\s+(?:voi|với|nha|nhe|nhé|nghen|hen|a|ạ|nhi|nhỉ|voi\s+a|với\s+ạ|nha\s+ban|nha\s+bạn|nhé\s+bạn))+"
    r"\s*[?!.]*$",
    re.I,
)
_CONTEXT_PATTERNS = (
    ("troi_mua_lanh", r"\b(?:troi (?:dang )?mua|troi lanh|mua lanh|se lanh|gio lanh|lanh qua)\b"),
    ("troi_nong_giai_nhiet", r"\b(?:troi nong|oi buc|nang nong|nong nuc|giai nhiet|giai khat)\b"),
    ("nhanh_gon", r"\b(?:nhanh gon|ban ron|khong co nhieu thoi gian|ve tre|ve muon|lam le|nau le|voi di)\b"),
    ("dua_com", r"\b(?:dua com|bat com|hao com|an com ngon|com trang)\b"),
    ("com_nha", r"\b(?:com nha|gia dinh|ca nha|sum hop)\b"),
    ("an_sang", r"\b(?:an sang|bua sang|buoi sang)\b"),
    ("an_trua", r"\b(?:an trua|bua trua|buoi trua|nghi trua)\b"),
    ("an_toi", r"\b(?:an toi|bua toi|buoi toi|toi nay)\b"),
    ("cuoi_tuan", r"\b(?:cuoi tuan|dai khach)\b"),
    ("it_tien", r"\b(?:it tien|sinh vien|tiet kiem|re)\b"),
)
_NARRATIVE_PREAMBLE_RE = re.compile(
    r"^(?:(?:hom nay|hôm nay|bua nay|bữa nay|toi nay|tối nay|trua nay|trưa nay|sang nay|sáng nay|"
    r"cuoi tuan|cuối tuần|bay gio|bây giờ)\s+)?"
    r"(?:troi|trời)\s+(?:mua|mưa|lanh|lạnh|nong|nóng|oi buc|oi bức|nang|nắng|gio|gió|mat|mát)"
    r"(?:\s+(?:qua|quá|lam|lắm|roi|rồi|nay|này))*\s*(?:[,;]+\s*|\s+(?=(?:goi y|gợi ý|muon|muốn|can|cần|nau|nấu|lam|làm|an|ăn|chi|chỉ|huong dan|hướng dẫn|co|có|cho|nen|nên)\b))",
    re.I,
)
_CLAUSE_SPLIT_RE = re.compile(
    r"(?:\s*[.!?;]+\s*"
    r"|\s*,\s+(?=(?:nhung|nhưng|con|còn|roi|rồi|xong|ma|mà|ngoai ra|ngoài ra|dong thoi|đồng thời|voi lai|với lại|neu|nếu|hoac|hoặc)\b)"
    r"|\s+\b(?:rồi|xong rồi|sau đó|ngoài ra|đồng thời|với lại|nhưng mà)\b\s+"
    r"|\s+\bvà\b\s+(?=(?:cách|chỉ|hướng dẫn|mẹo|sơ chế|bảo quản|thay thế|bao nhiêu|nấu sao|làm sao)\b))",
    re.I,
)
_CULINARY_SIGNAL_RE = re.compile(
    r"\b(?:mon|nau|lam|kho|xao|chien|hap|nuong|luoc|canh|lau|chao|bun|pho|banh|goi|mam|"
    r"thit|ca|tom|cua|muc|trung|ga|bo|heo|vit|luon|ech|dau hu|nam|rau|me|dua|"
    r"nguyen lieu|gia vi|so che|khu tanh|bao quan|thay the|calo|kcal|dam|chat beo|chat xo|"
    r"an chay|bua sang|bua trua|bua toi|com nha|che bien)\b"
)


def hien_thi_nguyen_lieu(items: list[str] | tuple[str, ...]) -> list[str]:
    """Đổi tên nguyên liệu dạng không dấu sang tiếng Việt có dấu chuẩn để hiển thị tự nhiên."""
    ket_qua: list[str] = []
    for raw in items or ():
        s = " ".join(str(raw or "").split()).strip()
        if not s:
            continue
        key = chuan_hoa(s)
        # Giữ nguyên nếu input vốn đã có dấu (ngoài các chữ thường) hoặc tra bảng chuẩn.
        has_diacritics = key != s.casefold()
        dep = s if has_diacritics else _NGUYEN_LIEU_CO_DAU.get(key, s)
        if dep not in ket_qua:
            ket_qua.append(dep)
    return ket_qua


def tach_ve_cau(text: str) -> dict[str, Any]:
    """Tách câu tự nhiên thành lời chào, bối cảnh, các vế câu, câu hỏi lõi và vế phụ."""
    goc = " ".join(str(text or "").split())
    if not goc:
        return {
            "cau_goc": "",
            "chao_hoi": "",
            "boi_canh": [],
            "ve_cau": [],
            "cau_hoi_chinh": "",
            "ve_phu": [],
        }

    chuan_dp = chuan_hoa_dia_phuong(goc)
    chao_hoi = ""
    phan_con_lai = chuan_dp

    m_greet = _GREETING_RE.match(phan_con_lai)
    if m_greet:
        chao_hoi = m_greet.group(1).strip(" ,.!:-")
        phan_con_lai = phan_con_lai[m_greet.end():].strip()

    # Tách bối cảnh từ toàn câu chuẩn hóa không dấu
    folded_all = chuan_hoa(chuan_dp)
    boi_canh = [name for name, pat in _CONTEXT_PATTERNS if re.search(pat, folded_all)]

    # Gỡ lời dẫn lịch sự đầu câu nhưng giữ nguyên phủ định/điều kiện
    m_open = _POLITE_OPEN_RE.match(phan_con_lai)
    if m_open and len(phan_con_lai[m_open.end():].split()) >= 2:
        phan_con_lai = phan_con_lai[m_open.end():].strip()

    raw_clauses = [c.strip(" ,;.") for c in _CLAUSE_SPLIT_RE.split(phan_con_lai) if c and c.strip(" ,;.")]
    ve_cau = raw_clauses or ([phan_con_lai] if phan_con_lai else [])

    # Tách riêng câu hỏi chính & vế phụ
    cau_chinh = phan_con_lai
    m_pre = _NARRATIVE_PREAMBLE_RE.match(cau_chinh)
    if m_pre:
        after_pre = cau_chinh[m_pre.end():].strip()
        if len(after_pre.split()) >= 2 and _CULINARY_SIGNAL_RE.search(chuan_hoa(after_pre)):
            cau_chinh = after_pre

    cau_chinh_cleaned = _TRAILING_FILLER_RE.sub("", cau_chinh).strip(" ,;.")
    if len(cau_chinh_cleaned.split()) >= 2:
        cau_chinh = cau_chinh_cleaned

    if not cau_chinh:
        cau_chinh = phan_con_lai or goc

    ve_phu: list[str] = []
    if len(ve_cau) > 1:
        main_norm = chuan_hoa(cau_chinh)
        for c in ve_cau:
            c_norm = chuan_hoa(c)
            if c_norm and c_norm not in main_norm and _CULINARY_SIGNAL_RE.search(c_norm):
                ve_phu.append(c)

    return {
        "cau_goc": goc,
        "chao_hoi": chao_hoi,
        "boi_canh": boi_canh,
        "ve_cau": ve_cau,
        "cau_hoi_chinh": cau_chinh,
        "ve_phu": ve_phu,
    }


def _tai_mau_nlu(include_merged: bool = True) -> tuple[list[str], list[str], int]:
    """Đọc dữ liệu huấn luyện câu tự nhiên và bổ sung dữ liệu nền + overlay nếu có."""
    X: list[str] = []
    y: list[str] = []

    if NLU_DATASET_PATH.exists():
        for raw in NLU_DATASET_PATH.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line:
                continue
            try:
                doc = json.loads(line)
                q = (doc.get("text") or "").strip()
                intent = (doc.get("intent") or "").strip()
                if q and intent:
                    X.append(chuan_hoa(chuan_hoa_dia_phuong(q)))
                    y.append(intent)
            except Exception:
                continue
    n_natural = len(X)

    if include_merged:
        from backend.chatbot.knowledge_policy import active_build
        build = active_build()
        dataset = (build / "nlp_train.csv") if build else DATASET_CSV
        if dataset.exists():
            with dataset.open(encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f, delimiter=";")
                for row in reader:
                    if row.get("Tập") != "Train":
                        continue
                    q = (row.get("Câu hỏi") or "").strip()
                    grp = (row.get("Nhóm") or "").strip()
                    intent = NHOM_SANG_INTENT.get(grp)
                    if q and intent:
                        X.append(chuan_hoa(chuan_hoa_dia_phuong(q)))
                        y.append(intent)

        overlay_path = ROOT / "du_lieu_nguoi_dung" / "tri_thuc_bo_sung.jsonl"
        if overlay_path.exists():
            for raw in overlay_path.read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if not line:
                    continue
                try:
                    doc = json.loads(line)
                    q = (doc.get("cau_hoi") or "").strip()
                    intent = NHOM_SANG_INTENT.get((doc.get("nhom") or "").strip())
                    if q and intent:
                        X.append(chuan_hoa(chuan_hoa_dia_phuong(q)))
                        y.append(intent)
                except Exception:
                    continue

    return X, y, n_natural


def _tao_pipeline() -> Pipeline:
    union = FeatureUnion([
        ("word", TfidfVectorizer(ngram_range=(1, 3), min_df=1, sublinear_tf=True)),
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=2, sublinear_tf=True)),
    ])
    clf = LogisticRegression(max_iter=500, C=3.0, class_weight="balanced", random_state=42)
    return Pipeline([("feats", union), ("clf", clf)])


class BoHieuCauTuNhienML:
    """Bộ phân loại ý định NLU cục bộ tối ưu cho câu hỏi tự nhiên tiếng Việt."""

    def __init__(self) -> None:
        self.pipeline: Pipeline | None = None
        self.intents: list[str] = []
        self.so_mau_tu_nhien: int = 0
        self.so_mau_tong: int = 0
        self.thoi_gian_giay: float = 0.0
        self._huan_luyen()

    def _huan_luyen(self) -> None:
        t0 = time.perf_counter()
        X, y, n_nat = _tai_mau_nlu(include_merged=True)
        self.so_mau_tu_nhien = n_nat
        self.so_mau_tong = len(X)
        if not X:
            return
        pipe = _tao_pipeline()
        pipe.fit(X, y)
        self.pipeline = pipe
        self.intents = list(pipe.classes_)
        self.thoi_gian_giay = round(time.perf_counter() - t0, 3)

    def du_doan_intent(self, cau_hoi: str, top_k: int = 3) -> dict[str, Any]:
        if not self.pipeline or not cau_hoi or not cau_hoi.strip():
            return {"intent": "thong_tin", "diem": 0.0, "top": []}
        q = chuan_hoa(chuan_hoa_dia_phuong(cau_hoi))
        probs = self.pipeline.predict_proba([q])[0]
        indexed = sorted(enumerate(probs), key=lambda item: item[1], reverse=True)
        top = [(self.intents[i], round(float(p), 4)) for i, p in indexed[:top_k]]
        return {"intent": top[0][0], "diem": top[0][1], "top": top}


@lru_cache(maxsize=1)
def lay_bo_hieu_tu_nhien() -> BoHieuCauTuNhienML:
    return BoHieuCauTuNhienML()


def co_tin_hieu_am_thuc(text: str) -> bool:
    """Kiểm tra nhanh câu có chứa từ khóa ẩm thực/nấu nướng hay không."""
    return bool(_CULINARY_SIGNAL_RE.search(chuan_hoa(chuan_hoa_dia_phuong(text or ""))))


def huan_luyen_va_danh_gia_nlu(n_splits: int = 5) -> dict[str, Any]:
    """Đánh giá chéo 5-fold trên bộ câu tự nhiên và huấn luyện lại bộ hiểu NLU."""
    from sklearn.metrics import accuracy_score, classification_report, f1_score
    from sklearn.model_selection import StratifiedKFold

    X_nat, y_nat, _ = _tai_mau_nlu(include_merged=False)
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
    y_pred: list[str] = [""] * len(y_nat)
    for train_idx, val_idx in skf.split(X_nat, y_nat):
        pipe = _tao_pipeline()
        pipe.fit([X_nat[i] for i in train_idx], [y_nat[i] for i in train_idx])
        preds = pipe.predict([X_nat[i] for i in val_idx])
        for idx, pred in zip(val_idx, preds):
            y_pred[idx] = str(pred)

    acc = round(float(accuracy_score(y_nat, y_pred)), 4)
    macro_f1 = round(float(f1_score(y_nat, y_pred, average="macro")), 4)
    report = classification_report(y_nat, y_pred, output_dict=True, zero_division=0)

    lay_bo_hieu_tu_nhien.cache_clear()
    bo = lay_bo_hieu_tu_nhien()

    return {
        "n_splits": n_splits,
        "so_mau_tu_nhien": len(X_nat),
        "so_mau_huan_luyen_tong": bo.so_mau_tong,
        "so_intent": len(bo.intents),
        "cv_accuracy": acc,
        "cv_macro_f1": macro_f1,
        "thoi_gian_train_giay": bo.thoi_gian_giay,
        "per_intent_f1": {
            k: round(float(v["f1-score"]), 4)
            for k, v in report.items()
            if isinstance(v, dict) and k not in ("macro avg", "weighted avg")
        },
    }
