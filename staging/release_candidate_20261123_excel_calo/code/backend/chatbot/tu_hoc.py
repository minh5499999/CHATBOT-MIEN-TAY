"""Hệ thống Tự học chủ động (Active Learning) và Cập nhật Vector tức thì (Incremental FAISS Indexing).

Hoàn toàn không sử dụng mô hình sinh (LLM).
- Tự động ghi nhận câu hỏi ngoài phạm vi / độ tin cậy thấp từ hội thoại.
- Gom cụm tự động bằng vector embedding + DBSCAN để phát hiện chủ đề mới cần bổ sung.
- Thêm trực tiếp câu hỏi & công thức mới vào chỉ mục FAISS (index.add) trong mili-giây mà không cần dựng lại từ đầu.
"""
from __future__ import annotations

import csv
import json
import logging
import os
import re
import shutil
import threading
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from backend.chatbot.cau_hinh import ROOT
from backend.chatbot.ngon_ngu import chuan_hoa


def lay_danh_sach_cau_hoi_chua_biet() -> list[dict[str, Any]]:
    try:
        from backend.chatbot.cau_hoi_cho_hoc import lay_danh_sach_cau_hoi_chua_biet as _fn
        return _fn()
    except ImportError:
        import importlib.util
        mod_path = ROOT / "backend" / "chatbot" / "cau_hoi_cho_hoc.py"
        if mod_path.is_file():
            spec = importlib.util.spec_from_file_location("_root_cau_hoi_cho_hoc", mod_path)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod.lay_danh_sach_cau_hoi_chua_biet()
        return []

LOGGER = logging.getLogger(__name__)
CHO_HOC_PATH = ROOT / "du_lieu_nguoi_dung" / "cau_hoi_cho_hoc.jsonl"
OVERLAY_PATH = ROOT / "du_lieu_nguoi_dung" / "tri_thuc_bo_sung.jsonl"
OVERLAY_VEC_PATH = ROOT / "du_lieu_nguoi_dung" / "tri_thuc_bo_sung_vec.npy"
SQLITE_DB = ROOT / "du_lieu_nguoi_dung" / "chatbot.sqlite3"
DATASET_CSV = ROOT / "data" / "merged" / "dataset.csv"
DATASET_JSONL = ROOT / "data" / "merged" / "dataset.jsonl"
_TU_HOC_LOCK = threading.Lock()
MAX_PENDING_LINES = 1000
MAX_PENDING_TEXT_CHARS = 300
MAX_CLUSTER_ITEMS = 300
_CAM_Y_TE_OVERLAY = re.compile(
    r"\b(?:chua (?:khoi |dut |duoc |tri )?(?:benh|ho|cam|dau|tieu duong|ung thu|huyet ap|suy than|suy gan|da day|gout|gut)|"
    r"tri (?:benh|ho|cam|dau|dut|khoi|tieu duong|ung thu|huyet ap|da day|gout|gut)|"
    r"dieu tri|ke (?:don|thuoc)|thay the thuoc|uong thuoc|"
    r"chong ung thu|benh ly|(?:ha|giam|tang|on dinh) (?:huyet ap|duong huyet)|"
    r"(?:cao|tang|ha) huyet ap|dai thao duong|suy (?:than|gan|tim)|"
    r"(?:dau|viem loet) da day|ngo doc)\b",
    re.I,
)


def _thoi_gian_hien_tai() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _backup_file(path: Path) -> Path:
    """Tự động sao lưu file trước khi chỉnh sửa hoặc ghi đè."""
    if not path.exists():
        return path
    backup_dir = ROOT / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = backup_dir / f"{path.stem}_BACKUP_{ts}{path.suffix}"
    shutil.copy2(path, dst)
    return dst


def _ghi_atomic(path: Path, data: bytes | str) -> None:
    tmp = path.with_name(f"{path.name}.tmp.{threading.get_ident()}")
    if isinstance(data, bytes):
        tmp.write_bytes(data)
    else:
        tmp.write_text(data, encoding="utf-8")
    os.replace(tmp, path)


