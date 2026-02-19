#!/usr/bin/env bash
# ============================================================================
# Content Safety AI — AWS Amplify Deployment Script
#
# Usage:
#   ./deploy.sh              # Deploy to sandbox (dev)
#   ./deploy.sh --prod       # Deploy to production
#   ./deploy.sh --secrets    # Set API keys in Lambda environment
#   ./deploy.sh --layer      # Build the ffmpeg Lambda layer
# ============================================================================

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")" && pwd)"
FUNCTION_NAME="content-safety-api"
REGION="${AWS_REGION:-us-east-1}"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log()  { echo -e "${GREEN}[deploy]${NC} $*"; }
warn() { echo -e "${YELLOW}[warn]${NC} $*"; }
err()  { echo -e "${RED}[error]${NC} $*" >&2; }

# --------------------------------------------------------------------------
# Pre-flight checks
# --------------------------------------------------------------------------

check_dependencies() {
    local missing=()
    for cmd in aws node npm python3 pip; do
        if ! command -v "$cmd" &>/dev/null; then
            missing+=("$cmd")
        fi
    done
    if [ ${#missing[@]} -gt 0 ]; then
        err "Missing dependencies: ${missing[*]}"
        err "Install them and re-run."
        exit 1
    fi
    log "All dependencies found"
}

# --------------------------------------------------------------------------
# Build the ffmpeg Lambda layer
# --------------------------------------------------------------------------

build_ffmpeg_layer() {
    log "Building ffmpeg Lambda layer..."

    local layer_dir="${PROJECT_ROOT}/layers/ffmpeg"
    mkdir -p "${layer_dir}/bin"

    if [ -f "${layer_dir}/bin/ffmpeg" ]; then
        log "ffmpeg binary already exists in layers/ffmpeg/bin — skipping download"
        return 0
    fi

    log "Downloading static ffmpeg build for Amazon Linux 2..."
    local tmp_dir
    tmp_dir=$(mktemp -d)

    curl -sL "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz" \
        -o "${tmp_dir}/ffmpeg.tar.xz"

    tar xf "${tmp_dir}/ffmpeg.tar.xz" -C "${tmp_dir}" --strip-components=1
    cp "${tmp_dir}/ffmpeg" "${layer_dir}/bin/ffmpeg"
    chmod +x "${layer_dir}/bin/ffmpeg"
    rm -rf "${tmp_dir}"

    log "ffmpeg layer ready at ${layer_dir}"
}

# --------------------------------------------------------------------------
# Install Python dependencies for Lambda packaging
# --------------------------------------------------------------------------

install_python_deps() {
    log "Installing Python dependencies..."
    pip install -r "${PROJECT_ROOT}/requirements.txt" \
        --target "${PROJECT_ROOT}/python_deps" \
        --platform manylinux2014_x86_64 \
        --only-binary=:all: \
        --upgrade \
        --quiet 2>/dev/null || {
            warn "Some packages lack manylinux wheels — falling back to standard install"
            pip install -r "${PROJECT_ROOT}/requirements.txt" \
                --target "${PROJECT_ROOT}/python_deps" \
                --upgrade --quiet
        }

    pip install mangum --target "${PROJECT_ROOT}/python_deps" --quiet
    log "Python dependencies installed"
}

# --------------------------------------------------------------------------
# Set API keys as Lambda environment variables
# --------------------------------------------------------------------------

set_secrets() {
    log "Setting API secrets on Lambda function..."

    if [ ! -f "${PROJECT_ROOT}/.env" ]; then
        err ".env file not found — copy .env.example to .env and fill in your keys"
        exit 1
    fi

    source <(grep -v '^\s*#' "${PROJECT_ROOT}/.env" | grep '=' | sed 's/^/export /')

    aws lambda update-function-configuration \
        --function-name "${FUNCTION_NAME}" \
        --region "${REGION}" \
        --environment "Variables={
            AWS_REGION_NAME=${AWS_REGION:-us-east-1},
            S3_BUCKET_NAME=${S3_BUCKET_NAME:-content-safety-media},
            DYNAMODB_TABLE_NAME=${DYNAMODB_TABLE_NAME:-content-metadata},
            DOWNLOAD_DIR=/tmp/downloads,
            LOG_LEVEL=${LOG_LEVEL:-INFO},
            ASSEMBLYAI_API_KEY=${ASSEMBLYAI_API_KEY:-},
            SIGHTENGINE_API_USER=${SIGHTENGINE_API_USER:-},
            SIGHTENGINE_API_SECRET=${SIGHTENGINE_API_SECRET:-},
            ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY:-}
        }" \
        --output text --query 'FunctionName' >/dev/null

    log "Secrets applied to ${FUNCTION_NAME}"
}

# --------------------------------------------------------------------------
# Deploy with Amplify
# --------------------------------------------------------------------------

deploy_sandbox() {
    log "Deploying to Amplify sandbox (dev)..."

    cd "${PROJECT_ROOT}/amplify"
    npm install --quiet
    npx ampx sandbox

    log "Sandbox deployment complete"
}

deploy_production() {
    log "Deploying to production..."

    cd "${PROJECT_ROOT}/amplify"
    npm install --quiet
    npx ampx pipeline-deploy --branch main

    log "Production deployment complete"
}

# --------------------------------------------------------------------------
# Show deployed endpoint
# --------------------------------------------------------------------------

show_endpoint() {
    local url
    url=$(aws lambda get-function-url-config \
        --function-name "${FUNCTION_NAME}" \
        --region "${REGION}" \
        --query 'FunctionUrl' \
        --output text 2>/dev/null || echo "")

    if [ -n "$url" ]; then
        log "API endpoint: ${url}"
        log "Health check: ${url}health"
        log "OpenAPI docs: ${url}docs"
    else
        warn "Function URL not found — deploy first"
    fi
}

# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

main() {
    check_dependencies

    case "${1:-}" in
        --prod|--production)
            build_ffmpeg_layer
            install_python_deps
            deploy_production
            set_secrets
            show_endpoint
            ;;
        --secrets)
            set_secrets
            ;;
        --layer)
            build_ffmpeg_layer
            ;;
        --endpoint)
            show_endpoint
            ;;
        *)
            build_ffmpeg_layer
            install_python_deps
            deploy_sandbox
            show_endpoint
            ;;
    esac
}

main "$@"
