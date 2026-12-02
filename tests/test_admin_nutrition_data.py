"""Use real reference inputs; never write knowledge or user databases."""
import copy
import json
import re
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from frontend import du_lieu_dinh_duong_admin as admin


class AdminNutritionTests(unittest.TestCase):
    def setUp(self):
        self.data=json.loads(admin.DATA.read_bytes())
        self.base=json.loads(admin.BASE.read_bytes())
        ref=next(r for r in self.base['recipes'] if r['id']==41)
        text=ref['original_answer']
        section=re.search(r'(?ims)^\s*(?:nguyên liệu|chuẩn bị nguyên liệu)[^\n]*\n(.*?)(?=^\s*(?:sơ chế|cách chế biến|cách làm|các bước|chế biến|hoàn thành)\b|\Z)',text)
        self.recipe=SimpleNamespace(id_goc=41,cau_hoi=ref['question'],noi_dung=text,khau_phan=ref['servings'],
                                    nguyen_lieu=tuple(line.strip() for line in section[1].splitlines() if line.strip().startswith(('-', '•'))))

    def test_recipe_values_sources_and_missing_fiber(self):
        with patch.object(admin,'danh_muc',return_value=[self.recipe]):
            rows,foods=admin.nap_du_lieu('fixture')
        self.assertEqual(len(rows),1)
        ref=next(r for r in self.data['recipes'] if r['id']==41)
        self.assertEqual(rows[0]['values'][0],ref['energy_per_serving_kcal'])
        self.assertEqual(rows[0]['values'][1],ref['per_serving']['protein_g'])
        self.assertIsNone(rows[0]['values'][4])
        self.assertIn(self.base['foods']['snakehead']['url'],rows[0]['energy_sources'])
        fish=next(food for food in foods if food['Mã']=='snakehead')
        self.assertEqual(fish['kcal'],self.base['foods']['snakehead']['energy'])
        self.assertEqual(fish['Đơn vị nguồn'],'100 g')

    def test_changed_recipe_cannot_borrow_reference_numbers(self):
        self.recipe.noi_dung+='\nDifferent ingredient version'
        with patch.object(admin,'danh_muc',return_value=[self.recipe]):
            rows,foods=admin.nap_du_lieu('fixture')
        self.assertEqual(rows,[])
        self.assertEqual(foods,[])

    def test_mismatched_workbook_is_rejected(self):
        changed=copy.deepcopy(self.data)
        changed['workbook_sha256']='changed'
        with patch.object(admin,'_load',return_value=(changed,self.base)):
            with self.assertRaises(ValueError): admin.nap_du_lieu('fixture')

    def test_missing_values_and_source_schemes(self):
        for value in (None,float('nan'),float('inf')):
            self.assertEqual(admin.dinh_dang_so(value),'—')
        self.assertEqual(admin.dinh_dang_so(0),'≈ 0.0')
        self.assertEqual(admin.tach_nguon('javascript:alert(1)'),[])
        self.assertEqual(admin.tach_nguon('https://example.com/a;'),['https://example.com/a'])


if __name__=='__main__': unittest.main()
