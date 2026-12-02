import sys
import types
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from backend.chatbot import request_resolution as resolver


class CombinedMenuTests(unittest.TestCase):
    def run_filter(self,allergy=False):
        views=types.ModuleType('backend.chatbot.recipe_views_v5')
        views._check_recipe=lambda row,state: ('ALLERGY_CONFLICT' if allergy and row['id']==1 else None,0,[])
        views.reference=lambda row:{'id_goc':row['id']}
        views.step_spans=lambda row:[1,2,3]
        views.recipe_option_label=lambda title:title
        recipes=[SimpleNamespace(id_goc=i) for i in (1,2,3)]
        ledger={i:{'id':i,'question':f'Món {i}','group_folder':'03_huong_dan_nau_mon_mien_tay'} for i in (1,2,3)}
        data={'ingredients':[{'recipe_id':i,'food_key':'oil','mass_before_refuse':4,'edible_fraction':1} for i in (1,2,3)]}
        scenario={'reference':{'servings':2,'per_serving':{'protein_g':20,'fat_g':6}}}
        with patch.dict(sys.modules,{'backend.chatbot.recipe_views_v5':views}), \
             patch('frontend.du_lieu_dieu_chinh._load',return_value=(data,{})), \
             patch('frontend.du_lieu_dieu_chinh.original_scenario',return_value=scenario), \
             patch.object(resolver,'_source_minutes',side_effect=lambda row:{1:15,2:25,3:None}[row['id']]):
            return resolver._combined_menu('Gợi ý 3 món miền Tây giàu đạm ít dầu không cay trong 20 phút',
                {'dieu_kien':{'nhu_cau':['giàu đạm','ít dầu'],'loai_tru':['cay']},'di_ung':['tôm'] if allergy else []},recipes,ledger,{})

    def test_only_proven_fast_recipes_are_exact_matches(self):
        result=self.run_filter()
        self.assertEqual(result['nutrition_result']['exact_match_ids'],[1])
        self.assertEqual(result['nutrition_result']['alternative_ids'],[2,3])
        self.assertEqual(result['goi_y'],['Món 1'])
        self.assertIn('CHƯA đạt giới hạn thời gian',result['cau_tra_loi'])
        self.assertIn('nguồn chưa ghi đủ tổng thời gian',result['cau_tra_loi'])

    def test_allergy_rejection_is_not_overridden_by_nutrient_filter(self):
        result=self.run_filter(allergy=True)
        self.assertEqual(result['nutrition_result']['exact_match_ids'],[])
        self.assertEqual(result['goi_y'],[])
        self.assertNotIn('Món 1',result['cau_tra_loi'])


if __name__=='__main__': unittest.main()
