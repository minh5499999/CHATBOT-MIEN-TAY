"""Chuẩn hóa keyword và điều kiện ăn uống; không tải model, không gọi mạng.

Lọc theo văn bản là biện pháp bảo thủ, không phải chứng nhận món ăn không dị ứng
hay phép tính thành phần dinh dưỡng. Không suy ra calo từ tên món.
"""
import re
import unicodedata


def chuan_hoa(text):
    text = unicodedata.normalize("NFD", text.lower().replace("_", " "))
    return " ".join("".join(c for c in text if unicodedata.category(c) != "Mn")
                    .replace("đ", "d").split())


def co_cum(text, phrase):
    return bool(re.search(r"(?<!\w)" + re.escape(chuan_hoa(phrase)) + r"(?!\w)", chuan_hoa(text)))


# Đổi cụm đầy đủ, không đổi riêng 'hột' vì hột é là hạt, không phải trứng.
DIA_PHUONG = (
    ('hột vịt', 'trứng vịt'), ('hot vit', 'trứng vịt'),
    ('hột gà', 'trứng gà'), ('hot ga', 'trứng gà'),
    ('hột cút', 'trứng cút'), ('hot cut', 'trứng cút'),
    ('mướp đắng', 'khổ qua'), ('muop dang', 'khổ qua'),
    ('đậu phụ', 'đậu hũ'), ('dau phu', 'đậu hũ'),
    ('tàu hũ', 'đậu hũ'), ('tau hu', 'đậu hũ'), ('thìa', 'muỗng'),
    ('thịt lợn', 'thịt heo'), ('thit lon', 'thịt heo'),
    ('thịt ba rọi', 'thịt ba chỉ'), ('thit ba roi', 'thịt ba chỉ'),
    ('thịt bằm', 'thịt băm'), ('thit bam', 'thịt băm'),
    ('người ốm', 'người bệnh'), ('nguoi om', 'người bệnh'),
    ('cá quả', 'cá lóc'), ('ca qua', 'cá lóc'),
    ('cá chuối', 'cá lóc'), ('ca chuoi', 'cá lóc'),
    ('cá điêu hồng', 'cá diêu hồng'), ('ca dieu hong', 'cá diêu hồng'),
    ('mì chính', 'bột ngọt'), ('mi chinh', 'bột ngọt'),
    ('rau mùi tàu', 'ngò gai'), ('mùi tàu', 'ngò gai'), ('mui tau', 'ngò gai'),
    ('dọc mùng', 'bạc hà'), ('doc mung', 'bạc hà'),
    ('củ lạc', 'đậu phộng'), ('hạt lạc', 'đậu phộng'),
    ('tui', 'mình'), ('mik', 'mình'), ('mk', 'mình'), ('mjk', 'mình'),
    ('ko', 'không'), ('k0', 'không'), ('hok', 'không'), ('khum', 'không'),
    ('hong', 'không'), ('hổng', 'không'), ('hem', 'không'),
    ('đc', 'được'), ('dc', 'được'), ('bik', 'biết'), ('bít', 'biết'),
    ('ntn', 'như thế nào'), ('bnh', 'bao nhiêu'),
    ('kalo', 'calo'), ('caloo', 'calo'), ('mìnhh', 'mình'), ('minhh', 'mình'),
    ('bữa nay', 'hôm nay'), ('bua nay', 'hôm nay'),
    ('mần món', 'làm món'), ('man mon', 'làm món'),
    ('dùm mình', 'giúp mình'), ('giùm mình', 'giúp mình'),
    ('giùm tui', 'giúp mình'), ('dùm tui', 'giúp mình'),
    ('kho xã', 'kho sả'), ('kho xả', 'kho sả'),
    ('xào xã', 'xào sả'), ('xào xả', 'xào sả'),
    ('nướng xã', 'nướng sả'), ('nướng xả', 'nướng sả'),
    ('hấp xã', 'hấp sả'), ('hấp xả', 'hấp sả'),
    ('chiên xã', 'chiên sả'), ('chiên xả', 'chiên sả'),
    ('xã ớt', 'sả ớt'), ('xả ớt', 'sả ớt'),
    ('xã tế', 'sa tế'), ('xả tế', 'sa tế'),
)


