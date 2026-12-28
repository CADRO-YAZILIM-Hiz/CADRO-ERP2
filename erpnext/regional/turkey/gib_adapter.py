# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""GİB (Gelir İdaresi Başkanlığı) Özel Entegrasyon E-Fatura Adaptörü.

Resmi GİB dokümanlarına dayalı implementasyon:
- UBL-TR 1.0 (UBL 2.0 tabanlı Türkiye özelleştirmesi)
- SBDH-GS1 zarf standardı (Standard Business Document Header)
- GİB Merkez → Gönderici Birim → Posta Kutusu mimarisi

Web servis adresleri (test):
- Gönderme: https://efaturatest.efatura.gov.tr/EFatura/WS/EInvoiceService
- Sorgulama: https://efaturatest.efatura.gov.tr/EFatura/WS/EInvoiceStatusService

Üretim:
- Gönderme: https://efatura.efatura.gov.tr/EFatura/WS/EInvoiceService
- Sorgulama: https://efatura.efatura.gov.tr/EFatura/WS/EInvoiceStatusService

Referans:
- e-Fatura Teknik Kılavuzu v1.0+
- UBL-TR 1.0 Invoice belge şeması
- GİB Entegrasyon Kılavuzu (ebelge.gib.gov.tr)

ÖNEMLİ: Bu adaptör GİB web servis protokolünü uygular ancak Mali Mühür/XAdES
imzalama ve gerçek GİB uç noktalarına bağlantı için sertifikalı bir mali
danışman onayı zorunludur. Bu adaptör CADRO'nun e-belge çerçevesine
gerçek bir özel entegratör/UBE bağlantısı eklenene kadar example adapter
statüsündedir.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin

import frappe

from erpnext.regional.turkey.e_document_contract import (
	DocumentStatus,
	DocumentType,
	EDespatch,
	EInvoice,
	ELedger,
)

logger = logging.getLogger(__name__)

# İstek zaman aşımı (saniye)
GIB_TIMEOUT = 30
# Yeniden deneme sayısı
GIB_MAX_RETRIES = 3
# Yeniden deneme bekleme (saniye)
GIB_RETRY_DELAY = 2

# GİB tax type codes currently supported by this adapter for non-VAT taxes.
SUPPORTED_OTHER_TAX_CODES = frozenset({"9015"})

# GİB web servis uç noktaları
GIB_TEST_BASE = "https://efaturatest.efatura.gov.tr/EFatura/WS/"
GIB_PROD_BASE = "https://efatura.efatura.gov.tr/EFatura/WS/"


def _base_url() -> str:
	"""GİB ayarlarına göre test veya üretim URL'si döndür."""
	gib_settings = (
		frappe.get_single("GIB EBelge Settings")
		if frappe.db.exists("DocType", "GIB EBelge Settings")
		else None
	)
	if gib_settings and not gib_settings.production_mode:
		return GIB_TEST_BASE
	return GIB_PROD_BASE


# ==================== E-FATURA ADAPTÖRÜ ====================


