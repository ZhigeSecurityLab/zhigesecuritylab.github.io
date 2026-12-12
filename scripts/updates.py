"""Stage a verified release. Only the launcher activates it, after shutdown."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import tempfile
import threading
from urllib.request import Request, urlopen
import zipfile

import certifi

ROOT = Path(__file__).resolve().parents[1]
REPO = "ZhigeSecurityLab/zhigesecuritylab.github.io"
LOCK = threading.Lock()


def version(value):
    if not re.fullmatch(r"\d+\.\d+\.\d+", value):
        raise ValueError("版本号无效")
    return tuple(map(int, value.split(".")))


def download(url, limit):
    req = Request(url, headers={"User-Agent": "Zhige-Faculty-Editor"})
    with urlopen(req, timeout=45, context=ssl.create_default_context(cafile=certifi.where())) as response:
        data = response.read(limit + 1)
        if len(data) > limit or not response.url.startswith("https://"):
            raise ValueError("下载响应无效")
        return data


def stage(data, digest, target, platform, home):
    if "sha256:" + hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("安装包校验失败，已保留当前版本")
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        tmp = Path(tmp)
        archive = tmp / "download.zip"
        archive.write_bytes(data)
        with zipfile.ZipFile(archive) as z:
            if sum(i.file_size for i in z.infolist()) > 450_000_000:
                raise ValueError("解压大小异常")
            for i in z.infolist():
                parts = i.filename.split("/")
                if (parts[0] != "FacultyEditor" or ".." in parts or ".local" in parts
                        or "\\" in i.filename or ":" in i.filename or i.external_attr >> 28 == 10):
                    raise ValueError("安装包路径无效")
                path = Path(z.extract(i, tmp))
                if i.external_attr >> 16 & 0o111:
                    path.chmod(0o755)
        app = tmp / "FacultyEditor"
        if ((app/"VERSION").read_text().strip() != target or
                (app/"PLATFORM").read_text().strip() != platform or
                not (app/"scripts/faculty.py").is_file()):
            raise ValueError("安装包版本或平台不匹配")
        if (home/"pending").exists():
            raise ValueError("已有更新等待重启")
        app.rename(home/"pending")


def run(install, requested):
    if not (ROOT/"VERSION").exists():
        return {"message": "源码模式，请使用正式便携包获取更新。"}
    current = (ROOT/"VERSION").read_text().strip()
    platform = (ROOT/"PLATFORM").read_text().strip()
    name = "Zhige-Faculty-Editor-" + platform + ".zip"
    home = Path(os.environ.get("ZHIGE_INSTALL_ROOT", ROOT))
    with LOCK:
        try:
            if (home/"pending").exists():
                return {"message": "更新已就绪。关闭启动终端，再双击原入口即可启用。"}
            releases = json.loads(download(f"https://api.github.com/repos/{REPO}/releases?per_page=50", 5_000_000))
            candidates = []
            for release in releases:
                tag = release["tag_name"]
                if release["draft"] or release["prerelease"] or not re.fullmatch(r"faculty-editor-v\d+\.\d+\.\d+", tag):
                    continue
                target = tag.split("-v")[-1]
                for asset in release["assets"]:
                    if asset["name"] == name and version(target) > version(current):
                        candidates.append((target, asset.get("digest") or ""))
            if not candidates:
                return {"message": f"当前版本 v{current}，没有可用更新。"}
            target, digest = max(candidates, key=lambda pair: version(pair[0]))
            if not install:
                return {"version": target, "message": f"当前 v{current}，可更新到 v{target}。"}
            if target != requested or not re.fullmatch("sha256:[a-f0-9]{64}", digest):
                raise ValueError("版本或校验信息已变化，请重新检查")
            url = f"https://github.com/{REPO}/releases/download/faculty-editor-v{target}/{name}"
            stage(download(url, 130_000_000), digest, target, platform, home)
            return {"message": "更新已就绪。关闭启动终端，再双击原入口即可启用。"}
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
            raise RuntimeError(f"v{current} 更新检查或安装失败，当前版本可继续使用。{exc}") from exc
