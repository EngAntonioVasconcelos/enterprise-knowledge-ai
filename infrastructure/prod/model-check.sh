#!/bin/sh
# Daily check that the language model answers (C2).
#
# Runs scripts.check_model inside the api container: one tiny call with
# the production key, no company data. When it works it calls the
# monitor's heartbeat, whose URL lives in model.heartbeat (chmod 600,
# never in Git, never printed). When a day passes without that call (key
# refused, spending limit reached, provider down) the monitor sends an
# e-mail, before the people testing notice.
#
# Run from infrastructure/prod, by hand or from cron:
#   sh model-check.sh
set -eu
cd "$(dirname "$0")"

STAMP=$(date -u +%Y-%m-%dT%H:%M:%SZ)
if docker compose exec -T api python -m scripts.check_model; then
  if [ -s model.heartbeat ]; then
    curl -fsS --retry 3 -o /dev/null "$(cat model.heartbeat)" && echo "Monitor avisado."
  else
    echo "AVISO: falta model.heartbeat; o monitor nao foi avisado."
  fi
  echo "OK: modelo $STAMP"
else
  echo "FALHOU: modelo $STAMP (o monitor nao foi avisado e vai enviar um e-mail)"
  exit 1
fi