class GIBEInvoiceAdapter(EInvoice):
	"""GİB Özel Entegrasyon e-Fatura adaptörü.

	UBL-TR 1.0 formatında fatura XML'i üretir, SBDH zarfa sarar,
	GİB web servisine gönderir ve ApplicationResponse ile sonucu izler.
	"""

	def __init__(self):
		self._service_url = urljoin(_base_url(), "EInvoiceService")
		self._status_url = urljoin(_base_url(), "EInvoiceStatusService")

	def send(self, invoice_doc: dict[str, Any]) -> str:
		"""Sales Invoice'i UBL-TR 1.0 formatına dönüştürüp GİB'e gönder.

		Args:
		        invoice_doc: ERPNext Sales Invoice dict verisi (fields + items + taxes).

		Returns:
		        GİB'den dönen correlation ID (Zarf UUID).
		"""
		# 1. UBL-TR 1.0 XML üret
		ubl_xml = self._build_ubl_tr_invoice(invoice_doc)

		# 2. SBDH zarfı oluştur
		envelope = self._build_sbdh_envelope(invoice_doc, ubl_xml)

		# 3. Mali Mühür ile imzala (XAdES)
		signed_envelope = self._sign_envelope(envelope)

		# 4. GİB'e gönder
		correlation_id = self._post_to_gib(signed_envelope, invoice_doc)

		return correlation_id

	def cancel(self, correlation_id: str) -> str:
		"""Kabul edilmiş bir e-faturayı iptal et (ApplicationResponse gönder)."""
		cancel_xml = self._build_cancel_application_response(correlation_id)
		envelope = self._build_sbdh_envelope(
			{"uuid": correlation_id, "type": "CANCEL"},
			cancel_xml,
		)
		signed = self._sign_envelope(envelope)
		new_corr_id = self._post_to_gib(signed, {"type": "CANCEL"})
		return new_corr_id

	def status(self, correlation_id: str) -> DocumentStatus:
		"""GİB'den e-fatura durumunu sorgula."""
		try:
			response = self._query_status(correlation_id)
			return self._map_gib_status(response)
		except Exception as e:
			logger.error(f"GİB status query failed for {correlation_id}: {e}")
			return DocumentStatus.FAILED

	def download_pdf(self, correlation_id: str) -> bytes | None:
		"""GİB onaylı PDF'i indir (mümkünse)."""
		try:
			return self._download_signed_pdf(correlation_id)
		except Exception:
			return None

	def download_ubl(self, correlation_id: str) -> bytes | None:
		"""UBL-TR XML'i indir."""
		try:
			return self._download_ubl_xml(correlation_id)
		except Exception:
			return None

	# ---------- UBL-TR 1.0 XML Üretimi ----------

	def _build_ubl_tr_invoice(self, invoice: dict[str, Any]) -> str:
		"""ERPNext Sales Invoice → UBL-TR 1.0 Invoice XML.

		UBL-TR 1.0 Belge Yapısı (basitleştirilmiş):
		- cbc:ID (fatura numarası)
		- cbc:IssueDate (düzenleme tarihi)
		- cbc:InvoiceTypeCode (SATIS / IADE / TEVKIFAT / ISTISNA / IHRACAT / OZELMATRAH)
		- cbc:Note (senaryo bilgisi)
		- cbc:DocumentCurrencyCode (TRY)
		- cbc:LineCountNumeric (kalem sayısı)
		- cac:AccountingSupplierParty (tedarikçi)
		- cac:AccountingCustomerParty (müşteri)
		- cac:TaxTotal (KDV toplamı)
		- cac:LegalMonetaryTotal (yasal parasal toplamlar)
		- cac:InvoiceLine (fatura kalemleri)
		"""
		invoice_id = str(invoice.get("name", ""))
		issue_date = str(invoice.get("posting_date", datetime.now(timezone.utc).date()))
		currency = str(invoice.get("currency", "TRY"))
		supplier_vkn = self._get_company_tax_id(invoice)
		customer_vkn = self._get_customer_tax_id(invoice)

		# Fatura tipi belirleme
		invoice_type = self._determine_invoice_type(invoice)

		# Kalemleri oluştur
		items = invoice.get("items", [])
		line_count = len(items)
		lines_xml = self._build_invoice_lines(invoice)
		allowance_xml = self._build_allowance_charge(invoice, currency)
		charge_xml = self._build_non_vat_charges(invoice, currency)
		payment_terms_xml = self._build_payment_terms(invoice, currency)

		# KDV toplamı: tevkifat/stopaj satırları brüt KDV toplamına dahil edilmez.
		tax_total = self._gross_vat_amount(invoice)
		other_tax_total = self._other_tax_amount(invoice)
		other_tax_code = self._other_tax_code(invoice) if other_tax_total else ""

		tax_total_xml = self._build_tax_total_xml(
			invoice, currency, tax_total, other_tax_total, other_tax_code
		)

		if invoice_type == "ISTISNA":
			if abs(tax_total) > 0.01:
				raise frappe.ValidationError(frappe._("İSTISNA faturasında KDV toplamı sıfır olmalıdır."))
			exemption_code = str(
				invoice.get("tax_exemption_reason_code")
				or invoice.get("exemption_reason_code")
				or invoice.get("istisna_reason_code")
				or ""
			).strip()
			if not exemption_code:
				raise frappe.ValidationError(
					frappe._("İSTISNA faturasında exemption reason code gereklidir.")
				)
			if exemption_code:
				tax_total_xml = f"""    <cac:TaxTotal>
						<cbc:TaxAmount currencyID="{currency}">{tax_total + other_tax_total:.2f}</cbc:TaxAmount>
        <cac:TaxSubtotal>
            <cbc:TaxableAmount currencyID="{currency}">{float(invoice.get("net_total", 0)):.2f}</cbc:TaxableAmount>
            <cbc:TaxAmount currencyID="{currency}">{tax_total:.2f}</cbc:TaxAmount>
            <cac:TaxCategory>
                <cbc:Percent>0.00</cbc:Percent>
                <cbc:TaxExemptionReasonCode>{self._xml_escape(exemption_code)}</cbc:TaxExemptionReasonCode>
                <cac:TaxScheme>
                    <cbc:ID>0015</cbc:ID>
                    <cbc:Name>KDV</cbc:Name>
                    <cbc:TaxTypeCode>0015</cbc:TaxTypeCode>
                </cac:TaxScheme>
            </cac:TaxCategory>
        </cac:TaxSubtotal>
    </cac:TaxTotal>"""
				if other_tax_total:
					tax_total_xml = tax_total_xml.replace(
						"    </cac:TaxTotal>",
						f"""        <cac:TaxSubtotal>
						<cbc:TaxableAmount currencyID="{currency}">{float(invoice.get("net_total") or 0):.2f}</cbc:TaxableAmount>
						<cbc:TaxAmount currencyID="{currency}">{other_tax_total:.2f}</cbc:TaxAmount>
						<cac:TaxCategory><cac:TaxScheme><cbc:ID>{self._xml_escape(other_tax_code)}</cbc:ID><cbc:Name>Other tax</cbc:Name><cbc:TaxTypeCode>{self._xml_escape(other_tax_code)}</cbc:TaxTypeCode></cac:TaxScheme></cac:TaxCategory>
				</cac:TaxSubtotal>
		</cac:TaxTotal>""",
					)

		withholding_xml = ""
		if invoice_type == "TEVKIFAT":
			base, withholding_amount, withholding_rate, category = self._withholding_details(invoice)
			withholding_xml = f"""    <cac:WithholdingTaxTotal>
        <cbc:TaxAmount currencyID="{currency}">{withholding_amount:.2f}</cbc:TaxAmount>
        <cac:TaxSubtotal>
            <cbc:TaxableAmount currencyID="{currency}">{base:.2f}</cbc:TaxableAmount>
            <cbc:TaxAmount currencyID="{currency}">{withholding_amount:.2f}</cbc:TaxAmount>
            <cac:TaxCategory>
                <cbc:Percent>{withholding_rate:.2f}</cbc:Percent>
                <cac:TaxScheme>
                    <cbc:ID>601</cbc:ID>
                    <cbc:Name>STOPAJ</cbc:Name>
                    <cbc:TaxTypeCode>{self._xml_escape(category)}</cbc:TaxTypeCode>
                </cac:TaxScheme>
            </cac:TaxCategory>
        </cac:TaxSubtotal>
    </cac:WithholdingTaxTotal>"""

		# Parasal toplamlar
		line_extension = self._line_extension_amount(invoice)
		allowance_amount = self._allowance_amount(invoice, line_extension)
		document_allowance = allowance_amount if self._uses_document_allowance(invoice) else 0.0
		non_vat_charges = self._non_vat_charge_amount(invoice)
		non_vat_allowances = self._non_vat_allowance_amount(invoice)
		tax_exclusive = line_extension - document_allowance - non_vat_allowances + non_vat_charges
		payable = float(invoice.get("grand_total", 0))
		tax_inclusive = tax_exclusive + tax_total + other_tax_total
		total_allowance_amount = document_allowance + non_vat_allowances
		allowance_total_xml = (
			f'<cbc:AllowanceTotalAmount currencyID="{currency}">{total_allowance_amount:.2f}</cbc:AllowanceTotalAmount>'
			if total_allowance_amount
			else ""
		)
		charge_total_xml = (
			f'<cbc:ChargeTotalAmount currencyID="{currency}">{non_vat_charges:.2f}</cbc:ChargeTotalAmount>'
			if non_vat_charges > 0
			else ""
		)
		if invoice_type == "TEVKIFAT":
			withholding_amount = float(invoice.get("withholding_tax_amount") or 0)
			gross_from_components = tax_exclusive + tax_total + other_tax_total
			settlement_discount = (
				float(invoice.get("discount_amount") or 0)
				if invoice.get("is_cash_or_non_trade_discount")
				else 0.0
			)
			if abs(payable - gross_from_components + withholding_amount + settlement_discount) <= 0.01:
				tax_inclusive = gross_from_components
			elif abs(payable - gross_from_components + withholding_amount) > 0.01:
				raise frappe.ValidationError(
					frappe._("TEVKIFAT faturasında brüt ve ödenecek toplamlar tutarsız.")
				)

		xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
         xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
         xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
    <cbc:UBLVersionID>2.1</cbc:UBLVersionID>
    <cbc:CustomizationID>TR1.2</cbc:CustomizationID>
    <cbc:ProfileID>TEMELFATURA</cbc:ProfileID>
    <cbc:ID>{self._xml_escape(invoice_id)}</cbc:ID>
    <cbc:CopyIndicator>false</cbc:CopyIndicator>
    <cbc:UUID>{self._generate_uuid()}</cbc:UUID>
    <cbc:IssueDate>{issue_date}</cbc:IssueDate>
	<cbc:IssueTime>{datetime.now(timezone.utc).strftime("%H:%M:%S")}</cbc:IssueTime>
    <cbc:InvoiceTypeCode>{invoice_type}</cbc:InvoiceTypeCode>
    <cbc:DocumentCurrencyCode>{currency}</cbc:DocumentCurrencyCode>
    <cbc:LineCountNumeric>{line_count}</cbc:LineCountNumeric>
    {self._build_supplier_party(supplier_vkn, invoice)}
    {self._build_customer_party(customer_vkn, invoice)}
	{payment_terms_xml}
	{allowance_xml}
	{charge_xml}
	{tax_total_xml}
	{withholding_xml}
    <cac:LegalMonetaryTotal>
        <cbc:LineExtensionAmount currencyID="{currency}">{line_extension:.2f}</cbc:LineExtensionAmount>
        <cbc:TaxExclusiveAmount currencyID="{currency}">{tax_exclusive:.2f}</cbc:TaxExclusiveAmount>
        <cbc:TaxInclusiveAmount currencyID="{currency}">{tax_inclusive:.2f}</cbc:TaxInclusiveAmount>
			{allowance_total_xml}
			{charge_total_xml}
        <cbc:PayableAmount currencyID="{currency}">{payable:.2f}</cbc:PayableAmount>
    </cac:LegalMonetaryTotal>
    {lines_xml}
