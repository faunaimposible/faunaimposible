#!/usr/bin/env bash
# Abre un aviso (issue) en el repositorio; GitHub lo manda por correo a quien vigila el repo.
TITULO="⚠️ $1 ($(TZ=Europe/Madrid date +%d/%m/%Y))"
ENLACE="$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID"
if gh issue list --state open --search "\"$TITULO\" in:title" --json number --jq 'length' | grep -qv '^0$'; then
  echo "Ya hay un aviso abierto con ese título"; exit 0
fi
gh issue create --title "$TITULO" --body "El robot ha fallado. Detalles: $ENLACE

Si no sabes qué pasa, pásale este enlace a Claude."
