# CADRO-ERP2 Performance Smoke Test (Locust-compatible)
# Run: CADRO_PERF_USER=... CADRO_PERF_PASSWORD=... python test_performance.py

import http.cookiejar
import json
import os
import time
import urllib.parse
import urllib.request

BASE = "http://cadro-pilot.localhost:8001"
HOST_HEADER = "cadro-pilot.localhost"


class PerfResult:
	def __init__(self):
		self.results = []
		# One cookie jar keeps the login session for every later request.
		self.opener = urllib.request.build_opener(
			urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
		)

	def measure(self, name, url, method="GET", data=None, iterations=10):
		times = []
		for _ in range(iterations):
			start = time.time()
			try:
				req = urllib.request.Request(
					url, data=data, headers={"Host": HOST_HEADER, "Content-Type": "application/json"}
				)
				resp = self.opener.open(req, timeout=10)
				elapsed = time.time() - start
				# A guest is redirected to /login, which also answers 200.
				if resp.status == 200 and urllib.parse.urlparse(resp.geturl()).path != "/login":
					times.append(elapsed)
				else:
					times.append(None)
			except Exception:
				times.append(None)

		avg = sum(t for t in times if t) / max(1, len([t for t in times if t]))
		success = len([t for t in times if t])
		self.results.append(
			{
				"name": name,
				"url": url,
				"iterations": iterations,
				"avg_ms": round(avg * 1000, 1),
				"success": success,
				"status": "PASS" if success >= iterations * 0.9 else "WARN",
			}
		)
		return self

	def report(self):
		print("\n" + "=" * 70)
		print("  CADRO-ERP2 PERFORMANCE SMOKE TEST")
		print("=" * 70)
		for r in self.results:
			icon = "✅" if r["status"] == "PASS" else "⚠️"
			print(f"  {icon} {r['name']:<35} avg={r['avg_ms']:>6}ms  {r['success']}/{r['iterations']}")
		total_pass = sum(1 for r in self.results if r["status"] == "PASS")
		print(f"\n  {total_pass}/{len(self.results)} tests PASS")


def run():
	r = PerfResult()

	# Altyapi
	r.measure("Ping", f"{BASE}/api/method/ping")

	# Auth
	credentials = {"usr": os.environ["CADRO_PERF_USER"], "pwd": os.environ["CADRO_PERF_PASSWORD"]}
	r.measure(
		"Login API",
		f"{BASE}/api/method/login",
		method="POST",
		data=json.dumps(credentials).encode(),
	)

	# Banking pages
	pages = [
		("Banking Home", "/banking/"),
		("Chart of Accounts", "/banking/accounting/chart-of-accounts"),
		("General Ledger", "/banking/accounting/general-ledger"),
		("Trial Balance", "/banking/accounting/trial-balance"),
		("Financial Statements", "/banking/accounting/financial-statements"),
		("Turkish Reports", "/banking/accounting/tr-reports"),
		("E-Document Manager", "/banking/accounting/e-documents"),
	]
	for name, path in pages:
		r.measure(name, f"{BASE}{path}", iterations=3)

	# Backend reports (heavier)
	query = urllib.parse.urlencode(
		{
			"doctype": "GL Entry",
			"filters": json.dumps([["company", "=", "CADRO E2E Test A.Ş."]], ensure_ascii=False),
		}
	)
	r.measure("GL Entry count", f"{BASE}/api/method/frappe.client.get_count?{query}", iterations=3)

	r.report()
	return r


if __name__ == "__main__":
	run()
