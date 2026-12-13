#!/usr/bin/env bash
set -euo pipefail

# Stage OpenWrt APK package feeds and build the full GitHub Pages portal
# (latest firmware matrix, compiled vs remote commit SHA cards, APK feed list,
# interactive searchable package directory tree, and per-directory index.html).
#
# Usage:
#   stage-apk-repo.sh <src_root> <site_dir> <base_url> <profile> <zwrt_sha> <kernel_ver> [zwrt_branch]
#
# <src_root> can be either:
#   - a live ZWRT build dir containing bin/targets/zte/zx279133/packages, bin/packages/aarch64_cortex-a53, public-key.pem
#   - or an extracted apk-repo-raw dir with the same layout.

SRC_ROOT="${1:?Missing src_root}"
SITE_DIR="${2:?Missing site_dir}"
BASE_URL="${3:?Missing base_url}"
PROFILE="${4:?Missing profile}"
ZWRT_SHA="${5:?Missing zwrt_sha}"
KERNEL_VER="${6:?Missing kernel_ver}"
ZWRT_BRANCH="${7:-next}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

rm -rf "$SITE_DIR"
mkdir -p "$SITE_DIR/targets/zte/zx279133/packages" "$SITE_DIR/packages/aarch64_cortex-a53"
touch "$SITE_DIR/.nojekyll"

TARGET_PKG_DIR="${SRC_ROOT}/bin/targets/zte/zx279133/packages"
ARCH_PKG_DIR="${SRC_ROOT}/bin/packages/aarch64_cortex-a53"

if [ -d "$TARGET_PKG_DIR" ]; then
  cp -a "${TARGET_PKG_DIR}/." "${SITE_DIR}/targets/zte/zx279133/packages/"
fi

if [ -d "$ARCH_PKG_DIR" ]; then
  cp -a "${ARCH_PKG_DIR}/." "${SITE_DIR}/packages/aarch64_cortex-a53/"
fi

if [ -f "${SRC_ROOT}/public-key.pem" ]; then
  cp -a "${SRC_ROOT}/public-key.pem" "${SITE_DIR}/public-key.pem"
fi

BUILDER_REPO="${GH_REPO:-${GITHUB_REPOSITORY:-Nattsu39/ZWRT-builder}}"
BUILDER_SHA="${GITHUB_SHA:-}"
BUILDER_REF="${GITHUB_REF_NAME:-main}"
RUN_ID="${GITHUB_RUN_ID:-}"
RUN_URL=""
if [ -n "${GITHUB_SERVER_URL:-}" ] && [ -n "${GITHUB_REPOSITORY:-}" ] && [ -n "$RUN_ID" ]; then
  RUN_URL="${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/actions/runs/${RUN_ID}"
fi

EXTRA_ARGS=()
if [ -n "${RELEASES_JSON_OVERRIDE:-}" ]; then
  EXTRA_ARGS+=(--releases-json "$RELEASES_JSON_OVERRIDE")
fi
if [ "${SKIP_REMOTE_API:-false}" = "true" ]; then
  EXTRA_ARGS+=(--skip-remote-api)
fi

python3 "${SCRIPT_DIR}/build-pages-site.py" \
  --site-dir "$SITE_DIR" \
  --devices "${REPO_ROOT}/configs/devices.json" \
  --base-url "$BASE_URL" \
  --builder-repo "$BUILDER_REPO" \
  --upstream-repo "fxfall/ZWRT" \
  --upstream-branch "$ZWRT_BRANCH" \
  --profile "$PROFILE" \
  --zwrt-sha "$ZWRT_SHA" \
  --kernel-ver "$KERNEL_VER" \
  --builder-sha "$BUILDER_SHA" \
  --builder-ref "$BUILDER_REF" \
  --run-id "$RUN_ID" \
  --run-url "$RUN_URL" \
  "${EXTRA_ARGS[@]}"

du -sh "$SITE_DIR"
