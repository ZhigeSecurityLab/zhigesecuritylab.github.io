"""Local, profile-scoped editor for the GitHub user garrisongys."""
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, unquote
import base64
import copy
import hashlib
from datetime import datetime
import json
import mimetypes
import os
import re
import secrets
import ssl
import shutil
import subprocess
import sys
import threading
import webbrowser
from urllib.request import Request, urlopen
import certifi

import admin
import updates
import publications
from build import DEFAULT_AVATARS, ROOT, OUT, MARKDOWN, build, validate
from media import store_avatar

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

VERSION = (ROOT / "VERSION").read_text().strip() if (ROOT / "VERSION").is_file() else "dev"
OWNER = "garrisongys"
BRANCH = "main"
STUDENT = False
REPO = "ZhigeSecurityLab/zhigesecuritylab.github.io"
UI = ROOT / "faculty_editor"
CONFIG = ROOT / ".local/faculty-github-auth"
BASELINE = ROOT / ".local/faculty-baseline.json"
BINDING = ROOT / ".local/member-binding-main.json"
TOKEN = secrets.token_urlsafe(32)
AUTH_STATE = {"state": "idle"}
SYNC_STATE = {"state": "idle", "message": "尚未同步"}
LOCK = threading.Lock()
FIELDS = ("name", "role", "url", "bio_markdown", "description")
DRAFT_AVATAR = "assets/people/draft-preview.jpg"
DRAFT_NAMES = {"en": "Faculty preview", "zh": "教师资料预览"}

SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())