def chuan_hoa_dia_phuong(text):
    result = ' '.join(unicodedata.normalize('NFC', text).replace('_', ' ').split())
    for alias, canonical in DIA_PHUONG:
        suffix = r'(?!\w)(?!\s+tết\b)' if alias == 'bít' else r'(?!\w)'
        prefix = r'(?<!\w)'
        if alias == 'hong':
            prefix += r'(?<!\b(?:dau|đau|rat|rát)\s)(?<!\b(?:viem|viêm)\s)'
        result = re.sub(prefix + re.escape(alias) + suffix, canonical, result, flags=re.I)
    return re.sub(r'(?<!bao )\bnhiêu(?=\s+(?:calo|kcal|năng lượng)\b)', 'bao nhiêu', result, flags=re.I)


def khoa_cau_hoi(text):
    """Khóa so khớp câu FAQ, bỏ lời dẫn/lịch sự nhưng giữ ý định và phủ định."""
    q = chuan_hoa(chuan_hoa_dia_phuong(text))
    q = re.sub(r'[^\w\s]', ' ', q)
    q = ' '.join(q.split())
    q = q.replace('luu y', 'chu y').replace('nau do an', 'nau an').replace('dieu gi', 'gi')
    q = re.sub(r'^(?:(?:ban oi|cho minh hoi|cho toi hoi|minh muon hoi|toi muon hoi|xin hoi)\s+)+', '', q)
    # Không bỏ 'nha': sau khi bỏ dấu, 'nhà' và tiểu từ 'nha' trùng nhau.
    return re.sub(r'(?:\s+(?:nhe|a|nghen|hen))+$', '', q).strip()


def khang_dinh(text):
    """Bỏ mệnh đề phủ định trước khi nhận diện triệu chứng/nhu cầu.

    Giữ nguyên câu người dùng ở nơi khác; không xóa phủ định khỏi câu truy hồi.
    """
    return chuan_hoa(_positive_surface(text))


def _positive_surface(text, *, omit_allergy=False):
    surface = chuan_hoa_dia_phuong(text).lower()
    key = chuan_hoa(surface)
    trigger = r'khong|chang|het|chua' + (r'|di ung' if omit_allergy else '')
    boundary = (r'(?=[,;.!?]|\b(?:nhung|tuy nhien|con thi)\b|'
                r'\b(?:va|ma)\s+(?=(?:thich|muon|can|yeu cau|goi y|uu tien|giu|kem|it|giau)\b)|$)')
    chars = list(surface)
    end = 0
    for m in re.finditer(r'\b('+trigger+r')\b',key):
        if m.start() < end:
            continue
        if m[1]=='chua' and surface[m.start():m.end()]!='chưa':
            if (surface[m.start():m.end()]!='chua'
                    or not re.match(r'chua (?:co|an|dung|bi|di ung|khoi|het|sot)\b',key[m.start():])
                    or re.search(r'\b(?:ca|canh|me|an|vi|nuoc|mang)\s*$',key[:m.start()])):
                continue
        end = m.end()+re.match(r'.*?'+boundary,key[m.end():]).end()
        chars[m.start():end] = ' '*(end-m.start())
    return ''.join(chars)


DONG_NGHIA = [
    (("nhieu protein", "giau protein", "nhieu dam", "giau dam", "high protein"), "giàu đạm protein"),
    (("it duong", "giam duong", "low sugar"), "ít đường"),
    (("it muoi", "giam muoi", "an nhat", "it natri"), "ít muối ít natri"),
    (("it beo", "low fat"), "ít béo"),
    (("it dau", "it dau mo", "han che dau"), "ít dầu"),
    (("giam can", "it calo", "low calorie"), "giảm cân ít năng lượng"),
    (("chat xo", "fiber", "nhieu xo"), "giàu chất xơ"),
    (("thit bam", "thit bam nho"), "thịt băm thịt bằm"),
    (("thit ba roi", "thit ba chi"), "thịt ba chỉ thịt ba rọi"),
    (("dau hu", "dau phu"), "đậu hũ đậu phụ"),
    (("calo", "calorie", "calories", "kcal", "nang luong"), "calo năng lượng"),
    (("kho qua", "muop dang"), "khổ qua mướp đắng"),
    (("nguoi met", "met", "met moi", "ue oai", "khong khoe"), "mệt mỏi dưỡng sức"),
    (("bi sot", "dang sot"), "bị sốt"),
    (("bi ho", "dau hong", "rat hong"), "đau họng thức ăn mềm"),
    (("tieu duong", "dai thao duong", "duong huyet cao"), "tiểu đường đái tháo đường đường huyết cao"),
    (("thanh dam", "an thanh dam"), "thanh đạm ít béo nhẹ bụng"),
]


def _nutrition_preferences(text):
    # A quantity question is not a request for a high-nutrient recipe.
    return re.sub(r'\bbao nhieu (?=(?:protein|dam|chat|xo)\b)', ' ', khang_dinh(text))


