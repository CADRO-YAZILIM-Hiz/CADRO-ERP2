"""Provider-independent e-document adapter contract for Turkish fiscal compliance.

This module defines the interface that every e-belge / e-fatura provider
integration must implement.  No provider-specific logic, API keys or URLs
belong here — those live in their own adapter package.

IMPORTANT: This contract does NOT claim official GİB compliance.  Every
implementation must be validated by a certified fiscal consultant before
use with real e-documents.
"""

from __future__ import annotations

import abc
import enum
from typing import Any
from urllib.parse import urlparse

import frappe


class DocumentDirection(str, enum.Enum):
	"""Whether the e-document is sent or received."""

	OUTBOUND = "outbound"
	INBOUND = "inbound"


class DocumentType(str, enum.Enum):
	"""Turkish e-document types supported by the contract."""

	E_FATURA = "e-fatura"
	E_ARSIV = "e-arsiv"
	E_IRSALIYE = "e-irsaliye"
	E_DEFTER = "e-defter"


class DocumentStatus(str, enum.Enum):
	"""Life-cycle states an e-document can be in."""

	DRAFT = "draft"  # preparing, not yet submitted to provider
	QUEUED = "queued"  # submitted, waiting for provider processing
	PROCESSING = "processing"  # provider is enriching / signing
	ACCEPTED = "accepted"  # successfully delivered / registered
	REJECTED = "rejected"  # provider or GİB rejected
	CANCELLED = "cancelled"  # successfully cancelled after acceptance
	FAILED = "failed"  # unrecoverable technical error


# Allowed status changes. Everything else is rejected, so an auditor can rely on the log.
VALID_TRANSITIONS: dict[DocumentStatus, set[DocumentStatus]] = {
	DocumentStatus.DRAFT: {DocumentStatus.QUEUED},
	DocumentStatus.QUEUED: {DocumentStatus.PROCESSING, DocumentStatus.FAILED},
	DocumentStatus.PROCESSING: {DocumentStatus.ACCEPTED, DocumentStatus.REJECTED, DocumentStatus.FAILED},
	DocumentStatus.ACCEPTED: {DocumentStatus.CANCELLED},
	DocumentStatus.REJECTED: {DocumentStatus.QUEUED},
	DocumentStatus.CANCELLED: set(),
	DocumentStatus.FAILED: {DocumentStatus.QUEUED},
}


def can_transition(current: str, new: str) -> bool:
	"""True if a log may move from status ``current`` to ``new`` (plain strings or enum values)."""
	try:
		return DocumentStatus(new) in VALID_TRANSITIONS[DocumentStatus(current)]
	except (ValueError, KeyError):
		return False


class EInvoice(abc.ABC):
	"""Abstract e-fatura / e-arsiv invoice adapter."""

	@abc.abstractmethod
	def send(self, invoice_doc: dict[str, Any]) -> str:
		"""Submit an invoice to the e-document provider.

		Returns the provider's correlation ID.  The caller is responsible
		for recording this ID and polling for the final status.
		"""

	@abc.abstractmethod
	def cancel(self, correlation_id: str) -> str:
		"""Request cancellation of a previously accepted e-invoice.

		Returns a new correlation ID for the cancellation request.
		"""

	@abc.abstractmethod
	def status(self, correlation_id: str) -> DocumentStatus:
		"""Poll the current status of an e-invoice from its correlation ID."""

	@abc.abstractmethod
	def download_pdf(self, correlation_id: str) -> bytes | None:
		"""Download the signed / stamped PDF (when available)."""

	@abc.abstractmethod
	def download_ubl(self, correlation_id: str) -> bytes | None:
		"""Download the UBL-TR XML representation."""


class EDespatch(abc.ABC):
	"""Abstract e-irsaliye adapter."""

	@abc.abstractmethod
	def send(self, despatch_doc: dict[str, Any]) -> str:
		"""Submit an e-irsaliye."""

	@abc.abstractmethod
	def status(self, correlation_id: str) -> DocumentStatus:
		"""Poll the status."""


class ELedger(abc.ABC):
	"""Abstract e-defter adapter."""

	@abc.abstractmethod
	def submit(self, period: str, data: bytes) -> str:
		"""Submit e-defter data for a fiscal period (YYYYMM)."""

	@abc.abstractmethod
	def status(self, correlation_id: str) -> DocumentStatus:
		"""Poll the status."""


# Registry of provider adapters.  At Phase 4 only the interface is defined;
# a concrete provider is selected before Phase 4 acceptance.
ADAPTERS: dict[str, EInvoice | EDespatch | ELedger] = {}


