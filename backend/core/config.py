import os
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get('LAST_SEEN_DATA_DIR', ROOT / 'backend' / 'runtime')).resolve()
FRAME_DIR = DATA_DIR / 'frames'
DATA_DIR.mkdir(parents=True, exist_ok=True)
FRAME_DIR.mkdir(parents=True, exist_ok=True)
DEFAULT_LAT, DEFAULT_LNG = 3.1466, 101.7113
ORIGINS = os.environ.get('LAST_SEEN_ORIGINS', 'http://localhost:3000,http://127.0.0.1:3000').split(',')
