"""Bilingual static site generator with Markdown news support; Python 3.9+."""
import publications
import ccf
from pathlib import Path
from html import escape
from urllib.parse import urlsplit, quote
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from datetime import date
from markdown_it import MarkdownIt
from appearance import settings as appearance_settings, stylesheet as appearance_stylesheet

ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
OUT = ROOT / "_site"
MARKDOWN = MarkdownIt("js-default")

# Older portable editors can still submit the original default filenames.
LEGACY_AVATARS = {
    "assets/people/default-male.svg": "assets/people/default-male-v3.webp",
    "assets/people/default-male-v2.webp": "assets/people/default-male-v3.webp",
    "assets/people/default-male.webp": "assets/people/default-male-v3.webp",
    "assets/people/default-female.svg": "assets/people/default-female-v2.webp",
    "assets/people/default-female.webp": "assets/people/default-female-v2.webp",
    "assets/people/default-student.png": "assets/people/default-student-v2.webp",
    "assets/people/default-student.webp": "assets/people/default-student-v2.webp",
}
DEFAULT_AVATARS = set(LEGACY_AVATARS) | set(LEGACY_AVATARS.values())


def validate(data):
    """Shared validation for the editor and CI builds."""
    appearance_settings(data)
    def string(value, field, required=False):
        if not isinstance(value, str) or len(value) > 100000 or (required and not value.strip()):
            raise ValueError(f"{field}: 请填写有效文字")
    for field in ("url", "github"):
        string(data[field], field, True)
        link(data[field])
    email = data["email"]
    string(email, "email")
    if email and (any(c.isspace() or c in '?&<>"' for c in email) or email.count('@') != 1 or not all(email.split('@'))):
        raise ValueError("联系邮箱格式无效")
    groups = data["people_categories"]
    if not isinstance(groups, list) or not groups:
        raise ValueError("至少保留一个成员分类")
    slugs = []
    for group in groups:
        slug = group["id"]
        string(slug, "category id", True)
        if not all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in slug):
            raise ValueError("分类 id 只允许小写字母、数字、连字符")
        slugs.append(slug)
        for lang in ("en", "zh"):
            string(group[lang], "分类名称", True)
    if len(slugs) != len(set(slugs)):
        raise ValueError("分类 id 不能重复")
    for lang in ("en", "zh"):
        t = data[lang]
        profile_owners = set()
        for field in ("name", "other_name", "institution", "eyebrow", "intro", "about"):
            string(t[field], f"{lang}.{field}", field == "name")
        recruitment = t.get("recruitment")
        if recruitment is not None:
            if not isinstance(recruitment, dict) or not isinstance(recruitment.get("enabled", True), bool):
                raise ValueError("加入我们模块格式无效")
            for field in ("title", "body_markdown", "cta_label", "email_subject"):
                string(recruitment.get(field, ""), f"{lang}.recruitment.{field}", recruitment.get("enabled", True) and field in ("title", "body_markdown"))
        for key in ("news", "publications", "people"):
            if not isinstance(t[key], list) or len(t[key]) > 5000:
                raise ValueError(f"{lang}.{key}: 列表格式无效")
            for item in t[key]:
                if item.get("url"):
                    string(item["url"], "链接")
                    link(item["url"])
                if key == "news":
                    if date.fromisoformat(item["date"]).isoformat() != item["date"]:
                        raise ValueError("新闻日期应为 YYYY-MM-DD")
                    string(item.get("title", item.get("text", "")), "新闻标题", True)
                    string(item.get("body_markdown", ""), "Markdown 正文")
                    if not isinstance(item.get("draft", False), bool):
                        raise ValueError("草稿状态格式无效")
                elif key == "publications":
                    for field in ("title", "authors", "venue"):
                        string(item[field], field, field == "title")
                    if type(item["year"]) is not int or not 1900 <= item["year"] <= 2200:
                        raise ValueError("论文年份应为 1900–2200")
                else:
                    string(item["name"], "成员姓名", True)
                    string(item["role"], "成员身份")
                    if item["category"] not in slugs:
                        raise ValueError("成员分类不存在")
                    owner = item.get("github_username", "")
                    if owner:
                        if not isinstance(owner, str) or not re.fullmatch(r"[A-Za-z0-9-]{1,39}", owner) or owner.lower() in profile_owners:
                            raise ValueError("成员 GitHub 用户名无效或重复")
                        profile_owners.add(owner.lower())
                    avatar = item.get("avatar", "")
                    if not isinstance(avatar, str) or (avatar not in DEFAULT_AVATARS and not re.fullmatch(r"assets/people/[a-zA-Z0-9_-]+\.(?:jpg|png|webp)", avatar)):
                        raise ValueError("请上传成员头像")
                    if not (ROOT / avatar).is_file():
                        raise ValueError("成员头像文件不存在：" + avatar)
                    string(item.get("bio_markdown", ""), "成员 Markdown 简介")
                    string(item.get("description", ""), "成员描述")
                    publications.validate_profile(item)


