# Bếp Của Ngoại

Trợ lý hỏi đáp công thức nấu ăn và dinh dưỡng món miền Tây trên nền tảng LangChain + FAISS (hoặc Neo4j dự phòng), kết hợp bộ tách câu tự nhiên tiếng Việt, lớp Active Learning Overlay và hỗ trợ AI cục bộ qua Ollama.

---

### 1. Chạy nhanh trên máy mới (SQLite độc lập hoặc MySQL)

Giải nén dự án, mở PowerShell tại thư mục gốc (chứa `app.py`, `chay_web.bat`) và cài Python 3.12 + Ollama (tùy chọn):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:CHATBOT_MODEL_DIR = .\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; print(snapshot_download('bkai-foundation-models/vietnamese-bi-encoder', revision='84f9d9ada0d1a3c37557398b9ae9fcedcdf40be0', ignore_patterns=['*.bin','*.onnx','*.h5','*.msgpack','*.gguf']))"
```

- **Chế độ SQLite cục bộ (chạy độc lập không cần MySQL/Neo4j):**
  Sao chép `.env.example` thành `.env`, đặt `TAI_KHOAN_BACKEND=sqlite` và điền `CHATBOT_MODEL_DIR` vừa tải, rồi chạy bản staging mới nhất:
  ```powershell
  $env:CHATBOT_STAGING_BUILD = "staging\release_candidate_20261123_excel_calo"
  $env:TAI_KHOAN_BACKEND = "sqlite"
  $env:HF_HUB_OFFLINE = "1"
  $env:TRANSFORMERS_OFFLINE = "1"
  .\.venv\Scripts\python.exe -m streamlit run app.py
  ```
- **Chế độ MySQL (khi dùng `chay_web.bat` / `scripts/chay_web_mysql.py`):**
  1. Cài MySQL Server, chạy `.\.venv\Scripts\python.exe scripts/chuan_bi_mysql.py` (hoặc tạo user riêng) rồi chạy `sql/bep_mien_tay.sql` / `du_lieu_nguoi_dung/khoi_tao_mysql_rieng.sql` trong MySQL Workbench.
  2. Điền thông tin kết nối vào `.env` theo `.env.example` (`TAI_KHOAN_BACKEND=mysql`, `MYSQL_*`), sau đó chạy `.\chay_web.bat` (lưu ý `chay_web.bat` yêu cầu MySQL cục bộ đang chạy) và mở `http://localhost:8501`.
  3. Tạo tài khoản đầu tiên trong giao diện (mặc định vai trò `user`); cấp quyền `admin` cho tài khoản đầu tiên bằng CLI `khoi_tao_admin_cuc_bo` nếu cơ sở dữ liệu chưa có quản trị viên.

*(Lưu ý: Repository đã tối ưu dung lượng bằng `.gitignore` để giữ bản nén `< 20 MB` — loại trừ các báo cáo nặng trong `reports/`, bản ghi kiểm toán `audit/`, các kho vector thử nghiệm phụ và dữ liệu build thô không cần thiết cho runtime; mã nguồn chạy app và bản staging `release_candidate_20261123_excel_calo` vẫn đầy đủ nguyên vẹn.)*

---

### 2. AI Cục bộ bằng Ollama (`qwen2.5:3b` / `bep-cua-ngoai:1.5b`)

Ứng dụng kết nối duy nhất tới Ollama loopback `http://127.0.0.1:11434` (không gọi API đám mây hay dùng proxy). Cấu hình mặc định tại `cau_hinh/ollama.json` sử dụng **`qwen2.5:3b`** (`"cpu_only": true` cho laptop GPU VRAM thấp như MX130) để đảm bảo tiếng Việt tự nhiên, không bịa công thức và không lặp từ; vẫn có thể tạo thêm bản tùy biến `bep-cua-ngoai:1.5b` từ `cau_hinh/Modelfile.bep_cua_ngoai` nếu cần nhẹ RAM tối đa:

```powershell
ollama pull qwen2.5:3b
# Hoặc tùy chọn bản nhẹ 1.5B:
ollama pull qwen2.5:1.5b
ollama create bep-cua-ngoai:1.5b -f cau_hinh/Modelfile.bep_cua_ngoai
```

Bốn chức năng trong `frontend/ollama_local.py`:
1. **`summarize`**: RAG trích xuất — LLM chỉ trả mảng JSON `passage_ids` số nguyên từ tối đa 3 đoạn nguồn đã kiểm định; không tự sinh định lượng hay URL.
2. **`rewrite_query`**: Viết lại câu hỏi đời thường (đã qua bộ tách câu `tach_ve_cau`) thành 1 truy vấn JSON ngắn để tìm lại trong kho.
3. **`ask_reference`**: Gợi ý tham khảo ngoài kho (chỉ kích hoạt khi không vướng nhánh y tế/dị ứng/an toàn, chặn cả câu có dấu và không dấu qua `_MEDICAL_BLOCK`, luôn gắn cảnh báo *"chưa có trong kho kiểm định"*).
4. **`suggest_draft`**: Soạn bản nháp công thức cho Admin kiểm duyệt thủ công trước khi lưu.

