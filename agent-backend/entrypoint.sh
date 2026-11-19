#!/bin/sh
set -e

python -c "
import os, sys

from app.infra.llm import check_llm_ready
try:
    check_llm_ready()
except Exception as e:
    sys.exit(f'LLM configuration error: {e}')

from kubernetes import config
try:
    config.load_incluster_config()
except Exception as e:
    sys.exit(f'Cannot load in-cluster kubeconfig: {e}')

database_url = os.getenv('DATABASE_URL')
if database_url:
    import psycopg
    try:
        with psycopg.connect(database_url, connect_timeout=5) as conn:
            pass
    except Exception as e:
        sys.exit(f'DATABASE_URL is set but Postgres is unreachable: {e}')
"

exec uvicorn app.main:app --host 0.0.0.0 --port 8000
