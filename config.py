import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, 'crystal.db')
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'uploads')

# Security: In production, set these environment variables.
# If not set, the app warns on startup and uses dev defaults.
SECRET_KEY = os.environ.get('SECRET_KEY')
PASSWORD = os.environ.get('CRYSTAL_PASSWORD')

if not SECRET_KEY or not PASSWORD:
    print("⚠️  WARNING: SECRET_KEY or CRYSTAL_PASSWORD not set in environment.", file=sys.stderr)
    print("   Using development defaults — DO NOT use in production!", file=sys.stderr)
    if not SECRET_KEY:
        SECRET_KEY = 'dev-secret-key-do-not-use-in-production'
    if not PASSWORD:
        PASSWORD = 'nh2024'

MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB max upload
