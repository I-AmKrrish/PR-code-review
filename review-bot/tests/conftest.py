import sys
from pathlib import Path

# Ensure review-bot/ is on sys.path even if pytest is invoked from repo root.
REVIEW_BOT_DIR = Path(__file__).resolve().parent.parent
if str(REVIEW_BOT_DIR) not in sys.path:
    sys.path.insert(0, str(REVIEW_BOT_DIR))
