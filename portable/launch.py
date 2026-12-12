"""Stable entry point. Never overwrite a running Python installation."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import re
import socket

home = Path(__file__).resolve().parent
os.environ["ZHIGE_INSTALL_ROOT"] = str(home)
pointer = home/"active.txt"
pending = home/"pending"


def start(app, check=False):
    python = app/("runtime/python.exe" if os.name == "nt" else "runtime/bin/python3.12")
    args = ["--check-package"] if check else ["--open"]
    return subprocess.call([python, "-B", "-X", "utf8", "scripts/faculty.py", *args], cwd=app)


def activate(previous):
    version = (pending/"VERSION").read_text().strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Invalid update")
    target = home/("app-" + version)
    if (previous/".local").is_dir():
        shutil.copytree(previous/".local", pending/".local", dirs_exist_ok=True)
    shutil.copy2(previous/"content/site.json", pending/"content/site.json")
    for image in (previous/"assets/people").iterdir():
        if image.is_file() and not (pending/"assets/people"/image.name).exists():
            shutil.copy2(image, pending/"assets/people")
    if start(pending, True):
        raise RuntimeError("Update failed startup check")
    pending.rename(target)
    tmp = home/"active.tmp"
    tmp.write_text(target.name)
    tmp.replace(pointer)
    return target


if __name__ == "__main__":
    with socket.socket() as lock:
        lock.bind(("127.0.0.1", 18082))
        lock.listen(1)
        app = home
        if pointer.exists():
            name = pointer.read_text().strip()
            if not re.fullmatch(r"app-\d+\.\d+\.\d+", name):
                raise ValueError("Invalid installation")
            app = home/name
        if pending.is_dir():
            try:
                app = activate(app)
            except Exception as exc:
                print("更新未启用，继续使用原版本。", exc)
        sys.exit(start(app))
