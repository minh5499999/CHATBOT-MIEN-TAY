"""Nutrition overview of source records and editable nutrition entries."""
import html
from urllib.parse import urlsplit

import streamlit as st

from backend.chatbot import tai_khoan
from backend.chatbot.cau_hinh import doc_cau_hinh
from backend.chatbot.ngon_ngu import chuan_hoa
from frontend.du_lieu_dinh_duong_admin import dinh_dang_so, nap_du_lieu
from frontend.noi_dung_quan_tri import noi_dung_bien_tap


def hien_thi_dinh_duong(actor, docs):
    if not tai_khoan.la_admin(actor):
        st.error('Chỉ quản trị viên đang hoạt động được truy cập.')
        return
    try:
        nutrition, foods = nap_du_lieu(doc_cau_hinh()['kho_vector'])
    except (OSError, ValueError, KeyError) as error:
        st.error(f'Không đọc được bộ tham chiếu calo/dinh dưỡng: {error}')
        return
    sources = sorted({url for row in nutrition for url in row['sources']})
    with st.container(key="admin_nutrition_page"):
        counts = (("database", "Món có dữ liệu dinh dưỡng", len(nutrition)),
                  ("restaurant", "Món có calo ước tính", sum(row['values'][0] is not None for row in nutrition)),
                  ("eco", "Nguyên liệu có số liệu", len(foods)),
                  ("menu_book", "Nguồn tài liệu", len(sources)))
        st.html('<div class="admin-metrics">' + ''.join(
            f'<div class="admin-metric"><i class="material-symbols-rounded">{icon}</i>'
            f'<div><small>{label}</small><strong>{count}</strong></div></div>'
            for icon, label, count in counts
        ) + '</div>')
        dishes, ingredients, references, edit = st.tabs(
            ["Dữ liệu món ăn", "Dữ liệu nguyên liệu", "Nguồn tham khảo", "Thêm dữ liệu"]
        )
        with dishes, st.container(key="nutrition_listing", border=True):
            query_col, source_col, status_col, add = st.columns([3, 1.2, 1.2, 1], gap="small")
            query = query_col.text_input("Tìm dữ liệu dinh dưỡng", placeholder="Tìm món (ví dụ: cá kho, canh chua…)",
                                         label_visibility="collapsed")
            source = source_col.selectbox("Nguồn", ["Tất cả nguồn"] + sources, label_visibility="collapsed")
            status_col.selectbox("Trạng thái", ["Ước tính tham chiếu"], label_visibility="collapsed")
            if add.button("Thêm dữ liệu", icon=":material/add:", type="primary", width="stretch"):
                st.session_state.nutrition_edit_open = True
            matched = [d for d in nutrition if chuan_hoa(query) in chuan_hoa(d['question'])
                       and (source == "Tất cả nguồn" or source in d['sources'])]
            pages = max(1, (len(matched) + 4) // 5)
            key = "nutrition_list_page"
            st.session_state[key] = min(st.session_state.get(key, 1), pages)
            page = st.session_state[key]
            rows = []
            for i, row in enumerate(matched[(page-1)*5:page*5], (page-1)*5+1):
                title = html.escape(row.get("question", ""))
                row_sources = row['energy_sources'] or row['sources']
                ref = '<br>'.join(f'<a href="{html.escape(url,quote=True)}" title="{html.escape(url,quote=True)}" target="_blank" rel="noopener noreferrer">{j}. {html.escape(urlsplit(url).hostname or url)}</a>'
                                   for j, url in enumerate(row_sources[:2], 1)) or 'Chưa ghi nguồn'
                if len(row_sources) > 2:
                    ref += f'<br>+{len(row_sources)-2} nguồn — xem chi tiết bên dưới'
                rows.append(f'<tr><td>{i}</td><td class="nutrition-dish">{title}</td>'
                            + ''.join(f'<td>{dinh_dang_so(value)}</td>' for value in row['values'])
                            + f'<td><span class="nutrition-source">{ref}</span></td><td>{html.escape(row["updated"])}</td></tr>')
            st.html('<div class="nutrition-table-scroll"><table class="nutrition-table">'
                    '<colgroup><col style="width:3%"><col style="width:20%">'
                    + '<col style="width:8%">'*6
                    + '<col style="width:19%"><col style="width:10%"></colgroup><thead>'
                    '<tr><th rowspan="2">#</th><th rowspan="2">Món ăn / tài liệu</th>'
                    '<th colspan="6">Giá trị dinh dưỡng (trong 1 khẩu phần)</th>'
                    '<th rowspan="2">Nguồn calo</th><th rowspan="2">Cập nhật<br>bộ dữ liệu</th></tr>'
                    '<tr><th>Năng lượng<span class="nutrition-unit">kcal</span></th>'
                    '<th>Chất đạm<span class="nutrition-unit">g</span></th><th>Chất béo<span class="nutrition-unit">g</span></th>'
                    '<th>Carb khả dụng<span class="nutrition-unit">g</span></th><th>Chất xơ<span class="nutrition-unit">g</span></th>'
                    '<th>Natri<span class="nutrition-unit">mg</span></th></tr>'
                    '</thead><tbody>' + ''.join(rows) + '</tbody></table></div>')
            st.caption('Số liệu ước tính theo khẩu phần tham chiếu, dùng cùng bộ dữ liệu với màn hình công thức. '
                       'Có quy đổi và nguyên liệu đại diện; chưa phải số đo món chín đã thẩm định. Dấu — là chỉ tiêu chưa có, không phải 0.')
            summary, previous, current, following = st.columns([6, .5, .5, .5])
            summary.caption(f"Hiển thị {len(rows)} / {len(matched)} mục")
            if previous.button("‹", key="nutrition_previous", disabled=page == 1):
                st.session_state[key] = page - 1
                st.rerun()
            current.button(str(page), key="nutrition_current", disabled=True, type="primary")
            if following.button("›", key="nutrition_next", disabled=page == pages):
                st.session_state[key] = page + 1
                st.rerun()
            titles = {str(d["id"]): d for d in matched}
            selected = st.selectbox("Xem số liệu và nguồn của món", [""] + list(titles),
                                    format_func=lambda i: titles[i]["question"] if i else "Chọn món ăn")
            if selected:
                row = titles[selected]
                st.caption(f"Khẩu phần tham chiếu: {row['servings']:g}. {row['portion_basis']}")
                st.write(row['note'])
                st.dataframe([{'Nguyên liệu': item['ingredient'], 'Lượng tính calo': f"{item['mass']:g} {item['unit']}",
                               'Calo cả công thức (kcal)': item['energy_kcal'],
                               'Calo/khẩu phần (kcal)': item['per_serving_kcal'], 'Cơ sở': item['note']}
                              for item in row['breakdown']], hide_index=True, width='stretch')
                with st.expander('Nguồn calo và dưỡng chất', expanded=True):
                    for url in row['sources']:
                        st.link_button(url, url)
                    for note in row['assumptions']:
                        st.caption(note)
            if st.session_state.get("nutrition_edit_open"):
                st.info("Mở tab Thêm dữ liệu để nhập thông tin và nguồn tham khảo.")
        with ingredients:
            st.caption('Giá trị trên 100 g hoặc 100 ml, theo cột Đơn vị nguồn. Có nguồn thực phẩm đại diện; xem ghi chú từng nguyên liệu.')
            st.dataframe(foods, hide_index=True, width="stretch",
                         column_config={'Nguồn calo': st.column_config.LinkColumn('Nguồn calo')})
        with references:
            st.caption('Các nguồn tính calo và dưỡng chất được liên kết với những công thức đang hiển thị.')
            for source in sources:
                st.link_button(source, source)
            with st.expander('Tài liệu dinh dưỡng khác trong kho'):
                for source in sorted({str(d['source']) for d in docs if d.get('source') and d.get('group_folder') in ('08_dinh_duong', '09_goi_y_mon_theo_dinh_duong')}):
                    st.write(source)
        with edit:
            noi_dung_bien_tap(actor, "Quản lý dinh dưỡng",
                             ("Kcal", "Đạm (g)", "Béo (g)", "Carbohydrate (g)", "Natri (mg)", "Nguồn tham khảo"))
