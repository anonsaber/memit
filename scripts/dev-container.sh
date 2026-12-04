#!/usr/bin/env bash
# [PLANS]: 1. Establish a reproducible Python Workers development environment and verify official MCP SDK and validation dependencies against the target runtime and free-tier CPU limits.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE_NAME="memit-dev:py312-node22"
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
        -e "UV_PROJECT_ENVIRONMENT=/opt/memit-venv" \
        -e "UV_PYTHON_INSTALL_DIR=/opt/uv-python" \
        -e "PYTHONPATH=/workspace:/workspace/src" \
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
        run_in_container bash -c "uv sync --python 3.12 --group dev && uv run pywrangler sync"
        ;;
    lint)
        run_in_container bash -c "ruff check src tests acceptance scripts/write_build_info.py && mypy src"
        ;;
    test)
        run_in_container bash -c "env -u PYTHONPATH pytest -v $*"
        ;;
    stage1)
        run_in_container bash -c "python3 acceptance/scripts/verify_stage1_runtime.py $*"
        ;;
    stage2)
        run_in_container bash -c "python3 acceptance/scripts/verify_stage2_contract.py $*"
        ;;
    stage3)
        run_in_container bash -c "python3 acceptance/scripts/verify_stage3_auth.py $*"
        ;;
    e2e)
        run_in_container bash -c "python3 acceptance/scripts/verify_e2e_live.py $*"
        ;;
    exec)
        run_in_container "$@"
        ;;
    *)
        echo "Usage: $0 {build|sync|lint|test|stage1|stage2|stage3|e2e|exec <cmd...>}"
        exit 2
        ;;
esac
