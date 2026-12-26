"""Apple Silicon 検査で使う GitHub 所有者と既定ブランチ。"""

import re

LOGIN = "yukiyukiyukihiro"
PREFIX = LOGIN + "/"
REPOSITORY = re.compile(re.escape(PREFIX) + r"katana-[a-z-]+")


def default_branch(repo: str) -> str:
    return "master" if repo == PREFIX + "katana-render-runtime" else "main"