def mo_rong_keyword(text):
    text = chuan_hoa_dia_phuong(text)
    positive = _nutrition_preferences(text)
    # "không khỏe" là một triệu chứng, không phải phủ định triệu chứng.
    if re.search(r'(?<!\w)(?:minh |toi |hom nay )?khong khoe\b',chuan_hoa(text)) and not co_cum(text,'neu'):
        positive += " met moi"
    additions = [canonical for aliases, canonical in DONG_NGHIA
                 if any(co_cum(positive, alias) for alias in aliases)]
    return " ".join([text.strip(), *additions]).strip()


NGUYEN_LIEU = {
    "tôm": ("tôm", "tép", "ruốc tôm", "mắm tôm", "mắm ruốc"),
    "cua": ("cua", "ghẹ"),
    "cá": ("cá", "nước mắm", "mắm", "chả cá"),
    "hải sản": ("tôm", "tép", "cua", "ghẹ", "mực", "nghêu", "ngao", "sò", "ốc", "hàu", "mắm tôm", "mắm ruốc"),
    "đậu phộng": ("đậu phộng", "lạc", "bơ đậu phộng"),
    "sữa": ("sữa", "bơ", "phô mai", "phômai", "phomai", "kem tươi", "whey"),
    "trứng": ("trứng", "mayonnaise"),
    "đậu nành": ("đậu nành", "đậu hũ", "đậu phụ", "tàu hũ", "nước tương", "xì dầu"),
    "thịt heo": ("heo", "lợn", "ba chỉ", "ba rọi", "giò lụa", "chả lụa", "mỡ heo"),
    "thịt bò": ("bò", "bê"),
    "thịt gà": ("gà",),
    "thịt": ("thịt", "heo", "lợn", "bò", "bê", "gà", "vịt", "ngan", "dê", "cừu", "thỏ", "giò", "chả", "xương"),
    "gluten": ("bột mì", "bánh mì", "mì sợi", "lúa mì", "nước tương", "xì dầu"),
    "cay": ("ớt", "tiêu", "sa tế", "cay"),
    "cơm": ("cơm",),
    "nấm": ("nấm",),
    "nước mắm": ("nước mắm",),
    "bơ động vật": ("bơ", "bơ động vật", "bơ sữa", "bơ lạt", "bơ mặn", "bơ nhạt", "butter"),
    "quả bơ": ("bơ", "quả bơ", "trái bơ", "avocado"),
    "ớt": ("ớt", "sa tế"),
    "me": ("me", "me chua", "nước cốt me"),
    "nước cốt dừa": ("nước cốt dừa", "cốt dừa"),
    "hành": ("hành lá", "hành tím", "hành phi", "hành tây"),
    "tỏi": ("tỏi", "tỏi băm", "tỏi phi"),
    "tiêu": ("tiêu", "hạt tiêu", "tiêu xay"),
}
ALIASES = {"tôm": ("tom", "tep"), "cua": ("cua", "ghe"), "cá": ("ca",),
           "hải sản": ("hai san",), "đậu phộng": ("dau phong", "lac"),
           "sữa": ("sua",), "trứng": ("trung",), "đậu nành": ("dau nanh",),
           "thịt heo": ("thit heo", "thit lon", "heo", "lon"),
           "thịt bò": ("thit bo",), "thịt gà": ("thit ga",), "gluten": ("gluten",), "cay": ("cay",), "cơm": ("com",), "ớt": ('ot',),
           "me": ("me", "me chua", "nuoc cot me"),
           "nước cốt dừa": ("nuoc cot dua", "cot dua"),
           "hành": ("hanh", "hanh la", "hanh tim", "hanh phi"),
           "tỏi": ("toi bam", "toi phi", "cu toi", "tep toi", "nhanh toi"),
           "tiêu": ("tieu", "hat tieu")}
# Local parsing can recognize specific exclusions without expanding the
# aliases used by Memory to remove an existing allergy.
_EXCLUSION_ALIASES = ALIASES | {
    "nấm": ("nam",), "nước mắm": ("nuoc mam",),
    "bơ động vật": ("bo dong vat", "bo sua", "bo lat", "bo man", "bo nhat", "butter"),
    "quả bơ": ("qua bo", "trai bo", "avocado"),
}
THIT_CA = ("thịt", "heo", "lợn", "bò", "gà", "vịt", "cá", "tôm", "tép", "cua", "ghẹ",
           "mực", "nghêu", "ngao", "ốc", "ếch", "lươn", "ba khía", "nước mắm", "mắm", "xương", "chả lụa", "giò lụa")
