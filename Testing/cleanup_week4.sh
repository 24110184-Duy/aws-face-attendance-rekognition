#!/usr/bin/env bash
# Wrapper for Week 4 Resource Cleanup, Log-Retention Optimization & Verification.
# Runs safely on AWS CloudShell and saves a timestamped audit log.
#
# Examples:
#   bash Testing/cleanup_week4.sh --dry-run
#   bash Testing/cleanup_week4.sh --set-log-retention 14
#   bash Testing/cleanup_week4.sh --execute --confirm-delete-all
#   bash Testing/cleanup_week4.sh --verify
set -euo pipefail
export AWS_PAGER=""
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG="cleanup_week4_$(date -u +%Y%m%dT%H%M%SZ).log"

echo "Audit log: $LOG"
python3 -u "${SCRIPT_DIR}/cleanup_week4.py" "$@" | tee "$LOG"