def get_einvoice_adapter() -> EInvoice:
	"""Seçili e-fatura adaptörünü döndür (GİB ayarlarına göre).

	GIB EBelge Settings'te seçili adaptör tipine göre uygun sınıfı döndürür.
	Varsayılan: GIB Özel Entegrasyon.

	Returns:
	        EInvoice implementasyonu (sağlayıcıya özel adapter)
	"""
	adaptor_type = _get_gib_setting("adaptor_type", "GIB")
	is_arsiv = _get_gib_setting("is_e_arsiv", False)
	api_key = _get_gib_setting("provider_api_key", "")
	api_url = (
		validate_provider_url(
			_get_gib_setting("provider_api_url", ""),
			production_mode=bool(_get_gib_setting("production_mode", False)),
		)
		if _get_gib_setting("provider_api_url", "")
		else ""
	)

	if adaptor_type == "Parasut":
		from erpnext.regional.turkey.parasut_adapter import ParasutEArsivAdapter, ParasutEInvoiceAdapter

		if is_arsiv:
			return ParasutEArsivAdapter(api_key=api_key, base_url=api_url)
		return ParasutEInvoiceAdapter(api_key=api_key, base_url=api_url)

	if adaptor_type == "Logo":
		from erpnext.regional.turkey.logo_adapter import LogoEArsivAdapter, LogoEInvoiceAdapter

		if is_arsiv:
			return LogoEArsivAdapter(api_key=api_key, base_url=api_url)
		return LogoEInvoiceAdapter(api_key=api_key, base_url=api_url)

	if adaptor_type == "Uyumsoft":
		from erpnext.regional.turkey.logo_adapter import UyumsoftEInvoiceAdapter

		return UyumsoftEInvoiceAdapter(api_key=api_key, base_url=api_url)

	# Default: GIB
	from erpnext.regional.turkey.gib_adapter import (
		GIBEArsivAdapter,
		GIBEInvoiceAdapter,
	)

	if is_arsiv:
		return GIBEArsivAdapter()
	return GIBEInvoiceAdapter()


def get_edespatched_adapter() -> EDespatch:
	"""Seçili e-irsaliye adaptörünü döndür."""
	adaptor_type = _get_gib_setting("adaptor_type", "GIB")
	api_key = _get_gib_setting("provider_api_key", "")
	api_url = _get_gib_setting("provider_api_url", "")

	if adaptor_type == "Parasut":
		from erpnext.regional.turkey.parasut_adapter import ParasutEIrsaliyeAdapter

		return ParasutEIrsaliyeAdapter(api_key=api_key, base_url=api_url)

	from erpnext.regional.turkey.gib_adapter import GIBEIrsaliyeAdapter

	return GIBEIrsaliyeAdapter()


def get_eledger_adapter() -> ELedger:
	"""Seçili e-defter adaptörünü döndür."""
	from erpnext.regional.turkey.gib_adapter import GIBEDefterAdapter

	return GIBEDefterAdapter()


def build_einvoice_invoice_data(si) -> dict:
	"""Sales Invoice'den GIB adapter'a gereken invoice_data sözlüğünü oluştur."""
	data = {
		"name": si.name,
		"posting_date": str(si.posting_date),
		"currency": si.currency or "TRY",
		"company": si.company,
		"customer": si.customer,
		"customer_name": si.customer_name,
		"net_total": si.net_total,
		"grand_total": si.grand_total,
		"total_taxes_and_charges": si.total_taxes_and_charges,
		"discount_amount": getattr(si, "discount_amount", 0),
		"base_discount_amount": getattr(si, "base_discount_amount", 0),
		"additional_discount_percentage": getattr(si, "additional_discount_percentage", 0),
		"apply_discount_on": getattr(si, "apply_discount_on", None),
		"is_cash_or_non_trade_discount": getattr(si, "is_cash_or_non_trade_discount", 0),
		"payment_terms_template": getattr(si, "payment_terms_template", None),
		"company_tax_id": frappe.db.get_value("Company", si.company, "tax_id"),
		"customer_tax_id": frappe.db.get_value("Customer", si.customer, "tax_id"),
		"is_return": si.is_return,
		"items": [
			{
				"item_name": item.item_name or item.item_code,
				"qty": item.qty,
				"rate": item.rate,
				"amount": item.amount,
				"net_amount": getattr(item, "net_amount", None),
				"net_rate": getattr(item, "net_rate", None),
				"item_tax_rate": getattr(item, "item_tax_rate", None),
			}
			for item in si.items
		],
		"taxes": [
			{
				"tax_rate": getattr(tax, "tax_rate", getattr(tax, "rate", 0)),
				"tax_amount": tax.tax_amount,
				"tax_amount_after_discount_amount": getattr(tax, "tax_amount_after_discount_amount", None),
				"is_vat": getattr(tax, "is_vat", None),
				"tax_type": getattr(tax, "tax_type", None),
				"charge_type": getattr(tax, "charge_type", None),
				"account_head": getattr(tax, "account_head", None),
				"description": getattr(tax, "description", None),
				"is_tax_withholding_account": getattr(tax, "is_tax_withholding_account", 0),
				"is_charge": getattr(tax, "is_charge", 0),
				"tax_type_code": getattr(tax, "tax_type_code", None),
			}
			for tax in si.taxes
			if tax.tax_amount != 0
		]
		if hasattr(si, "taxes")
		else [],
	}
	# is_vat belongs to the tax row, not the Sales Invoice. Preserve both
	# explicit 0 and 1 values: only missing markers need Account chart inference.
	account_heads = [
		row["account_head"] for row in data["taxes"] if row.get("is_vat") is None and row.get("account_head")
	]
	accounts = (
		{
			account.name: account
			for account in frappe.get_all(
				"Account",
				filters={
					"company": si.company,
					"name": ["in", account_heads],
					"account_type": "Tax",
				},
				fields=["name", "account_number", "account_type"],
			)
		}
		if account_heads
		else {}
	)
	for row in data["taxes"]:
		account = accounts.get(row.get("account_head"))
		account_number = (account.account_number if account else None) or ""
		if row.get("is_vat") is None and account_number:
			row["is_vat"] = int(account_number.startswith(("190", "191", "192", "390", "391", "392")))

	for field in (
		"gib_invoice_type",
		"invoice_type_code",
		"invoice_type",
		"is_export",
		"is_tevkifat",
		"tevkifat",
		"withholding_category",
		"tax_withholding_category",
		"withholding_tax_base",
		"is_istisna",
		"istisna",
		"ozel_matrah",
		"is_special_tax_base",
		"withholding_tax_base",
		"withholding_tax_amount",
		"withholding_tax_rate",
		"tax_exemption_reason_code",
		"exemption_reason_code",
		"istisna_reason_code",
	):
		if si.meta.has_field(field):
			data[field] = si.get(field)
	return data


