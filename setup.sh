#!/bin/sh
# Creates .env with fresh secrets. Safe to run again: it never overwrites a value.
set -eu
cd "$(dirname "$0")"
[ -f .env ] || cp .env.example .env
chmod 600 .env
for name in API_KEY REACHER_SECRET; do
  if grep -q "^$name=$" .env; then
    secret=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')
    sed "s/^$name=$/$name=$secret/" .env > .env.tmp && cat .env.tmp > .env && rm .env.tmp
    echo "Generated $name"
  fi
done
echo "Now edit .env: set HELLO_NAME, FROM_EMAIL and CANARY_EMAILS."