def e(value):
    return escape(str(value), quote=True)


def link(value):
    parsed = urlsplit(value)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        raise ValueError(f"Expected an absolute HTTP(S) URL: {value!r}")
    return e(value)


def labels(lang):
    return dict(zip(("home", "publications", "people", "news", "contact"),
                    ("首页", "学术论文", "实验室成员", "最新动态", "联系我们") if lang == "zh" else
                    ("Home", "Publications", "People", "News", "Contact Us")))


def empty(message):
    return f'<p class="empty-state">{e(message)}</p>'


def icon(name, prefix):
    return (f'<svg class="icon icon-{name}" width="20" height="20" aria-hidden="true">'
            f'<use href="{prefix}assets/icons.svg#{name}"></use></svg>')


def news_list(data, lang):
    rows = ""
    for item in sorted((entry for entry in data[lang]["news"] if not entry.get("draft", False)),
                       key=lambda entry: entry["date"], reverse=True):
        title = e(item.get("title", item.get("text", "")))
        if item.get("url"):
            title = f'<a href="{link(item["url"])}">{title}</a>'
        body = MARKDOWN.render(item.get("body_markdown", ""))
        rows += f'<li class="news-row"><time datetime="{e(item["date"])}">{e(item["date"])}</time><article><h3>{title}</h3><div class="markdown-body">{body}</div></article></li>'
    return f'<ul class="plain-list">{rows}</ul>' if rows else empty("最新动态待更新。" if lang == "zh" else "News and updates will be added.")


def publication_authors(paper, lang):
    details=paper.get("author_details")
    if not details:
        return e(paper.get("authors", ""))
    result=[]
    for author in details:
        name=e(author["name"])
        markers=("#" if author.get("equal_contribution") else "")+("*" if author.get("corresponding") else "")
        if author.get("lab_author"):
            name=f'<strong class="publication-lab-author">{name}</strong>'
        if markers:
            name+=f'<sup class="author-marker">{markers}</sup>'
        result.append(name)
    badges=[]
    gao=next((a for a in details if a.get("lab_author")),{})
    if gao.get("equal_contribution"):
        badges.append("共同一作" if lang=="zh" else "Co-first author")
    if gao.get("corresponding"):
        badges.append("通讯作者" if lang=="zh" else "Corresponding author")
    return ", ".join(result)+(' <span class="publication-author-role">'+" · ".join(badges)+"</span>" if badges else "")