@frappe.whitelist()
def send_einvoice(sales_invoice_name: str) -> dict:
	"""Bir Sales Invoice'i e-fatura olarak gönder.

	Args:
	        sales_invoice_name: Sales Invoice doküman adı

	Returns:
	        {"status": "...", "correlation_id": "...", "message": "..."}
	"""
	import frappe

	from erpnext.regional.turkey.e_document_queue import (
		create_log_entry,
		idempotent_send_log,
		transition_log,
	)

	if frappe.session.user == "Guest":
		frappe.throw(frappe._("E-belge göndermek için giriş yapmalısınız."), frappe.PermissionError)

	# Resolve and authorize the document before idempotency lookup; otherwise a user
	# could probe whether another company's invoice was already sent.
	si = frappe.get_doc("Sales Invoice", sales_invoice_name)
	if not frappe.has_permission("Sales Invoice", "read", doc=si):
		frappe.throw(frappe._("Bu faturayı e-belge olarak göndermeye yetkiniz yok."), frappe.PermissionError)
	if not frappe.has_permission("Company", "read", doc=si.company):
		frappe.throw(frappe._("Bu şirket için e-belge göndermeye yetkiniz yok."), frappe.PermissionError)
	if si.docstatus != 1:
		frappe.throw(frappe._("Yalnızca onaylanmış faturalar e-fatura olarak gönderilebilir."))

	# Mükerrer gönderim kontrolü
	existing = idempotent_send_log("Sales Invoice", sales_invoice_name, "e-fatura")
	if existing:
		return {
			"status": "already_sent",
			"correlation_id": existing,
			"message": "Bu fatura zaten gönderilmiş.",
		}

	invoice_data = build_einvoice_invoice_data(si)

	# Kayıt oluştur
	log_name = create_log_entry("e-fatura", "outbound", "Sales Invoice", si.name)
	transition_log(log_name, DocumentStatus.QUEUED.value)

	try:
		# Adaptör ile gönder
		adapter = get_einvoice_adapter()
		correlation_id = adapter.send(invoice_data)
		transition_log(log_name, DocumentStatus.PROCESSING.value, correlation_id=correlation_id)

		# Durum sorgula
		gib_status = adapter.status(correlation_id)
		transition_log(
			log_name,
			gib_status.value,
			response={"gib_status": gib_status.value},
		)

		return {
			"status": gib_status.value,
			"correlation_id": correlation_id,
			"message": f"E-Fatura gönderildi, durum: {gib_status.value}",
		}
	except Exception as e:
		# Provider errors may contain URLs, credentials, request bodies or tracebacks.
		# Keep only the exception class in the user-visible fiscal log.
		transition_log(log_name, DocumentStatus.FAILED.value, error=type(e).__name__)
		return {
			"status": "failed",
			"correlation_id": "",
			"message": frappe._("E-belge sağlayıcısı işlemi tamamlayamadı."),
		}


def _get_gib_setting(field: str, default: Any = None) -> Any:
	"""GİB EBelge Settings'ten bir alan değeri oku."""
	try:
		if frappe.db.exists("DocType", "GIB EBelge Settings"):
			settings = frappe.get_single("GIB EBelge Settings")
			return getattr(settings, field, default)
	except Exception:
		pass
	return default


def validate_provider_url(url: str, production_mode: bool = False) -> str:
	"""Allow only HTTPS provider URLs; HTTP is permitted only for local tests."""
	parsed = urlparse((url or "").strip())
	if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
		frappe.throw(frappe._("Geçersiz sağlayıcı URL'si."), frappe.ValidationError)
	if parsed.scheme != "https" and not (
		not production_mode and parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
	):
		frappe.throw(frappe._("Üretim sağlayıcı URL'si HTTPS olmalıdır."), frappe.ValidationError)
	return url.rstrip("/")
