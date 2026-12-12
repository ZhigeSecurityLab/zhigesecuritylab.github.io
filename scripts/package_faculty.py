"""Assemble portable releases from clean, pre-provisioned runtimes."""
from pathlib import Path
import argparse
import hashlib
import shutil
import zipfile
import re

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("version")
parser.add_argument("inputs", type=Path, help="Directory of per-platform runtime and gh files")
args = parser.parse_args()
assert re.fullmatch(r"\d+\.\d+\.\d+", args.version)
out = root.parent / ("Faculty-v" + args.version)
out.mkdir(exist_ok=True)
sums = []
for platform in ("Windows", "macOS-Apple-Silicon", "macOS-Intel"):
    app = root / ".local" / "build" / platform / "FacultyEditor"
    if app.exists():
        shutil.rmtree(app)
    app.mkdir(parents=True)
    windows = platform == "Windows"
    binary = "gh.exe" if windows else "gh"
    src = args.inputs / platform
    shutil.copy2(src / binary, app / binary)
    shutil.copytree(src / "runtime", app / "runtime",
                    ignore=shutil.ignore_patterns("*.pyc", "__pycache__", "._*", ".DS_Store", "pip", "pip-*"))
    if not windows:
        for dep in ("certifi", "markdown_it", "mdurl"):
            shutil.copytree(args.inputs / "Windows/runtime" / dep, app/"runtime/lib/python3.12/site-packages"/dep,
                            ignore=shutil.ignore_patterns("*.pyc", "__pycache__"))
    for folder in ("assets", "content", "scripts", "faculty_editor"):
        shutil.copytree(root / folder, app / folder, ignore=shutil.ignore_patterns(
            "test_*", "package_*", "publish.py", "*.pyc", "__pycache__", "._*", ".DS_Store", "draft-preview.jpg"))
    shutil.copy2(root/"portable/launch.py", app/"launch.py")
    (app/"VERSION").write_text(args.version)
    (app/"PLATFORM").write_text(platform)
    (app/"使用说明.txt").write_text(
        f"Zhige Faculty Editor v{args.version} · {platform}\n"
        "完整解压到本机可写目录，双击 Start-Faculty-Editor。请勿在压缩包内运行。\n"
        "首次使用先确认同步成功。请以 garrisongys 授权。保存仅更新本地预览，推送会更新正式网站。\n"
        "重新读取前请保存草稿，备份在当前版本的 .local/backups。ORCID 只读取公开成果，核对后勾选展示。\n"
        "更新下载后关闭启动终端，再双击原入口。保留整个目录，旧版本和草稿请勿外发。\n", encoding="utf-8-sig")
    if windows:
        (app/"Start-Faculty-Editor.bat").write_bytes(
            b'@echo off\r\nchcp 65001 >nul\r\ncd /d "%~dp0"\r\nruntime\\python.exe -B -X utf8 launch.py\r\nif errorlevel 1 pause\r\n')
    else:
        start = app/"Start-Faculty-Editor.command"
        start.write_text('#!/bin/zsh\ncd "${0:A:h}"\nexec ./runtime/bin/python3.12 -B -X utf8 launch.py\n')
        start.chmod(0o755)
    path = out / f"Zhige-Faculty-Editor-{platform}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        for f in sorted(app.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(app.parent))
    sums.append(hashlib.sha256(path.read_bytes()).hexdigest()+"  "+path.name)
    print(path, flush=True)
(out/"SHA256SUMS.txt").write_text("\n".join(sums)+"\n")
