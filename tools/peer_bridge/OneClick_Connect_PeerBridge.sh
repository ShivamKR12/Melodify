#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
echo "[Melodify Peer Bridge] Running One-Click Cross-PC & 5-Agent Setup..."
python3 tools/peer_bridge/network_setup.py --one-click
