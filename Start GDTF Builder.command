#!/bin/bash
cd "$(dirname "$0")"

echo ""
echo "  ⚡ GDTF Fixture Builder"
echo "  ─────────────────────────────"

# Check Python
if ! command -v python3 &>/dev/null; then
  echo "  ✗ Python3 niet gevonden. Installeer Python via python.org"
  read -p "  Druk op Enter om te sluiten..."
  exit 1
fi

echo "  → Installeer dependencies..."
pip3 install -r requirements.txt -q

echo "  → Server starten op http://localhost:5174"
echo "  → De browser opent automatisch"
echo ""
echo "  Stop de server: druk Ctrl+C in dit venster"
echo ""

python3 app.py
