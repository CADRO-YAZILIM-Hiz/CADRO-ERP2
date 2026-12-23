#!/bin/bash
# CADRO-ERP2 Full Test Suite
# The image does not ship this runner; copy it and cleanup_e2e.py into the container first:
#   docker cp scripts/run-all-tests.sh cadro-bench:/home/frappe/scripts/
#   docker cp scripts/cleanup_e2e.py cadro-bench:/home/frappe/scripts/
#   docker exec cadro-bench bash /home/frappe/scripts/run-all-tests.sh

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BENCH_DIR="/home/frappe/cadro-data/frappe-bench"
SITE="cadro-pilot.localhost"
export PATH="/home/frappe/.local/bin:${BENCH_DIR}/env/bin:/usr/local/bin:/usr/bin:/bin"
MODULE_BASE="erpnext.regional.turkey"
PASS=0
FAIL=0
START_TIME=$(date +%s)

echo "============================================"
echo "  CADRO-ERP2 FULL TEST SUITE"
echo "  $(date)"
echo "============================================"

# Helper function
run_module() {
    local name=$1
    local module=$2
    echo ""
    echo "--- $name ---"
    OUTPUT=$(cd ${BENCH_DIR} && bench --site ${SITE} run-tests --module "${MODULE_BASE}.${module}" 2>&1)
    # Show detailed output for failures
    # unittest ends a successful run with "OK" or "OK (skipped=N)".
    if echo "$OUTPUT" | grep -qE "^OK( \(skipped=[0-9]+\))?$"; then
        echo "$OUTPUT" | grep -E "Ran|OK" | tail -2
        echo "  ✅ $name PASS"
        PASS=$((PASS + 1))
    else
        echo "$OUTPUT" | grep -E "FAIL|ERROR|Ran" | head -5
        echo "  ❌ $name FAIL"
        FAIL=$((FAIL + 1))
    fi
}

# === BACKEND TESTS ===
echo ""
echo "=== BACKEND UNIT TESTS ==="

run_module "Muhasebe" "test_muhasebe_unit"
run_module "Satinalma & Satis" "test_satinalma_satis_unit"
run_module "Uretim & Varlik" "test_uretim_varlik_unit"
run_module "Stok" "test_stok_unit"   # Stok en son — E2E şirketini kirletir

echo ""
echo "=== INTEGRATION TESTS (temiz DB gerekir) ==="
echo "  Temizleniyor..."
cd ${BENCH_DIR} && bench --site ${SITE} execute "exec(open('${SCRIPT_DIR}/cleanup_e2e.py').read())" || {
    echo "  ❌ Cleanup failed; integration tests need a clean E2E company. Aborting."
    exit 1
}
echo ""

run_module "E2E Full Flow" "test_e2e_muhasebe"
run_module "Smoke Test" "test_smoke_bataryasi"

echo ""
echo "=== UI TESTS ==="
run_module "UI Smoke" "test_ui_smoke"

echo ""
echo "=== EXISTING REGIONAL TESTS ==="
run_module "Turkey Regional" "test_turkey_regional"

END_TIME=$(date +%s)
DURATION=$((END_TIME - START_TIME))

echo ""
echo "============================================"
echo "  RESULTS: $PASS passed, $FAIL failed"
echo "  Duration: ${DURATION}s"
echo "============================================"

exit $FAIL
