"""Runtime configuration, overridable through environment variables."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STORAGE_DIR = Path(os.getenv("HOLOSURG_STORAGE", BASE_DIR / "storage"))
DB_PATH = Path(os.getenv("HOLOSURG_DB", STORAGE_DIR / "holosurg.db"))

# Upload limits (secure file handling)
MAX_UPLOAD_BYTES = int(os.getenv("HOLOSURG_MAX_UPLOAD_MB", "1024")) * 1024 * 1024
MAX_FILES = int(os.getenv("HOLOSURG_MAX_FILES", "4000"))

# Meshing
MAX_VOXELS_PER_AXIS = int(os.getenv("HOLOSURG_MAX_AXIS", "256"))
TARGET_FACES_PER_STRUCTURE = int(os.getenv("HOLOSURG_TARGET_FACES", "120000"))

# Optional MONAI bundle / TorchScript model for AI segmentation
MONAI_MODEL_PATH = os.getenv("HOLOSURG_MONAI_MODEL", "")

CORS_ORIGINS = [o.strip() for o in os.getenv("HOLOSURG_CORS", "*").split(",") if o.strip()]

STORAGE_DIR.mkdir(parents=True, exist_ok=True)
