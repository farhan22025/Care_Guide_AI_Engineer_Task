#!/usr/bin/env bash
# One-time Fedora setup for the Document Intelligence project.
# Run as your normal user (it calls sudo itself):  bash scripts/fedora-setup.sh
set -euo pipefail

if [ "$(id -u)" -eq 0 ]; then
  echo "Run this as a normal user, not root." >&2
  exit 1
fi

. /etc/os-release
if [ "${ID:-}" != "fedora" ]; then
  echo "This script targets Fedora; found '${ID:-unknown}'." >&2
  exit 1
fi
echo "Fedora ${VERSION_ID}"

echo "== Base packages"
sudo dnf -y install git curl make jq iproute python3 python3-pip \
  tesseract tesseract-langpack-eng poppler-utils

node_major=0
npm_major=0
if command -v node >/dev/null 2>&1; then
  node_major="$(node -v | sed 's/v\([0-9]*\).*/\1/')"
fi
if command -v npm >/dev/null 2>&1; then
  npm_major="$(npm -v | sed 's/\([0-9]*\).*/\1/')"
fi
if [ "$node_major" -ge 20 ] && [ "$npm_major" -ge 10 ]; then
  echo "Node.js $(node -v) and npm $(npm -v) already meet the requirements."
else
  sudo dnf -y install nodejs npm
fi

echo "== Removing podman-docker shim if present (conflicts with Docker)"
sudo dnf -y remove podman-docker 2>/dev/null || true

echo "== Docker Engine"
install_docker_ce() {
  sudo curl -fsSL https://download.docker.com/linux/fedora/docker-ce.repo \
    -o /etc/yum.repos.d/docker-ce.repo &&
  sudo dnf -y install docker-ce docker-ce-cli containerd.io \
    docker-buildx-plugin docker-compose-plugin
}

if install_docker_ce; then
  echo "Installed Docker CE from Docker's repository."
else
  echo "Docker's repo does not support this Fedora release yet; falling back to moby-engine." >&2
  sudo rm -f /etc/yum.repos.d/docker-ce.repo
  sudo dnf -y install moby-engine docker-compose
  if ! docker compose version >/dev/null 2>&1 && command -v docker-compose >/dev/null; then
    sudo mkdir -p /usr/local/lib/docker/cli-plugins
    sudo ln -sf "$(command -v docker-compose)" /usr/local/lib/docker/cli-plugins/docker-compose
  fi
fi

sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"

echo "== SELinux mode (left unchanged)"
getenforce || true

echo "== Node version"
node -v
major="$(node -v | sed 's/v\([0-9]*\).*/\1/')"
if [ "$major" -lt 20 ]; then
  echo "WARNING: Node $major is older than 20. Frontend builds run in containers, so this only affects host dev." >&2
fi

echo "== Verifying Docker in a docker-group shell"
sg docker -c "docker --version && docker compose version && docker run --rm hello-world >/dev/null && echo 'hello-world OK'"

echo
echo "Done. Log out and back in (so VS Code and its terminals get the docker group),"
echo "then run:  bash scripts/check-env.sh"
