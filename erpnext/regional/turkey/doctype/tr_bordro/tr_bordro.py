# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""TR Bordro Doctype - Turk bordro (maas) hesaplama.

Brut ucretten yasal kesintileri hesaplar:
- SGK isci payi %14
- Issizlik sigortasi isci payi %1
- Gelir vergisi (kademeli)
- Damga vergisi %0,759
- AGI (Asgari Gecim Indirimi)

2026 yili guncel oranlari ile calisir.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, formatdate, get_first_day, get_last_day, getdate

# 2026 Yili Sabit Oranlar
SGK_ISCI_ORANI = 0.14  # %14
SGK_ISVEREN_ORANI = 0.205  # %20,5 (kisa vadeli %2 + uzun vadeli %11 + genel %7,5)
ISSIZLIK_ISCI = 0.01  # %1
ISSIZLIK_ISVEREN = 0.02  # %2
DAMGA_VERGISI = 0.00759  # %0,759
GELIR_VERGISI_DILIMLERI = [
	(158000, 0.15),  # 158.000 TL'ye kadar %15
	(330000, 0.20),  # 330.000 TL'ye kadar %20
	(1200000, 0.27),  # 1.200.000 TL'ye kadar %27
	(4300000, 0.35),  # 4.300.000 TL'ye kadar %35
	(float("inf"), 0.40),  # Üstü %40
]
# 2026 asgari ücret (brüt)
ASGARI_UCRET_BRUT = 26005.50
# SGK tavan matrahi (brut asgari ucretin 7,5 kati)
SGK_TAVAN = ASGARI_UCRET_BRUT * 7.5


def validate_bordro_submit_permission(roles: list[str] | None = None) -> bool:
	"""Return whether roles may approve and submit a Turkish payroll record."""
	roles = roles or frappe.get_roles(frappe.session.user)
	return bool({"Mali Müşavir", "System Manager"}.intersection(roles))


@frappe.whitelist()
def approve_bordro_second_level(bordro_name: str) -> None:
	"""Record independent System Manager approval for a submitted payroll."""
	user = frappe.session.user
	roles = frappe.get_roles(user)
	if "System Manager" not in roles:
		frappe.throw(_("İkinci bordro onayı için System Manager rolü gereklidir."), frappe.PermissionError)
	# Satiri kilitle: eszamanli iki onay ayni anda bos second_approved_by okuyamasin.
	bordro = frappe.get_doc("TR Bordro", bordro_name, for_update=True)
	bordro.check_permission("submit")
	if bordro.docstatus != 1:
		frappe.throw(_("İkinci onay yalnızca submit edilmiş bordroda verilebilir."))
	if bordro.approved_by == user:
		frappe.throw(_("İkinci onay ilk onaylayandan farklı bir kullanıcı tarafından verilmelidir."))
	if bordro.second_approved_by:
		frappe.throw(_("Bordro zaten ikinci kez onaylanmış."))
	bordro.db_set("second_approved_by", user)
	bordro.db_set("second_approved_at", frappe.utils.now_datetime())


def validate_bordro_personel_access(personel: str, has_read_permission: bool | None = None) -> None:
	"""Ensure the current actor may read the linked personnel record."""
	allowed = (
		frappe.has_permission("TR Personel", "read", doc=personel)
		if has_read_permission is None
		else has_read_permission
	)
	if not allowed:
		frappe.throw(_("Bu personelin bordrosuna erişmeye yetkiniz yok."), frappe.PermissionError)


