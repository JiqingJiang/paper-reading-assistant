#!/usr/bin/env bash
set -euo pipefail

# One-command deploy to Hugging Face Spaces (Docker SDK)
# Usage:
#   HF_TOKEN=hf_xxx bash scripts/deploy_hf_space.sh <hf-username>/<space-name>
# Example:
#   HF_TOKEN=hf_xxx bash scripts/deploy_hf_space.sh JiqingJiang/paperlens

if [ "${1:-}" = "" ]; then
  echo "Usage: HF_TOKEN=hf_xxx bash scripts/deploy_hf_space.sh <hf-username>/<space-name>" >&2
  exit 1
fi

SPACE_ID="$1"
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "[1/4] Exporting clean repository snapshot (respecting .gitignore / tracked files)..."
git -C "$REPO_ROOT" archive HEAD | tar -x -C "$TMP_DIR"

echo "[2/4] Applying Hugging Face Space README.md (YAML frontmatter: sdk=docker, app_port=7860)..."
cp "$TMP_DIR/deploy/hf-space-README.md" "$TMP_DIR/README.md"

echo "[3/4] Removing non-runtime directories from Space bundle..."
rm -rf "$TMP_DIR/evals" "$TMP_DIR/docs" "$TMP_DIR/.agents" "$TMP_DIR/.claude" "$TMP_DIR/.github"

echo "[4/4] Pushing to Hugging Face Space: https://huggingface.co/spaces/${SPACE_ID}"
cd "$TMP_DIR"
git init -q -b main
git config user.name "PaperLens Deploy"
git config user.email "deploy@paperlens.local"
git add -A
git commit -q -m "Deploy PaperLens to Hugging Face Spaces"

if [ -n "${HF_TOKEN:-}" ]; then
  REMOTE_URL="https://user:${HF_TOKEN}@huggingface.co/spaces/${SPACE_ID}"
else
  REMOTE_URL="https://huggingface.co/spaces/${SPACE_ID}"
fi

git push --force "$REMOTE_URL" main
echo "Done! Check build logs at: https://huggingface.co/spaces/${SPACE_ID}"