---

### 3. NLU Tách câu tự nhiên, Active Learning Overlay & Bộ dữ liệu Fine-tune

- **Bộ tách câu tự nhiên & NLU cục bộ (`tach_cau_tu_nhien.py`):** Tách lời chào, nhận diện bối cảnh đời thường (thời tiết, bữa ăn, nhanh gọn, đưa cơm), tách vế câu và phân loại 9 ý định bằng `TF-IDF + LogisticRegression` trên tập `data/nlu/cau_tu_nhien_train.jsonl` (180 mẫu tự nhiên + 887 mẫu huấn luyện tổng). Kết quả đánh giá chéo 5-fold lưu tại `data/nlu/nlu_eval_report.json` (`cv_accuracy = 0.90`, `cv_macro_f1 = 0.901`).
- **Active Learning Overlay (`tu_hoc.py` + `knowledge_policy.py`):** Cho phép Admin duyệt tri thức mới vào `du_lieu_nguoi_dung/tri_thuc_bo_sung.jsonl` (+ vector `.npy`) và retrain lại bộ phân loại ML ngay mà không làm thay đổi checksum kho staging gốc (`manifest.json`), vẫn giữ nguyên niêm phong HMAC `policy_seal` và các khóa chặn dị ứng/y tế.
- **Xuất bộ dữ liệu Fine-tune & Notebook Colab (`scripts/xuat_dataset_finetune.py`, `notebooks/finetune_qwen25_bep_cua_ngoai_colab.ipynb`):** Chỉ trích xuất các dòng `split == "Train"` và `allowed_for_answer == True` từ `staging/release_candidate_20261123_excel_calo/ledger.jsonl` (đã xác thực SHA-256 theo `manifest.json`) ra `data/finetune/` để chạy QLoRA 4-bit trên Google Colab GPU T4.

---

### 4. Kho tri thức FAISS / Neo4j & Bản Staging hiện hành

- **Mặc định truy hồi:** `cau_hinh/chatbot.json` đặt `"kho_tim_kiem": "faiss"` (và bản staging cũng sử dụng FAISS + BM25 RRF để chạy độc lập không cần Neo4j). Nếu muốn dùng đồ thị Neo4j (`(:Doan)-[:THUOC_VE]->(:CauHoi)-[:THUOC_NHOM]->(:Nhom)`), nạp dữ liệu qua `scripts/nap_neo4j.py` và cấu hình `NEO4J_PASSWORD` trong `.env`.
- **Bản staging hiện hành:** `staging/release_candidate_20261123_excel_calo` tích hợp dữ liệu calo 250 công thức (`data/calo/cong_thuc.json`) và dữ liệu dinh dưỡng 4 chỉ số (`data/dinh_duong/cong_thuc_250.json`), kiểm định toàn vẹn bằng SHA-256 (`manifest.json`) và niêm phong kết quả lịch sử bằng HMAC (`policy_seal`).

---

### 5. Kiến trúc tệp chính & Bảo mật

| Tệp / Thư mục | Vai trò |
|---|---|
| `app.py` | Điểm vào gốc điều hướng nạp giao diện `frontend/app.py`, giữ cấu hình backend staging |
| `scripts/chay_web_mysql.py` | Launcher chạy web với MySQL (dùng bởi `chay_web.bat`) |
| `frontend/` | Giao diện Streamlit (`app.py`, `giao_dien_dang_nhap.py`, `hoi_thoai.py`, `ollama_local.py`, `tuy_chon_ho_so.py`, `bang_quan_tri.py`, các trang quản trị) |
| `staging/release_candidate_20261123_excel_calo/` | Kho vector FAISS/BM25, `ledger.jsonl`, `manifest.json` và backend runtime đã ghim checksum |
| `backend/chatbot/` | Bản đồng bộ lõi xử lý (SQLite/MySQL auth PBKDF2 600k vòng, NLU, lọc dị ứng/sức khỏe, tự học Overlay) |
| `sql/bep_mien_tay.sql` | Schema DDL chuẩn cho MySQL (`nguoi_dung`, `phien`, `cuoc_tro_chuyen`, `tin_nhan`, `nhat_ky_quan_tri`, `gioi_han_dang_nhap`, `tuy_chon_ho_so`, `noi_dung_quan_tri`) |
| `.env.example`, `.gitignore` | Mẫu biến môi trường an toàn; loại trừ `.env*`, `du_lieu_nguoi_dung/`, `*.sqlite3`, `staging/*/runtime/`, `backups/` khỏi Git |

---

### 6. Kiểm thử

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -p "test_training_upgrades.py" -v
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -p "test_ollama_local.py" -v
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -p "test_database_tai_khoan.py" -v
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -p "test_security_and_intelligence.py" -v
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -p "test_suc_khoe.py" -v
```