# -----------------------------------------------------------------------------
# 1. GHI NHẬN CÂU HỎI NGOÀI PHẠM VI / ĐIỂM THẤP
# -----------------------------------------------------------------------------

def _ghi_nhat_ky_tu_hoc(actor: str, target: str, action: str, details: str = "") -> None:
    try:
        from backend.chatbot import tai_khoan
        tai_khoan.ghi_nhat_ky_quan_tri(actor, target, action, details)
    except Exception:
        pass


def _an_toan_csv(val: Any) -> str:
    s = str(val if val is not None else "")
    return f"'{s}" if s.startswith(("=", "+", "-", "@", "\t", "\r")) else s


def ghi_nhan_cau_hoi_cho_hoc(cau_hoi: str, loai: str, diem: float, kho: str = "") -> None:
    """Ghi nhận câu hỏi người dùng cần học thêm vào cau_hoi_cho_hoc.jsonl (giới hạn hàng đợi vòng)."""
    cau = " ".join(str(cau_hoi or "").split())[:MAX_PENDING_TEXT_CHARS].strip()
    if not cau or len(cau.split()) < 2:
        return

    with _TU_HOC_LOCK:
        CHO_HOC_PATH.parent.mkdir(parents=True, exist_ok=True)
        dong = {
            "thoi_gian": _thoi_gian_hien_tai(),
            "cau_hoi": cau,
            "loai": str(loai),
            "diem": round(float(diem), 4),
            "kho": str(kho),
        }
        q_key = cau.casefold()
        con_lai: list[str] = []
        if CHO_HOC_PATH.exists():
            for raw in CHO_HOC_PATH.read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    if str(obj.get("cau_hoi") or "").strip().casefold() == q_key:
                        continue
                except Exception:
                    pass
                con_lai.append(line)
        con_lai.append(json.dumps(dong, ensure_ascii=False))
        if len(con_lai) > MAX_PENDING_LINES:
            con_lai = con_lai[-MAX_PENDING_LINES:]
        _ghi_atomic(CHO_HOC_PATH, "\n".join(con_lai) + "\n")


# -----------------------------------------------------------------------------
# 2. KHAI PHÁ & GOM CỤM CÂU HỎI MỚI (CLUSTERING)
# -----------------------------------------------------------------------------

def gom_cum_cau_hoi(danh_sach_cau_hoi: list[str] | None = None, eps: float = 0.35, min_samples: int = 1) -> list[dict[str, Any]]:
    """Gom cụm các câu hỏi chưa biết theo chủ đề bằng vector embedding + DBSCAN."""
    import numpy as np
    from sklearn.cluster import DBSCAN
    from backend.chatbot.mo_hinh_vector import sinh_vector
    from backend.chatbot.trich_xuat_thuc_the import trich_xuat_textrank

    if danh_sach_cau_hoi is None:
        raw_list = lay_danh_sach_cau_hoi_chua_biet()
        cau_hoi_list = [item["cau_hoi"] for item in raw_list]
    else:
        cau_hoi_list = [q.strip() for q in danh_sach_cau_hoi if q.strip()]

    if not cau_hoi_list:
        return []

    unique_q = list(dict.fromkeys(cau_hoi_list))[-MAX_CLUSTER_ITEMS:]
    if not unique_q:
        return []

    vectors = sinh_vector(unique_q)
    clustering = DBSCAN(eps=eps, min_samples=min_samples, metric="cosine")
    labels = clustering.fit_predict(vectors)

    nhom_cum: dict[int, list[int]] = {}
    for idx, label in enumerate(labels):
        nhom_cum.setdefault(label, []).append(idx)

    ket_qua: list[dict[str, Any]] = []
    for cluster_id, indices in nhom_cum.items():
        if cluster_id == -1 and len(indices) > 3:
            continue
        members = [unique_q[i] for i in indices]
        cluster_vecs = vectors[indices]
        centroid = np.mean(cluster_vecs, axis=0)
        centroid /= np.linalg.norm(centroid) or 1.0

        sims = np.dot(cluster_vecs, centroid)
        rep_idx = int(np.argmax(sims))
        dai_dien = members[rep_idx]

        chuoi_gop = " . ".join(members)
        rank_kw = trich_xuat_textrank(chuoi_gop, top_k=2)
        chu_de = " / ".join(k for k, _ in rank_kw) if rank_kw else dai_dien

        ket_qua.append({
            "cum_id": int(cluster_id),
            "chu_de": chu_de,
            "cau_hoi_dai_dien": dai_dien,
            "so_cau_hoi": len(members),
            "danh_sach_cau_hoi": members,
        })

    ket_qua.sort(key=lambda x: x["so_cau_hoi"], reverse=True)
    return ket_qua


