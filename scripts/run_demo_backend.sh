#!/usr/bin/env bash
set -euo pipefail

demo_python="${VIRTUAL_ENV:-civicfin_env}/bin/python"
if [[ ! -x "${demo_python}" ]]; then
  echo "Activate the project environment first: source civicfin_env/bin/activate" >&2
  exit 1
fi

export APP_ENV="${APP_ENV:-development}"
export CIVICFIN_DATA_DIR="${CIVICFIN_DATA_DIR:-./data/demo}"
export DATABASE_PATH="${DATABASE_PATH:-${CIVICFIN_DATA_DIR}/civicfin.sqlite3}"
export DOCUMENT_STORAGE_PATH="${DOCUMENT_STORAGE_PATH:-${CIVICFIN_DATA_DIR}/documents}"
export FAISS_INDEX_DIR="${FAISS_INDEX_DIR:-${CIVICFIN_DATA_DIR}/indexes}"
if [[ -z "${CIVICFIN_SOURCES_JSON:-}" ]]; then
  export CIVICFIN_SOURCES_JSON='[{"source_id":"pm-kisan","publisher":"Ministry of Agriculture & Farmers Welfare, Government of India","domains":["pmkisan.gov.in"],"jurisdiction":"India","description":"Official PM-KISAN scheme portal","active":true}]'
fi

echo "CivicFin demo API: http://127.0.0.1:8000"
echo "Demo database and documents: ${CIVICFIN_DATA_DIR}"
echo "Official source allowlist: PM-KISAN (pmkisan.gov.in)"
if [[ -n "${LLM_BASE_URL:-}" && -n "${LLM_API_KEY:-}" && -n "${LLM_MODEL:-}" ]]; then
  echo "Configured LLM provider: enabled (credentials are not displayed)"
else
  echo "LLM provider: not configured; assistant will abstain and show verified evidence"
fi

"${demo_python}" -m uvicorn backend.app.main:app --host 127.0.0.1 --port "${PORT:-8000}"