NHU_CAU = {
    "giàu đạm": ("giau dam", "nhieu dam", "giau protein", "nhieu protein", "high protein"),
    "ít đường": ("it duong", "giam duong", "low sugar"),
    "ít muối": ("it muoi", "giam muoi", "it natri", "an nhat"),
    "ít béo": ("it beo", "giam beo", "low fat"),
    "ít dầu": ("it dau", "it dau mo", "han che dau"),
    "giảm cân": ("giam can", "it calo", "low calorie"),
    "giàu chất xơ": ("giau chat xo", "nhieu chat xo", "nhieu xo"),
}


def _matches_ingredient(text, alias):
    # Allow accentless input while retaining explicit accents on ambiguous words.
    alias = alias.casefold()
    folded = chuan_hoa(alias)
    suffix = r'(?!\w)'
    if folded == 'ca':
        suffix += r'(?!\s+(?:chua|hai|ba)\b)' if alias == folded else ''
    pattern = r'(?<!\w)' + re.escape(alias) + suffix
    return re.finditer(pattern,text)


def _ingredient_forms(name, alias):
    forms = [word for word in (name,*NGUYEN_LIEU.get(name, ())) if chuan_hoa(word)==alias]
    # Exact unaccented forms remain useful for short requests. Bare "nam"
    # can be nấm, nắm, nằm, năm or nam, so require nấm or a qualifier.
    if alias != 'nam':
        forms.append(alias)
    return dict.fromkeys(forms)


def dieu_kien(text, lich_su=None):
    """Nhớ loại trừ ở các lượt được truyền vào; nhu cầu dinh dưỡng lấy lượt hiện tại."""
    cam = set()
    chay = False
    chua_ro = []
    # Không đọc câu trả lời bot để tránh biến nguyên liệu gợi ý thành sở thích.
    for q in [*(h.get("cau_hoi", "") for h in (lich_su or [])), text]:
        original = chuan_hoa_dia_phuong(q).lower()
        q = chuan_hoa(original)
        # Keep boundaries shared by the folded key and its NFC surface.
        exclusion = (r'\b(?:di ung(?: voi)?|khong (?:an(?: duoc)?|dung|them|can|muon dung|thich(?: an)?)'
                     r'|(?<!an )kieng|tranh|(?:(?<=, )|(?<=; )|(?<=nhung ))khong'
                     r'(?!\s+(?:co|con|bi|di ung|phai|biet|ro|nen|the|duoc)\b))\s+([^.!?]+)')
        for m in re.finditer(exclusion,q):
            span = re.split(r"\b(?:nhung|con|muon|can|hay|goi y|nau|thich|thi|de|nen|la gi|cach nau|cach lam|huong dan)\b|\b(?:va|ma)\s+(?=(?:thich|muon|can|goi y|uu tien|giu|kem|it|giau)\b)",m[1])[0]
            sentence = re.split(r'[;.!?]',q[:m.start()])[-1]
            if re.search(r'\b(?:neu|gia su|gia dinh)\b',sentence):
                continue
            surface = original[m.start(1):m.start(1)+len(span)]
            # Câu hỏi về kiêng gì/ngộ độc/dị ứng nói chung không phải khai báo
            # danh sách nguyên liệu cá nhân. Không lưu các từ này vào hồ sơ.
            if re.match(r'^(?:gi\b|an gi\b|thuc pham\b|thuc an\b|ngo doc\b|nhiem khuan\b|sao\b|trong\b|ma\b)', span):
                continue
            # "không dị ứng" không được xem là một dị ứng. Tránh nhầm "canh chua" với "chưa"
            if re.search(r"(?<!canh\s)(?<!me\s)(?<!mang\s)(?<!ca\s)(?<!tai\s)\b(?:khong|chua)(?: con)?(?: bi)?\s*$", sentence):
                continue
            remaining = list(span)
            matched = set()
            # Prefer complete ingredient phrases over their shorter components.
            matches = [(match.start(),match.end(),name) for name,aliases in _EXCLUSION_ALIASES.items()
                       for alias in aliases for form in _ingredient_forms(name,alias)
                       for match in _matches_ingredient(surface,form)]
            for start,end,name in sorted(matches,key=lambda item:(item[0],item[0]-item[1])):
                if not ''.join(remaining[start:end]).strip():
                    continue
                matched.add(name)
                remaining[start:end] = ' '*(end-start)
            remaining = ''.join(remaining)
            if co_cum(remaining,"thit"):
                matched.add("thịt")
                remaining = re.sub(r"\bthit\b", " ", remaining)
            remaining = re.sub(r"[,;]+", " ", remaining)
            remaining = re.sub(r"\b(?:va|voi|hoac|cac|loai|bat ky|duoc|nua|chay|an|nha|nhe|nghen|hen|a)\b", " ", remaining)
            if q[m.start():m.start(1)].strip()=='khong' and (not matched or remaining.strip()):
                continue
            cam.update(matched)
            if remaining.strip():
                chua_ro.append(' '.join(remaining.split()))
        positive = khang_dinh(original)
        if any(co_cum(positive,term) for term in ("an chay","thuan chay","vegan")):
            chay = True
    positive = _nutrition_preferences(text)
    needs = [name for name, aliases in NHU_CAU.items() if any(co_cum(positive, a) for a in aliases)]
    if not needs and re.search(r"\b(mon do|mon nay|mon kia|cai do|cai nay)\b", chuan_hoa(text)):
        for luot in reversed(lich_su or []):
            previous = dieu_kien(luot.get("cau_hoi", ""))["nhu_cau"]
            if previous:
                needs = previous
                break
    dinh_luong = bool(re.search(r"\d+(?:[.,]\d+)?\s*(?:kcal|calo|calories|g\s*(?:dam|protein|chat beo|carb))\b", chuan_hoa(text)))
    return {"loai_tru": sorted(cam), "an_chay": chay, "nhu_cau": needs,
            "chua_ro": chua_ro, "can_dinh_luong": dinh_luong}