# -----------------------------------------------------------------------------
# 3. CẬP NHẬT VECTOR TỨC THÌ (INCREMENTAL FAISS INDEXING)
# -----------------------------------------------------------------------------

def them_cau_hoi_moi(
    cau_hoi: str,
    cau_tra_loi: str,
    nhom: str = "Hướng dẫn nấu món ăn miền Tây",
    nhom_folder: str = "03_huong_dan_nau_mon_mien_tay",
    nguon: str = "Học chủ động (Active Learning)",
    actor: str = "admin",
    kho_rel: str = "kho_vector/cau_truc_tat_ca",
    kiem_tra_quyen: bool = True,
) -> dict[str, Any]:
    """Thêm trực tiếp câu hỏi & câu trả lời vào chỉ mục FAISS và siêu dữ liệu."""
    if kiem_tra_quyen:
        from backend.chatbot import tai_khoan
        if not tai_khoan.la_admin(actor):
            raise PermissionError("Chỉ quản trị viên đang hoạt động mới được cập nhật kho tri thức.")

    store_root = (ROOT / "kho_vector").resolve()
    kho_dir = (ROOT / kho_rel).resolve()
    if not kho_dir.is_relative_to(store_root) or kho_dir == store_root:
        raise ValueError("Đường dẫn kho vector không hợp lệ.")

    from backend.chatbot.knowledge_policy import active_build
    if active_build():
        raise ValueError("Staging knowledge build is immutable; rebuild in a new version")

    cau_hoi = cau_hoi.strip()
    cau_tra_loi = cau_tra_loi.strip()
    if not cau_hoi or not cau_tra_loi:
        raise ValueError("Câu hỏi và câu trả lời không được để trống.")

    index_path = kho_dir / "index.faiss"
    sieu_path = kho_dir / "sieu_du_lieu.jsonl"
    info_path = kho_dir / "thong_tin.json"

    if not index_path.exists() or not sieu_path.exists():
        raise FileNotFoundError(f"Không tìm thấy kho vector tại {kho_dir}")

    import faiss
    import numpy as np
    from backend.chatbot.mo_hinh_vector import sinh_vector
    from scripts.tach_tu import TachTu, doc_tu_dien, tien_xu_ly

    with _TU_HOC_LOCK:
        _backup_file(index_path)
        _backup_file(sieu_path)
        _backup_file(info_path)
        if DATASET_CSV.exists():
            _backup_file(DATASET_CSV)

        tach = TachTu(doc_tu_dien())
        hoi_tx = tien_xu_ly(cau_hoi, {"doi_kieu_dau": 0, "them_cach_sau_dau": 0})
        tl_tx = tien_xu_ly(cau_tra_loi, {"doi_kieu_dau": 0, "them_cach_sau_dau": 0})
        hoi_tach = tach.tach_cau_hoi(hoi_tx)
        tl_tach, _ = tach.tach_cau_tra_loi(tl_tx)

        noi_dung_kem_tieu_de = f"{nhom} · {cau_hoi}\n{cau_tra_loi}"
        noi_dung_kem_tieu_de_tach_tu = f"{tach.tach_cau_hoi(nhom)} · {hoi_tach} {tl_tach}"

        vector_moi = sinh_vector([noi_dung_kem_tieu_de_tach_tu])

        index = faiss.deserialize_index(np.frombuffer(index_path.read_bytes(), dtype=np.uint8))
        index.add(vector_moi)
        _ghi_atomic(index_path, faiss.serialize_index(index).tobytes())

        sieu_lines = [line for line in sieu_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        sieu_cu = [json.loads(line) for line in sieu_lines]
        max_id_goc = max((d.get("id_goc", 0) for d in sieu_cu), default=0) + 1
        new_chunk_id = f"cau_truc_{max_id_goc:04d}_01"

        new_doc = {
            "chunk_id": new_chunk_id,
            "cach_cat": "cau_truc",
            "id_goc": max_id_goc,
            "nhom": nhom,
            "nhom_folder": nhom_folder,
            "tap": "Train",
            "cau_hoi": cau_hoi,
            "ten_muc": "",
            "muc_truoc": "",
            "thu_tu_doan": 1,
            "tong_so_doan_cua_cau": 1,
            "nguon": nguon,
            "noi_dung": cau_tra_loi,
            "noi_dung_kem_tieu_de": noi_dung_kem_tieu_de,
            "noi_dung_kem_tieu_de_tach_tu": noi_dung_kem_tieu_de_tach_tu,
            "so_token": len(noi_dung_kem_tieu_de_tach_tu.split()),
            "so_ky_tu": len(noi_dung_kem_tieu_de),
            "vi_tri_ky_tu": [0, len(noi_dung_kem_tieu_de)],
            "so_ky_tu_chong_lan": 0,
            "chia_theo_cau": False,
            "canh_bao": [],
            "nguoi_tao": actor,
            "ngay_tao": _thoi_gian_hien_tai(),
        }

        sieu_lines.append(json.dumps(new_doc, ensure_ascii=False))
        _ghi_atomic(sieu_path, "\n".join(sieu_lines) + "\n")

        if info_path.exists():
            info = json.loads(info_path.read_text(encoding="utf-8"))
            info["so_doan"] = index.ntotal
            info["ngay_cap_nhat_cuoi"] = _thoi_gian_hien_tai()
            _ghi_atomic(info_path, json.dumps(info, ensure_ascii=False, indent=2))

        if DATASET_CSV.exists():
            csv_enc = "utf-8" if DATASET_CSV.stat().st_size > 0 else "utf-8-sig"
            with DATASET_CSV.open("a", encoding=csv_enc, newline="") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow([
                    max_id_goc,
                    _an_toan_csv(nhom),
                    "Train",
                    _an_toan_csv(cau_hoi),
                    _an_toan_csv(cau_tra_loi),
                    _an_toan_csv(nguon),
                ])

        if DATASET_JSONL.exists():
            with DATASET_JSONL.open("a", encoding="utf-8") as f:
                f.write(json.dumps({
                    "id": max_id_goc,
                    "group": nhom,
                    "group_folder": nhom_folder,
                    "split": "Train",
                    "question": cau_hoi,
                    "answer": cau_tra_loi,
                    "source": nguon,
                }, ensure_ascii=False) + "\n")

        _xoa_tat_ca_cache()
        _loai_bo_cau_hoi_da_hoc(cau_hoi)
    _ghi_nhat_ky_tu_hoc(actor, f"faiss:{new_chunk_id}", "them_cau_hoi_moi", cau_hoi[:120])

    return {
        "id_goc": max_id_goc,
        "chunk_id": new_chunk_id,
        "cau_hoi": cau_hoi,
        "tong_so_vector": index.ntotal,
        "thoi_gian": _thoi_gian_hien_tai(),
    }


def _xoa_tat_ca_cache() -> None:
    """Xóa tất cả các tầng cache để hệ thống nhận dữ liệu mới ngay lập tức."""
    _nap_overlay_index.cache_clear()
    try:
        from backend.chatbot import trich_xuat_thuc_the as mod_trich_xuat
        fn = getattr(mod_trich_xuat, "lay_bo_phan_loai_ml", None)
        if fn and hasattr(fn, "cache_clear"):
            fn.cache_clear()
    except Exception:
        pass

    try:
        from backend.chatbot import truy_hoi as mod_truy_hoi
        for fn_name in ("nap_kho", "nap_bm25", "truy_hoi"):
            fn = getattr(mod_truy_hoi, fn_name, None)
            if fn and hasattr(fn, "cache_clear"):
                fn.cache_clear()
    except Exception:
        pass

    try:
        from backend.chatbot import doi_chieu as mod_doi_chieu
        for fn_name in ("chi_muc_cau_hoi", "chi_muc_ten_mon"):
            fn = getattr(mod_doi_chieu, fn_name, None)
            if fn and hasattr(fn, "cache_clear"):
                fn.cache_clear()
    except Exception:
        pass

    try:
        from backend.chatbot import cong_thuc as mod_cong_thuc
        fn = getattr(mod_cong_thuc, "danh_muc", None)
        if fn and hasattr(fn, "cache_clear"):
            fn.cache_clear()
    except Exception:
        pass


# -----------------------------------------------------------------------------
# 4. KHO TRI THỨC BỔ SUNG ĐÃ DUYỆT (ACTIVE LEARNING OVERLAY CHO STAGING)
# -----------------------------------------------------------------------------

def doc_tri_thuc_bo_sung() -> list[dict[str, Any]]:
    """Đọc toàn bộ tri thức bổ sung đã được Admin duyệt từ đĩa."""
    if not OVERLAY_PATH.exists():
        return []
    docs: list[dict[str, Any]] = []
    for raw in OVERLAY_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict) and obj.get("overlay_id") and obj.get("cau_hoi") and obj.get("cau_tra_loi"):
                docs.append(obj)
        except Exception:
            continue
    return docs


