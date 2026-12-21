#!/usr/bin/env bash
set -euo pipefail

# Run only in a fresh hosted runner, never against a deployed bench.
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted ]]
[[ $DB == mariadb || $DB == postgres ]]
[[ $SCENARIO == clean || $SCENARIO == upgrade ]]
repo=$PWD
bench=$(mktemp -d "$RUNNER_TEMP/cadro.XXXXXXXX")
site=test_cadro.localhost
mkdir -p "$bench"/{apps,sites,logs,config}
git init -q "$bench/apps/frappe"

cd "$bench"
python -m venv env
py=$bench/env/bin/python
"$py" -m pip install --quiet --upgrade pip
printf 'frappe\nerpnext\n' > sites/apps.txt
printf '%s\n' '{"db_host":"127.0.0.1","redis_cache":"redis://127.0.0.1:6379/0","redis_queue":"redis://127.0.0.1:6379/1","redis_socketio":"redis://127.0.0.1:6379/2"}' > sites/common_site_config.json
cd sites
cli() { "$py" -m frappe.utils.bench_helper frappe "$@"; }
install_source() {
  local pin
  pin=$(git -C "$repo" show "$1:cadro.baseline.json" | "$py" -c 'import json, sys; print(next(c["commit"] for c in json.load(sys.stdin)["components"] if c["name"] == "frappe"))')
  [[ $pin =~ ^[0-9a-f]{40}$ ]]
  if [[ $pin != "${installed_pin:-}" ]]; then
    git -C "$bench/apps/frappe" fetch -q --depth=1 https://github.com/frappe/frappe.git "$pin"
    git -C "$bench/apps/frappe" checkout -q --detach FETCH_HEAD
    [[ $(git -C "$bench/apps/frappe" rev-parse HEAD) == "$pin" ]]
    installed_pin=$pin
  fi
  mkdir "$bench/apps/erpnext"
  git -C "$repo" archive "$1" erpnext pyproject.toml README.md package.json | tar -xf - -C "$bench/apps/erpnext"
  "$py" -m pip install --quiet -e "$bench/apps/frappe" -e "$bench/apps/erpnext" coverage
}

if [[ $SCENARIO == upgrade ]]; then
  # The PR merge commit's first parent is the current base tip; the event's base.sha goes stale
  # once the base branch advances and is absent from the shallow checkout.
  PREVIOUS=$(git -C "$repo" rev-parse --verify HEAD^1)
  [[ $PREVIOUS =~ ^[0-9a-f]{40}$ ]]
  install_source "$PREVIOUS"
else
  install_source HEAD
fi
if [[ $DB == mariadb ]]; then
  db_args=(--db-port 3306 --db-root-username root --mariadb-user-host-login-scope '%')
else
  db_args=(--db-port 5432 --db-root-username postgres)
fi
cli new-site "$site" --db-type "$DB" --db-host 127.0.0.1 "${db_args[@]}" \
  --db-root-password cadro-ci-only --admin-password "$(openssl rand -hex 24)"
cli --site "$site" install-app erpnext
cli --site "$site" set-config allow_tests true --parse
verify_args=()
if [[ $SCENARIO == upgrade ]]; then
  # Load the previous regional DocTypes before recording a legacy payroll and its link.
  cli --site "$site" migrate
  # Bench resolves commands under installed apps. Only the disposable previous tree gets the helper.
  cp "$repo/scripts/cadro_ci_site.py" "$bench/apps/erpnext/erpnext/cadro_ci_site.py"
  cli --site "$site" execute erpnext.cadro_ci_site.seed_upgrade
  mv "$bench/apps/erpnext" "$bench/previous"
  install_source HEAD
  verify_args=(--upgrade)
fi
for pass in 1 2; do
  cli --site "$site" migrate
  "$py" "$repo/scripts/cadro_ci_site.py" "$site" verify "${verify_args[@]}"
  echo "Migration $pass: metadata, columns and 27 permission checks passed ($DB / $SCENARIO)." >> "$GITHUB_STEP_SUMMARY"
done
cp "$repo/scripts/cadro_ci_site.py" "$bench/apps/erpnext/erpnext/cadro_ci_site.py"
cli --site "$site" execute erpnext.cadro_ci_site.seed_concurrency
start_at=$(( $(date +%s) + 20 ))
for worker in 1 2; do
  cli --site "$site" execute erpnext.cadro_ci_site.insert_concurrent_payroll \
    --kwargs "{'start_at': $start_at}" > "$bench/logs/concurrent-$worker.log" 2>&1 &
  pids[$worker]=$!
done
passed=0
for worker in 1 2; do
  if wait "${pids[$worker]}"; then
    passed=$((passed + 1))
  # Both workers derive the same period name, so the primary key may reject the loser first.
  elif ! grep -Eq 'aktif bordro|UniqueValidationError|DuplicateEntryError|Record has changed since last read|could not serialize' \
    "$bench/logs/concurrent-$worker.log"; then
    cat "$bench/logs/concurrent-$worker.log"
    exit 1
  fi
done
[[ $passed == 1 ]]
cli --site "$site" execute erpnext.cadro_ci_site.verify_concurrency
echo "Concurrent duplicate payroll: one accepted, one rejected ($DB / $SCENARIO)." >> "$GITHUB_STEP_SUMMARY"
"$py" "$repo/scripts/cadro_ci_tests.py" "$site" | tee -a "$GITHUB_STEP_SUMMARY"