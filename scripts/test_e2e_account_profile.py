"""Test E2E cleanup without a Frappe site."""

import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parent.parent


class TestE2EAccountProfile(unittest.TestCase):
	def setUp(self):
		self.frappe = Mock()
		spec = importlib.util.spec_from_file_location(
			"e2e_account_profile", ROOT / "scripts/e2e_account_profile.py"
		)
		self.script = importlib.util.module_from_spec(spec)
		with patch.dict(sys.modules, {"frappe": self.frappe}):
			spec.loader.exec_module(self.script)

	def test_cleanup_only_deletes_tracked_records_for_selected_company(self):
		self.frappe.db.get_value.side_effect = ["Company A", "Company B"]
		self.script.cleanup("Company A", [("Account Structure", "other"), ("GL Posting Profile", "mine")])
		self.frappe.delete_doc.assert_called_once_with("GL Posting Profile", "mine", ignore_permissions=True)

	def test_failed_insert_does_not_track_existing_record(self):
		self.frappe.get_doc.return_value.insert.side_effect = RuntimeError("already exists")
		created = []
		with patch.dict(sys.modules, {"erpnext.accounts.services.gl_structure_validator": Mock()}):
			with self.assertRaises(RuntimeError):
				self.script.test_mandatory_dimension_gate("Company A", created)
		self.assertEqual(created, [])

	def test_successful_inserts_are_tracked(self):
		self.frappe.ValidationError = type("ValidationError", (Exception,), {})
		self.frappe.get_doc.return_value.insert.side_effect = [
			SimpleNamespace(name="structure"),
			SimpleNamespace(name="profile"),
		]
		validator = Mock()
		validator.validate_account_structure.side_effect = self.frappe.ValidationError
		resolver = Mock()
		resolver.resolve_posting_profile.return_value = SimpleNamespace(profile="profile", reason="matched")
		created = []
		with (
			patch.dict(sys.modules, {
				"erpnext.accounts.services.gl_structure_validator": validator,
				"erpnext.accounts.services.gl_posting_profile": resolver,
			}),
			patch.object(self.script, "company_defaults", return_value=SimpleNamespace(income="income")),
		):
			self.script.test_mandatory_dimension_gate("Company A", created)
			self.script.test_posting_profile_idempotency("Company A", created)
		self.assertEqual(created, [("Account Structure", "structure"), ("GL Posting Profile", "profile")])

	def test_settings_restored_before_cleanup_commit_on_success_and_failure(self):
		for fail in (False, True):
			with self.subTest(fail=fail):
				settings = Mock()
				original = {
					"enable_cadro_posting_profile": 0,
					"cadro_posting_profile_dry_run": 0,
					"cadro_posting_profile_strict_mode": 1,
				}
				settings.get.side_effect = original.get
				self.frappe.get_single.return_value = settings
				events = []
				settings.update.side_effect = lambda values: events.append(("restore", values.copy()))
				self.frappe.db.commit.side_effect = lambda: events.append(("commit",))
				with (
					patch.object(
						self.script, "test_sales_invoice_gl", side_effect=RuntimeError if fail else None
					),
					patch.object(self.script, "test_payment_entry_gl"),
					patch.object(self.script, "test_mandatory_dimension_gate"),
					patch.object(self.script, "test_posting_profile_idempotency"),
					patch.object(self.script, "cleanup", side_effect=lambda *args: events.append(("cleanup",))),
				):
					if fail:
						with self.assertRaises(RuntimeError):
							self.script.main(["--site", "load", "--company", "Company A"])
					else:
						self.assertEqual(self.script.main(["--site", "load", "--company", "Company A"]), 0)
				self.assertEqual(events, [("restore", original), ("cleanup",), ("commit",)])
				self.frappe.destroy.assert_called()


class TestRealtimeBackend(unittest.TestCase):
	def test_host_for_web_and_development(self):
		entrypoint = (ROOT / "cadro/entrypoint.sh").read_text()
		function = entrypoint.split("set_realtime_backend() {", 1)[1].split("\n}", 1)[0]
		for role, expected in (("web", "http://bench"), ("", "http://127.0.0.1")):
			with self.subTest(role=role):
				command = (
					f'ROLE="$1"; bench() {{ echo "$*"; }}; '
					f"set_realtime_backend() {{{function}\n}}; set_realtime_backend"
				)
				result = subprocess.run(
					["bash", "-c", command, "--", role],
					check=True,
					capture_output=True,
					text=True,
				)
				self.assertEqual(
					result.stdout.splitlines(),
					[f"set-config -g webserver_host {expected}", "set-config -g webserver_port 8000"],
				)


if __name__ == "__main__":
	unittest.main()
