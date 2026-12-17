#!/usr/bin/env bash
# Sube al repositorio lo que haya cambiado el robot (cola, publicadas, estado, pruebas).
set -e
git config user.name "Fauna Imposible (robot)"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add -A cola publicadas estado prueba manual
if git diff --cached --quiet; then echo "Nada que guardar"; exit 0; fi
git commit -q -m "$1"
for i in 1 2 3 4; do
  if git pull --rebase -q && git push -q; then echo "Guardado"; exit 0; fi
  sleep 7
done
exit 1