def gh(args, payload=None):
    binary = gh_binary()
    if not binary:
        raise RuntimeError("请先安装 GitHub CLI。")
    env = dict(os.environ, GH_CONFIG_DIR=str(CONFIG), GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1")
    result = subprocess.run([binary] + args, input=json.dumps(payload) if payload is not None else None,
                            encoding="utf-8", errors="replace", capture_output=True, cwd=ROOT, env=env, timeout=35)
    if result.returncode:
        if "401" in result.stderr or "gh auth login" in result.stderr:
            raise RuntimeError("GitHub 未登录或授权失效，请重新连接 GitHub。")
        if "403" in result.stderr:
            raise RuntimeError("GitHub 拒绝访问 (403)，请检查组织授权、写权限或请求限额。")
        if "404" in result.stderr:
            raise FileNotFoundError("GitHub 文件不存在")
        if "409" in result.stderr or "422" in result.stderr:
            raise RuntimeError("远程内容已变化，请重新同步后重试；本地资料已保留。")
        raise RuntimeError("GitHub 请求失败，请检查登录、仓库权限和网络。")
    return json.loads(result.stdout) if result.stdout.strip() else {}


def gh_binary():
    bundled = ROOT / ("gh.exe" if os.name == "nt" else "gh")
    return str(bundled) if bundled.is_file() else (admin.publish.gh_path() if admin.publish else shutil.which("gh"))


def connection():
    if not gh_binary():
        return {"installed": False, "connected": False, "account": "", "login": dict(AUTH_STATE)}
    user = ""
    try:
        user = gh(["api", "user"])["login"]
        repo = gh(["api", "repos/" + REPO])
        allowed = bool(repo.get("permissions", {}).get("push"))
        if STUDENT and not OWNER and allowed:
            select_student_owner(user)
        return {"installed": True, "connected": user.lower() == OWNER.lower() and allowed,
                "account": user, "login": dict(AUTH_STATE)}
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        return {"installed": True, "connected": False, "account": user, "login": dict(AUTH_STATE), "error": str(exc)}


def login():
    if AUTH_STATE["state"] == "waiting":
        return dict(AUTH_STATE)
    if not gh_binary():
        raise RuntimeError("请先安装 GitHub CLI。")
    AUTH_STATE.update(state="waiting", message="正在获取一次性验证码…", url="https://github.com/login/device")
    threading.Thread(target=_login, daemon=True).start()
    return dict(AUTH_STATE)


def _login():
    try:
        CONFIG.mkdir(parents=True, exist_ok=True)
        CONFIG.chmod(0o700)
        env = dict(os.environ, GH_CONFIG_DIR=str(CONFIG), GH_NO_UPDATE_NOTIFIER="1")
        if os.name != "nt":
            env["GH_BROWSER"] = "/usr/bin/true"
        process = subprocess.Popen([gh_binary(), "auth", "login", "--web", "--hostname", "github.com",
                                    "--git-protocol", "https"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", cwd=ROOT, env=env)
        process.stdin.write("\n")
        process.stdin.flush()
        timer = threading.Timer(900, process.terminate)
        timer.start()
        try:
            for line in process.stdout:
                match = re.search(r"\b([A-Z0-9]{4}-[A-Z0-9]{4})\b", line)
                if match:
                    AUTH_STATE.update(code=match.group(1), message=f"请用 {OWNER or '自己的 GitHub 账号'} 在 GitHub 输入验证码并授权。")
            exit_code = process.wait()
        finally:
            timer.cancel()
        AUTH_STATE.pop("code", None)
        status = connection() if exit_code == 0 else {}
        if status.get("connected"):
            AUTH_STATE.update(state="success", message=f"{OWNER} 已连接。")
        elif status.get("account") and status["account"].lower() != OWNER.lower():
            AUTH_STATE.update(state="error", message=f"GitHub 已授权，当前账号与维护对象 {OWNER} 不匹配。")
        else:
            AUTH_STATE.update(state="error", message="请检查 GitHub 授权状态及仓库写入权限。")
    except Exception:
        AUTH_STATE.update(state="error", message="连接失败，请检查 GitHub CLI 和网络。")


def own_record(data, lang):
    if not OWNER:
        return None
    matches = [person for person in data[lang]["people"] if person.get("github_username", "").lower() == OWNER.lower()]
    if len(matches) > 1 or (not STUDENT and matches and matches[0]["category"] != "faculty"):
        raise ValueError("Faculty 资料归属设置异常")
    return matches[0] if matches else None


def profiles(data):
    return {lang: own_record(data, lang) or {"name": "", "role": "", "url": "", "bio_markdown": "", "description": "", "avatar": "", "category": "phd" if STUDENT else "faculty"}
            for lang in ("en", "zh")}


def member_binding():
    if not STUDENT:
        return None
    try:
        binding = json.loads(BINDING.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        raise RuntimeError("本机成员绑定文件无法读取，请联系负责人处理。")
    if (binding.get("repo") != REPO or binding.get("branch") != BRANCH
            or not re.fullmatch(r"[A-Za-z0-9-]{1,39}", str(binding.get("owner", "")))
            or not re.fullmatch(r"[a-z0-9-]+", str(binding.get("category", "")))):
        raise RuntimeError("本机成员绑定信息无效，请联系负责人处理。")
    return binding


def bound_category(data):
    categories = {record["category"] for lang in ("en", "zh") if (record := own_record(data, lang))}
    if len(categories) > 1:
        raise ValueError("本人中英文成员类别不一致，请联系负责人处理。")
    if categories:
        return next(iter(categories))
    binding = member_binding()
    if binding and binding["owner"].lower() == OWNER.lower():
        return binding["category"]
    return None


def bind_member(data):
    if not STUDENT or not OWNER:
        return
    category = bound_category(data)
    if not category:
        return
    binding = member_binding()
    if binding and binding["owner"].lower() != OWNER.lower():
        raise RuntimeError("此安装包已绑定其他 GitHub 账号。")
    BINDING.parent.mkdir(parents=True, exist_ok=True)
    candidate = BINDING.with_suffix(".tmp")
    candidate.write_text(json.dumps({"repo": REPO, "branch": BRANCH, "owner": OWNER,
                                     "category": category}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(candidate, BINDING)


def shared_papers(data, lang):
    if STUDENT or OWNER.lower() != "garrisongys":
        return []
    return [paper for paper in data[lang].get("publications", [])
            if any(a.get("lab_author") and a.get("name") == "Yansong Gao"
                   for a in paper.get("author_details", []))]


def papers(data, lang):
    return shared_papers(data, lang) + (own_record(data, lang) or {}).get("publications", [])


def merge(data, submitted=None, recruitment=None):
    result = copy.deepcopy(data)
    if submitted is not None:
        if not isinstance(submitted, dict) or set(submitted) not in ({"en", "zh", "avatar"}, {"en", "zh", "avatar", "category"}):
            raise ValueError("资料格式无效")
        avatar = submitted["avatar"]
        category = submitted.get("category", "faculty")
        if category not in {group["id"] for group in result["people_categories"]} or (not STUDENT and category != "faculty"):
            raise ValueError("成员分类无效")
        if STUDENT:
            locked = bound_category(result)
            if locked and category != locked:
                raise ValueError("该成员已绑定身份，不能改为其他类别；请联系负责人调整。")
            if not locked and category not in {"phd", "masters"}:
                raise ValueError("首次登记请选择博士生或硕士生。")
        for lang in ("en", "zh"):
            source = submitted[lang]
            if not isinstance(source, dict) or not set(source) <= set(FIELDS) | {"orcid", "publications"} or not (set(FIELDS) - {"description"}) <= set(source):
                raise ValueError("资料字段无效")
            record = own_record(result, lang)
            if record is None:
                record = {"category": category, "github_username": OWNER}
                result[lang]["people"].append(record)
            for field in FIELDS:
                if field in record or source.get(field) or field != "description":
                    record[field] = source.get(field, "")
            if not STUDENT:
                for key, default in (("orcid", ""), ("publications", [])):
                    if key in source and (source[key] or key in record):
                        record[key] = (publications.orcid_id(source[key]) if source[key] else "") if key == "orcid" else copy.deepcopy(source[key])
                if "publications" in source:
                    publications.validate_profile(record)
                    shared = {p["id"]: p for p in shared_papers(result, lang)}
                    personal = []
                    for paper in record.get("publications", []):
                        old = shared.get(paper["id"])
                        if old is None:
                            personal.append(paper)
                        elif paper != old:
                            if paper.get("authors") != old.get("authors"):
                                raise ValueError("已有论文含作者贡献标记，请联系管理员一并调整署名。")
                            changed = any(old[k] != paper[k] for k in ("venue", "kind"))
                            old.update(paper)
                            if changed:
                                publications.classify(old)
                    if personal or "publications" in (own_record(data, lang) or {}):
                        record["publications"] = personal
                    else:
                        record.pop("publications", None)
                for paper in record.get("publications", []):
                    publications.classify(paper)
                publications.validate_profile(record)
            record["category"] = category
            record["avatar"] = avatar
    if STUDENT and recruitment is not None:
        raise ValueError("成员入口不能修改 Recruitment")
    if recruitment is not None:
        expected = {"enabled", "title", "body_markdown", "cta_label", "email_subject"}
        if not isinstance(recruitment, dict) or set(recruitment) != {"en", "zh"}:
            raise ValueError("Recruitment 格式无效")
        for lang in ("en", "zh"):
            if not isinstance(recruitment[lang], dict) or set(recruitment[lang]) != expected:
                raise ValueError("Recruitment 字段无效")
            result[lang]["recruitment"] = copy.deepcopy(recruitment[lang])
    return result


def preview_profile(submitted):
    """Fill required public-site fields in a local draft without claiming they are complete."""
    if submitted is None:
        return None
    draft = copy.deepcopy(submitted)
    if not draft.get("avatar"):
        target = ROOT / DRAFT_AVATAR
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "assets/logo.jpg", target)
        draft["avatar"] = DRAFT_AVATAR
    for lang in ("en", "zh"):
        if not draft[lang].get("name", "").strip():
            draft[lang]["name"] = DRAFT_NAMES[lang]
    return draft


def current_state():
    raw = admin.CONTENT.read_bytes()
    data = json.loads(raw)
    p = profiles(data)
    locked = bound_category(data) if STUDENT else "faculty"
    category = locked or ("" if STUDENT else "faculty")
    categories = [group for group in data["people_categories"]
                  if not STUDENT or group["id"] in ({category} if locked else {"phd", "masters"})]
    return {"profiles": {lang: {field: ("" if field == "name" and p[lang].get("name") == DRAFT_NAMES[lang]
                                        else p[lang].get(field, "")) for field in FIELDS} for lang in ("en", "zh")},
            "avatar": "" if p["en"].get("avatar") == DRAFT_AVATAR else (p["en"].get("avatar", "") or p["zh"].get("avatar", "")),
            "category": category, "category_locked": bool(locked),
            "categories": categories, "student": STUDENT,
            "recruitment": {lang: data[lang]["recruitment"] for lang in ("en", "zh")},
            "version": "v" + VERSION, "orcid": "", "publications": papers(data, "en"),
            "sync": dict(SYNC_STATE), "owner": OWNER, "branch": BRANCH, "revision": admin.revision(raw), "token": TOKEN}


def snapshot(data):
    return {lang: dict(person=own_record(data, lang), shared=shared_papers(data, lang),
                       recruitment=data[lang]["recruitment"]) for lang in ("en", "zh")}


def profile_hash(data):
    return hashlib.sha256(json.dumps([profiles(data), shared_papers(data,"en"), shared_papers(data,"zh")], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def recruitment_hash(data):
    return hashlib.sha256(json.dumps({lang: data[lang]["recruitment"] for lang in ("en", "zh")},
                                     sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def baseline_hash(scope):
    try:
        saved = json.loads(BASELINE.read_text())
        if saved.get("branch") == BRANCH:
            return saved[scope + "_hash"]
    except (OSError, ValueError, KeyError):
        pass
    if getattr(sys, "frozen", False) or (ROOT / "VERSION").exists():
        raise RuntimeError("尚未建立线上同步基线，请联网重新启动编辑器。")
    try:
        raw = subprocess.check_output(["git", "show", "HEAD:content/site.json"], cwd=ROOT)
    except (OSError, subprocess.CalledProcessError):
        raise RuntimeError("尚未建立线上同步基线，请联网重新启动编辑器。")
    return (profile_hash if scope == "profile" else recruitment_hash)(json.loads(raw))


def save_baseline(data):
    BASELINE.parent.mkdir(exist_ok=True)
    BASELINE.write_text(json.dumps({"base": snapshot(data), "branch": BRANCH, "owner": OWNER, "profile_hash": profile_hash(data),
                                    "recruitment_hash": recruitment_hash(data),
                                    "local_sha": admin.revision(admin.CONTENT.read_bytes())}))


def fetch_remote():
    api_path = f"repos/{REPO}/contents/content/site.json?ref={BRANCH}"
    if STUDENT:
        return json.loads(base64.b64decode(gh(["api", api_path])["content"]))
    # Once authorized, prefer the contents API over the raw CDN (which can lag a recent push).
    try:
        return json.loads(base64.b64decode(gh(["api", api_path])["content"]))
    except (RuntimeError, FileNotFoundError, subprocess.TimeoutExpired):
        pass
    endpoint = "https://api.github.com/" + api_path
    with urlopen(Request(endpoint, headers={"User-Agent": "Zhige-faculty-editor"}), timeout=20, context=SSL_CONTEXT) as response:
        return json.loads(base64.b64decode(json.load(response)["content"]))


def sync_on_start(force=False):
    """Refresh a clean portable copy while preserving edits from a previous session."""
    try:
        saved = json.loads(BASELINE.read_text())
    except (OSError, ValueError):
        saved = {}
    local_raw = admin.CONTENT.read_bytes()
    if not force and not saved and (ROOT / ".local/unsynced-draft").exists():
        SYNC_STATE.update(state="local_draft", message="未建立线上基线。请复制草稿后重新读取正式资料。")
        return
    if not force and saved.get("branch") == BRANCH and saved.get("local_sha") != admin.revision(local_raw):
        SYNC_STATE.update(state="local_draft", message="已保留本地未发布草稿。可点击重新读取正式资料；现有资料会先备份。")
        print(SYNC_STATE["message"], flush=True)
        return
    try:
        remote = fetch_remote()
        for lang in ("en", "zh"):
            for person in remote[lang]["people"]:
                path = person.get("avatar", "")
                if path not in DEFAULT_AVATARS and not re.fullmatch(r"assets/people/[a-zA-Z0-9_-]+\.(?:jpg|png|webp)", path):
                    raise ValueError("线上成员头像路径无效")
                target = ROOT / path
                if not target.is_file():
                    url = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/{path}"
                    with urlopen(Request(url, headers={"User-Agent": "Zhige-faculty-editor"}), timeout=20, context=SSL_CONTEXT) as response:
                        raw = response.read(2_500_001)
                    if len(raw) > 2_500_000:
                        raise ValueError("线上头像文件过大")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(raw)
        validate(remote)
        if force:
            backup = ROOT / (".local/backups/faculty-before-sync-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json")
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(local_raw)
        admin.CONTENT.write_text(json.dumps(remote, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        save_baseline(remote)
        (ROOT / ".local/unsynced-draft").unlink(missing_ok=True)
        SYNC_STATE.update(state="synced", message=f"已读取 GitHub {BRANCH} 最新资料 · {OWNER} · {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        print(SYNC_STATE["message"], flush=True)
    except Exception as exc:
        SYNC_STATE.update(state="error", message=f"暂未同步成功，当前为本地副本：{exc}。请联网后点击重新读取资料。")
        print(SYNC_STATE["message"], flush=True)


def select_student_owner(user):
    global OWNER, BASELINE
    if OWNER:
        return
    if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", user):
        raise ValueError("GitHub 用户名无效")
    binding = member_binding()
    if binding and binding["owner"].lower() != user.lower():
        raise RuntimeError(f"此安装包已绑定 {binding['owner']}，当前登录为 {user}；请连接绑定账号。")
    OWNER = user
    BASELINE = ROOT / (".local/student-baseline-" + user.lower() + "-" + BRANCH + ".json")
    sync_on_start()
    build()
    bind_member(json.loads(admin.CONTENT.read_bytes()))


def blob_sha(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def reconcile(local, remote, scopes):
    """Apply non-overlapping field changes. Treat each paper list as one field."""
    base = json.loads(BASELINE.read_bytes()).get("base") if BASELINE.exists() else None
    for lang in ("en", "zh"):
        for key in ("person", "shared", "recruitment"):
            scope = "recruitment" if key == "recruitment" else "profile"
            if scope not in scopes:
                continue
            if not base:
                raise RuntimeError("线上资料已变化，请备份草稿并重新读取。")
            before = base[lang][key]
            ours = snapshot(local)[lang][key]
            theirs = snapshot(remote)[lang][key]
            if theirs == before or ours == theirs:
                continue
            if isinstance(before, dict) and isinstance(ours, dict) and isinstance(theirs, dict):
                for field in set(before) | set(ours) | set(theirs):
                    if theirs.get(field) == before.get(field) or ours.get(field) == theirs.get(field):
                        continue
                    if ours.get(field) != before.get(field):
                        raise RuntimeError(f"{lang} 的 {key}.{field} 双方均有修改。草稿已保留，请复制修改后重新读取并核对。")
                    if field in theirs:
                        ours[field] = theirs[field]
                    else:
                        ours.pop(field, None)
            elif key == "shared" and ours == before:
                local[lang]["publications"] = copy.deepcopy(remote[lang]["publications"])
            else:
                raise RuntimeError(f"{lang} 的 {key} 与线上冲突。请复制修改后重新读取资料。")


def publish_profile():
    if not OWNER:
        raise RuntimeError("请先连接有仓库写入权限的 GitHub 账号。")
    status = connection()
    if not status["connected"]:
        if status.get("error"):
            raise RuntimeError(status["error"])
        if status.get("account"):
            if status["account"].lower() != OWNER.lower():
                raise RuntimeError(f"已登录 {status['account']}，此入口只允许 {OWNER}。请重新连接 GitHub。")
            raise RuntimeError("当前账号没有仓库写权限，请检查组织授权。")
        raise RuntimeError(f"请先使用 {OWNER} 连接 GitHub，并确认仓库写入权限。")
    local = json.loads(admin.CONTENT.read_bytes())

    scopes = {scope for scope, function in (("profile", profile_hash), ("recruitment", recruitment_hash))
              if function(local) != baseline_hash(scope)}
    if STUDENT:
        scopes.discard("recruitment")
    endpoint = "repos/" + REPO + "/contents/content/site.json"
    remote_file = gh(["api", endpoint + "?ref=" + BRANCH])
    remote = json.loads(base64.b64decode(remote_file["content"]))
    if not scopes:
        return {"unchanged": True, "branch": BRANCH}
    changed = {scope for scope in scopes if (profile_hash if scope == "profile" else recruitment_hash)(remote) != baseline_hash(scope)}
    if changed:
        reconcile(local, remote, changed)
    local_profiles = profiles(local)
    submitted = None
    if "profile" in scopes:
        if (not local_profiles["en"].get("avatar") or local_profiles["en"]["avatar"] == DRAFT_AVATAR
                or local_profiles["en"].get("avatar") != local_profiles["zh"].get("avatar")
                or local_profiles["en"].get("category") != local_profiles["zh"].get("category")
                or any(local_profiles[lang].get("name") == DRAFT_NAMES[lang] for lang in ("en", "zh"))):
            raise ValueError("正式推送前，请填写中英文姓名并上传共用头像；本地草稿已保留。")
        avatar = local_profiles["en"]["avatar"]
        if avatar not in DEFAULT_AVATARS:
            image_raw = (ROOT / avatar).read_bytes()
            image_endpoint = "repos/" + REPO + "/contents/" + avatar
            try:
                existing = gh(["api", image_endpoint + "?ref=" + BRANCH])
            except FileNotFoundError:
                existing = None
            if existing and existing["sha"] != blob_sha(image_raw):
                raise RuntimeError("线上已有同名但内容不同的头像，请重新上传。")
            if not existing:
                gh(["api", "--method", "PUT", image_endpoint, "--input", "-"],
                   {"message": f"Add {OWNER} profile photo", "content": base64.b64encode(image_raw).decode(), "branch": BRANCH})
        submitted = {"avatar": avatar}
        submitted["category"] = local_profiles["en"].get("category", "faculty")
        for lang in ("en", "zh"):
            submitted[lang] = {field: local_profiles[lang].get(field, "") for field in FIELDS}
            if not STUDENT:
                submitted[lang].update(orcid=local_profiles[lang].get("orcid", ""), publications=papers(local, lang))
    recruitment = ({lang: local[lang]["recruitment"] for lang in ("en", "zh")}
                   if "recruitment" in scopes else None)
    updated = merge(remote, submitted, recruitment)
    raw = (json.dumps(updated, ensure_ascii=False, indent=2) + "\n").encode()
    if len(raw) > 1_048_576:
        raise ValueError("网站资料超过 1 MiB，请减少导入的论文或联系维护人员，避免后续读取失败。")
    result = gh(["api", "--method", "PUT", endpoint, "--input", "-"],
                {"message": f"Update {OWNER} faculty and recruitment content", "content": base64.b64encode(raw).decode(),
                 "sha": remote_file["sha"], "branch": BRANCH})
    admin.CONTENT.write_bytes(raw)
    save_baseline(updated)
    return {"commit": result["commit"]["sha"], "branch": BRANCH,
            "url": "https://github.com/" + REPO + "/commit/" + result["commit"]["sha"]}


class Handler(admin.Handler):
    server_version = "ZhigeFacultyEditor/" + VERSION

    def do_GET(self):
        if not self.trusted_host():
            return self.send(403, {"error": "只允许本机访问"})
        path = urlsplit(self.path).path
        if path == "/api/state":
            return self.send(200, current_state())
        if path == "/api/connection":
            return self.send(200, connection())
        if path.startswith("/preview/"):
            root = OUT
            name = unquote(path[len("/preview/"):]) or "index.html"
        elif path.startswith("/assets/"):
            root = OUT
            name = unquote(path.lstrip("/"))
        else:
            root = UI
            name = unquote(path.lstrip("/")) or "index.html"
        target = (root / name).resolve()
        if root.resolve() not in target.parents:
            return self.send(403, {"error": "无效路径"})
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            return self.send(404, {"error": "文件不存在"})
        mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if mime.startswith("text/"):
            mime += "; charset=utf-8"
        return self.send(200, target.read_bytes(), mime)

    def do_POST(self):
        origin = self.headers.get("Origin")
        allowed = {f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"}
        if not self.trusted_host() or (origin is not None and origin not in allowed) or not secrets.compare_digest(self.headers.get("X-Editor-Token", ""), TOKEN):
            return self.send(403, {"error": "请求校验失败"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 12_000_000 or self.headers.get_content_type() != "application/json":
                return self.send(413, {"error": "请求格式或大小无效"})
            payload = json.loads(self.rfile.read(length))
            path = urlsplit(self.path).path
            if path in ("/api/update-check", "/api/update-install") and not STUDENT:
                return self.send(200, updates.run(path.endswith("install"), payload.get("version")))
            if path == "/api/sync":
                if STUDENT or BRANCH != "main" or OWNER != "garrisongys":
                    raise ValueError("此同步入口仅供 garrisongys 正式资料维护使用")
                with LOCK:
                    if payload.get("revision") != admin.revision(admin.CONTENT.read_bytes()):
                        raise RuntimeError("本地内容已变化，请刷新后重试")
                    sync_on_start(force=True)
                    build()
                    return self.send(200, current_state())
            if path == "/api/connect":
                return self.send(200, login())
            if path in ("/api/orcid", "/api/publication", "/api/paper-search"):
                if STUDENT:
                    raise ValueError("此接口仅供 Faculty 使用")
                if path == "/api/paper-search":
                    return self.send(200, publications.search_title(payload.get("title")))
                if path == "/api/orcid":
                    return self.send(200, publications.sync(payload.get("orcid", "")))
                item = payload.get("publication")
                publications.validate_profile({"publications": [item]})
                return self.send(200, publications.enrich(item))
            if path == "/api/avatar":
                return self.send(200, {"path": store_avatar(payload.get("data"))})
            if path == "/api/markdown":
                body = payload.get("markdown")
                if not isinstance(body, str) or len(body) > 100000:
                    raise ValueError("Markdown 最长 100000 字符")
                with LOCK:
                    return self.send(200, {"html": MARKDOWN.render(body)})
            if path == "/api/save":
                with LOCK:
                    if STUDENT and not OWNER:
                        raise RuntimeError("请先连接自己的 GitHub 账号。")
                    original = admin.CONTENT.read_bytes()
                    if payload.get("revision") != admin.revision(original):
                        raise RuntimeError("本地文件已变化，请重新加载后编辑。")
                    merged = merge(json.loads(original), preview_profile(payload.get("profile")), payload.get("recruitment"))
                    validate(merged)
                    admin.save(merged, payload["revision"])
                    if not STUDENT and not BASELINE.exists():
                        (ROOT / ".local/unsynced-draft").touch()
                    bind_member(merged)
                    return self.send(200, current_state())
            if path == "/api/publish":
                with LOCK:
                    if payload.get("revision") != admin.revision(admin.CONTENT.read_bytes()):
                        raise RuntimeError("资料已变化，请先重新加载。")
                    return self.send(200, publish_profile())
            return self.send(404, {"error": "接口不存在"})
        except (ValueError, KeyError, TypeError, RuntimeError) as exc:
            return self.send(409, {"error": str(exc)})
        except subprocess.TimeoutExpired:
            return self.send(504, {"error":"GitHub 超时，请检查网络和远程提交状态后重试。"})
        except Exception as exc:
            self.log_error("Faculty editor error: %r", exc)
            return self.send(500, {"error": "操作失败，请查看启动终端。"})


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8002)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--user", default="garrisongys", choices=("garrisongys", "zhengfeiLian"))
    parser.add_argument("--branch", default="main", choices=("main", "faculty-editor-test", "member-editor-test", "faculty-publications-test", "faculty-ccf-test"))
    parser.add_argument("--student", action="store_true", help="Self-service member editor; account comes from GitHub login")
    parser.add_argument("--check-package", action="store_true")
    args = parser.parse_args()
    if args.check_package:
        build()
        current_state()
        sys.exit(0)
    STUDENT = args.student
    OWNER = "" if STUDENT else args.user
    BRANCH = args.branch
    if not STUDENT and (OWNER, BRANCH) not in {("garrisongys", "main"), ("zhengfeiLian", "faculty-editor-test"), ("zhengfeiLian", "faculty-publications-test"), ("zhengfeiLian", "faculty-ccf-test")}:
        parser.error("账号与目标分支不匹配")
    UI = ROOT / ("student_editor" if STUDENT else "faculty_editor")
    CONFIG = ROOT / (".local/member-github-auth" if STUDENT else ".local/faculty-github-auth-" + OWNER.lower())
    BASELINE = ROOT / (".local/member-baseline-pending.json" if STUDENT else ".local/faculty-baseline-" + OWNER.lower() + "-" + BRANCH + ".json")
    BINDING = ROOT / (".local/member-binding-" + BRANCH + ".json")
    if STUDENT:
        connection()
        if not OWNER:
            build()
    else:
        sync_on_start()
        build()
    url = f"http://127.0.0.1:{args.port}/"
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Faculty 资料维护 v{VERSION} · " + url, flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