def publication_list(items, lang, prefix=""):
    selected = [ccf.classify(dict(p)) for p in items if p.get("selected")]
    if not selected:
        return ""
    zh = lang == "zh"
    kinds = [("conference", "会议论文" if zh else "Conference Papers"), ("journal", "期刊论文" if zh else "Journal Articles")]
    if any(p.get('kind', 'other') == 'other' for p in selected):
        kinds.append(('other', '其他成果' if zh else 'Other Works'))
    result = '<div class="publication-browser"><div class="publication-toolbar"><div class="publication-kinds" role="group" aria-label="'+('论文类型' if zh else 'Publication type')+'">'
    for i, (kind, label) in enumerate(kinds):
        result += f'<button type="button" data-paper-kind="{kind}" aria-pressed="{"true" if i == 0 else "false"}">{label}</button>'
    result += '</div><label class="publication-year-label">'+('年份' if zh else 'Year')+' <select class="publication-year"><option value="all">'+('全部年份' if zh else 'All years')+'</option></select></label></div>'
    result += '<p class="publication-filter-empty" hidden>'+('该分类暂无论文。' if zh else 'No publications in this category yet.')+'</p><div class="publication-results">'
    for year in sorted({p['year'] for p in selected}, reverse=True):
        result += f'<section class="publication-year-group" data-year="{year}"><h2>{year}</h2><ul class="plain-list">'
        for p in sorted([p for p in selected if p['year'] == year], key=lambda p:(p.get('display_order',9999),p['title'])):
            title = e(p['title'])
            if p.get('url'):
                title = f'<a href="{link(p["url"])}">{title}</a>'
            actions = []
            if p.get("pdf_url"):
                actions.append(f'<a href="{link(p["pdf_url"])}" target="_blank" rel="noopener">PDF {icon("external", prefix)}</a>')
            else:
                unavailable = "待补充" if zh else "unavailable"
                actions.append(f'<span class="muted">PDF {unavailable}</span>')
            if p.get("bibtex"):
                citation = quote(p["bibtex"], safe="")
                actions.append(f'<a download="citation.bib" href="data:application/x-bibtex;charset=utf-8,{citation}">BibTeX {icon("download", prefix)}</a>')
                view = "查看 BibTeX" if zh else "View BibTeX"
                actions.append(f'<details><summary>{view} {icon("down", prefix)}</summary><pre><code>{e(p["bibtex"])}</code></pre></details>')
            award = f'<p class="publication-award">{icon("award", prefix)}{e(p["award"])}</p>' if p.get("award") else ''
            tier = f' <span class="publication-ccf">[CCF {p["tier"]}]</span>' if p.get('tier') in ('A','B','C') else ''
            hidden = ' hidden' if p.get('kind','other') != 'conference' else ''
            result += f'<li class="publication" data-kind="{e(p.get("kind","other"))}"{hidden}><h3>{title}</h3>{award}<p>{publication_authors(p,lang)}</p><p class="muted">{e(p.get("venue",""))}{tier} · {p["year"]}</p><div class="publication-actions">{"".join(actions)}</div></li>'
        result += '</ul></section>'
    return result+'</div></div>'

def image_set(stem, widths, extension="webp"):
    """List the prebuilt image files by pixel width for native browser selection."""
    return ", ".join(f"{stem}-{width}.{extension} {width}w" for width in widths)


def members(data, lang, category):
    items = [person for person in data[lang]["people"] if person["category"] == category]
    if not items:
        return empty("成员信息待更新。" if lang == "zh" else "Member information will be added.")
    rows = ""
    rich = category in ("faculty", "postdocs")
    for person in items:
        name = e(person["name"])
        if person.get("url"):
            name = f'<a href="{link(person["url"])}">{name}</a>'
        description = ""
        if rich and person.get("bio_markdown"):
            description = f'<div class="markdown-body">{MARKDOWN.render(person["bio_markdown"])}</div>'
        elif not rich and person.get("description"):
            description = f'<p class="person-description">{e(person["description"])}</p>'
        orcid = person.get("orcid", "")
        identity = f'<p><a href="https://orcid.org/{e(orcid)}" target="_blank" rel="noopener">ORCID: {e(orcid)}</a></p>' if orcid else ''
        avatar = LEGACY_AVATARS.get(person["avatar"], person["avatar"])
        variants = ""
        if avatar in DEFAULT_AVATARS:
            sizes = "(max-width: 680px) 82px, " + ("(max-width: 1040px) 100px, 132px" if rich else "112px")
            sources = image_set(f"/assets/optimized/{Path(avatar).stem}", (272, 400))
            variants = f' srcset="{sources}, /{e(avatar)} 724w" sizes="{sizes}"'
        rows += f'<li class="person"><img class="person-avatar" src="/{e(avatar)}"{variants} alt="" loading="lazy"><div><h3>{name}</h3><p class="muted">{e(person["role"])}</p>{identity}{description}</div></li>'
    layout = "profiles" if rich else "roster"
    return f'<ul class="plain-list people-list {layout}">{rows}</ul>'


def home_content(data, lang):
    t = data[lang]
    zh = lang == "zh"
    names = labels(lang)
    institution = f' <span class="affiliation"><span class="at">@</span> {e(t["institution"])}</span>' if t["institution"] else ""
    other = data['en' if zh else 'zh']
    other_institution = f' <span class="affiliation"><span class="at">@</span> {e(other["institution"])}</span>' if other['institution'] else ""
    # Keep the panorama in HTML so the preload scanner can start before CSS runs.
    assets = "../assets/" if zh else "assets/"
    sizes = "(max-width: 840px) 91vw, (max-width: 1167px) calc(91vw - 245px), (max-width: 1560px) 70vw, 1110px"
    avif = image_set(assets + "optimized/seu-auditorium", (720, 1120, 1600, 2240, 3813), "avif")
    webp = image_set(assets + "seu-auditorium", (760, 1248, 1600, 2352))
    result = f'''<section id="about" class="intro-section">
      <p class="eyebrow">{e(t['eyebrow'])}</p><h1>{e(t['name'])}{institution}</h1><p class="other-name" lang="{'en' if zh else 'zh-CN'}">{e(t['other_name'])}{other_institution}</p>
      <p class="intro">{e(t['intro'])}</p><p class="about-copy">{e(t['about'])}</p>
      <picture class="intro-art">
        <source type="image/avif" srcset="{avif}" sizes="{sizes}">
        <img alt="" fetchpriority="high" src="{assets}seu-auditorium-1248.webp"
             srcset="{webp}, {assets}seu-auditorium.webp?v=hd1 3813w" sizes="{sizes}">
      </picture>
    </section>'''

    return result + f'<section id="news" class="section"><h2>{names["news"]}</h2>{news_list(data, lang)}</section>'


