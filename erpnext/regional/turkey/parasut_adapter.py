# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""Parasut API adapter for Turkish e-document compliance.

Implements the EInvoice and EDespatch abstract contracts using Parasut REST API.
Parasut is a widely-used Turkish accounting platform that provides e-invoice
integration as an e-document service provider.

API Reference:
    https://apidocs.parasut.com/

Sandbox:
    https://api.parasut.com/v4/{company_id}

Production:
    Same base URL; determined by the API key type (live vs test).

IMPORTANT: This adapter MUST be validated by a certified fiscal consultant
before use with real e-documents. Parasut API tokens and company IDs must
never be stored in source code.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import frappe

from erpnext.regional.turkey.e_document_contract import (
	DocumentStatus,
	EDespatch,
	EInvoice,
)

logger = logging.getLogger(__name__)

# API configuration
PARASUT_TIMEOUT = 30  # seconds
PARASUT_MAX_RETRIES = 3
PARASUT_RETRY_DELAY = 2  # seconds, doubled after each retry
PARASUT_SANDBOX = "https://api.parasut.com/v4"


class ParasutEInvoiceAdapter(EInvoice):
	"""Parasut e-invoice adapter.

	Uses Parasut REST API to send e-invoices, e-archive invoices, and poll
	their status. The adapter is stateless — all state is managed by the
	CADRO EDocument Log (e_document_queue.py).
	"""

	def __init__(self, api_key: str = "", base_url: str = "") -> None:
		"""Initialize the adapter.

		Args:
		    api_key: Parasut API token (from GIB EBelge Settings provider_api_key).
		    base_url: Parasut API base URL (from GIB EBelge Settings provider_api_url).
		              If empty, defaults to the sandbox URL.
		"""
		self._api_key = api_key
		self._base_url = (base_url or PARASUT_SANDBOX).rstrip("/")

		if not self._api_key:
			logger.warning("Parasut adapter: no API key configured, using sandbox mode")

	# ------------------------------------------------------------------
	# EInvoice abstract method implementations
	# ------------------------------------------------------------------

	def send(self, invoice_doc: dict[str, Any]) -> str:
		"""Submit an invoice to Parasut e-invoice API.

		Args:
		    invoice_doc: Invoice data dict as built by send_einvoice() in
		                 e_document_contract.py.

		Returns:
		    Parasut correlation ID (e-invoice record ID).

		Raises:
		    RuntimeError: If the API call fails after all retries.
		"""
		correlation_id = f"PARASUT-{uuid.uuid4().hex[:12].upper()}"
		payload = self._build_einvoice_payload(invoice_doc)
		digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]

		logger.info(
			"Parasut send: digest=%s customer=%s amount=%s",
			digest,
			invoice_doc.get("customer_name", ""),
			invoice_doc.get("grand_total", 0),
		)

		endpoint = f"{self._base_url}/e_invoices"
		response = self._request("POST", endpoint, json_data=payload, retry=False)

		parasut_id = response.get("data", {}).get("id", "")
		if not parasut_id:
			logger.error("Parasut response did not contain a provider ID")
			raise RuntimeError("Parasut response did not contain data.id")

		logger.info("Parasut e-invoice created: parasut_id=%s correlation_id=%s", parasut_id, correlation_id)
		return parasut_id

	def cancel(self, correlation_id: str) -> str:
		"""Request cancellation of a previously accepted e-invoice.

		Returns a new correlation ID for the cancellation request.
		"""
		endpoint = f"{self._base_url}/e_invoices/{correlation_id}/cancel"
		self._request("POST", endpoint)

		cancel_id = f"CANCEL-{uuid.uuid4().hex[:8].upper()}"
		logger.info("Parasut cancel: correlation_id=%s cancel_id=%s", correlation_id, cancel_id)
		return cancel_id

	def status(self, correlation_id: str) -> DocumentStatus:
		"""Poll the current status of an e-invoice from Parasut.

		Parasut status mapping:
		    draft       → QUEUED
		    sent        → PROCESSING
		    accepted    → ACCEPTED
		    rejected    → REJECTED
		    cancelled   → CANCELLED
		    error       → FAILED
		"""
		endpoint = f"{self._base_url}/e_invoices/{correlation_id}"
		try:
			response = self._request("GET", endpoint)
		except Exception as exc:
			logger.error("Parasut status poll failed: %s", exc)
			return DocumentStatus.FAILED

		parasut_status = response.get("data", {}).get("attributes", {}).get("status", "").lower()
		return _map_parasut_status(parasut_status)

	def download_pdf(self, correlation_id: str) -> bytes | None:
		"""Download the signed/stamped PDF from Parasut."""
		endpoint = f"{self._base_url}/e_invoices/{correlation_id}/pdf"
		return self._request_raw("GET", endpoint)

	def download_ubl(self, correlation_id: str) -> bytes | None:
		"""Download the UBL-TR XML from Parasut."""
		endpoint = f"{self._base_url}/e_invoices/{correlation_id}"
		response = self._request("GET", endpoint)
		ubl_xml = response.get("data", {}).get("attributes", {}).get("ubl_xml", "")
		if ubl_xml:
			return ubl_xml.encode("utf-8")
		return None

	# ------------------------------------------------------------------
	# Private helpers
	# ------------------------------------------------------------------

	def _build_einvoice_payload(self, invoice_doc: dict[str, Any]) -> dict[str, Any]:
		"""Build the JSON payload for Parasut e-invoice API.

		Parasut expected structure (simplified):
		{
		    "data": {
		        "type": "e_invoices",
		        "attributes": {
		            "invoice_number": "FAT-2026-00001",
		            "invoice_date": "2026-11-29",
		            "invoice_type": "SATIS",
		            "customer_name": "...",
		            "customer_tax_number": "...",
		            "items": [...],
		            "total": 1000.00,
		            "currency": "TRY",
		            "note": "..."
		        }
		    }
		}
		"""
		is_return = invoice_doc.get("is_return", False)
		invoice_type = "IADE" if is_return else "SATIS"

		items = invoice_doc.get("items", [])
		payload_items = []
		vat_accounts = self._get_vat_account_heads(invoice_doc)
		invoice_tax_rates = self._get_invoice_tax_rates(invoice_doc)
		for item in items:
			payload_items.append(
				{
					"item_code": item.get("item_name", ""),
					"description": item.get("item_name", ""),
					"quantity": float(item.get("qty", 0)),
					"unit_price": float(item.get("rate", 0)),
					"amount": float(item.get("amount", 0)),
					"tax_rate": self._resolve_item_tax_rate(
						item, invoice_doc, vat_accounts, invoice_tax_rates
					),
				}
			)

		return {
			"data": {
				"type": "e_invoices",
				"attributes": {
					"invoice_number": invoice_doc.get("name", ""),
					"invoice_date": str(invoice_doc.get("posting_date", "")),
					"invoice_type": invoice_type,
					"customer_name": invoice_doc.get("customer_name", ""),
					"customer_tax_number": invoice_doc.get("customer_tax_id", ""),
					"company_tax_number": invoice_doc.get("company_tax_id", ""),
					"items": payload_items,
					"total": float(invoice_doc.get("grand_total", 0)),
					"net_total": float(invoice_doc.get("net_total", 0)),
					"tax_total": float(invoice_doc.get("total_taxes_and_charges", 0)),
					"currency": invoice_doc.get("currency", "TRY"),
					"note": f"CADRO ERP - {invoice_doc.get('company', '')}",
				},
			}
		}

	@classmethod
	def _resolve_item_tax_rate(
		cls,
		item: dict[str, Any],
		invoice_doc: dict[str, Any],
		vat_accounts: set[str],
		invoice_tax_rates: set[float],
	) -> float | None:
		"""Resolve an item VAT override before requiring an unambiguous fallback."""

		def get_fallback() -> float:
			return cls._resolve_invoice_tax_rate(invoice_doc)

		for raw_value in (item.get("item_tax_rate"), item.get("tax_rate")):
			if raw_value in (None, "", {}, "{}"):
				continue
			if isinstance(raw_value, str):
				try:
					raw_value = json.loads(raw_value)
				except (TypeError, ValueError, json.JSONDecodeError):
					return 0.0
			if isinstance(raw_value, int | float):
				if len(invoice_tax_rates) > 1 and not vat_accounts:
					return float(raw_value)
				if len(invoice_tax_rates) > 1 and len(vat_accounts) > 1:
					raise frappe.ValidationError(
						frappe._("Birden fazla KDV oranı için item tax mapping gereklidir.")
					)
				return float(raw_value)
			if not isinstance(raw_value, dict):
				raise frappe.ValidationError(frappe._("Item tax mapping geçersiz."))
			tax_rows = invoice_doc.get("taxes") or []
			metadata_rows = [row for row in tax_rows if row.get("account_head")]
			account_keyed = len(metadata_rows) == len(tax_rows) and any(
				row.get("account_head") in raw_value for row in metadata_rows
			)
			if account_keyed:
				unknown_vat_rows = [
					row
					for row in metadata_rows
					if row.get("is_vat") is None
					and not row.get("is_tax_withholding_account")
					and row.get("charge_type") not in ("Actual", "On Item Quantity")
				]
				if unknown_vat_rows:
					raise frappe.ValidationError(
						frappe._(
							"KDV sınıflandırılamayan vergi hesabı var. Account hesap numarası veya is_vat belirtilmelidir."
						)
					)
				# ERPNext uses an item override only for its matching account. An
				# absent account keeps the invoice row's rate; N/A applies no VAT.
				applied_vat_rows = [
					row
					for row in metadata_rows
					if row.get("is_vat") == 1 and raw_value.get(row.get("account_head")) != "N/A"
				]
				if len(applied_vat_rows) > 1:
					raise frappe.ValidationError(
						frappe._("Birden fazla uygulanabilir KDV satırı tek Paraşüt oranına indirgenemez.")
					)
				rates = set()
				for account in vat_accounts:
					if raw_value.get(account) == "N/A":
						continue
					value = raw_value.get(account)
					if value is None:
						rows = [row for row in metadata_rows if row.get("account_head") == account]
						if len({row.get("tax_rate") for row in rows}) > 1:
							raise frappe.ValidationError(
								frappe._(
									"Aynı KDV hesabı için birden fazla oran tek Paraşüt oranına indirgenemez."
								)
							)
						value = rows[0].get("tax_rate") if rows else None
					rate = cls._normalize_item_tax_rate(value, None)
					if rate is None:
						return get_fallback()
					rates.add(float(rate))
				if len(rates) > 1:
					raise frappe.ValidationError(
						frappe._("Birden fazla KDV hesabı için item tax oranı çözümlenemez.")
					)
				return next(iter(rates), 0.0)

			if metadata_rows and any(
				row.get("is_vat") is None
				and not row.get("is_tax_withholding_account")
				and row.get("charge_type") not in ("Actual", "On Item Quantity")
				for row in metadata_rows
			):
				raise frappe.ValidationError(
					frappe._(
						"KDV sınıflandırılamayan vergi hesabı var. Account hesap numarası veya is_vat belirtilmelidir."
					)
				)
			known_non_vat = {row.get("account_head") for row in metadata_rows if not row.get("is_vat")}
			if set(raw_value).issubset(known_non_vat):
				return 0.0
			if vat_accounts:
				return get_fallback()
			if len(raw_value) > 1:
				raise frappe.ValidationError(
					frappe._("KDV hesabı bilgisi olmadan çok hesaplı item tax mapping çözümlenemez.")
				)
			if raw_value:
				value = next(iter(raw_value.values()))
				if value == "N/A":
					return 0.0
				if value is None:
					return get_fallback()
				if isinstance(value, int | float):
					return float(value)
				rate = cls._normalize_item_tax_rate(value, None)
				if isinstance(rate, int | float):
					return rate
				return get_fallback()
			continue
		return get_fallback()

	@staticmethod
	def _get_vat_account_heads(invoice_doc: dict[str, Any]) -> set[str]:
		return {
			row.get("account_head")
			for row in invoice_doc.get("taxes") or []
			if row.get("account_head")
			and row.get("is_vat") == 1
			and not row.get("is_tax_withholding_account")
			and row.get("charge_type") not in ("Actual", "On Item Quantity")
		}

	@staticmethod
	def _normalize_item_tax_rate(value: Any, fallback: float = 0.0) -> float | None:
		"""Return N/A as an unresolved rate instead of treating it as a numeric tax."""
		if value == "N/A":
			return None
		if value in (None, ""):
			return fallback
		if isinstance(value, int | float):
			return float(value)
		if isinstance(value, str):
			try:
				value = json.loads(value)
			except (TypeError, ValueError, json.JSONDecodeError):
				return fallback
		return float(value) if isinstance(value, int | float) else fallback

	@staticmethod
	def _get_invoice_tax_rates(invoice_doc: dict[str, Any]) -> set[float]:
		return {
			float(row.get("tax_rate"))
			for row in invoice_doc.get("taxes") or []
			if row.get("tax_rate") is not None
			and row.get("is_vat") == 1
			and not row.get("is_tax_withholding_account")
			and row.get("charge_type") not in ("Actual", "On Item Quantity")
		}

	@classmethod
	def _resolve_invoice_tax_rate(cls, invoice_doc: dict[str, Any]) -> float:
		if any(
			row.get("is_vat") is None
			and not row.get("is_tax_withholding_account")
			and row.get("charge_type") not in ("Actual", "On Item Quantity")
			for row in invoice_doc.get("taxes") or []
		):
			raise frappe.ValidationError(
				frappe._(
					"KDV sınıflandırılamayan vergi hesabı var. Account hesap numarası veya is_vat belirtilmelidir."
				)
			)
		vat_rows = [
			row
			for row in invoice_doc.get("taxes") or []
			if row.get("is_vat") == 1
			and not row.get("is_tax_withholding_account")
			and row.get("charge_type") not in ("Actual", "On Item Quantity")
		]
		if len(vat_rows) > 1:
			raise frappe.ValidationError(
				frappe._("Birden fazla uygulanabilir KDV satırı tek Paraşüt oranına indirgenemez.")
			)
		return float(vat_rows[0].get("tax_rate", 0.0)) if vat_rows else 0.0

	def _request(self, method: str, url: str, json_data: dict | None = None, retry: bool = True) -> dict:
		"""Make an authenticated HTTP request to Parasut API with retries."""
		headers = {
			"Authorization": f"Bearer {self._api_key}",
			"Content-Type": "application/json",
			"Accept": "application/json",
		}

		max_attempts = PARASUT_MAX_RETRIES if retry else 1
		for attempt in range(max_attempts):
			try:
				import urllib.error
				import urllib.request

				req = urllib.request.Request(url, method=method, headers=headers)
				if json_data is not None:
					req.data = json.dumps(json_data).encode("utf-8")

				with urllib.request.urlopen(req, timeout=PARASUT_TIMEOUT) as resp:
					body = resp.read().decode("utf-8")
					return json.loads(body) if body else {}

			except urllib.error.HTTPError as e:
				logger.error("Parasut HTTP %s response body suppressed", e.code)
				if e.code in (401, 403, 404, 422):
					raise RuntimeError(f"Parasut API error {e.code}") from None
			except Exception as e:
				logger.error("Parasut request attempt %d failed: %s", attempt + 1, type(e).__name__)

			if attempt < max_attempts - 1:
				delay = PARASUT_RETRY_DELAY * (2**attempt)
				time.sleep(delay)

		raise RuntimeError(
			f"Parasut API unreachable after {max_attempts} {'attempt' if max_attempts == 1 else 'attempts'}"
		) from None

	def _request_raw(self, method: str, url: str) -> bytes | None:
		"""Make a request expecting raw bytes (e.g., PDF download)."""
		headers = {
			"Authorization": f"Bearer {self._api_key}",
			"Accept": "application/pdf",
		}
		try:
			import urllib.error
			import urllib.request

			req = urllib.request.Request(url, method=method, headers=headers)
			with urllib.request.urlopen(req, timeout=PARASUT_TIMEOUT) as resp:
				return resp.read()
		except urllib.error.HTTPError as e:
			if e.code == 404:
				return None
			logger.warning("Parasut download failed with HTTP %s", e.code)
			raise RuntimeError(f"Parasut PDF download error {e.code}") from None
		except Exception as e:
			logger.warning("Parasut download failed: %s", type(e).__name__)
			return None