def lay_tri_thuc_bo_sung_theo_id(overlay_id: str) -> dict[str, Any] | None:
    """Tra cứu một bản ghi tri thức bổ sung theo mã overlay_id trên đĩa."""
    if not overlay_id:
        return None
    for doc in doc_tri_thuc_bo_sung():
        if doc.get("overlay_id") == overlay_id:
            return doc
    return None


def _luu_overlay_vectors(docs: list[dict[str, Any]]) -> Any:
    """Tính và lưu ma trận vector L2-normalized cho toàn bộ tri thức bổ sung."""
    import numpy as np
    if not docs:
        if OVERLAY_VEC_PATH.exists():
            OVERLAY_VEC_PATH.unlink()
        return None
    from backend.chatbot.mo_hinh_vector import sinh_vector
    texts = [f"{d.get('nhom', '')} · {d['cau_hoi']}\n{d['cau_tra_loi']}" for d in docs]
    vecs = np.asarray(sinh_vector(texts), dtype=np.float32)
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    vecs = vecs / np.where(norms > 0, norms, 1.0)
    OVERLAY_VEC_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = OVERLAY_VEC_PATH.with_name(f"{OVERLAY_VEC_PATH.stem}.tmp.{threading.get_ident()}.npy")
    np.save(tmp, vecs)
    os.replace(tmp, OVERLAY_VEC_PATH)
    return vecs