def vi_pham(text, dk):
    forbidden = [alias for name in dk["loai_tru"] for alias in NGUYEN_LIEU[name]]
    if dk["an_chay"]:
        forbidden += [*THIT_CA, "trứng", "sữa", "phô mai"]  # bảo thủ: thuần chay
    # Dữ liệu có dấu: phân biệt bò/bỏ, cá/cả, lợn/lớn. Câu không dấu mới bỏ dấu.
    original = chuan_hoa_dia_phuong(text).lower()
    forbidden = set(forbidden) | {chuan_hoa(alias) for alias in forbidden}
    exclusions = set(dk["loai_tru"])
    dairy = exclusions & {"sữa","bơ động vật"}
    if dairy and "quả bơ" not in exclusions:
        original = re.sub(r'\b(?:quả|trái|qua|trai) (?:bơ|bo)\b', ' ', original)
    if "quả bơ" in exclusions and not dairy:
        original = re.sub(r'\b(?:bơ (?:động vật|sữa|lạt|mặn|nhạt)|bo (?:dong vat|sua|lat|man|nhat))\b',' ',original)
    for alias in forbidden:
        for match in _matches_ingredient(original,alias):
            surface_prefix = original[max(0, match.start()-75):match.start()]
            prefix = chuan_hoa(surface_prefix)
            removal = re.search(r'\bbỏ\s*$',surface_prefix) and re.match(
                r'^(?:ra|di|khoi)\b',chuan_hoa(original[match.end():match.end()+24]))
            if (removal or re.search(r'\b(?:khong|tranh|kieng)(?:\s+(?:an|dung|them|cho|bi|chua|nen|can|duoc|muon))*\s*$',prefix)):
                continue
            return True
    return False


def du_bang_chung(text, dk):
    """Chỉ công nhận nhu cầu định tính nếu tài liệu có nhãn tương ứng.

    Không tự gán 'giàu đạm' chỉ vì món có thịt; số liệu kcal/g cần dữ liệu khác.
    """
    positive = _nutrition_preferences(text)
    return all(any(co_cum(positive, a) for a in NHU_CAU[name]) for name in dk["nhu_cau"])


def tach_phu_dinh(text, lich_su=None):
    """Tách rõ 2 tập: positive_keywords (cần tìm) và negative_keywords (cần loại trừ)."""
    dk = dieu_kien(text, lich_su)
    neg = list(dk["loai_tru"])
    for c in dk["chua_ro"]:
        if c and c not in neg:
            neg.append(c)
    positive = _positive_surface(text,omit_allergy=True)
    pos = [name for name,aliases in _EXCLUSION_ALIASES.items() if name not in neg
           and any(next(_matches_ingredient(positive,form),None) is not None
                   for alias in aliases for form in _ingredient_forms(name,alias))]
    for need in dk["nhu_cau"]:
        if need not in pos:
            pos.append(need)
    return {"positive_keywords": pos, "negative_keywords": neg}

