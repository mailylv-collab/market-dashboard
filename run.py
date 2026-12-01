"""入口：python run.py dashboard|news|daily [--telegram]（embedded Python 不读当前目录，所以用这个脚本）。"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """读取本地 .env（已在 .gitignore 中，不会上传）。已存在的环境变量优先，云端用 GitHub Secrets。"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


load_dotenv()

from mdash.build import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
