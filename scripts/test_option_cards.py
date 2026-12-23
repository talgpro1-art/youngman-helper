"""Synthetic fixtures for the Santa Fe pilot. Never load CDP records."""

from dataclasses import replace
from datetime import date
import unittest

from option_cards import OPTIONS, POWERTRAIN, PRICE_SHEET, SANTA_FE, TRIMS, Selection, card_html, santa_fe_panel
from scripts.option_selection import Delivery, summarize


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.today = date(2026, 12, 23)
        self.cohort = dict(through=self.today, generation=SANTA_FE, powertrain=POWERTRAIN,
                           trims=TRIMS, option="빌트인 캠 2 Plus")
        self.cam = Delivery("A", self.today, SANTA_FE, POWERTRAIN, "익스클루시브",
                            self.cohort["option"], orderable=True, standard=False, selected=True)
        self.rows = [
            self.cam,
            # B did not buy the 17-inch screen but could have ordered the combination.
            replace(self.cam, vehicle_key="B", selected=False),
            replace(self.cam, vehicle_key="C", trim="H-Pick"),
            replace(self.cam, vehicle_key="D", trim="H-Pick", selected=False),
        ]

    def test_two_trims_four_unique_deliveries(self):
        result = summarize(self.rows, **self.cohort)
        self.assertEqual(result, Selection(4, 2))
        self.assertEqual(result.rate, 0.5)
        self.assertEqual(result.label(), "최근 1년 출고 차량 4대 중 2대 선택")
        for trim in TRIMS:
            self.assertEqual(summarize(self.rows, **dict(self.cohort, trims=(trim,))), Selection(2, 1))

    def test_exclusions_and_duplicates_do_not_change_counts(self):
        exclusions = [
            dict(generation="싼타페"), dict(powertrain="하이브리드"), dict(trim="XRT"),
            dict(selected=None), dict(delivered_on=None), dict(option="다른 옵션"),
            dict(orderable=False), dict(orderable=None), dict(standard=True), dict(standard=None),
            dict(delivered_on=date(2025, 12, 23)), dict(delivered_on=date(2026, 12, 24)),
        ]
        extra = [replace(self.cam, vehicle_key=str(i), **fields) for i, fields in enumerate(exclusions)]
        extra += [self.cam, self.rows[1], replace(self.cam, vehicle_key="")]
        self.assertEqual(summarize(self.rows + extra, **self.cohort), Selection(4, 2))

    def test_calendar_boundaries_and_conflicts(self):
        first_day = replace(self.cam, delivered_on=date(2025, 12, 24))
        self.assertEqual(summarize([first_day], **self.cohort), Selection(1, 1))
        leap = dict(self.cohort, through=date(2024, 2, 29))
        rows = [replace(self.cam, delivered_on=date(2023, 2, 28)),
                replace(self.rows[1], delivered_on=date(2023, 3, 1))]
        self.assertEqual(summarize(rows, **leap), Selection(1, 0))
        conflict = replace(self.cam, selected=False)
        self.assertIsNone(summarize([self.cam, conflict, self.cam], **self.cohort).rate)

    def test_absent_or_invalid_aggregates_are_hidden(self):
        for counts in (None, Selection(0, 0), Selection(4, 5), Selection(5, -1), Selection(4, True)):
            self.assertNotIn("option-count", card_html(OPTIONS[0], counts))
        card = card_html(OPTIONS[0], Selection(4, 2))
        self.assertLess(card.index("consult-tip"), card.index("최근 1년 출고 차량 4대 중 2대 선택"))

    def test_gasoline_panel_has_prices_conditions_and_no_unapproved_metrics(self):
        panel = santa_fe_panel("test-rail")
        self.assertEqual(panel.count('class="consult-card"'), 6)
        for text in ("더 뉴 싼타페", "가솔린 2.5 터보", "익스클루시브", "총 145만 원", "단독 선택 불가",
                     "17인치 플레오스 필수", "플레오스 75만 원 + 캠 70만 원", "H-Pick",
                     "17인치 플레오스 기본 장착", "70만 원", PRICE_SHEET):
            self.assertIn(text, panel)
        self.assertTrue(PRICE_SHEET.endswith("/the-new-santafe_price.pdf#page=2"))
        for text in ("당사", "하이브리드", "최근 1년", "대 선택", "option-count", "%"):
            self.assertNotIn(text, panel)