@lru_cache(maxsize=1)
def _nap_overlay_index() -> tuple[tuple[dict[str, Any], ...], Any]:
    """Nạp cache tri thức bổ sung và ma trận embedding tương ứng."""
    docs = tuple(doc_tri_thuc_bo_sung())
    if not docs:
        return docs, None
    import numpy as np
    vecs = None
    if OVERLAY_VEC_PATH.exists():
        try:
            loaded = np.load(OVERLAY_VEC_PATH)
            if len(loaded) == len(docs):
                vecs = np.asarray(loaded, dtype=np.float32)
        except Exception:
            vecs = None
    if vecs is None:
        try:
            vecs = _luu_overlay_vectors(list(docs))
        except Exception:
            vecs = None
    return docs, vecs


def tim_tri_thuc_bo_sung(cau_hoi: str, nguong: float = 0.72) -> dict[str, Any] | None:
    """Tìm câu trả lời khớp trong Overlay tri thức bổ sung (trả None ngay nếu chưa có dữ liệu)."""
    if not OVERLAY_PATH.exists() or not cau_hoi or not cau_hoi.strip():
        return None
    docs, vecs = _nap_overlay_index()
    if not docs:
        return None

    q_norm = chuan_hoa(cau_hoi).strip()
    for doc in docs:
        if chuan_hoa(doc["cau_hoi"]).strip() == q_norm:
            return {**doc, "diem": 1.0}

    if vecs is not None:
        try:
            import numpy as np
            from backend.chatbot.mo_hinh_vector import sinh_vector
            q_vec = np.asarray(sinh_vector([cau_hoi]), dtype=np.float32)
            q_norm_val = np.linalg.norm(q_vec, axis=1, keepdims=True)
            q_vec = q_vec / np.where(q_norm_val > 0, q_norm_val, 1.0)
            sims = np.dot(vecs, q_vec[0])
            best_idx = int(np.argmax(sims))
            best_sim = float(sims[best_idx])
            if best_sim >= nguong:
                return {**docs[best_idx], "diem": round(best_sim, 4)}
        except Exception:
            pass

    # Fallback đối chiếu từ vựng nhẹ nếu không nạp được vector embedding
    q_tokens = set(q_norm.split())
    if q_tokens:
        best_doc, best_j = None, 0.0
        for doc in docs:
            d_tokens = set(chuan_hoa(doc["cau_hoi"]).strip().split())
            if not d_tokens:
                continue
            j = len(q_tokens & d_tokens) / len(q_tokens | d_tokens)
            if j > best_j:
                best_j, best_doc = j, doc
        if best_doc and best_j >= 0.80:
            return {**best_doc, "diem": round(best_j, 4)}
    return None


