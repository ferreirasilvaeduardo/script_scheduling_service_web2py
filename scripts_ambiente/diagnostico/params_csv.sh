#!/bin/sh
set -eu

. "$SSS_CONTEXT_FILE"
awk -F'|' 'NR > 1 { count++ } END { print count + 0 }' "$SSS_PARAMS_CSV"