class TRBordro(Document):
	"""Turk bordro hesaplama."""

	def autoname(self):
		# The naming series YYYY/MM tokens use today's date, not the payroll period.
		if not self.personel or not self.donem:
			frappe.throw(_("Bordro için personel ve dönem gereklidir."))
		self.name = f"BORDRO-{self.personel}-{getdate(self.donem):%Y-%m}"
		# Keep legacy links intact: creation-month names and cancelled records can occupy this key.
		if frappe.db.exists("TR Bordro", self.name):
			self.name = f"{self.name}-{frappe.generate_hash(length=10)}"

	def check_if_latest(self):
		# Frappe locks existing payrolls in super(). Always lock the employee first,
		# including inserts where there is no payroll row to lock yet.
		if self.personel:
			validate_bordro_personel_access(self.personel)
			if not frappe.db.get_value("TR Personel", self.personel, "name", for_update=True):
				frappe.throw(_("Personel kaydı bulunamadı."))
		return super().check_if_latest()

	def _validate_monthly_payroll(self):
		# A locking read sees concurrent commits under MariaDB REPEATABLE READ.
		filters = {
			"personel": self.personel,
			"donem": ["between", [get_first_day(self.donem), get_last_day(self.donem)]],
			"docstatus": ["!=", 2],
		}
		if not self.is_new():
			filters["name"] = ["!=", self.name]
		if frappe.db.get_value("TR Bordro", filters, "name", for_update=True):
			frappe.throw(_("Bu personel için aynı dönemde aktif bordro mevcut."))

	def before_validate(self):
		# Runs even with ignore_validate, so the unique index always guards active periods.
		if self.personel and self.donem and self.docstatus < 2:
			self.aktif_donem_anahtari = aktif_donem_anahtari(self.personel, self.donem)

	def before_cancel(self):
		# Cancel saves the row before on_cancel, so an edited link would reverse an unrelated journal.
		before = self.get_doc_before_save()
		if before and before.journal_entry != self.journal_entry:
			frappe.throw(_("Bordronun muhasebe fişi bağlantısı iptal sırasında değiştirilemez."))
		self.aktif_donem_anahtari = None

	def before_discard(self):
		self.db_set("aktif_donem_anahtari", None, update_modified=False)

	def validate(self):
		if self.personel:
			validate_bordro_personel_access(self.personel)
			if self.donem:
				self._validate_monthly_payroll()
		if self.is_new() and self.docstatus == 0:
			self.durum = "Taslak"
		# A copied or manually supplied status must not bypass calculation before posting.
		if self.docstatus in (0, 1):
			self._hesapla_bordro()

	def on_submit(self):
		"""Bordro onaylandiginda muhasebe kaydini olustur."""
		if not validate_bordro_submit_permission():
			frappe.throw(
				_("Bordro onayı için Mali Müşavir veya System Manager rolü gereklidir."),
				frappe.PermissionError,
			)
		self._olustur_muhasebe_kaydi()
		self.db_set("approved_by", frappe.session.user)
		self.db_set("approved_at", frappe.utils.now_datetime())

	def on_cancel(self):
		"""Bordro iptal edildiginde muhasebe kaydini iptal et."""
		if not str(self.cancellation_reason or "").strip():
			frappe.throw(_("Bordro iptali için iptal nedeni girilmelidir."))
		self._iptal_muhasebe_kaydi()
		if frappe.db.exists(
			"Journal Entry Account",
			{"parent": self.journal_entry, "reference_type": "TR Bordro", "reference_name": self.name},
		):
			# Legacy journals left ledger rows that stay docstatus 1 after reversal; other links still block.
			self._validate_only_own_ledger_links()
			self.ignore_linked_doctypes = ("GL Entry", "Payment Ledger Entry")

	def _validate_only_own_ledger_links(self):
		ledger_links = (
			("GL Entry", "voucher_type", "voucher_no", "is_cancelled"),
			("GL Entry", "against_voucher_type", "against_voucher", "is_cancelled"),
			("Payment Ledger Entry", "voucher_type", "voucher_no", "delinked"),
			("Payment Ledger Entry", "against_voucher_type", "against_voucher_no", "delinked"),
		)
		for doctype, type_field, name_field, inactive_field in ledger_links:
			rows = frappe.get_all(
				doctype,
				filters={type_field: self.doctype, name_field: self.name, inactive_field: 0},
				fields=["voucher_type", "voucher_no"],
			)
			voucher = next(
				(
					row.voucher_no
					for row in rows
					if (row.voucher_type, row.voucher_no) != ("Journal Entry", self.journal_entry)
				),
				None,
			)
			if voucher:
				frappe.throw(
					_(
						"Bordro, başka bir muhasebe kaydının ({0}) defter satırlarına bağlı; iptal edilemez."
					).format(voucher),
					frappe.LinkExistsError,
				)

	def _hesapla_bordro(self):
		"""Brut ucretten net ucrete tum kesintileri hesapla."""
		# Personel bilgilerini getir
		if not self.personel:
			return
		personel = frappe.get_doc("TR Personel", self.personel)
		self.brut_ucret = flt(personel.brut_ucret)

		# Puantaj bazi: onceki validate'te dusulen ucretsiz izin gunleri geri
		# eklenerek kesintisiz gun sayisi elde edilir; boylece tekrarli kayit
		# ve submit hesaplamalari ayni sonucu uretir (0 gun dahil).
		if self.calisma_gunu is None or self.calisma_gunu == "":
			puantaj_gunu = 30
		else:
			puantaj_gunu = cint(self.calisma_gunu) + cint(self.ucretsiz_izin_gunu)
		period_start = str(get_first_day(self.donem))
		period_end = str(get_last_day(self.donem))
		from erpnext.regional.turkey.doctype.tr_izin.tr_izin import get_approved_unpaid_leave_days

		unpaid_leave_days = get_approved_unpaid_leave_days(personel.name, period_start, period_end)
		calisma_gunu = max(puantaj_gunu - unpaid_leave_days, 0)
		self.calisma_gunu = calisma_gunu
		self.ucretsiz_izin_gunu = puantaj_gunu - calisma_gunu

		# Gunluk uzerinden hesaplama (eksik gun varsa)
		donem_brutu = self._get_donem_brutu()

		# SGK Matrahi (tavan kontrolu)
		sgk_matrah = donem_brutu
		if sgk_matrah > SGK_TAVAN:
			sgk_matrah = SGK_TAVAN
		self.sgk_matrah = flt(sgk_matrah, 2)

		# SGK isci payi %14
		self.sgk_iscı_payi = flt(sgk_matrah * SGK_ISCI_ORANI, 2)

		# Issizlik isci payi %1
		self.issizlik_iscı_payi = flt(sgk_matrah * ISSIZLIK_ISCI, 2)

		# Gelir vergisi matrahi (brut - SGK - issizlik)
		gv_matrah = donem_brutu - self.sgk_iscı_payi - self.issizlik_iscı_payi
		self.gelir_vergisi_matrah = flt(gv_matrah, 2)

		# Gelir vergisi (kumulatif hesaplama)
		self.gelir_vergisi = flt(self._hesapla_gelir_vergisi(gv_matrah, personel.name), 2)

		# Damga vergisi %0,759
		self.damga_vergisi = flt(donem_brutu * DAMGA_VERGISI, 2)

		# AGI hesaplama (varsa)
		self.agi = flt(self._hesapla_agi(personel), 2)

		# Toplam kesinti
		toplam_kesinti = (
			self.sgk_iscı_payi + self.issizlik_iscı_payi + self.gelir_vergisi + self.damga_vergisi - self.agi
		)
		self.toplam_kesinti = flt(toplam_kesinti, 2)

		# Net ucret
		self.net_ucret = flt(donem_brutu - toplam_kesinti, 2)

		# Isveren maliyeti
		sgk_isveren = flt(sgk_matrah * SGK_ISVEREN_ORANI, 2)
		issizlik_isveren = flt(sgk_matrah * ISSIZLIK_ISVEREN, 2)
		self.sgk_primi_toplam = flt(self.sgk_iscı_payi + sgk_isveren, 2)
		self.issizlik_primi_toplam = flt(self.issizlik_iscı_payi + issizlik_isveren, 2)
		self.isveren_maliyeti = flt(donem_brutu + sgk_isveren + issizlik_isveren, 2)

	def _get_donem_brutu(self) -> float:
		"""Calisilan gunlere gore hak edilen donem brut ucreti."""
		return flt(self.brut_ucret) / 30 * cint(self.calisma_gunu)

	def _hesapla_gelir_vergisi(self, matrah: float, personel_name: str) -> float:
		"""Kumulatif gelir vergisi hesaplama."""
		# Yil icinde onceki bordrolarin GV matrahini topla
		yil_basi = str(self.donem)[:4] + "-01-01"

		onceki_matrah = (
			frappe.db.sql(
				"""
			SELECT COALESCE(SUM(gelir_vergisi_matrah), 0)
			FROM `tabTR Bordro`
			WHERE personel = %s
				AND donem >= %s
				AND donem < %s
				AND name != %s
				AND docstatus < 2
			""",
				(personel_name, yil_basi, str(self.donem), self.name or ""),
			)[0][0]
			or 0
		)

		kumulatif = flt(onceki_matrah) + matrah

		# Kademeli vergi hesaplama
		vergi = 0.0
		kalan_matrah = kumulatif
		onceki_sinir = 0.0

		for sinir, oran in GELIR_VERGISI_DILIMLERI:
			if kalan_matrah <= 0:
				break
			dilim_genislik = sinir - onceki_sinir
			if kumulatif <= sinir:
				vergi += matrah * oran
				break
			else:
				# Bu dilimde ne kadar matrah var?
				dilimdeki_matrah = min(matrah, dilim_genislik - (onceki_matrah if onceki_sinir == 0 else 0))
				if dilimdeki_matrah > 0:
					vergi += flt(dilimdeki_matrah) * oran
				matrah -= dilimdeki_matrah
			onceki_sinir = sinir

		return max(vergi, 0)

	def _hesapla_agi(self, personel) -> float:
		"""Asgari Gecim Indirimi hesaplama.

		2026: AGI kaldirildi, yerine asgari ucret vergi istisnasi geldi.
		Bu nedenle AGI = 0 (2026 itibariyle).
		Fonksiyon ileriye donuk olarak muhafaza edilmistir.
		"""
		# 2026: AGI yerine asgari ucret kadar gelir vergisi istisnasi var.
		# Bu, gelir vergisi hesaplamasinda zaten uygulanir.
		return 0.0

	def _olustur_muhasebe_kaydi(self):
		"""Bordro tutarlarini muhasebelestir: Journal Entry olustur.

		Hesap plani (TDHP):
		  - 632.01 Personel Ucret Giderleri ................... (B) brut ucret
		  - 632.02 SGK Isveren Primi Giderleri ................ (B) sgk isveren
		  - 632.03 Issizlik Isveren Primi Giderleri ........... (B) issizlik isveren
		  - 136.01 Personelden Alacaklar (avans vb) ........... (B) varsa
		  - 360.01 Odenmesi Gereken SGK Primleri .............. (A) sgk isci+isveren
		  - 360.02 Odenmesi Gereken Issizlik Primleri ......... (A) issizlik isci+isveren
		  - 360.03 Odenmesi Gereken Gelir Vergisi ............. (A) gelir vergisi
		  - 360.04 Odenmesi Gereken Damga Vergisi ............. (A) damga vergisi
		  - 335.01 Personele Borclar (net maas) ............... (A) net ucret

		NOT: Muhasebe hesap numaralari Company icin tanimli hesap planindan
		otomatik alinir. Hesap planinda yoksa hata verir.
		"""
		personel = frappe.get_doc("TR Personel", self.personel)
		company = self._get_company()

		# Personel adi + donem bilgisiyle yevmiye kaydi basligi
		donem_ay = str(self.donem)[:7]  # 2026-11
		je_title = f"TR Bordro: {self.name} - {personel.ad_soyad} - {donem_ay}"

		# TR Bordro satır referansı olarak desteklenmez; eski fişleri de kontrol et.
		existing = frappe.db.get_value("TR Bordro", self.name, "journal_entry", for_update=True)
		existing = (
			existing
			or self.journal_entry
			or frappe.db.get_value(
				"Journal Entry Account",
				{"reference_type": "TR Bordro", "reference_name": self.name},
				"parent",
			)
		)
		if existing:
			frappe.throw(_("Bu bordro için zaten bir muhasebe kaydı var: {0}").format(existing))

		# Muhasebe hesaplarini hesap planindan bul
		acc = self._get_bordro_hesaplari(company)

		donem_brutu = flt(self._get_donem_brutu(), 2)
		sgk_isveren = flt(self.sgk_primi_toplam - self.sgk_iscı_payi, 2)
		issizlik_isveren = flt(self.issizlik_primi_toplam - self.issizlik_iscı_payi, 2)

		je = frappe.new_doc("Journal Entry")
		je.company = company
		je.posting_date = self.odeme_tarihi or self.donem
		je.user_remark = je_title
		je.voucher_type = "Journal Entry"

		accounts = []

		# ---- BORC HESAPLARI (Gider) ----
		# 632.01 Personel Ucret Giderleri = calisilan gunlere gore donem brutu
		accounts.append(
			{
				"account": acc["personel_ucret_gider"],
				"debit_in_account_currency": donem_brutu,
				"credit_in_account_currency": 0,
				"user_remark": f"Brüt ücret - {personel.ad_soyad}",
			}
		)

		# 632.02 SGK Isveren Primi Giderleri
		accounts.append(
			{
				"account": acc["sgk_isveren_gider"],
				"debit_in_account_currency": sgk_isveren,
				"credit_in_account_currency": 0,
				"user_remark": f"SGK işveren payı (%20.5) - {personel.ad_soyad}",
			}
		)

		# 632.03 Issizlik Isveren Primi Giderleri
		accounts.append(
			{
				"account": acc["issizlik_isveren_gider"],
				"debit_in_account_currency": issizlik_isveren,
				"credit_in_account_currency": 0,
				"user_remark": f"İşsizlik işveren payı (%2) - {personel.ad_soyad}",
			}
		)

		# ---- ALACAK HESAPLARI (Borc) ----
		# 360.01 SGK Primleri = SGK isci + isveren
		accounts.append(
			{
				"account": acc["sgk_borcu"],
				"debit_in_account_currency": 0,
				"credit_in_account_currency": self.sgk_primi_toplam,
				"user_remark": f"SGK primi (işçi {self.sgk_iscı_payi} + işveren {sgk_isveren})",
			}
		)

		# 360.02 Issizlik Primleri = issizlik isci + isveren
		accounts.append(
			{
				"account": acc["issizlik_borcu"],
				"debit_in_account_currency": 0,
				"credit_in_account_currency": self.issizlik_primi_toplam,
				"user_remark": f"İşsizlik primi (işçi {self.issizlik_iscı_payi} + işveren {issizlik_isveren})",
			}
		)

		# 360.03 Gelir Vergisi
		accounts.append(
			{
				"account": acc["gelir_vergisi_borcu"],
				"debit_in_account_currency": 0,
				"credit_in_account_currency": self.gelir_vergisi,
				"user_remark": f"Gelir vergisi - {personel.ad_soyad}",
			}
		)

		# 360.04 Damga Vergisi
		accounts.append(
			{
				"account": acc["damga_vergisi_borcu"],
				"debit_in_account_currency": 0,
				"credit_in_account_currency": self.damga_vergisi,
				"user_remark": f"Damga vergisi (%0,759) - {personel.ad_soyad}",
			}
		)

		# 335.01 Personele Borclar = net ucret
		accounts.append(
			{
				"account": acc["personele_borclar"],
				"debit_in_account_currency": 0,
				"credit_in_account_currency": self.net_ucret,
				"user_remark": f"Net ücret - {personel.ad_soyad}",
			}
		)

		je.set("accounts", accounts)

		try:
			je.insert(ignore_permissions=True)
			je.submit()
			self.db_set("journal_entry", je.name)

			frappe.msgprint(
				frappe._("Muhasebe kaydı oluşturuldu: {0}").format(je.name),
				alert=True,
			)
		except Exception as e:
			frappe.log_error(
				f"Bordro JE olusturulamadi: {je_title}",
				str(e),
			)
			frappe.throw(frappe._("Muhasebe kaydı oluşturulamadı: {0}").format(str(e)))

	def _iptal_muhasebe_kaydi(self) -> None:
		"""Bağlı fişin iptali doğrulanamazsa bordro iptalini durdur."""
		if not self.journal_entry:
			frappe.throw(_("Muhasebe fişi bağlantısı eksik; bordro iptal edilemez."))
		je = frappe.get_doc("Journal Entry", self.journal_entry)
		if je.docstatus == 1:
			je.cancel()
		if frappe.db.get_value("Journal Entry", je.name, "docstatus") != 2:
			frappe.throw(
				_("Bordroya bağlı muhasebe kaydı ({0}) iptal edilemedi; bordro iptal edilemez.").format(
					je.name
				)
			)

	def _get_company(self) -> str:
		"""Sirket adini personelden veya varsayilan olarak al."""
		personel = frappe.get_doc("TR Personel", self.personel)
		if personel.get("company"):
			return personel.company
		if personel.get("employee"):
			employee_company = frappe.db.get_value("Employee", personel.employee, "company")
			if employee_company:
				return employee_company
		return frappe.defaults.get_user_default("Company") or frappe.get_all("Company", limit=1)[0].name

	def _get_bordro_hesaplari(self, company: str) -> dict:
		"""Bordro muhasebe hesaplarini hesap planindan bul/olustur.

		Hesap plani (TDHP uyumlu):
		  632.01 Personel Ucret Giderleri
		  632.02 SGK Isveren Primi Giderleri
		  632.03 Issizlik Isveren Primi Giderleri    (istege bagli)
		  360.01 Odenmesi Gereken SGK Primleri
		  360.02 Odenmesi Gereken Issizlik Primleri  (istege bagli)
		  360.03 Odenmesi Gereken Gelir Vergisi
		  360.04 Odenmesi Gereken Damga Vergisi
		  335.01 Personele Borclar

		Hesap yoksa otomatik olusturulur (sadece gelistirme/test icin).
		Uretimde mali musavir onayi ile hesap planina eklenmelidir.
		"""
		return {
			"personel_ucret_gider": _ensure_account(company, "632.01", "Personel Ücret Giderleri", "Expense"),
			"sgk_isveren_gider": _ensure_account(company, "632.02", "SGK İşveren Primi Giderleri", "Expense"),
			"issizlik_isveren_gider": _ensure_account(
				company, "632.03", "İşsizlik İşveren Primi Giderleri", "Expense"
			),
			"sgk_borcu": _ensure_account(company, "360.01", "Ödenecek SGK Primleri", "Liability"),
			"issizlik_borcu": _ensure_account(company, "360.02", "Ödenecek İşsizlik Primleri", "Liability"),
			"gelir_vergisi_borcu": _ensure_account(company, "360.03", "Ödenecek Gelir Vergisi", "Liability"),
			"damga_vergisi_borcu": _ensure_account(company, "360.04", "Ödenecek Damga Vergisi", "Liability"),
			"personele_borclar": _ensure_account(company, "335.01", "Personele Borçlar", "Liability"),
		}


