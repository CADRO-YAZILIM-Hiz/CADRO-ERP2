"""Security-oriented tests for the deterministic sandbox e-document adapter."""

from __future__ import annotations

import unittest

from erpnext.regional.turkey.example_adapter import ExampleEInvoiceAdapter
from erpnext.regional.turkey.e_document_contract import DocumentStatus, validate_provider_url


class TestExampleEInvoiceAdapter(unittest.TestCase):
    def test_provider_url_requires_https_except_local_test(self):
        self.assertEqual(validate_provider_url("https://sandbox.example.com/"), "https://sandbox.example.com")
        self.assertEqual(validate_provider_url("http://localhost:8080", production_mode=False), "http://localhost:8080")
        with self.assertRaises(Exception):
            validate_provider_url("http://provider.example.com", production_mode=True)
        with self.assertRaises(Exception):
            validate_provider_url("https://user:password@provider.example.com", production_mode=False)

    def test_send_and_status_follow_the_contract(self):
        adapter = ExampleEInvoiceAdapter(api_key="sandbox-secret")
        correlation_id = adapter.send({"name": "SI-TEST-001", "grand_total": 100})

        self.assertTrue(correlation_id.startswith("EXAMPLE-"))
        self.assertEqual(adapter.status(correlation_id), DocumentStatus.PROCESSING)
        self.assertIsNone(adapter.download_pdf(correlation_id))
        self.assertIsNone(adapter.download_ubl("unknown-correlation"))

    def test_unknown_or_unaccepted_documents_cannot_be_cancelled(self):
        adapter = ExampleEInvoiceAdapter(api_key="sandbox-secret")
        with self.assertRaisesRegex(ValueError, "Unknown correlation ID"):
            adapter.cancel("unknown-correlation")

        correlation_id = adapter.send({"name": "SI-TEST-002"})
        with self.assertRaisesRegex(ValueError, "Cannot cancel invoice"):
            adapter.cancel(correlation_id)

    def test_credentials_are_not_in_adapter_outputs(self):
        secret = "sandbox-secret-that-must-not-leak"
        adapter = ExampleEInvoiceAdapter(api_key=secret)
        correlation_id = adapter.send({"name": "SI-TEST-003"})

        self.assertNotIn(secret, correlation_id)
        self.assertNotIn(secret, repr(adapter._store))
