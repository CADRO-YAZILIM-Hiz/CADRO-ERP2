"""Tests for foreign exchange valuation calculations."""

from __future__ import annotations

import unittest


class TestDovizDegerleme(unittest.TestCase):
    def test_exchange_submit_requires_accounting_role(self):
        from erpnext.regional.turkey.doviz_degerleme import validate_exchange_submit_permission

        self.assertTrue(validate_exchange_submit_permission(["Mali Müşavir"]))
        self.assertTrue(validate_exchange_submit_permission(["System Manager"]))
        self.assertFalse(validate_exchange_submit_permission(["Muhasebe Uzmanı"]))
    def test_positive_rate_difference_is_gain(self):
        from erpnext.regional.turkey.doviz_degerleme import calculate_exchange_difference

        result = calculate_exchange_difference(1000, 30, 32)
        self.assertEqual(result["historical_tl"], 30000)
        self.assertEqual(result["valued_tl"], 32000)
        self.assertEqual(result["difference"], 2000)
        self.assertEqual(result["direction"], "gain")

    def test_negative_rate_difference_is_loss(self):
        from erpnext.regional.turkey.doviz_degerleme import calculate_exchange_difference

        result = calculate_exchange_difference(1000, 32, 30)
        self.assertEqual(result["difference"], -2000)
        self.assertEqual(result["direction"], "loss")

    def test_rate_precision_is_preserved_until_tl_rounding(self):
        from erpnext.regional.turkey.doviz_degerleme import calculate_exchange_difference

        result = calculate_exchange_difference(1000, 30.0040, 30.0049)
        self.assertEqual(result["historical_tl"], 30004.00)
        self.assertEqual(result["valued_tl"], 30004.90)
        self.assertEqual(result["difference"], 0.90)

    def test_invalid_currency_amount_or_rate_is_rejected(self):
        from erpnext.regional.turkey.doviz_degerleme import DovizDegerlemeError, calculate_exchange_difference

        with self.assertRaises(DovizDegerlemeError):
            calculate_exchange_difference(0, 30, 32)

    def test_exchange_journal_builder_requires_accounts(self):
        from erpnext.regional.turkey.doviz_degerleme import DovizDegerlemeError, build_exchange_journal_entry

        with self.assertRaises(DovizDegerlemeError):
            build_exchange_journal_entry(
                company="Faz 9 Bordro Company",
                valuation={"difference": 2000, "direction": "gain"},
                gain_account=None,
                loss_account=None,
                position_account=None,
            )

    def test_gain_exchange_journal_has_balanced_debit_credit_rows(self):
        from erpnext.regional.turkey.doviz_degerleme import build_exchange_journal_entry

        je = build_exchange_journal_entry(
            company="Faz 9 Bordro Company",
            valuation={"difference": 2000, "direction": "gain"},
            gain_account="Exchange Gain - F9BC",
            loss_account="Exchange Loss - F9BC",
            position_account="Cash - F9BC",
        )
        self.assertEqual(sum(row.debit_in_account_currency or 0 for row in je.accounts), 2000)
        self.assertEqual(sum(row.credit_in_account_currency or 0 for row in je.accounts), 2000)

    def test_loss_exchange_journal_has_balanced_debit_credit_rows(self):
        from erpnext.regional.turkey.doviz_degerleme import build_exchange_journal_entry

        je = build_exchange_journal_entry(
            company="Faz 9 Bordro Company",
            valuation={"difference": -2000, "direction": "loss"},
            gain_account="Exchange Gain - F9BC",
            loss_account="Exchange Loss - F9BC",
            position_account="Cash - F9BC",
        )
        self.assertEqual(sum(row.debit_in_account_currency or 0 for row in je.accounts), 2000)
        self.assertEqual(sum(row.credit_in_account_currency or 0 for row in je.accounts), 2000)

    def test_zero_exchange_difference_does_not_create_journal_entry(self):
        from erpnext.regional.turkey.doviz_degerleme import DovizDegerlemeError, build_exchange_journal_entry

        with self.assertRaises(DovizDegerlemeError):
            build_exchange_journal_entry(
                company="Faz 9 Bordro Company",
                valuation={"difference": 0, "direction": "none"},
                gain_account="Exchange Gain - F9BC",
                loss_account="Exchange Loss - F9BC",
                position_account="Cash - F9BC",
            )