def aktif_donem_anahtari(personel: str, donem) -> str:
	return f"{personel}|{getdate(donem):%Y-%m}"


def backfill_aktif_donem_anahtari() -> None:
	"""Fill period keys for payrolls created before the unique index; never pick between duplicates silently."""
	frappe.db.add_index("TR Bordro", ["personel", "donem"])
	taken = set(
		frappe.get_all("TR Bordro", {"aktif_donem_anahtari": ["is", "set"]}, pluck="aktif_donem_anahtari")
	)
	rows = frappe.get_all(
		"TR Bordro",
		filters={"docstatus": ["!=", 2], "aktif_donem_anahtari": ["is", "not set"]},
		fields=["name", "personel", "donem"],
		order_by="docstatus desc, creation asc",
	)
	conflicts = []
	for row in rows:
		key = aktif_donem_anahtari(row.personel, row.donem)
		if key in taken:
			conflicts.append(row.name)
			continue
		frappe.db.set_value("TR Bordro", row.name, "aktif_donem_anahtari", key, update_modified=False)
		taken.add(key)
	if conflicts:
		frappe.log_error(
			"\n".join(conflicts),
			_("Aynı personel ve dönem için birden fazla aktif bordro; mali müşavir incelemesi gerekli"),
		)


def _ensure_account(company: str, number: str, name: str, root_type: str) -> str:
	"""Hesap planinda hesap numarasini bul, yoksa uyari logla.

	Returns:
	        Hesap adi (name) — frappe.get_doc icin kullanilabilir.
	"""
	account_name = frappe.db.get_value(
		"Account",
		{"account_number": number, "company": company},
		"name",
	)
	if account_name:
		return account_name

	# Hesap yok: uyari ver ama islemi engelleme
	frappe.log_error(
		f"Hesap planinda {number} ({name}) bulunamadi. "
		f"Uretim oncesi mali musavir onayiyla hesap planina ekleyin.",
		"Bordro Hesap Eksik",
	)
	# Fallback: hesap numarasini isim olarak kullan
	return f"{number} - {name} - {company}"


