import unittest
from backend.chatbot.request_resolution import classify


class RequestKinds(unittest.TestCase):
    def test_paraphrases(self):
        cases={
            'Có món chiên nào dễ làm không?':'fried_options',
            'Gợi ý đồ rán đơn giản':'fried_options',
            'Tôi dị ứng tôm, sửa công thức bánh xèo giúp tôi':'allergy_adjustment',
            'Giảm 50% dầu ăn cá lóc kho tộ thì giảm bao nhiêu kcal?':'oil_delta',
            'Bỏ hết dầu ăn thì giảm bao nhiêu calo?':'oil_delta',
            'Gợi ý món giàu protein ít béo, không cay trong 15 phút':'combined_constraints',
        }
        for text,expected in cases.items():
            with self.subTest(text=text): self.assertEqual(classify(text),expected)

    def test_unrelated_queries_stay_on_existing_routes(self):
        for text in ('Cách chiên cá lóc','Dầu chiên lại có hại không?',
                     'Một phần bánh xèo bao nhiêu calo?','Tôi không dị ứng tôm nữa',
                     'Bỏ đường trong cà phê thì giảm bao nhiêu calo?',
                     'Bỏ dầu ăn và thêm 20 g đường thì thay đổi bao nhiêu calo?'):
            with self.subTest(text=text): self.assertIsNone(classify(text))


if __name__=='__main__': unittest.main()
