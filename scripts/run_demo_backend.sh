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
  export CIVICFIN_SOURCES_JSON='[
    {"source_id":"pm-kisan","publisher":"Ministry of Agriculture & Farmers Welfare, Government of India","domains":["pmkisan.gov.in","fw.pmkisan.gov.in"],"jurisdiction":"India","description":"Official PM-KISAN portal and guidelines subdomain","active":true},
    {"source_id":"rbi","publisher":"Reserve Bank of India","domains":["rbi.org.in","www.rbi.org.in"],"jurisdiction":"India","description":"Official Reserve Bank of India website","active":true},
    {"source_id":"sebi","publisher":"Securities and Exchange Board of India","domains":["www.sebi.gov.in"],"jurisdiction":"India","description":"Official SEBI website","active":true},
    {"source_id":"dfs","publisher":"Department of Financial Services, Ministry of Finance, Government of India","domains":["www.financialservices.gov.in","www.pmjdy.gov.in","pmjdy.gov.in"],"jurisdiction":"India","description":"Official Department of Financial Services and PMJDY websites","active":true},
    {"source_id":"pib","publisher":"Press Information Bureau, Government of India","domains":["www.pib.gov.in","static.pib.gov.in"],"jurisdiction":"India","description":"Official Government of India press releases and document repository","active":true}
  ]'
fi

llm_values_set=0
for name in LLM_BASE_URL LLM_API_KEY LLM_MODEL; do
  if [[ -n "${!name:-}" ]]; then llm_values_set=$((llm_values_set + 1)); fi
done
if [[ "${llm_values_set}" -ne 0 && "${llm_values_set}" -ne 3 ]]; then
  echo "LLM configuration is partial. Set all three LLM_* variables or leave all unset." >&2
  exit 1
fi
if [[ "${llm_values_set}" -eq 0 && -t 0 ]]; then
  read -r -p "Enable Groq answer generation for this run? [y/N] " enable_groq
  if [[ "${enable_groq}" =~ ^[Yy]$ ]]; then
    read -r -s -p "Enter a newly rotated Groq API key (input hidden): " groq_key
    printf '\n'
    if [[ -z "${groq_key}" ]]; then
      echo "No key entered; continuing with evidence-only abstention." >&2
    else
      export LLM_BASE_URL="https://api.groq.com/openai/v1"
      export LLM_API_KEY="${groq_key}"
      export LLM_MODEL="openai/gpt-oss-20b"
      unset groq_key
    fi
  fi
fi

echo "CivicFin demo API: http://127.0.0.1:8000"
echo "Demo database and documents: ${CIVICFIN_DATA_DIR}"
echo "Approved publisher domains: PM-KISAN, RBI, SEBI, DFS and PIB"
if [[ -n "${LLM_BASE_URL:-}" && -n "${LLM_API_KEY:-}" && -n "${LLM_MODEL:-}" ]]; then
  echo "Groq-compatible answer provider: enabled (credentials are not displayed)"
else
  echo "LLM provider: not configured; assistant will abstain and show verified evidence"
fi

"${demo_python}" -m uvicorn backend.app.main:app --host 127.0.0.1 --port "${PORT:-8000}"
