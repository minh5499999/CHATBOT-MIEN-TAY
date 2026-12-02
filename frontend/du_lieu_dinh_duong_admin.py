"""Bind admin nutrition tables to the same reference scenarios as recipe views."""
import math
import re
from urllib.parse import urlsplit

from backend.chatbot.cong_thuc import danh_muc
from frontend.du_lieu_dieu_chinh import DATA, BASE, _load, original_scenario


def tach_nguon(text):
    urls=[]
    for value in re.findall(r'https?://[^\s<>]+',str(text or '')):
        value=value.rstrip('.,;')
        try:
            parsed=urlsplit(value)
            if parsed.scheme in ('http','https') and parsed.hostname and not parsed.username:
                urls.append(value)
        except ValueError:
            continue
    return urls


def dinh_dang_so(value):
    if not isinstance(value,(int,float)) or not math.isfinite(value):
        return '—'
    return f'≈ {value:,.1f}'


def nap_du_lieu(kho):
    data,base=_load(DATA.stat().st_mtime_ns,BASE.stat().st_mtime_ns)
    if data['workbook_sha256']!=base['workbook_sha256']:
        raise ValueError('Hai bộ tham chiếu dinh dưỡng không cùng phiên bản workbook.')
    rows=[]
    used=set()
    ingredient_keys={}
    for item in data['ingredients']:
        ingredient_keys.setdefault(item['recipe_id'],set()).add(item['food_key'])
    for recipe in danh_muc(kho):
        scenario=original_scenario(recipe)
        if not scenario:
            continue
        ref=scenario['reference']
        keys=ingredient_keys.get(recipe.id_goc,set())
        used.update(keys)
        energy_sources=sorted({url for key in keys for url in tach_nguon(base['foods'].get(key,{}).get('url'))})
        sources=sorted({url for value in energy_sources+scenario['sources']+[ref.get('recipe_source','')]
                        for url in tach_nguon(value)})
        rows.append(dict(id=recipe.id_goc,question=recipe.cau_hoi,answer=recipe.noi_dung,
                         values=[ref.get('energy_per_serving_kcal')]+[ref.get('per_serving',{}).get(key) for key in
                                 ('protein_g','fat_g','carbohydrate_available_g','fiber_g','sodium_mg')],
                         sources=sources,energy_sources=energy_sources,updated=data.get('published_date','—'),
                         servings=ref['servings'],portion_basis=ref.get('portion_basis',''),note=ref.get('note',''),
                         breakdown=scenario['energy_breakdown'],assumptions=scenario['assumptions']))
    profiles={item['key']:item for item in data['profiles']}
    ingredients=[]
    for key in sorted(used):
        food=base['foods'].get(key,{})
        profile=profiles.get(key,{})
        values=profile.get('values',{})
        ingredients.append({'Mã':key,'Nguyên liệu':food.get('name',key),
                            'Đơn vị nguồn':f"100 {food.get('unit',profile.get('source_unit','g'))}",
                            'kcal':food.get('energy'),'Đạm (g)':values.get('protein_g'),
                            'Béo (g)':values.get('fat_g'),'Carb khả dụng (g)':values.get('carbohydrate_available_g'),
                            'Natri (mg)':values.get('sodium_mg'),'Nguồn calo':food.get('url',''),
                            'Ghi chú nguồn':profile.get('notes',food.get('reference',''))})
    return rows,ingredients