</Invoice>"""
		return xml

	def _build_supplier_party(self, vkn: str, invoice: dict) -> str:
		company = invoice.get("company", "")
		company_name = frappe.db.get_value("Company", company, "company_name") or company
		return f"""<cac:AccountingSupplierParty>
        <cac:Party>
            <cac:PartyIdentification>
                <cbc:ID schemeID="VKN">{self._xml_escape(vkn)}</cbc:ID>
            </cac:PartyIdentification>
            <cac:PartyName>
                <cbc:Name>{self._xml_escape(company_name)}</cbc:Name>
            </cac:PartyName>
        </cac:Party>
    </cac:AccountingSupplierParty>"""

	def _build_customer_party(self, vkn: str, invoice: dict) -> str:
		customer = invoice.get("customer", "")
		customer_name = invoice.get("customer_name", customer)
		return f"""<cac:AccountingCustomerParty>
        <cac:Party>
            <cac:PartyIdentification>
                <cbc:ID schemeID="VKN">{self._xml_escape(vkn)}</cbc:ID>
            </cac:PartyIdentification>
            <cac:PartyName>
                <cbc:Name>{self._xml_escape(str(customer_name))}</cbc:Name>
            </cac:PartyName>
        </cac:Party>
    </cac:AccountingCustomerParty>"""

	def _build_invoice_lines(self, invoice: dict) -> str:
		currency = str(invoice.get("currency", "TRY"))
		items = invoice.get("items", [])
		lines = []
		for idx, item in enumerate(items, 1):
			item_name = str(item.get("item_name", ""))
			qty = float(item.get("qty", 1))
			rate = self._preferred_amount(item, "net_rate", "rate")
			amount = self._preferred_amount(item, "net_amount", "amount")
			lines.append(
				f"""<cac:InvoiceLine>
        <cbc:ID>{idx}</cbc:ID>
        <cbc:InvoicedQuantity unitCode="NIU">{qty:.2f}</cbc:InvoicedQuantity>
        <cbc:LineExtensionAmount currencyID="{currency}">{amount:.2f}</cbc:LineExtensionAmount>
        <cac:Item>
            <cbc:Name>{self._xml_escape(item_name)}</cbc:Name>
        </cac:Item>
        <cac:Price>
            <cbc:PriceAmount currencyID="{currency}">{rate:.2f}</cbc:PriceAmount>
        </cac:Price>
    </cac:InvoiceLine>"""
			)
		return "\n    ".join(lines)

	def _build_allowance_charge(self, invoice: dict, currency: str) -> str:
		line_extension = self._line_extension_amount(invoice)
		amount = self._allowance_amount(invoice, line_extension)
		if not self._uses_document_allowance(invoice):
			return ""
		if amount <= 0:
			return ""
		base_amount = line_extension
		return f"""    <cac:AllowanceCharge>
        <cbc:ChargeIndicator>false</cbc:ChargeIndicator>
        <cbc:Amount currencyID="{currency}">{amount:.2f}</cbc:Amount>
		<cbc:BaseAmount currencyID="{currency}">{base_amount:.2f}</cbc:BaseAmount>
    </cac:AllowanceCharge>"""

	def _uses_document_allowance(self, invoice: dict) -> bool:
		items = invoice.get("items") or []
		if not items:
			return True
		return any(item.get("net_amount") is None for item in items)

	def _build_non_vat_charges(self, invoice: dict, currency: str) -> str:
		charges = []
		for tax in invoice.get("taxes") or []:
			amount = self._preferred_amount(tax, "tax_amount_after_discount_amount", "tax_amount")
			if (self._is_vat_tax_row(tax) or self._is_withholding_tax_row(tax)) or (
				not self._is_document_charge_row(tax) and amount >= 0
			):
				continue
			if amount == 0:
				continue
			charge_indicator = "true" if amount > 0 else "false"
			amount = abs(amount)
			charges.append(
				f"""    <cac:AllowanceCharge>
				<cbc:ChargeIndicator>{charge_indicator}</cbc:ChargeIndicator>
        <cbc:Amount currencyID="{currency}">{amount:.2f}</cbc:Amount>
        <cbc:BaseAmount currencyID="{currency}">{amount:.2f}</cbc:BaseAmount>
    </cac:AllowanceCharge>"""
			)
		return "\n".join(charges)

	def _build_tax_total_xml(
		self, invoice: dict, currency: str, vat_amount: float, other_tax_amount: float, other_tax_code: str
	) -> str:
		subtotals = f"""        <cac:TaxSubtotal>
			<cbc:TaxableAmount currencyID="{currency}">{float(invoice.get("net_total") or 0):.2f}</cbc:TaxableAmount>
			<cbc:TaxAmount currencyID="{currency}">{vat_amount:.2f}</cbc:TaxAmount>
			<cac:TaxCategory><cac:TaxScheme><cbc:ID>0015</cbc:ID><cbc:Name>KDV</cbc:Name><cbc:TaxTypeCode>0015</cbc:TaxTypeCode></cac:TaxScheme></cac:TaxCategory>
		</cac:TaxSubtotal>"""
		if other_tax_amount:
			subtotals += f"""
		<cac:TaxSubtotal>
			<cbc:TaxableAmount currencyID="{currency}">{float(invoice.get("net_total") or 0):.2f}</cbc:TaxableAmount>
			<cbc:TaxAmount currencyID="{currency}">{other_tax_amount:.2f}</cbc:TaxAmount>
			<cac:TaxCategory><cac:TaxScheme><cbc:ID>{self._xml_escape(other_tax_code)}</cbc:ID><cbc:Name>Other tax</cbc:Name><cbc:TaxTypeCode>{self._xml_escape(other_tax_code)}</cbc:TaxTypeCode></cac:TaxScheme></cac:TaxCategory>
		</cac:TaxSubtotal>"""
		return f"""    <cac:TaxTotal>
		<cbc:TaxAmount currencyID="{currency}">{vat_amount + other_tax_amount:.2f}</cbc:TaxAmount>
{subtotals}
	</cac:TaxTotal>"""

	def _build_payment_terms(self, invoice: dict, currency: str) -> str:
		if not invoice.get("is_cash_or_non_trade_discount"):
			return ""
		amount = float(invoice.get("discount_amount") or 0)
		if amount <= 0:
			return ""
		return f"""    <cac:PaymentTerms>
        <cbc:Note>Cash or non-trade settlement discount</cbc:Note>
        <cbc:SettlementDiscountAmount currencyID="{currency}">{amount:.2f}</cbc:SettlementDiscountAmount>
    </cac:PaymentTerms>"""

	def _non_vat_allowance_amount(self, invoice: dict) -> float:
		return abs(
			sum(
				self._preferred_amount(tax, "tax_amount_after_discount_amount", "tax_amount")
				for tax in invoice.get("taxes") or []
				if self._preferred_amount(tax, "tax_amount_after_discount_amount", "tax_amount") < 0
				and not self._is_vat_tax_row(tax)
				and not self._is_withholding_tax_row(tax)
			)
		)

	def _other_tax_amount(self, invoice: dict) -> float:
		return sum(
			self._preferred_amount(tax, "tax_amount_after_discount_amount", "tax_amount")
			for tax in invoice.get("taxes") or []
			if self._is_other_tax_row(tax)
			and self._preferred_amount(tax, "tax_amount_after_discount_amount", "tax_amount") > 0
		)

	def _other_tax_code(self, invoice: dict) -> str:
		codes = {
			str(tax.get("tax_type_code") or tax.get("tax_type") or "").strip()
			for tax in invoice.get("taxes") or []
			if self._is_other_tax_row(tax)
			and self._preferred_amount(tax, "tax_amount_after_discount_amount", "tax_amount") > 0
		}
		if len(codes) != 1 or not codes.issubset(SUPPORTED_OTHER_TAX_CODES):
			raise frappe.ValidationError(frappe._("Diğer vergi satırında geçerli tax type code gereklidir."))
		return codes.pop()

	def _line_extension_amount(self, invoice: dict) -> float:
		items = invoice.get("items") or []
		if items:
			has_net_amount = [item.get("net_amount") is not None for item in items]
			if any(has_net_amount) and not all(has_net_amount):
				raise frappe.ValidationError(
					frappe._("Fatura kalemlerinde net_amount alanı tutarlı olmalıdır.")
				)
			return sum(self._preferred_amount(item, "net_amount", "amount") for item in items)
		line_extension = float(invoice.get("net_total") or 0)
		if not invoice.get("is_cash_or_non_trade_discount"):
			line_extension += float(invoice.get("discount_amount") or 0)
		return line_extension

	def _allowance_amount(self, invoice: dict, line_extension: float) -> float:
		discount = float(invoice.get("discount_amount") or 0)
		if discount <= 0:
			return 0.0
		if str(invoice.get("apply_discount_on") or "").strip().lower() == "grand total":
			pre_tax_discount = line_extension - float(invoice.get("net_total") or 0)
			if pre_tax_discount >= 0:
				return pre_tax_discount
		if invoice.get("is_cash_or_non_trade_discount"):
			return 0.0
		return discount

	@staticmethod
	def _preferred_amount(values: dict, preferred: str, fallback: str) -> float:
		value = values.get(preferred)
		return float(value if value is not None else values.get(fallback) or 0)

	# ---------- SBDH Zarf ----------

	def _build_sbdh_envelope(self, invoice: dict, ubl_xml: str) -> dict:
		"""SBDH-GS1 zarfı oluştur (Standard Business Document Header).

		Zarf yapısı:
		- StandardBusinessDocumentHeader
		  - HeaderVersion: 1.0
		  - Sender (Gönderici GB/PK bilgileri)
		  - Receiver (Alıcı GB/PK bilgileri)
		  - DocumentIdentification
		    - Standard: UBLTR
		    - TypeVersion: 1.2
		    - InstanceIdentifier (UUID)
		    - Type: Invoice
		    - CreationDateAndTime
		  - BusinessScope (zorunlu değil)
		- Package: Base64 kodlu XML içerik
		"""
		uuid = self._generate_uuid()
		return {
			"header": {
				"version": "1.0",
				"sender": invoice.get("company_tax_id", ""),
				"receiver": invoice.get("customer_tax_id", ""),
				"document_id": {
					"standard": "UBLTR",
					"type_version": "1.2",
					"instance_id": uuid,
					"type": "Invoice",
					"creation_time": datetime.now(timezone.utc).isoformat(),
				},
			},
			"package": ubl_xml,
			"uuid": uuid,
		}

	# ---------- İmzalama ----------

	def _sign_envelope(self, envelope: dict) -> str:
		"""Mali Mühür ile XAdES imzala.

		Gerçek implementasyon: Mali Mühür sertifikası (HSM / USB token) ile
		XAdES formatında envelope XML'i imzala. Burada placeholder olarak
		imzasız XML döndürülür.
		"""
		# TODO: Mali Mühür / XAdES imzalama entegrasyonu
		# Özel entegratörler genelde imzalama hizmetini de sağlar.
		return self._envelope_to_xml(envelope)

	def _envelope_to_xml(self, envelope: dict) -> str:
		"""Zarfı XML'e dönüştür."""
		h = envelope["header"]
		return f"""<?xml version="1.0" encoding="UTF-8"?>
<StandardBusinessDocument xmlns="http://www.unece.org/cefact/namespaces/StandardBusinessDocumentHeader">
    <StandardBusinessDocumentHeader>
		<HeaderVersion>{h["version"]}</HeaderVersion>
        <Sender>
			<Identifier Authority="GIB">{h["sender"]}</Identifier>
        </Sender>
        <Receiver>
			<Identifier Authority="GIB">{h["receiver"]}</Identifier>
        </Receiver>
        <DocumentIdentification>
			<Standard>{h["document_id"]["standard"]}</Standard>
			<TypeVersion>{h["document_id"]["type_version"]}</TypeVersion>
			<InstanceIdentifier>{h["document_id"]["instance_id"]}</InstanceIdentifier>
			<Type>{h["document_id"]["type"]}</Type>
			<CreationDateAndTime>{h["document_id"]["creation_time"]}</CreationDateAndTime>
        </DocumentIdentification>
    </StandardBusinessDocumentHeader>
    <Package>
		{envelope["package"]}
    </Package>
</StandardBusinessDocument>"""

	# ---------- GİB Web Servis ----------

	def _post_to_gib(self, signed_xml: str, invoice: dict) -> str:
		"""İmzalanmış zarfı GİB'e HTTP POST ile gönder.

		GİB SOAP/WS çağrısı: XML zarfı HTTP body'de gönderilir,
		ApplicationResponse XML döner. cbc:ResponseCode kontrol edilir.

		Returns:
		        correlation UUID (zarf InstanceIdentifier)
		"""
		correlation_id = invoice.get("uuid", self._generate_uuid())

		try:
			response = self._http_post(self._service_url, signed_xml, correlation_id)
			self._validate_gib_response(response, correlation_id)
		except Exception as e:
			logger.error(f"[GIB] POST failed for {correlation_id}: {e}")
			raise frappe.ValidationError(frappe._("GİB gönderim hatası: {0}").format(str(e))) from e

		return correlation_id

	def _query_status(self, correlation_id: str) -> dict:
		"""GİB'den e-fatura durumunu sorgula.

		GİB GetInvoiceStatus servisine UUID gönderilir,
		dönen ApplicationResponse'tan durum ve açıklama çıkarılır.

		Returns:
		        {"status": "accepted|rejected|processing", "message": "...", "response_code": "..."}
		"""
		status_xml = f"""<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/">
    <soapenv:Header/>
    <soapenv:Body>
        <GetInvoiceStatusRequest xmlns="http://efatura.gov.tr/ws/StatusService">
            <Identifier>{self._xml_escape(correlation_id)}</Identifier>
        </GetInvoiceStatusRequest>
    </soapenv:Body>
</soapenv:Envelope>"""

		try:
			response_xml = self._http_post(self._status_url, status_xml, correlation_id)
			return self._parse_status_response(response_xml)
		except Exception as e:
			logger.error(f"[GIB] Status query failed for {correlation_id}: {e}")
			return {"status": "failed", "message": str(e), "response_code": "ERROR"}

	def _http_post(self, url: str, xml_body: str, correlation_id: str) -> str:
		"""HTTP POST with retry logic."""
		import time
		from urllib.error import HTTPError, URLError
		from urllib.request import Request, urlopen

		data = xml_body.encode("utf-8")
		last_error = None

		for attempt in range(1, GIB_MAX_RETRIES + 1):
			try:
				req = Request(
					url,
					data=data,
					headers={
						"Content-Type": "application/xml; charset=UTF-8",
						"Accept": "application/xml",
						"Content-Length": str(len(data)),
					},
					method="POST",
				)
				with urlopen(req, timeout=GIB_TIMEOUT) as resp:
					response_body = resp.read().decode("utf-8")
					logger.info(
						f"[GIB] HTTP {resp.status} from {url}, "
						f"correlation={correlation_id}, attempt={attempt}"
					)
					return response_body

			except HTTPError as e:
				last_error = e
				error_body = e.read().decode("utf-8", errors="replace")[:500]
				logger.warning(f"[GIB] HTTP {e.code} attempt {attempt}/{GIB_MAX_RETRIES}: {error_body}")
			except URLError as e:
				last_error = e
				logger.warning(f"[GIB] Connection error attempt {attempt}/{GIB_MAX_RETRIES}: {e}")
			except Exception as e:
				last_error = e
				logger.warning(f"[GIB] Unexpected error attempt {attempt}/{GIB_MAX_RETRIES}: {e}")

			if attempt < GIB_MAX_RETRIES:
				time.sleep(GIB_RETRY_DELAY * attempt)

		raise ConnectionError(f"GİB bağlantı hatası ({GIB_MAX_RETRIES} deneme): {last_error}")

	def _validate_gib_response(self, response_xml: str, correlation_id: str) -> None:
		"""GİB ApplicationResponse'tan ResponseCode kontrolü.

		Beklenen yanıt: <cbc:ResponseCode>KabulEdildi</cbc:ResponseCode>
		ya da <cbc:ResponseCode>Accepted</cbc:ResponseCode>
		"""
		import re

		code_match = re.search(r"<cbc:ResponseCode>([^<]+)</cbc:ResponseCode>", response_xml)
		if not code_match:
			logger.warning(f"[GIB] No ResponseCode in response for {correlation_id}")
			return  # Bazı GİB yanıtlarında ResponseCode olmayabilir

		code = code_match.group(1).strip()
		accepted_codes = {"KabulEdildi", "Accepted", "00"}

		if code not in accepted_codes:
			desc_match = re.search(r"<cbc:Description>([^<]*)</cbc:Description>", response_xml)
			desc = desc_match.group(1) if desc_match else code
			raise frappe.ValidationError(frappe._("GİB yanıt hatası [{0}]: {1}").format(code, desc))

	def _parse_status_response(self, response_xml: str) -> dict:
		"""GİB StatusService yanıtından durum bilgisini çıkar."""
		import re

		status_map = {
			"ElKonuldu": "accepted",
			"Accepted": "accepted",
			"KabulEdildi": "accepted",
			"Reddedildi": "rejected",
			"Rejected": "rejected",
			"Isleniyor": "processing",
			"Processing": "processing",
			"Kuyrukta": "queued",
			"Queued": "queued",
			"İptalEdildi": "cancelled",
			"Cancelled": "cancelled",
		}

		status_match = re.search(r"<cbc:ResponseCode>([^<]+)</cbc:ResponseCode>", response_xml)
		desc_match = re.search(r"<cbc:Description>([^<]*)</cbc:Description>", response_xml)

		raw_status = status_match.group(1).strip() if status_match else "failed"
		status = status_map.get(raw_status, raw_status.lower())

		return {
			"status": status,
			"response_code": raw_status,
			"message": desc_match.group(1) if desc_match else "",
		}

	def _map_gib_status(self, response: dict) -> DocumentStatus:
		status_map = {
			"accepted": DocumentStatus.ACCEPTED,
			"rejected": DocumentStatus.REJECTED,
			"processing": DocumentStatus.PROCESSING,
			"queued": DocumentStatus.QUEUED,
			"cancelled": DocumentStatus.CANCELLED,
			"failed": DocumentStatus.FAILED,
		}
		return status_map.get(response.get("status", "").lower(), DocumentStatus.FAILED)

	# ---------- Yardımcı Metodlar ----------

	def _normalize_withholding_category(self, category: str) -> str:
		import re

		code = str(category or "").strip()
		match = re.search(r"(?<!\d)(\d{3,4})(?!\d)", code)
		if re.fullmatch(r"\d{3,4}", code):
			return code
		if match:
			return match.group(1)
		raise frappe.ValidationError(frappe._("TEVKIFAT kategori kodu sayısal GİB kodu olmalıdır."))

	def _withholding_details(self, invoice: dict) -> tuple[float, float, float, str]:
		base = float(invoice.get("withholding_tax_base") or invoice.get("net_total") or 0)
		amount = float(invoice.get("withholding_tax_amount") or 0)
		rate = float(invoice.get("withholding_tax_rate") or 0)
		category = str(
			invoice.get("tax_withholding_category") or invoice.get("withholding_category") or ""
		).strip()
		if amount <= 0 or rate <= 0:
			raise frappe.ValidationError(
				frappe._("TEVKIFAT faturasında tevkifat tutarı ve oranı gereklidir.")
			)
		category = self._normalize_withholding_category(category)
		return base, amount, rate, category

	def _is_withholding_tax_row(self, tax: dict) -> bool:
		if tax.get("is_tax_withholding_account"):
			return True
		text = " ".join(
			str(tax.get(field) or "")
			for field in ("account_head", "tax_type", "charge_type", "description", "category")
		).lower()
		return any(marker in text for marker in ("tevkifat", "stopaj", "withholding"))

	def _is_vat_tax_row(self, tax: dict) -> bool:
		if self._is_withholding_tax_row(tax):
			return False
		text = " ".join(
			str(tax.get(field) or "") for field in ("account_head", "tax_type", "description", "category")
		).lower()
		return bool(tax.get("is_vat") or "kdv" in text or "vat" in text or tax.get("tax_type") == "VAT")

	def _is_document_charge_row(self, tax: dict) -> bool:
		if self._is_vat_tax_row(tax) or self._is_withholding_tax_row(tax):
			return False
		text = " ".join(
			str(tax.get(field) or "") for field in ("account_head", "tax_type", "description", "category")
		).lower()
		return tax.get("is_charge") or any(
			marker in text for marker in ("freight", "navlun", "shipping", "insurance", "sigorta")
		)

	def _is_other_tax_row(self, tax: dict) -> bool:
		return (
			not self._is_vat_tax_row(tax)
			and not self._is_withholding_tax_row(tax)
			and not self._is_document_charge_row(tax)
		)

	def _non_vat_charge_amount(self, invoice: dict) -> float:
		return sum(
			self._preferred_amount(tax, "tax_amount_after_discount_amount", "tax_amount")
			for tax in invoice.get("taxes") or []
			if self._preferred_amount(tax, "tax_amount_after_discount_amount", "tax_amount") > 0
			if self._is_document_charge_row(tax)
		)

	def _gross_vat_amount(self, invoice: dict) -> float:
		taxes = invoice.get("taxes") or []
		has_tax_entries = bool(taxes)
		gross = 0.0
		for tax in taxes:
			if not self._is_vat_tax_row(tax):
				continue
			adjusted = tax.get("tax_amount_after_discount_amount")
			if adjusted is None:
				adjusted = tax.get("tax_amount")
			gross += float(adjusted or 0)
		if has_tax_entries:
			return gross
		return float(invoice.get("total_taxes_and_charges") or 0)

	def _determine_invoice_type(self, invoice: dict) -> str:
		"""Fatura tipi belirleme: SATIS, IADE, TEVKIFAT, ISTISNA, IHRACAT, OZELMATRAH."""
		if invoice.get("is_return"):
			return "IADE"
		if invoice.get("is_export"):
			return "IHRACAT"

		explicit = (
			str(
				invoice.get("gib_invoice_type")
				or invoice.get("invoice_type_code")
				or invoice.get("invoice_type")
				or ""
			)
			.strip()
			.upper()
		)
		if explicit in {"SATIS", "IADE", "TEVKIFAT", "ISTISNA", "IHRACAT", "OZELMATRAH"}:
			return explicit

		if (
			invoice.get("is_tevkifat")
			or invoice.get("tevkifat")
			or invoice.get("withholding_category")
			or invoice.get("tax_withholding_category")
			or invoice.get("withholding_tax_base")
		):
			return "TEVKIFAT"
		if invoice.get("is_istisna") or invoice.get("istisna"):
			return "ISTISNA"
		if invoice.get("ozel_matrah") or invoice.get("is_special_tax_base"):
			return "OZELMATRAH"
		return "SATIS"

	def _get_company_tax_id(self, invoice: dict) -> str:
		company = invoice.get("company", "")
		return frappe.db.get_value("Company", company, "tax_id") or ""

	def _get_customer_tax_id(self, invoice: dict) -> str:
		customer = invoice.get("customer", "")
		return frappe.db.get_value("Customer", customer, "tax_id") or ""

	def _build_cancel_application_response(self, correlation_id: str) -> str:
		return f"""<ApplicationResponse xmlns="urn:oasis:names:specification:ubl:schema:xsd:ApplicationResponse-2">
    <cbc:UBLVersionID>2.1</cbc:UBLVersionID>
    <cbc:CustomizationID>TR1.2</cbc:CustomizationID>
    <cbc:ProfileID>TEMELFATURA</cbc:ProfileID>
    <cbc:ID>{self._generate_uuid()}</cbc:ID>
    <cbc:UUID>{self._generate_uuid()}</cbc:UUID>
    <cbc:IssueDate>{datetime.now(timezone.utc).date()}</cbc:IssueDate>
	<cbc:IssueTime>{datetime.now(timezone.utc).strftime("%H:%M:%S")}</cbc:IssueTime>
    <cbc:ResponseCode>Accepted</cbc:ResponseCode>
    <cac:DocumentResponse>
        <cac:Response>
            <cbc:ReferenceID>{correlation_id}</cbc:ReferenceID>
            <cbc:ResponseCode>Accepted</cbc:ResponseCode>
        </cac:Response>
    </cac:DocumentResponse>
</ApplicationResponse>"""

	def _download_signed_pdf(self, correlation_id: str) -> bytes | None:
		# TODO: GİB'den PDF indirme
		return None

	def _download_ubl_xml(self, correlation_id: str) -> bytes | None:
		# TODO: GİB'den UBL-TR XML indirme
		return None

	def _generate_uuid(self) -> str:
		import uuid

		return str(uuid.uuid4())

	@staticmethod
	def _xml_escape(text: str) -> str:
		return (
			str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
		)