CAMPUS_SKETCHES = {
    "news": "jiulonghu-arena",
    "recruitment": "sipailou-gate",
    "publications": "li-wenzheng-library",
    "contact": "jiuqu-bridge",
    "people": "zhishan-pavilion",
    "faculty": "meian",
    "postdocs": "zhongdayuan",
    "phd": "jiao-tingbiao-hall",
    "masters": "meiyuan",
    "alumni": "sipailou-plane-trees",
}


def page_heading(lang, title, home, section):
    label = "返回首页" if lang == "zh" else "Back to home"
    prefix = home + ("../" if lang == "zh" else "")
    sketch = CAMPUS_SKETCHES.get(section, CAMPUS_SKETCHES["people"])
    sources = image_set(f"{prefix}assets/optimized/{sketch}", (420, 768, 1152))
    # Separate warm ink from navy and turn the paper into transparency.
    ink = '''<svg aria-hidden="true" width="0" height="0" style="position:absolute">
      <defs><filter id="campus-ink" color-interpolation-filters="sRGB">
        <feColorMatrix type="matrix" values="
          2.6 0 -2.6 0 0
          0 0 0 0 0
          0 0 0 0 0
          -0.24 -0.40 -0.62 1.24 0"/>
        <feColorMatrix type="matrix" values="
          .80 0 0 0 0
          .44 0 0 0 .14
          -.13 0 0 0 .286
          0 0 0 1 0"/>
      </filter></defs>
    </svg>'''
    return (f'<header class="page-heading">{ink}<a class="back-link" href="{home}">← {label}</a>'
            f'<h1>{e(title)}</h1><img class="campus-sketch" alt="" '
            f'src="{prefix}assets/campus/{sketch}.webp?v=hd1" srcset="{sources}" '
            f'sizes="(max-width: 680px) 210px, (max-width: 840px) 220px, '
            f'(max-width: 1040px) 210px, (max-width: 1520px) 25vw, 380px"></header>')


def section_content(data, lang, page):
    t = data[lang]
    zh = lang == "zh"
    names = labels(lang)
    label = ("加入我们" if zh else "Recruitment") if page == "recruitment" else names[page]
    result = page_heading(lang, label, "../", page)
    if page == "news":
        return result + f'<section id="news" class="section">{news_list(data, lang)}</section>'
    recruitment = t.get("recruitment", {})
    if page == "recruitment" and recruitment and recruitment.get("enabled", True):
        contact = ""
        if data["email"]:
            subject = quote(recruitment.get("email_subject", ""), safe="")
            cta = recruitment.get("cta_label") or ("邮件咨询" if zh else "Get in touch")
            contact = f'<a class="recruitment-cta" href="mailto:{e(data["email"])}?subject={subject}">{e(cta)} <span aria-hidden="true">↗</span></a>'
        result += f'<section id="recruitment" class="section recruitment-section"><div class="markdown-body recruitment-copy">{MARKDOWN.render(recruitment["body_markdown"])}</div>{contact}</section>'
    if page == "publications":
        works = list(t["publications"])
        for person in t["people"]:
            works.extend(p for p in person.get("publications", []) if p.get("selected"))
        seen = set()
        unique = []
        for paper in works:
            key = paper.get("doi") or paper.get("id") or paper["title"].casefold()
            if key not in seen:
                seen.add(key)
                unique.append(dict(paper, selected=True))
        result += publication_list(unique, lang, "../../" if zh else "../") or empty("论文信息待更新。" if zh else "Publication information will be added.")
    if page == "contact" and data["email"]:
        email = data["email"]
        if any(c in email for c in "\r\n?&") or "@" not in email:
            raise ValueError("Invalid contact email")
        prefix = "../../" if zh else "../"
        result += f'<section id="contact" class="section"><a href="mailto:{e(email)}">{icon("contact", prefix)}{e(email)}{icon("external", prefix)}</a></section>'
    return result


