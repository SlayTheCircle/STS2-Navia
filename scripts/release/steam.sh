#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
source scripts/dev-env.sh
if [[ -n "${MOD_WORKSPACE_MAINTENANCE:-}" ]]; then
    python3 "$MOD_WORKSPACE_MAINTENANCE/sync.py" "$PWD"
fi
if [[ -f local_dev/workshop/config.sh ]]; then source local_dev/workshop/config.sh; fi
exec python3 scripts/release/workshop.py "$@" --repository "${REPO:-SlayTheCircle/$MOD_ID}" \
    --account "${STEAM_ACCOUNT:?Set STEAM_ACCOUNT to the cached Steam login name}" \
    --owner "${WORKSHOP_OWNER:?Set WORKSHOP_OWNER to the item owner SteamID64}" \
    --steamcmd "${STEAMCMD:-steamcmd}" --title "${VDF_TITLE:-$MOD_ID}"