class ParasutEArsivAdapter(EInvoice):
	"""Parasut e-archive invoice adapter.

	E-archive invoices use the same Parasut e-invoice endpoint with
	a different document type indicator. They are not sent to GIB
	immediately but are reported periodically.
	"""

	def __init__(self, api_key: str = "", base_url: str = "") -> None:
		self._inner = ParasutEInvoiceAdapter(api_key=api_key, base_url=base_url)

	def send(self, invoice_doc: dict[str, Any]) -> str:
		"""Submit an e-archive invoice through Parasut."""
		# Parasut uses the same endpoint for e-archive; the API key scope
		# determines whether it's e-invoice or e-archive.
		cid = self._inner.send(invoice_doc)
		logger.info("Parasut e-archive sent: correlation_id=%s", cid)
		return cid

	def cancel(self, correlation_id: str) -> str:
		return self._inner.cancel(correlation_id)

	def status(self, correlation_id: str) -> DocumentStatus:
		return self._inner.status(correlation_id)

	def download_pdf(self, correlation_id: str) -> bytes | None:
		return self._inner.download_pdf(correlation_id)

	def download_ubl(self, correlation_id: str) -> bytes | None:
		return self._inner.download_ubl(correlation_id)


class ParasutEIrsaliyeAdapter(EDespatch):
	"""Parasut e-irsaliye (e-despatch) adapter."""

	def __init__(self, api_key: str = "", base_url: str = "") -> None:
		self._api_key = api_key
		self._base_url = (base_url or PARASUT_SANDBOX).rstrip("/")

	def send(self, despatch_doc: dict[str, Any]) -> str:
		"""Submit an e-irsaliye through Parasut."""
		correlation_id = f"DESPATCH-{uuid.uuid4().hex[:12].upper()}"

		payload = {
			"data": {
				"type": "e_despatches",
				"attributes": {
					"despatch_number": despatch_doc.get("name", ""),
					"despatch_date": str(despatch_doc.get("posting_date", "")),
					"sender_name": despatch_doc.get("company", ""),
					"receiver_name": despatch_doc.get("customer_name", ""),
					"receiver_tax_number": despatch_doc.get("customer_tax_id", ""),
					"items": [
						{
							"item_code": item.get("item_name", ""),
							"quantity": float(item.get("qty", 0)),
						}
						for item in despatch_doc.get("items", [])
					],
				},
			}
		}

		endpoint = f"{self._base_url}/e_despatches"
		response = self._request("POST", endpoint, json_data=payload)
		parasut_id = response.get("data", {}).get("id", "")
		logger.info("Parasut e-irsaliye sent: parasut_id=%s correlation_id=%s", parasut_id, correlation_id)
		return correlation_id

	def status(self, correlation_id: str) -> DocumentStatus:
		"""Poll the status of an e-irsaliye."""
		endpoint = f"{self._base_url}/e_despatches/{correlation_id}"
		try:
			response = self._request("GET", endpoint)
		except Exception as exc:
			logger.error("Parasut despatch status poll failed: %s", exc)
			return DocumentStatus.FAILED

		parasut_status = response.get("data", {}).get("attributes", {}).get("status", "").lower()
		return _map_parasut_status(parasut_status)

	def _request(self, method: str, url: str, json_data: dict | None = None) -> dict:
		"""Make an authenticated HTTP request to Parasut API."""
		headers = {
			"Authorization": f"Bearer {self._api_key}",
			"Content-Type": "application/json",
			"Accept": "application/json",
		}
		import urllib.error
		import urllib.request

		req = urllib.request.Request(url, method=method, headers=headers)
		if json_data is not None:
			req.data = json.dumps(json_data).encode("utf-8")

		with urllib.request.urlopen(req, timeout=PARASUT_TIMEOUT) as resp:
			body = resp.read().decode("utf-8")
			return json.loads(body) if body else {}


# ------------------------------------------------------------------
# Status mapping
# ------------------------------------------------------------------


def _map_parasut_status(parasut_status: str) -> DocumentStatus:
	"""Map Parasut API status strings to CADRO DocumentStatus enum."""
	mapping: dict[str, DocumentStatus] = {
		"draft": DocumentStatus.QUEUED,
		"waiting": DocumentStatus.QUEUED,
		"queued": DocumentStatus.QUEUED,
		"sent": DocumentStatus.PROCESSING,
		"processing": DocumentStatus.PROCESSING,
		"accepted": DocumentStatus.ACCEPTED,
		"approved": DocumentStatus.ACCEPTED,
		"rejected": DocumentStatus.REJECTED,
		"denied": DocumentStatus.REJECTED,
		"cancelled": DocumentStatus.CANCELLED,
		"canceled": DocumentStatus.CANCELLED,
		"error": DocumentStatus.FAILED,
		"failed": DocumentStatus.FAILED,
	}
	result = mapping.get(parasut_status, DocumentStatus.PROCESSING)
	logger.debug("Parasut status mapping: '%s' → %s", parasut_status, result.value)
	return result
