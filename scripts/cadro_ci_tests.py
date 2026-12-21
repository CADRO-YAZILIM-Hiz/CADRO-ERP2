"""From bench/sites: ../env/bin/python /absolute/path/cadro_ci_tests.py test_cadro.localhost"""

import argparse
import sys
import traceback
import unittest
from contextlib import redirect_stdout
from importlib import import_module

PACKAGE = "erpnext.regional.turkey"
MODULES = tuple(
	f"{PACKAGE}.test_{name}"
	for name in (
		"bordro",
		"bordro_donem",
		"bordro_integration",
		"ik_izin",
		"sgk_bildirge",
		"bordro_hrms_adapter",
		"doviz_degerleme",
		"kdv_iade",
		"kdv_kaynak",
		"kdv_iade_doctype",
		"stopaj_integration",
		"mevzuat",
		"banka_mutabakat",
	)
)


def run_modules(results, problems):
	runner = unittest.TextTestRunner(verbosity=2)
	for name in MODULES:
		try:
			suite = unittest.TestLoader().loadTestsFromModule(import_module(name))
			result = runner.run(suite)
		except Exception as exc:
			traceback.print_exc()
			problems.append(f"`{name}`: {type(exc).__name__}")
			continue

		results.append(result)
		if not result.testsRun:
			problems.append(f"`{name}`: no tests ran")
		for label, entries in (
			("Failure", result.failures),
			("Error", result.errors),
			("Skipped", result.skipped),
		):
			problems.extend(f"{label}: `{test.id()}`" for test, _ in entries)
		problems.extend(f"Unexpected success: `{test.id()}`" for test in result.unexpectedSuccesses)


def main(site):
	results = []
	problems = []
	coverage_text = "unavailable"
	try:
		import coverage
		import frappe

		cov = coverage.Coverage(source=[PACKAGE], omit=["*/test_*.py"], data_file=None)
		cov.start()
		try:
			frappe.init(site=site)
			try:
				frappe.connect()
				frappe.in_test = True
				frappe.flags.in_test = True
				with redirect_stdout(sys.stderr):
					run_modules(results, problems)
			finally:
				frappe.destroy()
		finally:
			cov.stop()
		coverage_text = f"{cov.report(file=sys.stderr):.2f}%"
	except Exception as exc:
		traceback.print_exc()
		problems.append(f"CI runner: {type(exc).__name__}")

	total = sum(r.testsRun for r in results)
	if not total:
		problems.append("No tests ran")
	failed = bool(problems) or any(not r.wasSuccessful() for r in results)
	summary = (
		f"### CADRO TR: {'FAILED' if failed else 'PASSED'}\n\n"
		f"Tests: {total} | Failures: {sum(len(r.failures) for r in results)} | "
		f"Errors: {sum(len(r.errors) for r in results)} | Skipped: {sum(len(r.skipped) for r in results)}\n\n"
		f"Coverage (`{PACKAGE}`): {coverage_text}\n\n"
	) + "".join(f"- {problem}\n" for problem in problems)
	print(summary)
	return int(failed)


if __name__ == "__main__":
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("site", choices=["test_cadro.localhost"])
	raise SystemExit(main(parser.parse_args().site))