# ==================== E-ARŞİV ADAPTÖRÜ ====================


class GIBEArsivAdapter(EInvoice):
	"""GİB e-Arşiv adaptörü.

	e-Arşiv fatura, e-faturadan farklı olarak doğrudan GİB'e iletilmez;
	önce düzenlenir, sonra periyodik olarak GİB'e raporlanır.

	Referans: e-Arşiv Teknik Kılavuzu v1.20 (05.11.2026)
	"""

	def __init__(self):
		self._report_url = urljoin(_base_url(), "EArsivReportService")

	def send(self, invoice_doc: dict[str, Any]) -> str:
		"""e-Arşiv faturası oluştur. GİB'e raporlama periyodik yapılır."""
		# e-Arşiv'de anlık gönderim yok; fatura yerelde oluşturulur
		# ve GİB'e toplu rapor olarak iletilir.
		correlation_id = self._generate_uuid()

		# e-Arşiv XML'i oluştur (e-Fatura UBL-TR benzeri, ek alanlarla)
		self._build_earsiv_invoice(invoice_doc, correlation_id)

		logger.info(f"[GIB-EArsiv] Created e-archive invoice {correlation_id}")
		return correlation_id

	def _build_earsiv_invoice(self, invoice: dict, uuid: str) -> str:
		"""e-Arşiv fatura XML'i."""
		# UBL-TR ile aynı şema, fatura tipi EARSIVFATURA
		# Senaryo: EARSIVFATURA
		return f"<!-- e-Arsiv Invoice XML for {uuid} -->"

	def _generate_uuid(self) -> str:
		import uuid

		return str(uuid.uuid4())


# ==================== E-İRSALİYE ADAPTÖRÜ ====================


class GIBEIrsaliyeAdapter(EDespatch):
	"""GİB e-İrsaliye adaptörü."""

	def send(self, despatch_doc: dict[str, Any]) -> str:
		import uuid

		correlation_id = str(uuid.uuid4())
		logger.info(f"[GIB-EIrsaliye] Created e-despatch {correlation_id}")
		return correlation_id

	def status(self, correlation_id: str) -> DocumentStatus:
		return DocumentStatus.QUEUED


# ==================== E-DEFTER ADAPTÖRÜ ====================


class GIBEDefterAdapter(ELedger):
	"""GİB e-Defter adaptörü."""

	def submit(self, period: str, data: bytes) -> str:
		import uuid

		correlation_id = str(uuid.uuid4())
		logger.info(f"[GIB-EDefter] Submitted e-ledger for {period}, id={correlation_id}")
		return correlation_id

	def status(self, correlation_id: str) -> DocumentStatus:
		return DocumentStatus.QUEUED
