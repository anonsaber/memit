#!/usr/bin/env bash
# TypeScript Cloudflare Workers development container helper.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE_NAME="memit-dev:node22"
LOG_DIR="${ROOT_DIR}/.logs"
mkdir -p "${LOG_DIR}"

build_image() {
    local build_log="${LOG_DIR}/docker-build.log"
    echo "[dev-container] Building ${IMAGE_NAME} (log: ${build_log})..."
    if ! docker build -f "${ROOT_DIR}/Dockerfile.dev" -t "${IMAGE_NAME}" "${ROOT_DIR}" >"${build_log}" 2>&1; then
        echo "[dev-container] Build failed. Full log:"
        cat "${build_log}"
        exit 1
    fi
    tail -n 20 "${build_log}"
}

ensure_image() {
    if ! docker image inspect "${IMAGE_NAME}" >/dev/null 2>&1; then
        build_image
    fi
}

run_in_container() {
    ensure_image
    local env_args=()
    if [[ -f "${ROOT_DIR}/.env" ]]; then
        env_args=(--env-file "${ROOT_DIR}/.env")
    fi
    docker run --rm \
        -v "${ROOT_DIR}:/workspace" \
        -w /workspace \
        "${env_args[@]}" \
        "${IMAGE_NAME}" \
        "$@"
}

cmd="${1:-help}"
shift || true

case "${cmd}" in
    build)
        build_image
        ;;
    sync)
        run_in_container bash -c "npm ci --legacy-peer-deps"
        ;;
    lint)
        run_in_container bash -c "npm run typecheck && npm run check:brand && npm run check:docs"
        ;;
    test)
        run_in_container bash -c "npm test -- $*"
        ;;
    exec)
        run_in_container "$@"
        ;;
    *)
        echo "Usage: $0 {build|sync|lint|test|exec <cmd...>}"
        exit 2
        ;;
esac
