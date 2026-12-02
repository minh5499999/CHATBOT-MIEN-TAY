"""Resolve request types using authorized recipes and deterministic calculations."""
import copy
import re


def _source_minutes(row):
    from backend.chatbot.recipe_views_v5 import document
    from backend.chatbot.recipe_time import summary_durations
    phases={}
    for phase,_,match in summary_durations(row['answer_text'],document(row)['sections']):
        minutes=int(match['b'] or match['a'])*(60 if match['unit'].lower()=='giờ' else 1)
        if match['minutes']:
            minutes+=int(match['minutes'])
        phases.setdefault(phase,[]).append(minutes)
    if phases.get('total'):
        return max(phases['total'])
    if phases.get('prep') and phases.get('cook'):
        return sum(max(phases[key]) for key in ('prep','cook','marinate') if phases.get(key))
    return None


def _combined_menu(query,state,recipes,ledger,response):
    """Filter measured reference values; distinguish matches from alternatives."""
    from backend.chatbot.ngon_ngu import chuan_hoa
    from backend.chatbot.recipe_views_v5 import _check_recipe,reference,step_spans,recipe_option_label
    from frontend.du_lieu_dieu_chinh import DATA,BASE,_load,original_scenario
    data,_=_load(DATA.stat().st_mtime_ns,BASE.stat().st_mtime_ns)
    # These are transparent search defaults, not certified nutrition labels.
    protein_min,oil_max,fat_max=15.0,5.0,10.0
    q=chuan_hoa(query)
    found=re.search(r'(?:trong|toi da|khong qua)\s+(\d+)\s*phut',q)
    minutes_max=int(found[1]) if found else None
    found=re.search(r'goi y\s+(\d+)\s+mon',q)
    count=max(1,min(10,int(found[1]))) if found else 3
    dietary=copy.deepcopy(state)
    conditions=dietary.setdefault('dieu_kien',{})
    conditions['nhu_cau']=[v for v in conditions.get('nhu_cau',[]) if chuan_hoa(v) not in ('giau dam','it dau','it beo','it dau mo','giau protein')]
    grouped={}
    for item in data['ingredients']:
        grouped.setdefault(item['recipe_id'],[]).append(item)
    matches,near=[],[]
    for recipe in recipes:
        row=ledger[recipe.id_goc]
        if 'mien tay' in q and not row['group_folder'].endswith('mon_mien_tay'):
            continue
        if _check_recipe(row,dietary)[0]:
            continue
        scenario=original_scenario(recipe)
        if not scenario:
            continue
        ref=scenario['reference']
        values=ref['per_serving']
        protein,fat=values.get('protein_g'),values.get('fat_g')
        items=grouped.get(recipe.id_goc,[])
        oil=sum(item['mass_before_refuse']*item['edible_fraction'] for item in items
                if item['food_key'] in ('oil','sesameoil','porkfat','scallionoil'))/ref['servings']
        if protein is None or fat is None or protein<protein_min or fat>fat_max or oil>oil_max:
            continue
        minutes=_source_minutes(row)
        item=dict(row=row,protein=protein,fat=fat,oil=oil,minutes=minutes,steps=len(step_spans(row)))
        (matches if minutes_max is None or minutes is not None and minutes<=minutes_max else near).append(item)
    order=lambda item:(item['minutes'] is None,item['minutes'] or float('inf'),item['steps'],-item['protein'])
    matches.sort(key=order);near.sort(key=order)
    selected=matches[:count]
    lines=[f'Bộ lọc tham khảo: từ {protein_min:g} g đạm, tối đa {oil_max:g} g dầu/mỡ thêm và {fat_max:g} g chất béo mỗi khẩu phần. Đây là quy ước tìm món, không phải nhãn dinh dưỡng đã chứng nhận.']
    if selected:
        lines.insert(0,f'Mình tìm được **{len(selected)} món** đáp ứng các số liệu và giới hạn thời gian trong bộ lọc:')
    else:
        lines.insert(0,f'Kho hiện chưa có món được đối chiếu đủ số liệu và tổng thời gian để xác nhận trọn yêu cầu **{minutes_max} phút**.' if minutes_max is not None else 'Kho chưa có món khớp đủ các tiêu chí này.')
    def describe(item,index):
        timing=f"{item['minutes']} phút cả chuẩn bị và nấu theo nguồn" if item['minutes'] is not None else 'nguồn chưa ghi đủ tổng thời gian'
        return (f"{index}. **{recipe_option_label(item['row']['question'])}** — ≈ {item['protein']:.1f} g đạm; "
                f"≈ {item['fat']:.1f} g chất béo; ≈ {item['oil']:.1f} g dầu/mỡ thêm mỗi phần. **Thời gian: {timing}.**")
    lines.extend(describe(item,index) for index,item in enumerate(selected,1))
    alternatives=near[:max(0,count-len(selected))]
    if alternatives:
        lines.append('**Các lựa chọn gần phù hợp về thành phần bên dưới CHƯA đạt giới hạn thời gian.** Mình đưa số liệu để bạn cân nhắc, không tính chúng là món đáp ứng đầy đủ:')
        lines.extend(describe(item,index) for index,item in enumerate(alternatives,1))
        lines.append('Nếu bạn có thể nới thời gian, hãy chọn một món để xem công thức gốc. Mình chưa tự thay nguyên liệu hoặc rút ngắn thời gian trong nguồn.')
    if not selected and not alternatives:
        lines.append('Không có món gần phù hợp vượt qua các điều kiện thành phần đang giữ; mình không thêm món sai điều kiện để đủ số lượng.')
    lines.append('Điều kiện không cay được kiểm tra trên nội dung công thức; với gia vị/sốt đóng gói vẫn cần kiểm tra thành phần thực tế. “Dễ nấu” chỉ dùng để ưu tiên số bước ít hơn trong các món cùng thời gian.')
    response['cau_tra_loi']='\n\n'.join(lines)
    shown=selected+alternatives
    # Alternatives are for inspecting the source only, never labeled exact matches.
    response['goi_y']=[item['row']['question'] for item in selected]
    response['nguon']=[reference(item['row']) for item in shown]
    response['nutrition_result']={'exact_match_ids':[item['row']['id'] for item in selected],
                                  'alternative_ids':[item['row']['id'] for item in alternatives],
                                  'time_limit_minutes':minutes_max,'protein_min_g':protein_min,
                                  'oil_max_g':oil_max,'fat_max_g':fat_max}
    return response


