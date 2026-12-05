#!/usr/bin/env bash
# Read-only environment check. Never uses sudo. Exit code 1 if anything fails.
set -u
fail=0
ok()  { printf '  [ok]   %s\n' "$1"; }
bad() { printf '  [FAIL] %s\n         fix: %s\n' "$1" "$2"; fail=1; }

echo "Environment check"

if command -v git >/dev/null; then ok "git $(git --version | awk '{print $3}')"
else bad "git missing" "run: bash scripts/fedora-setup.sh"; fi

if command -v docker >/dev/null; then
  if docker info >/dev/null 2>&1; then ok "docker daemon reachable without sudo"
  else bad "docker installed but this session cannot use it" \
    "sudo systemctl enable --now docker; confirm 'docker' appears in: id -nG; then log out and back in so VS Code inherits the group"; fi
  if docker compose version >/dev/null 2>&1; then ok "docker compose $(docker compose version --short)"
  else bad "docker compose v2 missing" "run: bash scripts/fedora-setup.sh"; fi
else
  bad "docker missing" "run: bash scripts/fedora-setup.sh"
fi

if command -v node >/dev/null; then
  major="$(node -v | sed 's/v\([0-9]*\).*/\1/')"
  if [ "$major" -ge 20 ]; then ok "node $(node -v)"
  else bad "node $(node -v) is older than 20" "sudo dnf install nodejs npm"; fi
else bad "node missing" "run: bash scripts/fedora-setup.sh"; fi

if command -v npm >/dev/null; then ok "npm $(npm -v)"
else bad "npm missing" "run: bash scripts/fedora-setup.sh"; fi

free_gb="$(df -BG --output=avail . | tail -1 | tr -dc '0-9')"
if [ "${free_gb:-0}" -ge 15 ]; then ok "${free_gb} GB free disk"
else bad "only ${free_gb:-0} GB free (need 15)" "free disk space"; fi

for p in 8000 8080 5433; do
  if ss -ltn "( sport = :$p )" 2>/dev/null | grep -q LISTEN; then
    bad "port $p already in use" "find it with: ss -ltnp | grep :$p"
  else ok "port $p free"; fi
done

echo "  [info] SELinux: $(getenforce 2>/dev/null || echo unknown) (do not disable)"

if [ "$fail" -eq 0 ]; then echo "All checks passed."; else echo "Checks failed."; fi
exit "$fail"
