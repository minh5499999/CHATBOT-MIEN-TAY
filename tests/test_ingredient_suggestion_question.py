import sys
import types
import unittest
from unittest.mock import patch, Mock

from frontend.hoi_thoai import ingredient_suggestion_question, tra_loi


class IngredientSuggestionTests(unittest.TestCase):
    def normalize(self, question):
        with patch('backend.chatbot.cong_thuc.tu_vung_nguyen_lieu',return_value=('ca loc','ca chua','tom')):
            return ingredient_suggestion_question(question,'fixture')

    def test_natural_ingredient_questions(self):
        for question in ('cá lóc thì làm món gì','cá lóc làm món gì?','tôi có cá lóc nấu món gì ngon'):
            self.assertEqual(self.normalize(question),'Gợi ý món cá lóc, phải dùng cá lóc')
        self.assertEqual(self.normalize('ca loc thi lam mon gi'),'Gợi ý món ca loc, phải dùng ca loc')

    def test_constraints_are_never_removed(self):
        for question in ('cá lóc làm món gì không chiên','cá lóc nấu món gì cho người dị ứng tôm',
                         'không có cá lóc thì làm món gì','cá lóc nấu món gì trong 10 phút'):
            self.assertEqual(self.normalize(question),question)

    def test_named_dishes_and_unknown_ingredients_are_not_rewritten(self):
        for question in ('cá lóc kho tộ làm món gì','cách nấu cá lóc kho tộ','nguyên liệu lạ làm món gì'):
            self.assertEqual(self.normalize(question),question)

    def test_history_is_forwarded_unchanged(self):
        history=[{'cau_hoi':'Tôi dị ứng tôm','trang_thai':{'di_ung':['tom']}}]
        module=types.ModuleType('backend.chatbot.sinh_cau_tra_loi')
        module.tra_loi=Mock(return_value={'checked':True})
        with patch.dict(sys.modules,{'backend.chatbot.sinh_cau_tra_loi':module}), \
             patch('backend.chatbot.che_do_du_lieu.chon_kho',return_value=('fixture','fixture')), \
             patch('backend.chatbot.knowledge_policy.policy',return_value=None), \
             patch('backend.chatbot.cong_thuc.tu_vung_nguyen_lieu',return_value=('ca loc',)):
            tra_loi('cá lóc thì làm món gì',history)
        module.tra_loi.assert_called_once_with('Gợi ý món cá lóc, phải dùng cá lóc',history,{'ghi_cho_hoc':True})
        self.assertIs(module.tra_loi.call_args.args[1],history)


if __name__=='__main__': unittest.main()