def classify(question):
    from backend.chatbot.ngon_ngu import chuan_hoa
    q=chuan_hoa(question)
    if re.search(r'\b(?:goi y|mon .+ nao|co mon|mon do chien|do chien nao)\b',q) and re.search(r'\b(?:chien|ran)\b',q) and re.search(r'\b(?:don gian|de lam|de nau|it buoc)\b',q):
        return 'fried_options'
    if 'di ung' in q and re.search(r'\b(?:dieu chinh|thay|bo|sua)\b',q):
        return 'allergy_adjustment'
    if re.search(r'\b(?:calo|kcal)\b',q) and re.search(r'\b(?:bo|giam|bot|khong dung)\b',q) and re.search(r'\bdau(?: an)?\b',q):
        if re.search(r'\b(?:them|tang|thay|bo duong|giam duong|giam muoi)\b',q):
            return None
        return 'oil_delta'
    if 'goi y' in q and re.search(r'\b(?:giau dam|nhieu dam|giau protein)\b',q) and re.search(r'\b(?:it dau|it mo|it beo)\b',q):
        return 'combined_constraints'
    return None


def _catalog(store,policy):
    from backend.chatbot.cong_thuc import danh_muc
    manifest,ledger=policy
    excluded=set(manifest.get('demo_excluded_recipe_ids',()))
    return [r for r in danh_muc(store) if r.id_goc not in excluded and ledger.get(r.id_goc,{}).get('allowed_for_answer')]


def _oil_candidates(query,recipes):
    from backend.chatbot.ngon_ngu import chuan_hoa
    from backend.chatbot.recipe_views_v5 import named_recipe_ids, recipe_aliases
    ids=named_recipe_ids(query,recipes)
    # Generic fish-in-claypot wording does not identify a species/version.
    q=chuan_hoa(query)
    if re.search(r'\bca kho to\b',q):
        return [r for r in recipes if 'kho to' in chuan_hoa(r.cau_hoi)]
    return [r for r in recipes if r.id_goc in ids]