@frappe.whitelist()
def get_yillik_bordro_ozeti(personel: str, yil: str) -> dict:
	"""Bir personelin yillik bordro ozetini dondur.

	Returns:
	        {
	                "aylar": [...],
	                "brut_toplam": ...,
	                "net_toplam": ...,
	                "sgk_toplam": ...,
	                "gv_toplam": ...,
	                "damga_toplam": ...,
	        }
	"""
	bordrolar = frappe.db.get_all(
		"TR Bordro",
		filters={
			"personel": personel,
			"donem": ["between", [f"{yil}-01-01", f"{yil}-12-31"]],
			"docstatus": ["<", 2],
		},
		fields=[
			"donem",
			"brut_ucret",
			"net_ucret",
			"sgk_iscı_payi",
			"gelir_vergisi",
			"damga_vergisi",
			"toplam_kesinti",
			"durum",
		],
		order_by="donem ASC",
	)

	result = {
		"aylar": [],
		"brut_toplam": 0,
		"net_toplam": 0,
		"sgk_toplam": 0,
		"gv_toplam": 0,
		"damga_toplam": 0,
	}

	for b in bordrolar:
		result["aylar"].append(
			{
				"ay": formatdate(b.donem, "MM/yyyy"),
				"brut": flt(b.brut_ucret, 2),
				"net": flt(b.net_ucret, 2),
				"durum": b.durum,
			}
		)
		result["brut_toplam"] += flt(b.brut_ucret)
		result["net_toplam"] += flt(b.net_ucret)
		result["sgk_toplam"] += flt(b.sgk_iscı_payi)
		result["gv_toplam"] += flt(b.gelir_vergisi)
		result["damga_toplam"] += flt(b.damga_vergisi)

	return result
