"""Tests for Turkish VAT refund entitlement calculations."""

from __future__ import annotations

import unittest


class TestKdvIadeCalculation(unittest.TestCase):
    def test_refund_entitlement_is_output_vat_minus_input_vat_floor_zero(self):
        from erpnext.regional.turkey.kdv_iade import calculate_refund_entitlement

        result = calculate_refund_entitlement(
            output_vat=12000,
            input_vat=7000,
            prior_refunds=1000,
            requested_refund=5000,
        )
        self.assertEqual(result["gross_entitlement"], 5000)
        self.assertEqual(result["available_entitlement"], 4000)
        self.assertEqual(result["approved_amount"], 4000)

    def test_refund_cannot_be_negative_or_exceed_available_entitlement(self):
        from erpnext.regional.turkey.kdv_iade import calculate_refund_entitlement

        result = calculate_refund_entitlement(
            output_vat=5000,
            input_vat=8000,
            prior_refunds=0,
            requested_refund=1000,
        )
        self.assertEqual(result["gross_entitlement"], 0)
        self.assertEqual(result["available_entitlement"], 0)
        self.assertEqual(result["approved_amount"], 0)

    def test_invalid_money_values_are_rejected(self):
        from erpnext.regional.turkey.kdv_iade import KdvIadeError, calculate_refund_entitlement

        with self.assertRaises(KdvIadeError):
            calculate_refund_entitlement(-1, 100, 0, 0)

    def test_status_transition_allows_only_declared_sequence(self):
        from erpnext.regional.turkey.kdv_iade import KdvIadeError, transition_status

        self.assertEqual(transition_status("Taslak", "İncelemede"), "İncelemede")
        self.assertEqual(transition_status("İncelemede", "Onaylandı"), "Onaylandı")
        self.assertEqual(transition_status("Onaylandı", "Mahsup Edildi"), "Mahsup Edildi")
        with self.assertRaises(KdvIadeError):
            transition_status("Taslak", "Mahsup Edildi")
