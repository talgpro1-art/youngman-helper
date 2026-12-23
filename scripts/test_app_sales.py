"""Offline Streamlit smoke tests for the published TOP50 data and entrant cards."""
from pathlib import Path
import json
from html import unescape
import unittest
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


class AppSalesTests(unittest.TestCase):
    def setUp(self):
        original_read_csv = pd.read_csv

        def local_read_csv(source, *args, **kwargs):
            # Exercise the application's existing local-roadmap fallback; keep QA offline.
            if isinstance(source, str) and source.startswith(('http://', 'https://')):
                raise OSError('Offline smoke test')
            return original_read_csv(source, *args, **kwargs)

        self.reader = patch.object(pd, 'read_csv', side_effect=local_read_csv)
        self.reader.start()
        self.addCleanup(self.reader.stop)
        self.app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=20).run()
        self.assertFalse(self.app.exception)

    def run_app(self):
        self.app.run()
        self.assertFalse(self.app.exception)

    def test_complete_table_periods_and_entrant_cards(self):
        master = pd.read_csv(ROOT / 'vehicle_master.csv').fillna('')
        cards = [item.value for item in self.app.markdown if '<article class="vehicle-card"' in item.value]
        self.assertEqual(len(cards), 10)
        for remaining in (40, 30, 20, 10):
            next(b for b in self.app.button if b.label == f'더 보기 ({remaining}개 남음)').click()
            self.run_app()
        cards = [item.value for item in self.app.markdown if '<article class="vehicle-card"' in item.value]
        self.assertEqual(len(cards), 50)
        self.assertEqual(sum('class="consult-rail"' in card for card in cards), 1)
        self.assertEqual(master['rank'].tolist(), list(range(1, 51)))
        self.assertEqual(set(master.source_period), {'국산 2026-11', '수입 2026-11'})
        for card, (_, row) in zip(cards, master.iterrows()):
            self.assertIn(f'aria-label="{row["rank"]}위 {row.vehicle}"', card)
            self.assertIn(row.source_period, card)
            self.assertIn(str(row.units_sold), card)
            self.assertIn('class="option-trigger" aria-expanded="false"', card)
            self.assertIn(f'aria-controls="rank-options-{row["rank"]}"', card)
            self.assertIn(f'id="rank-options-{row["rank"]}"', card)
            for url in (row.price_url, row.catalog_url):
                if url:
                    self.assertIn(f'href="{url}" target="_blank" rel="noopener noreferrer"', unescape(card))
        self.assertIn('폴스타 Polestar 4', cards[-1])
        captions = '\n'.join(item.value for item in self.app.caption)
        self.assertNotIn('국산·수입 기준월이 다른', captions)
        self.assertIn('이전 앱 반영 순위 대비', captions)
        markdown = '\n'.join(item.value for item in self.app.markdown)
        for name, rank in [('볼보 ES90', 45), ('폴스타 Polestar 4', 50)]:
            row = master.loc[master.vehicle.eq(name)].iloc[0]
            self.assertEqual((row['rank'], row['rank_change']), (rank, 'NEW'))
            self.assertIn(name, markdown)
        sclass = master.loc[master.model.eq('The New S-Class')].iloc[0]
        self.assertEqual((sclass['rank'], sclass.rank_change), (48, '▼8'))
        self.assertIn('11,866', markdown)
        self.assertIn('1,350', markdown)

    def test_santa_fe_pilot_preserves_sales_and_prior_documents(self):
        self.app.selectbox[0].select('SUV')
        for name in ('싼타페', '더 뉴 싼타페', '현대 더 뉴 싼타페'):
            self.app.text_input[0].set_value(name)
            self.run_app()
            cards = [item.value for item in self.app.markdown if '<article class="vehicle-card"' in item.value]
            self.assertEqual(len(cards), 1)
            card = cards[0]
            self.assertIn('10위 현대 싼타페', card)
            self.assertIn('4,756', card)
            self.assertIn('국산 2026-11', card)
            self.assertIn('santafe-2026-price.pdf', card)
            self.assertIn('santafe-catalog.pdf', card)
            self.assertIn('세대/연식 미검증', card)
            self.assertEqual(card.count('the-new-santafe_price.pdf#page=2'), 2)
            self.assertIn('빌트인 캠 2 Plus', card)
            self.assertNotIn('최근 1년 출고 차량', card)
            self.assertNotIn('당사', card)
        self.app.selectbox[0].select('세단')
        self.run_app()
        self.assertTrue(any('검색 결과가 없습니다' in item.value for item in self.app.info))

    def test_search_price_links_and_repeated_reset(self):
        master = pd.read_csv(ROOT / 'vehicle_master.csv').fillna('')
        for model in ['The New S-Class', 'X5', 'ES90', 'Polestar 4']:
            self.app.text_input[0].set_value(model)
            self.app.text_input[1].set_value(model)
            self.run_app()
            self.assertIn('표시 차량: 1개', [item.value for item in self.app.caption])
            self.assertEqual(len(self.app.expander), 2)
            expected = master.loc[master.model.eq(model)].iloc[0]
            markdown = '\n'.join(item.value for item in self.app.markdown)
            self.assertIn(expected.price_url.replace('&', '&amp;'), markdown)
            if expected.image_file:
                self.assertIn('data:image/webp;base64,', markdown)
            else:
                self.assertIn(expected.image_url.replace('&', '&amp;'), markdown)
            self.app.text_input[0].set_value('')
            self.app.text_input[1].set_value('')
            self.run_app()
            self.assertIn('표시 차량: 50개', [item.value for item in self.app.caption])
            self.assertEqual(len(self.app.expander), 51)

    def test_literal_search_no_matches_and_segment_reset(self):
        for query in ['[', '없는차량xyz']:
            self.app.text_input[0].set_value(query)
            self.app.text_input[1].set_value(query)
            self.run_app()
            self.assertIn('표시 차량: 0개', [item.value for item in self.app.caption])
            self.assertTrue(any('검색 결과가 없습니다' in item.value for item in self.app.info))
        self.app.text_input[0].set_value('')
        self.app.text_input[1].set_value('')
        self.app.selectbox[0].select('SUV')
        self.run_app()
        master = pd.read_csv(ROOT / 'vehicle_master.csv')
        expected = master[master.segment.eq('SUV')]
        cards = [item.value for item in self.app.markdown if '<article class="vehicle-card"' in item.value]
        self.assertEqual(len(cards), min(10, len(expected)))
        self.app.selectbox[0].select('전체')
        self.run_app()
        self.assertIn('표시 차량: 50개', [item.value for item in self.app.caption])

    def test_editorial_previews_copy_and_navigation(self):
        markdown = '\n'.join(item.value for item in self.app.markdown)
        self.assertIn('<h1>영맨헬퍼</h1>', markdown)
        self.assertIn('차량 판매순위부터 가격표까지 원클릭으로', markdown)
        self.assertNotIn('보안 원칙: 고객 개인정보, 실제 계약정보', '\n'.join(item.value for item in self.app.caption))
        self.assertEqual([tab.label for tab in self.app.tabs], ['TOP50', '가격표', '옵션', '업무효과'])
        preview = next(item.value for item in self.app.markdown if 'class="updates-preview"' in item.value)
        notifications = json.loads((ROOT / 'data/notifications.json').read_text())[:5]
        selected = next((item for item in notifications if item.get('source') == 'price_link_checker'), notifications[0])
        self.assertIn(selected['title'], unescape(preview))
        self.assertIn(selected['date'], preview)
        self.assertIn('data-preview="roadmap"', preview)
        self.assertIn('소식 전체보기', self.app.expander[0].label)

    def test_entrant_options_preserve_generation_and_existing_data(self):
        self.app.radio[0].set_value('전체 차량')
        self.run_app()
        options = pd.read_csv(ROOT / 'data/option_summary.csv')
        for name in ['현대 디 올 뉴 투싼', '현대 베뉴', '기아 EV6', '벤츠 The New S-Class', 'BMW X5', '볼보 ES90', '폴스타 Polestar 4']:
            self.app.selectbox[1].select(name)
            self.run_app()
            cards = [item.value for item in self.app.markdown if 'class="option-card"' in item.value]
            brand, model = name.split(' ', 1)
            expected = options[options.brand.eq(brand) & options.model.eq(model)]
            if expected.empty:
                self.assertIn('아직 옵션 설명 데이터가 없습니다.', [item.value for item in self.app.info])
                self.assertEqual(cards, [])  # Do not reuse the old Tucson generation's options.
            else:
                self.assertEqual(len(cards), len(expected))
                for option in expected.option_name:
                    self.assertTrue(any(option in card for card in cards))
        self.app.radio[0].set_value('TOP10 데모')
        self.run_app()
        self.assertEqual(len(self.app.selectbox[1].options), 10)


if __name__ == '__main__':
    unittest.main()

