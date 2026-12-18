"""Exercise the CI gate without Bench, Frappe or a database."""

import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import ModuleType
from unittest.mock import Mock, mock_open, patch


class TestCadroCI(unittest.TestCase):
	def setUp(self):
		if __package__:
			from . import cadro_ci_tests as ci
		else:
			import cadro_ci_tests as ci

		self.ci = ci
		self.frappe = Mock()
		self.frappe.flags.in_test = False
		coverage = Mock()
		coverage.Coverage.return_value.report.return_value = 73.25
		self.modules = {"frappe": self.frappe, "coverage": coverage}

	def run_gate(self, *names):
		output = mock_open()
		with (
			patch.dict(sys.modules, self.modules),
			patch.dict(os.environ, GITHUB_STEP_SUMMARY="summary.md"),
			patch.object(self.ci, "MODULES", names),
			patch("builtins.open", output),
			redirect_stderr(io.StringIO()),
			redirect_stdout(io.StringIO()),
		):
			status = self.ci.main("test_cadro.localhost")
		self.summary = "".join(call.args[0] for call in output().write.call_args_list)
		return status

	def add_case(self, name, method):
		module = ModuleType(name)
		module.Case = type("Case", (unittest.TestCase,), {"test_example": method})
		self.modules[name] = module

	def test_passing(self):
		self.add_case("passing", lambda case: case.assertTrue(self.frappe.flags.in_test))
		self.assertEqual(self.run_gate("passing"), 0)
		self.assertIn("Tests: 1", self.summary)
		self.assertIn("73.25%", self.summary)

	def test_empty_selection(self):
		self.assertNotEqual(self.run_gate(), 0)
		self.assertIn("Tests: 0", self.summary)

	def test_empty_module_among_passing_tests(self):
		self.add_case("passing", lambda case: None)
		self.modules["empty"] = ModuleType("empty")
		self.assertNotEqual(self.run_gate("passing", "empty"), 0)
		self.assertIn("empty", self.summary)

	def test_missing_module(self):
		self.assertNotEqual(self.run_gate("missing_cadro_ci_module"), 0)
		self.assertIn("missing_cadro_ci_module", self.summary)

	def test_broken_test_still_reports_coverage(self):
		self.add_case("broken", lambda case: case.fail("deliberate failure"))
		self.assertNotEqual(self.run_gate("broken"), 0)
		self.assertIn("Failures: 1", self.summary)
		self.assertIn("test_example", self.summary)
		self.assertIn("73.25%", self.summary)

	def test_skipped(self):
		self.add_case("skipped", lambda case: case.skipTest("not available"))
		self.assertNotEqual(self.run_gate("skipped"), 0)
		self.assertIn("Skipped: 1", self.summary)

	def test_connection_error(self):
		self.frappe.connect.side_effect = RuntimeError("offline")
		self.assertNotEqual(self.run_gate("passing"), 0)
		self.assertIn("RuntimeError", self.summary)


if __name__ == "__main__":
	unittest.main()