def them_tri_thuc_bo_sung(
    cau_hoi: str,
    cau_tra_loi: str,
    nhom: str = "Hướng dẫn nấu món ăn miền Tây",
    nhom_folder: str = "03_huong_dan_nau_mon_mien_tay",
    nguon: str = "Admin cập nhật (Active Learning)",
    actor: str = "admin",
    kiem_tra_quyen: bool = True,
) -> dict[str, Any]:
    """Lưu tri thức mới đã được Admin duyệt vào lớp Overlay an toàn và retrain bộ phân loại ML."""
    if kiem_tra_quyen:
        from backend.chatbot import tai_khoan
        if not tai_khoan.la_admin(actor):
            raise PermissionError("Chỉ quản trị viên đang hoạt động mới được cập nhật kho tri thức.")

    cau_hoi = (cau_hoi or "").strip()
    cau_tra_loi = (cau_tra_loi or "").strip()
    nguon = (nguon or "Admin cập nhật (Active Learning)").strip() or "Admin cập nhật (Active Learning)"
    if not cau_hoi or not cau_tra_loi:
        raise ValueError("Câu hỏi và câu trả lời không được để trống.")
    if _CAM_Y_TE_OVERLAY.search(chuan_hoa(f"{cau_hoi}\n{cau_tra_loi}")):
        raise ValueError("Nội dung có dấu hiệu khẳng định chữa bệnh hoặc kê đơn thuốc; không được phép lưu vào tri thức bổ sung.")

    with _TU_HOC_LOCK:
        OVERLAY_PATH.parent.mkdir(parents=True, exist_ok=True)
        if OVERLAY_PATH.exists():
            _backup_file(OVERLAY_PATH)
        docs = doc_tri_thuc_bo_sung()
        q_norm = chuan_hoa(cau_hoi).strip()
        existing_idx = next((i for i, d in enumerate(docs) if chuan_hoa(d["cau_hoi"]).strip() == q_norm), None)
        now_ts = _thoi_gian_hien_tai()
        if existing_idx is not None:
            record = {
                **docs[existing_idx],
                "nhom": nhom,
                "nhom_folder": nhom_folder,
                "cau_hoi": cau_hoi,
                "cau_tra_loi": cau_tra_loi,
                "nguon": nguon,
                "nguoi_tao": actor,
                "ngay_cap_nhat": now_ts,
            }
            docs[existing_idx] = record
        else:
            next_id = max((int(d.get("id_goc", 900000)) for d in docs), default=900000) + 1
            record = {
                "overlay_id": f"ov_{datetime.now().strftime('%Y%m%d%H%M%S')}_{len(docs)+1:04d}",
                "id_goc": next_id,
                "nhom": nhom,
                "nhom_folder": nhom_folder,
                "cau_hoi": cau_hoi,
                "cau_tra_loi": cau_tra_loi,
                "nguon": nguon,
                "nguoi_tao": actor,
                "ngay_tao": now_ts,
            }
            docs.append(record)

        _ghi_atomic(OVERLAY_PATH, "\n".join(json.dumps(d, ensure_ascii=False) for d in docs) + "\n")
        try:
            _luu_overlay_vectors(docs)
        except Exception as exc:
            LOGGER.warning("Không thể dựng vector overlay, giữ fallback từ vựng: %s", exc)
        _loai_bo_cau_hoi_da_hoc(cau_hoi)

    _xoa_tat_ca_cache()
    ml_stats: dict[str, Any] = {}
    try:
        from backend.chatbot.trich_xuat_thuc_the import huan_luyen_lai_bo_phan_loai
        ml_stats = huan_luyen_lai_bo_phan_loai()
    except Exception as exc:
        LOGGER.warning("Không thể retrain bộ phân loại ML: %s", exc)
    _ghi_nhat_ky_tu_hoc(actor, f"overlay:{record['overlay_id']}", "them_tri_thuc_bo_sung", cau_hoi[:120])

    return {
        "che_do": "active_learning_overlay",
        "overlay_id": record["overlay_id"],
        "id_goc": record["id_goc"],
        "cau_hoi": cau_hoi,
        "nhom": nhom,
        "tong_so_overlay": len(docs),
        "tong_so_vector": len(docs),
        "ml_stats": ml_stats,
        "thoi_gian": now_ts,
    }


