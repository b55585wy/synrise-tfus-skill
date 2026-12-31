#!/usr/bin/env bash
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

TARGETS=(
  "${HOME}/.agents/skills/synrise-tfus"
  "${HOME}/.claude/skills/synrise-tfus"
  "${HOME}/.codex/skills/synrise-tfus"
)

for dst in "${TARGETS[@]}"; do
  mkdir -p "${dst}/scripts"
  cp -f "${SRC_DIR}/SKILL.md" "${dst}/SKILL.md"
  cp -f "${SRC_DIR}/README.md" "${dst}/README.md"
  cp -f "${SRC_DIR}/scripts/synrise_tfus_cli.py" "${dst}/scripts/synrise_tfus_cli.py"
  cp -f "${SRC_DIR}/scripts/update_skill.py" "${dst}/scripts/update_skill.py"
  cp -f "${SRC_DIR}/release.json" "${dst}/release.json"
  chmod +x "${dst}/scripts/synrise_tfus_cli.py"
  echo "[OK] Installed Agent Skill -> ${dst}"
done

BIN_DIR="${HOME}/.local/bin"
mkdir -p "${BIN_DIR}"
CLI_TARGET="${HOME}/.agents/skills/synrise-tfus/scripts/synrise_tfus_cli.py"
SHIM="${BIN_DIR}/synrise-tfus"
cat > "${SHIM}" <<EOF
#!/usr/bin/env bash
exec python3 "${CLI_TARGET}" "\$@"
EOF
chmod +x "${SHIM}"
echo "[OK] Created CLI shim -> ${SHIM}"

echo ""
echo "Next step — sign in once:"
echo "  python3 \"${CLI_TARGET}\" login --server https://tfus.synrise-tech.com"
echo "  (Add ~/.local/bin to PATH if not already present, and pass --no-proxy if behind a local proxy)"