def people_content(data, lang, category):
    zh = lang == "zh"
    groups = data["people_categories"]
    selected = next((group for group in groups if group["id"] == category), None)
    title = selected[lang] if selected else labels(lang)["people"]
    home_prefix = "../../" if category else "../"
    all_people = "../" if category else "./"
    tabs = f'<a href="{all_people}"' + (' aria-current="page"' if not category else '') + f'>{"全部成员" if zh else "All people"}</a>'
    for group in groups:
        href = ("../" if category else "") + group["id"] + "/"
        current = ' aria-current="page"' if category == group["id"] else ''
        tabs += f'<a href="{href}"{current}>{e(group[lang])}</a>'
    result = page_heading(lang, title, home_prefix, category or "people")
    tab_label = "成员分类" if zh else "People categories"
    result += f'<nav class="people-tabs" aria-label="{tab_label}">{tabs}</nav>'
    for group in groups:
        if selected and group["id"] != category:
            continue
        heading = ""
        if not selected:
            heading = f'<h2><a href="{group["id"]}/">{e(group[lang])} <span aria-hidden="true">↗</span></a></h2>'
        result += f'<section class="section people-group" id="{group["id"]}">{heading}{members(data, lang, group["id"])}</section>'
    return result


def render(data, lang, page="home", category=None):
    t = data[lang]
    zh = lang == "zh"
    names = labels(lang)
    subpath = "" if page == "home" else ("people/" + (category + "/" if category else "") if page == "people" else page + "/")
    prefix = "../" * (subpath.count("/") + int(zh))
    local_home = "../" * subpath.count("/") or "./"
    base = data["url"].rstrip("/")
    en_path = subpath
    zh_path = "zh/" + subpath
    canonical_path = zh_path if zh else en_path
    switch_path = en_path if zh else zh_path
    title = t["name"] if page == "home" else (labels(lang)["people"] if page == "people" else ("加入我们" if zh else "Recruitment") if page == "recruitment" else names[page])
    if category:
        title = next(group[lang] for group in data["people_categories"] if group["id"] == category)
    document_title = f'{title} | {t["other_name"] if page == "home" else t["name"]}'
    names["recruitment"] = "加入我们" if zh else "Recruitment"
    menu = ""
    for key in ("home", "news", "recruitment", "publications", "people", "contact"):
        if key == "recruitment" and not (t.get("recruitment") and t["recruitment"].get("enabled", True)):
            continue
        if key == "contact" and not data["email"]:
            continue
        href = local_home if key == "home" else f"{local_home}{key}/"
        label = icon(key, prefix) + names[key]
        if key == "people":
            groups = [(None, "全部成员" if zh else "All people")]
            groups.extend((g["id"], g[lang]) for g in data["people_categories"])
            submenu = ""
            for slug, text in groups:
                path = href + (slug + "/" if slug else "")
                current = ' aria-current="page"' if page == key and category == slug else ''
                submenu += f'<a href="{path}"{current}>{e(text)}</a>'
            current = ' aria-current="true"' if page == key else ''
            menu += (f'<details class="people-menu"><summary{current}>{label}{icon("down", prefix)}</summary>'
                     f'<div class="people-submenu">{submenu}</div></details>')
        else:
            current = ' aria-current="page"' if page == key else ''
            menu += f'<a href="{href}"{current}>{label}</a>'
    content = home_content(data, lang) if page == "home" else people_content(data, lang, category) if page == "people" else section_content(data, lang, page)
    return f'''<!doctype html>
<html lang="{'zh-CN' if zh else 'en'}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(document_title)}</title><meta name="description" content="{e(t['intro'])}"><meta name="theme-color" content="#ffffff">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(t['intro'])}">
<meta property="og:type" content="website"><meta property="og:url" content="{e(base + '/' + canonical_path)}">
<link rel="canonical" href="{e(base + '/' + canonical_path)}">
<link rel="alternate" hreflang="en" href="{e(base + '/' + en_path)}"><link rel="alternate" hreflang="zh-CN" href="{e(base + '/' + zh_path)}">
<link rel="alternate" hreflang="x-default" href="{e(base + '/' + en_path)}">
<link rel="icon" type="image/png" sizes="64x64" href="{prefix}assets/optimized/logo-icon.png">
<script src="{prefix}assets/site.js?v=views-3"></script><link rel="stylesheet" href="{prefix}assets/style.css?v=campus-6"><link rel="stylesheet" href="{prefix}assets/appearance.css?v=campus-2">
</head><body>
<a class="skip-link" href="#main">{'跳转到正文' if zh else 'Skip to content'}</a>
<div class="site-shell"><aside class="sidebar">
<a class="brand" href="{local_home}" aria-label="Zhige Security Lab — 止戈安全实验室"><span class="brand-logo" aria-hidden="true"></span></a>
<div id="navigation">
  <nav class="main-nav" aria-label="{'主导航' if zh else 'Main navigation'}">{menu}</nav>
</div>
<div class="sidebar-bottom">
  <button type="button" class="theme-toggle" data-theme-toggle hidden>{icon("moon", prefix)}{icon("sun", prefix)}<span data-theme-label>{'夜间模式' if zh else 'Night mode'}</span></button>
  <a class="language-switch" href="{prefix}{switch_path or './'}" lang="{'en' if zh else 'zh-CN'}" hreflang="{'en' if zh else 'zh-CN'}">{icon("globe", prefix)}{'English' if zh else '中文'}</a>
  <button class="nav-toggle" type="button" aria-label="{'主导航' if zh else 'Main navigation'}" aria-expanded="false" aria-controls="navigation" hidden>{icon("menu", prefix)}{icon("close", prefix)}</button>
</div>
</aside><main id="main">{content}
<footer><span>Zhige Security Lab <span class="footer-dot">·</span> 止戈安全实验室</span><div class="footer-meta"><span class="visit-counter" title="{'全站浏览量，含重复访问。历史基数为 1800 次，新增访问由 Vercount 统计。' if zh else 'Total page views, including repeat visits. Historical baseline of 1,800, plus new views counted by Vercount.'}">{icon("eye", prefix)}{'累计访问量' if zh else 'Site views'} <span id="site-views" role="status" aria-live="polite">—</span></span><a href="{link(data['github'])}">GitHub {icon("external", prefix)}</a></div></footer>
</main></div></body></html>'''


