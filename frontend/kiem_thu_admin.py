"""Feedback and active-learning dashboard; expensive tools run on demand."""
from html import escape
import streamlit as st
try:
    from backend.chatbot.cau_hoi_cho_hoc import lay_danh_sach_cau_hoi_chua_biet
except ImportError:
    from backend.chatbot.tu_hoc import lay_danh_sach_cau_hoi_chua_biet

LABELS = [":material/layers: Khai phá & Gom cụm câu hỏi", ":material/add: Thêm câu hỏi & Công thức mới",
          ":material/settings: Thử nghiệm Tách từ & Trích xuất NLP"]


def _teach(cluster):
    st.session_state.form_cau_hoi = cluster['cau_hoi_dai_dien']
    st.session_state.feedback_tabs = LABELS[1]


@st.dialog('Chi tiết cụm câu hỏi', width='small')
def _view(cluster):
    st.subheader(cluster['chu_de'])
    st.caption(f"{cluster['so_cau_hoi']} câu hỏi trong cụm")
    for question in cluster['danh_sach_cau_hoi']:
        st.write('• '+question)
    st.button('Biên tập câu trả lời', icon=':material/edit:', on_click=_teach, args=(cluster,), type='primary')


def hien_thi_kiem_thu(actor, docs):
    from backend.chatbot import tai_khoan
    if not tai_khoan.la_admin(actor):
        st.stop()
    # The outer container is a stable CSS hook shared with the other admin pages.
    with st.container(key='admin_feedback_page'):
        _noi_dung(actor, docs)