def xoa_tri_thuc_bo_sung(overlay_id: str, actor: str = "admin", kiem_tra_quyen: bool = True) -> bool:
    """Gỡ bỏ một bản ghi khỏi lớp Overlay tri thức bổ sung."""
    if kiem_tra_quyen:
        from backend.chatbot import tai_khoan
        if not tai_khoan.la_admin(actor):
            raise PermissionError("Chỉ quản trị viên đang hoạt động mới được xóa tri thức bổ sung.")
    if not overlay_id or not OVERLAY_PATH.exists():
        return False
    with _TU_HOC_LOCK:
        docs = doc_tri_thuc_bo_sung()
        kept = [d for d in docs if d.get("overlay_id") != overlay_id]
        if len(kept) == len(docs):
            return False
        _backup_file(OVERLAY_PATH)
        _ghi_atomic(OVERLAY_PATH, "\n".join(json.dumps(d, ensure_ascii=False) for d in kept) + ("\n" if kept else ""))
        try:
            _luu_overlay_vectors(kept)
        except Exception:
            pass
    _xoa_tat_ca_cache()
    try:
        from backend.chatbot.trich_xuat_thuc_the import huan_luyen_lai_bo_phan_loai
        huan_luyen_lai_bo_phan_loai()
    except Exception:
        pass
    _ghi_nhat_ky_tu_hoc(actor, f"overlay:{overlay_id}", "xoa_tri_thuc_bo_sung")
    return True


def _loai_bo_cau_hoi_da_hoc(cau_hoi: str) -> None:
    """Xóa các câu hỏi tương tự khỏi file chờ học khi đã được admin giải đáp."""
    if not CHO_HOC_PATH.exists():
        return
    q_chuan = cau_hoi.strip().lower()
    con_lai = []
    for line in CHO_HOC_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if obj.get("cau_hoi", "").strip().lower() != q_chuan:
                con_lai.append(line)
        except Exception:
            con_lai.append(line)
    _ghi_atomic(CHO_HOC_PATH, "\n".join(con_lai) + ("\n" if con_lai else ""))