def resolve(question,result,store,history=None):
    from backend.chatbot.knowledge_policy import policy,seal_result
    from backend.chatbot.ngon_ngu import chuan_hoa
    selected=policy(store)
    if not selected or selected[0].get('runtime_policy_version')!=5:
        return result
    from backend.chatbot.recipe_views_v5 import simple_recipe_options,reference,document,normalize,_check_recipe,step_spans
    state=copy.deepcopy(result.get('trang_thai') or {})
    kind=classify(question)
    if kind=='combined_constraints' and (state.get('tinh_trang_suc_khoe') or (state.get('health_context_v5') or {}).get('active')):
        return result
    previous=next((turn['trang_thai'] for turn in reversed(history or []) if isinstance(turn.get('trang_thai'),dict)),{})
    pending=previous.get('pending_oil_delta')
    if not kind and pending:
        choices=_catalog(store,selected)
        chosen=next((r for r in choices if chuan_hoa(r.cau_hoi)==chuan_hoa(question)),None)
        if chosen and chosen.id_goc in pending['ids']:
            kind='oil_delta'
            question=pending['query']
            forced_id=chosen.id_goc
        else:
            forced_id=None
    else:
        forced_id=None
    if not kind:
        return result
    if kind=='fried_options':
        if state.get('tinh_trang_suc_khoe') or (state.get('health_context_v5') or {}).get('active'):
            return result
        recipes=_catalog(store,selected)
        # "Simple" ranks actual preparation/ingredient counts; it does not
        # invent an elapsed cooking time that is absent from the source.
        options=[row for recipe in recipes for row in simple_recipe_options(normalize(question),(recipe,),selected[1],state,category='chien')]
        options.sort(key=lambda row:(len(document(row)['ingredients']),len(step_spans(row))))
        if not options:
            return result
        value=dict(result,reason_code='RECIPE_OPTIONS',loai='khong_chac',
                   nguon=[reference(row) for row in options[:3]],goi_y=[row['question'] for row in options[:3]],
                   chu_de=None,trang_thai=state)
        value.pop('policy_seal',None)
        return seal_result(value,store)
    if kind=='allergy_adjustment' and result.get('reason_code') not in ('ALLERGY_CONFLICT','ALLERGY_CLARIFICATION'):
        return result
    contract={'kind':kind,'query':question}
    if forced_id is not None:
        contract['recipe_id']=forced_id
    value=dict(result,request_contract=contract,trang_thai=state)
    for key in ('structured_view','excel_calo_request','nutrition_request','adjustment_request'):
        value.pop(key,None)
    return seal_result(value,store)


