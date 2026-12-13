#!/bin/sh
# usage: build.sh <entry> <outdir>
set -e
NODE_PATH=/opt/npm-tools/node_modules /opt/npm-tools/node_modules/.bin/esbuild "$1" --bundle --outdir="$2" \
  --loader:.js=jsx --loader:.jsx=jsx --loader:.woff2=file --loader:.woff=file --loader:.svg=file --loader:.png=file \
  --jsx=automatic --alias:axios=/home/claude/harness/axios-stub.js \
  --define:import.meta.env.BASE_URL='"/"' --define:import.meta.env.VITE_API_URL='""' --define:import.meta.env.DEV=false --define:import.meta.env.MODE='"harness"' \
  --log-level=warning
