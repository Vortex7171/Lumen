#!/usr/bin/env bash
set -euo pipefail

REPO_NAME="${1:-Lumen}"
if ! command -v gh >/dev/null 2>&1; then
  echo "GitHub CLI (gh) is required. Install it and run: gh auth login" >&2
  exit 1
fi
if ! command -v git >/dev/null 2>&1; then
  echo "Git is required." >&2
  exit 1
fi
if ! gh auth status >/dev/null 2>&1; then
  echo "Sign in first with: gh auth login" >&2
  exit 1
fi

OWNER="${GITHUB_OWNER:-$(gh api user --jq .login)}"
REMOTE="https://github.com/${OWNER}/${REPO_NAME}.git"

if [ ! -d .git ]; then
  git init -b main
fi
git add .
if ! git diff --cached --quiet; then
  git commit -m "Initial Lumen 0.1.0 preview"
fi

if ! gh repo view "${OWNER}/${REPO_NAME}" >/dev/null 2>&1; then
  VISIBILITY="${GITHUB_VISIBILITY:-private}"
  if [ "$VISIBILITY" = "public" ]; then
    gh repo create "${OWNER}/${REPO_NAME}" --public --source=. --remote=origin
  else
    gh repo create "${OWNER}/${REPO_NAME}" --private --source=. --remote=origin
  fi
else
  if git remote get-url origin >/dev/null 2>&1; then
    EXISTING_REMOTE="$(git remote get-url origin)"
    if [ "$EXISTING_REMOTE" != "$REMOTE" ]; then
      echo "Existing origin points to $EXISTING_REMOTE, not $REMOTE. Fix it manually before publishing." >&2
      exit 1
    fi
  else
    git remote add origin "$REMOTE"
  fi
fi

git push -u origin main
printf '\nRepository published: %s\n' "$REMOTE"
printf 'To build the first release: git tag v0.1.0 && git push origin v0.1.0\n'