def render_contract(result,store,selected):
    from backend.chatbot.recipe_views_v5 import limitation,reference,_check_recipe,named_recipe_ids
    from backend.chatbot.ngon_ngu import chuan_hoa
    contract=result.get('request_contract') or {}
    state=copy.deepcopy(result.get('trang_thai') or {})
    query=contract.get('query')
    kind=contract.get('kind')
    if not selected or not isinstance(query,str) or len(query)>4000 or classify(query)!=kind:
        return limitation('VALIDATION_FAILED')
    recipes=_catalog(store,selected)
    ledger=selected[1]
    response=dict(loai='khong_chac',reason_code='REQUEST_RESOLVED',nguon=[],goi_y=[],doan_truy_hoi=[],
                  chu_de=None,giai_thich={},trang_thai=state,request_contract=copy.deepcopy(contract))
    if kind=='allergy_adjustment':
        ids=named_recipe_ids(query,recipes)
        names=[r.cau_hoi for r in recipes if r.id_goc in ids]
        target=' / '.join(names) or 'món bạn yêu cầu'
        response['cau_tra_loi']=(f'Bạn muốn điều chỉnh **{target}** theo dị ứng đang khai báo. '
            'Kho hiện chưa có phiên bản thay thế đã kiểm chứng để mình đưa ra công thức điều chỉnh phù hợp. '
            'Mình không tự coi việc bỏ nguyên liệu gây dị ứng là đủ để xác nhận món an toàn, và chưa tính calo cho một bản sửa chưa được xác định.')
        return response
    if kind=='combined_constraints':
        return _combined_menu(query,state,recipes,ledger,response)
    if kind!='oil_delta':
        return limitation('VALIDATION_FAILED')
    candidates=_oil_candidates(query,recipes)
    forced=contract.get('recipe_id')
    if forced is not None:
        candidates=[r for r in candidates if r.id_goc==forced]
    if not candidates:
        response['cau_tra_loi']='Mình hiểu bạn muốn tính phần calo giảm do dầu, nhưng chưa xác định được công thức tương ứng. Bạn ghi rõ tên món và loại nguyên liệu chính để mình tra đúng định lượng dầu.'
        return response
    if len(candidates)!=1:
        response['cau_tra_loi']=('Bạn đang hỏi **phần calo giảm khi bỏ/giảm dầu**, không phải calo của công thức gốc. '
            'Kho có nhiều công thức cùng nhóm món với lượng dầu khác nhau. Bạn chọn đúng công thức bên dưới để mình tính chênh lệch cả mẻ và mỗi khẩu phần; mình chưa đoán thay phiên bản.')
        response['goi_y']=[r.cau_hoi for r in candidates]
        state['pending_oil_delta']={'query':query,'ids':[r.id_goc for r in candidates]}
        return response
    recipe=candidates[0]
    if _check_recipe(ledger[recipe.id_goc],state)[0]:
        response['cau_tra_loi']='Công thức này xung đột với điều kiện ăn uống đang giữ; mình chưa tính một phiên bản điều chỉnh phù hợp.'
        return response
    from frontend.du_lieu_dieu_chinh import original_scenario,DATA,BASE,_load
    import hashlib
    expected=((DATA,'612cebe9e894152b25bb0c02c5432f4e57980e10268b8290a602029f0204f303'),
              (BASE,'8070cce0ea6552bc4a3cdc7f0b8805311b5ab646896619012b1d20b255da5aef'))
    try:
        if any(hashlib.sha256(path.read_bytes()).hexdigest()!=digest for path,digest in expected):
            return limitation('VALIDATION_FAILED')
    except OSError:
        return limitation('MISSING_NUTRITION')
    scenario=original_scenario(recipe)
    if not scenario:
        response['cau_tra_loi']='Mình đã xác định món nhưng thiếu định lượng dầu hoặc bản tham chiếu khớp công thức, nên chưa tính được mức giảm calo.'
        return response
    q=chuan_hoa(query)
    percentage=re.search(r'\b(\d+(?:[.,]\d+)?)\s*%',query)
    factor=float(percentage[1].replace(',','.'))/100 if percentage else 1 if re.search(r'\b(?:bo het|bo toan bo|khong dung)\b',q) else None
    if factor is None or not 0<=factor<=1:
        response['cau_tra_loi']='Bạn muốn bỏ toàn bộ dầu hay giảm bao nhiêu phần trăm? Mình cần mức giảm để tính chênh lệch calo.'
        return response
    data,base=_load(DATA.stat().st_mtime_ns,BASE.stat().st_mtime_ns)
    oils=[item for item in data['ingredients'] if item['recipe_id']==recipe.id_goc and item['food_key']=='oil']
    if not oils:
        response['cau_tra_loi']='Bản tham chiếu chưa tách được lượng dầu ăn của công thức này, nên mình chưa coi mức giảm là 0 hay tự gán lượng dầu.'
        return response
    delta=sum(item['nutrition_energy_kcal'] for item in oils)*factor
    ref=scenario['reference']
    response.update(loai='tra_loi',chu_de={'id_goc':recipe.id_goc,'cau_hoi':recipe.cau_hoi},nguon=[reference(ledger[recipe.id_goc])])
    response['cau_tra_loi']=(f"**Ước tính giảm {factor*100:g}% dầu ăn — {recipe.cau_hoi}**\n\n"
        f"- Giảm khoảng **{delta:,.1f} kcal cả công thức**.\n"
        f"- Giảm khoảng **{delta/ref['servings']:,.1f} kcal mỗi khẩu phần**, theo mốc {ref['servings']:g} phần tham chiếu.\n"
        f"- Năng lượng cả công thức: khoảng {ref['energy_total_kcal']:,.1f} → {ref['energy_total_kcal']-delta:,.1f} kcal.\n\n"
        'Đây là phép tính giả định: chỉ trừ phần năng lượng dầu theo lượng và hệ số giữ lại trong bộ tham chiếu, giữ các nguyên liệu khác. '
        'Chưa áp dụng thay đổi vào các bước nấu, chưa tính món ăn kèm và không khẳng định kết quả món chín sẽ giống bản gốc.')
    state.pop('pending_oil_delta',None)
    response['nutrition_result']={'oil_delta_kcal':delta,'oil_delta_per_serving_kcal':delta/ref['servings']}
    return response