def _noi_dung(actor, docs):
    pending = lay_danh_sach_cau_hoi_chua_biet()
    st.markdown('<div class="feedback-banner"><span class="feedback-banner-icon">'
                '<svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round">'
                '<path d="m12 2 10 5-10 5L2 7zM2 12l10 5 10-5M2 17l10 5 10-5"/></svg></span>'
                '<div><strong>Quản trị Tự học (Active Learning) &amp; Tối ưu NLP</strong>'
                '<p>Mở rộng tri thức và tối ưu khả năng hiểu ngôn ngữ tiếng Việt, không cần gọi API LLM.</p></div></div>', unsafe_allow_html=True)
    tab_active, tab_them, tab_nlp = st.tabs(LABELS, key='feedback_tabs', on_change='rerun')
    stats = [('chat_bubble', 'Tổng câu hỏi', str(len(docs))), ('check', 'Tỷ lệ trả lời đúng', '—'),
             ('help', 'Câu hỏi chưa hiểu', str(len(pending))), ('star', 'Đánh giá tích cực', '—')]
    selected_tab = next(tab for tab in (tab_active, tab_them, tab_nlp) if tab.open)
    with selected_tab:
        st.markdown('<div class="admin-metrics feedback-metrics">'+''.join(
            f'<div class="admin-metric"><i class="material-symbols-rounded">{icon}</i>'
            f'<div><small>{label}</small><strong>{value}</strong></div></div>' for icon,label,value in stats)+'</div>', unsafe_allow_html=True)
    if tab_active.open:
        with tab_active:
            st.markdown('#### 1. Phát hiện khoảng trống tri thức từ lịch sử hỏi đáp')
            st.info('Hệ thống ghi nhận câu hỏi bot chưa trả lời được hoặc có độ tin cậy thấp. '
                    'Bấm quét để dùng vector embedding và DBSCAN gom các câu hỏi theo chủ đề.', icon=':material/info:')
            if st.button('Quét & Gom cụm câu hỏi', icon=':material/search:', type='primary', key='btn_gom_cum'):
                try:
                    with st.spinner('Đang phân tích và gom cụm câu hỏi…'):
                        from backend.chatbot.tu_hoc import gom_cum_cau_hoi
                        st.session_state.cum_da_gom = gom_cum_cau_hoi(eps=.35, min_samples=1)
                except Exception:
                    st.error('Chưa gom cụm được. Kiểm tra mô hình embedding cục bộ và thử lại.')
            st.markdown('#### :material/layers: Kết quả gom cụm chủ đề')
            clusters = st.session_state.get('cum_da_gom')
            if clusters:
                widths = [.4, 1.5, .7, 3, 1.6]
                with st.container(key='feedback_cluster_table'):
                    with st.container(key='feedback_cluster_header'):
                        for col,label in zip(st.columns(widths,gap=None),['STT','Chủ đề (cụm câu hỏi)','Số câu hỏi','Ví dụ câu hỏi','Thao tác']):
                            col.markdown(f'**{label}**')
                    for index,cluster in enumerate(clusters,1):
                        with st.container(key=f'feedback_cluster_row_{index}'):
                            cols=st.columns(widths,gap=None,vertical_alignment='center')
                            for column,value in zip(cols[:4],[index,cluster['chu_de'],cluster['so_cau_hoi'], '; '.join(cluster['danh_sach_cau_hoi'][:2])]):
                                column.markdown(escape(str(value)))
                            view,edit=cols[4].columns([1,1.3],gap='small')
                            if view.button('Xem',icon=':material/visibility:',key=f'feedback_view_{index}'):
                                _view(cluster)
                            edit.button('Chỉnh sửa',icon=':material/edit:',key=f'feedback_edit_{index}',on_click=_teach,args=(cluster,))
            elif clusters is not None:
                st.caption('Không có cụm câu hỏi phù hợp trong lần quét này.')
            elif pending:
                st.caption(f'Có {len(pending)} câu hỏi cần xem lại. Bấm “Quét & Gom cụm câu hỏi” để tạo kết quả.')
                with st.expander('Xem câu hỏi đang chờ'):
                    for row in pending:
                        st.write('• '+row.get('cau_hoi',''))
            else:
                st.caption('Chưa có câu hỏi cần gom cụm.')

    if tab_them.open:
        with tab_them:
            st.markdown("#### 2. Thêm câu hỏi & công thức mới (Active Learning + Tự động huấn luyện lại ML)")
            st.caption("Bản mới tự động được bổ sung vào kho tri thức và huấn luyện lại bộ phân loại ý định (TF-IDF + LogisticRegression) trong < 2 giây.")
            from backend.chatbot.knowledge_policy import active_build
            is_staging = bool(active_build())
            if is_staging:
                st.info("Đang chạy bản Staging bất biến: câu hỏi mới Admin duyệt sẽ được lưu vào **Kho Tri thức Bổ sung (Active Learning Overlay)** + tự động huấn luyện lại bộ phân loại Ý định ML ngay tức thì, giữ nguyên checksum kho gốc.", icon=":material/auto_awesome:")

            default_q = st.session_state.get("form_cau_hoi", "")
            q_preview = st.text_input("Câu hỏi cần soạn nháp (tùy chọn gọi Ollama gợi ý)", value=default_q, key="ollama_draft_query", placeholder="Nhập câu hỏi rồi bấm Gợi ý bản nháp nếu Ollama đang bật")
            if st.button("✨ Gợi ý bản nháp bằng Ollama (cần Admin duyệt)", key="btn_ollama_draft") and q_preview.strip():
                from frontend.ollama_local import suggest_draft
                draft = suggest_draft(q_preview.strip())
                if draft.get("status") == "ok":
                    st.session_state["form_cau_hoi"] = q_preview.strip()
                    st.session_state["form_cau_tra_loi_nhap"] = draft["text"]
                    st.success("Đã tạo bản nháp từ Ollama. Admin vui lòng kiểm tra và chỉnh sửa kỹ trước khi lưu.")
                else:
                    st.warning("Ollama cục bộ chưa sẵn sàng hoặc đang tắt. Bạn có thể tự nhập câu trả lời bên dưới.")

            with st.form("form_them_tri_thuc"):
                q_in = st.text_input("Câu hỏi của người dùng", value=st.session_state.get("form_cau_hoi", default_q), placeholder="Ví dụ: Cách làm lạp xưởng tươi Mai Quế Lộ miền Tây")
                nhom_in = st.selectbox("Nhóm tri thức", [
                    "Hướng dẫn nấu món ăn miền Tây",
                    "Món ăn miền Tây",
                    "Giải thích nguyên liệu, gia vị",
                    "Thay thế nguyên liệu",
                    "Dinh dưỡng, lượng calo, chất đạm, chất béo",
                    "Bảo quản và chế biến thực phẩm",
                    "Gợi ý khi ốm, mệt mỏi, phục hồi",
                ])
                a_in = st.text_area("Câu trả lời / Công thức chuẩn", value=st.session_state.get("form_cau_tra_loi_nhap", ""), height=180, placeholder="Nhập nguyên liệu, các bước thực hiện hoặc lưu ý...")
                nguon_in = st.text_input("Nguồn tham khảo", value="Admin cập nhật trực tiếp")
                btn_label = "🚀 Lưu vào Tri thức bổ sung & Huấn luyện lại ML" if is_staging else "🚀 Lưu & Cập nhật FAISS tức thì"
                submitted = st.form_submit_button(btn_label, type="primary")

                if submitted:
                    if not q_in.strip() or not a_in.strip():
                        st.error("Vui lòng nhập đầy đủ câu hỏi và nội dung câu trả lời.")
                    else:
                        nhom_folder_map = {
                            "Hướng dẫn nấu món ăn miền Tây": "03_huong_dan_nau_mon_mien_tay",
                            "Món ăn miền Tây": "04_mon_an_mien_tay",
                            "Giải thích nguyên liệu, gia vị": "05_giai_thich_nguyen_lieu",
                            "Thay thế nguyên liệu": "06_thay_the_nguyen_lieu",
                            "Dinh dưỡng, lượng calo, chất đạm, chất béo": "08_dinh_duong",
                            "Bảo quản và chế biến thực phẩm": "09_bao_quan_an_toan_thuc_pham",
                            "Gợi ý khi ốm, mệt mỏi, phục hồi": "12_goi_y_khi_om_met",
                        }
                        folder = nhom_folder_map.get(nhom_in, "03_huong_dan_nau_mon_mien_tay")
                        try:
                            from backend.chatbot.tu_hoc import them_cau_hoi_moi, them_tri_thuc_bo_sung
                            saver = them_tri_thuc_bo_sung if is_staging else them_cau_hoi_moi
                            res = saver(
                                cau_hoi=q_in,
                                cau_tra_loi=a_in,
                                nhom=nhom_in,
                                nhom_folder=folder,
                                nguon=nguon_in,
                                actor=actor,
                            )
                            ml_info = res.get("ml_stats") or {}
                            ml_note = (
                                f" Bộ phân loại ML đã huấn luyện lại ({ml_info.get('so_mau_tong', '?')} mẫu trong {ml_info.get('thoi_gian_giay', '?')}s)."
                                if ml_info else ""
                            )
                            st.success(f"🎉 Đã lưu thành công! Tổng tri thức bổ sung/vector: {res['tong_so_vector']}.{ml_note} Người dùng có thể hỏi câu này ngay lập tức.")
                            st.session_state.pop("form_cau_hoi", None)
                            st.session_state.pop("form_cau_tra_loi_nhap", None)
                        except Exception as exc:
                            import logging
                            logging.getLogger(__name__).exception("Lỗi khi thêm tri thức mới: %s", exc)
                            st.error("Không thể lưu vào kho tri thức (dữ liệu không hợp lệ hoặc vi phạm giới hạn an toàn).")

            st.divider()
            col_ml, col_ov = st.columns([1, 2])
            with col_ml:
                if st.button("🔄 Huấn luyện lại bộ phân loại Ý định ML ngay", key="btn_retrain_ml"):
                    from backend.chatbot import tai_khoan
                    from backend.chatbot.trich_xuat_thuc_the import huan_luyen_lai_bo_phan_loai
                    stats_ml = huan_luyen_lai_bo_phan_loai()
                    try:
                        tai_khoan.ghi_nhat_ky_quan_tri(
                            actor,
                            "ml_intent_classifier",
                            "retrain_ml",
                            f"samples={stats_ml.get('so_mau_tong', 0)}",
                        )
                    except Exception:
                        pass
                    st.success(f"Đã retrain ML: {stats_ml['so_mau_tong']} mẫu ({stats_ml['so_mau_bo_sung']} bổ sung), {stats_ml['so_nhom']} nhóm trong {stats_ml['thoi_gian_giay']}s.")
            with col_ov:
                from backend.chatbot.tu_hoc import doc_tri_thuc_bo_sung, xoa_tri_thuc_bo_sung
                ov_docs = doc_tri_thuc_bo_sung()
                st.caption(f"Tri thức bổ sung đã duyệt: **{len(ov_docs)}** mục")
            if ov_docs:
                with st.expander(f"Xem & quản lý {len(ov_docs)} tri thức bổ sung đã duyệt"):
                    for idx_ov, ov in enumerate(reversed(ov_docs)):
                        st.markdown(f"**{ov.get('cau_hoi')}** (`{ov.get('nhom')}` — _{ov.get('ngay_tao')}_)")
                        st.caption(ov.get("cau_tra_loi", "")[:220] + ("..." if len(ov.get("cau_tra_loi", "")) > 220 else ""))
                        if st.button("Xóa mục này", key=f"del_ov_{ov.get('overlay_id')}_{idx_ov}"):
                            if xoa_tri_thuc_bo_sung(ov["overlay_id"], actor=actor):
                                st.rerun()

    if tab_nlp.open:
        with tab_nlp:
            st.markdown("#### 3. Thử nghiệm Tách từ (BiMM), Keyword (TextRank) & Intent (ML)")
            st.caption("Xem cách hệ thống NLP cổ điển phân rã và hiểu câu hỏi người dùng.")

            q_test = st.text_input("Nhập câu hỏi để thử nghiệm", value="Tôi muốn nấu canh chua cá lóc không dùng me, cần nhiều đạm")
            if st.button("Phân tích câu hỏi", type="primary") and q_test.strip():
                from backend.chatbot.trich_xuat_thuc_the import phan_tich_chuyen_sau, lay_bo_tach_tu
                analysis = phan_tich_chuyen_sau(q_test)
                col1, col2 = st.columns(2)
                with col1:
                    st.markdown("**1. Tách từ hai chiều (BiMM Tokenizer):**")
                    tach = lay_bo_tach_tu()
                    tokens_str = tach.tach_cau_hoi(analysis['cau_chuan'])
                    st.code(tokens_str, language="text")

                    st.markdown("**2. Từ khóa Đồ thị (TextRank / PageRank):**")
                    for kw, score in analysis['tu_khoa_textrank']:
                        st.write(f"- `{kw}`: điểm PageRank `{score}`")

                    st.markdown("**3. Phân loại Ý định (Classical ML - TF-IDF + LogisticRegression):**")
                    ml_res = analysis['phan_loai_ml']
                    st.write(f"- Dự đoán: **{ml_res['nhom']}** (Độ tin cậy: `{ml_res['diem']*100:.1f}%`)")
                    for grp, p in ml_res.get('top_nhom', []):
                        st.write(f"  * {grp}: {p*100:.1f}%")

                with col2:
                    st.markdown("**4. Cụm cú pháp thực thể (POS Grammar Chunker):**")
                    chunks = analysis['cum_cu_phap']
                    st.write("- **Cụm món ăn:**", chunks.get('cum_mon_an') or "Không có")
                    st.write("- **Ràng buộc dinh dưỡng:**", chunks.get('rang_buoc_dinh_duong') or "Không có")
                    st.write("- **Dị ứng / Kiêng khem:**", chunks.get('di_ung_kieng') or "Không có")

                    st.markdown("**5. Tách phạm vi phủ định (Negation Scope):**")
                    st.write("- ✅ **Positive (cần tìm):**", analysis['positive_keywords'] or "Không có")
                    st.write("- ❌ **Negative (loại trừ):**", analysis['negative_keywords'] or "Không có")

                    from backend.chatbot.tach_cau_tu_nhien import lay_bo_hieu_tu_nhien, tach_ve_cau
                    tach_info = tach_ve_cau(q_test)
                    nlu_pred = lay_bo_hieu_tu_nhien().du_doan_intent(tach_info["cau_hoi_chinh"] or q_test)
                    st.markdown("**6. Tách câu tự nhiên & Bối cảnh (Natural Parser + NLU):**")
                    st.write("- **Lời chào mở đầu:**", tach_info.get("chao_hoi") or "Không có")
                    st.write("- **Bối cảnh phát hiện:**", ", ".join(tach_info.get("boi_canh") or []) or "Không có")
                    st.write("- **Câu hỏi lõi sau tách:**", f"`{tach_info.get('cau_hoi_chinh')}`")
                    st.write("- **Vế câu tách được:**", tach_info.get("ve_cau") or [])
                    st.write(f"- **Ý định NLU tự nhiên:** `{nlu_pred['intent']}` ({nlu_pred['diem']*100:.1f}%)")
