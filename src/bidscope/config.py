"""Settings, all from environment variables."""
import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(os.getenv("BIDSCOPE_ROOT", Path(__file__).resolve().parent.parent.parent))
REGION = "Region VII"


@dataclass
class Settings:
    data_dir: Path = ROOT / "data/runtime"
    model_dir: Path = ROOT / "models/runtime"
    api_key: str = field(default_factory=lambda: os.getenv("BIDSCOPE_API_KEY", "").strip())
    as_of: str = field(default_factory=lambda: os.getenv("BIDSCOPE_AS_OF", "").strip())
    cors: str = field(default_factory=lambda: os.getenv("BIDSCOPE_CORS_ORIGINS", "").strip())

    def today(self):
        return self.as_of or date.today().isoformat()