def build(data=None, output=None):
    data = data if data is not None else json.loads((ROOT / "content/site.json").read_text(encoding="utf-8"))
    validate(data)
    output = Path(output) if output is not None else OUT
    categories = [group["id"] for group in data["people_categories"]]
    if len(categories) != len(set(categories)) or any(not slug or not all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in slug) for slug in categories):
        raise ValueError("Category ids must be unique lowercase URL slugs")
    pages = {}
    for lang in ("en", "zh"):
        for person in data[lang]["people"]:
            if person["category"] not in categories:
                raise ValueError(f'Unknown member category: {person["category"]}')
        prefix = "zh/" if lang == "zh" else ""
        pages[prefix + "index.html"] = render(data, lang)
        for section in ("news", "recruitment", "publications", "contact"):
            if section != "recruitment" or data[lang].get("recruitment", {}).get("enabled", True):
                pages[prefix + section + "/index.html"] = render(data, lang, section)
        pages[prefix + "people/index.html"] = render(data, lang, "people")
        for category in categories:
            pages[prefix + f"people/{category}/index.html"] = render(data, lang, "people", category)
    if output.exists():
        shutil.rmtree(output)
    output.mkdir()
    shutil.copytree(ROOT / "assets", output / "assets")
    (output / "assets/appearance.css").write_text(appearance_stylesheet(data), encoding="utf-8")
    for path, html in pages.items():
        target = output / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html, encoding="utf-8")
    (output / ".nojekyll").touch()
    (output / "404.html").write_text('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Page not found · Zhige Security Lab</title><body style="font-family:system-ui;max-width:40rem;margin:15vh auto;padding:2rem"><h1>Page not found / 页面未找到</h1><p><a href="/">English home</a> · <a href="/zh/">中文首页</a></p></body></html>', encoding="utf-8")
    base = data["url"].rstrip("/")
    (output / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n", encoding="utf-8")
    sitemap = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for path in pages:
        ET.SubElement(ET.SubElement(sitemap, "url"), "loc").text = base + "/" + path.removesuffix("index.html")
    ET.ElementTree(sitemap).write(output / "sitemap.xml", encoding="utf-8", xml_declaration=True)
    print(f"Built {len(pages)} bilingual pages in {output}")


if __name__ == "__main__":
    build()
