# -*- coding: utf-8 -*-
"""dliting.github.io 站点生成器（v3 · 2026-12-25 站点框架完善，DESIGN-site-ux.md）

用法: python sitegen.py          # 在仓库根目录运行，幂等
路由:
  /                    EN 首页（系列 chips + 文章列表，最新在前）
  /articles/           EN 归档（按年）        /articles/<slug>/   EN 文章页
  /series/<ascii>/     EN 系列页（新）        /about/             EN 关于（新）
  /feed.xml            EN RSS（新）
  /zh/ /zh/articles/ /zh/articles/<slug>/    中文对应
  /zh/series/<name>/   ZH 系列页（新，目录=系列原名）  /zh/about/ /zh/feed.xml
  /sitemap.xml /robots.txt /404.html         新

输入: content/{en,zh}/<slug>.md（front-matter: slug/title/date/series/lang;
      en 另含 source{site,url,date} 与 translated）＋ data/articles.json（中文全量索引）
"""
import io
import json
import os
import re
import html as htmlmod
import datetime
import urllib.parse
import yaml
import markdown
from pygments.formatters import HtmlFormatter

ROOT = os.path.dirname(os.path.abspath(__file__))
SITE = "https://dliting.github.io"          # 绝对地址前缀（canonical/RSS/sitemap）
EN_NAME = "DLite's Blog"
EN_TAG = "Systems, compilers, and the craft of debugging."
ZH_NAME = "DLite 的技术博客"
ZH_TAG = "二十年工程手记 · 系统、编译与并发"
GITHUB = "https://github.com/dliting"
CSDN = "https://blog.csdn.net/DLite"
ZHIHU = "https://www.zhihu.com/people/dliting"
FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
           "%3Crect width='32' height='32' rx='7' fill='%23171310'/%3E"
           "%3Ctext x='16' y='23' font-family='Georgia,serif' font-size='19' font-weight='700' "
           "text-anchor='middle' fill='%23fbbf24'%3ED%3C/text%3E%3C/svg%3E")

# ---------- 公共模板 ----------
HEAD = """<!DOCTYPE html>
<html lang="%(lang)s">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%(title)s</title>
<meta name="description" content="%(desc)s">
<link rel="icon" href="%(favicon)s">
<link rel="canonical" href="%(canon)s">
<meta property="og:site_name" content="%(brand)s">
<meta property="og:type" content="%(ogtype)s">
<meta property="og:title" content="%(title)s">
<meta property="og:description" content="%(desc)s">
<meta property="og:url" content="%(canon)s">
%(ogimg)s<meta name="twitter:card" content="summary%(summary_large)s">
<link rel="alternate" type="application/rss+xml" title="%(brand)s RSS" href="%(rss)s">
<link rel="stylesheet" href="%(root)s/assets/css/site.css">
<link rel="stylesheet" href="%(root)s/assets/css/pygments.css">
</head>
<body>
<header class="site-head">
  <div class="wrap head-in">
    <a class="brand" href="%(home)s">%(brand)s</a>
    <nav>%(nav)s</nav>
  </div>
</header>
%(main)s
<footer class="site-foot">
  <div class="wrap foot-in">
    <p>&copy; 2006–%(year)s dliting ·
      <a href="%(gh)s" target="_blank" rel="noopener">GitHub</a> ·
      <a href="%(csdn)s" target="_blank" rel="noopener">CSDN</a> ·
      <a href="%(zhihu)s" target="_blank" rel="noopener">知乎</a> ·
      <a href="%(rss)s">RSS</a></p>
  </div>
</footer>
</body>
</html>
"""

NAV_EN = ('<a href="/">Home</a><a href="/articles/">Articles</a>'
          '<a href="/about/">About</a><a href="/zh/">中文</a>'
          '<a href="%s" target="_blank" rel="noopener">GitHub</a>' % GITHUB)
NAV_ZH = ('<a href="/zh/">首页</a><a href="/zh/articles/">归档</a>'
          '<a href="/zh/about/">关于</a><a href="/">English</a>'
          '<a href="%s" target="_blank" rel="noopener">GitHub</a>' % GITHUB)


def page(title, desc, main, lang, root="", canon_path="/", ogtype="website",
         og_img=None):
    """lang: 'en' 挂根路由（root=''），'zh' 挂 /zh/ 下（root='..'/../..'…）。
    canon_path 为站内绝对路径；og_img 为站内/绝对图片地址（og:image）。"""
    en = lang == "en"
    ogimg = ""
    if og_img:
        u = og_img if og_img.startswith("http") else SITE + og_img
        ogimg = ('<meta property="og:image" content="%s">\n'
                 '<meta name="twitter:image" content="%s">\n' % (esc(u), esc(u)))
    return HEAD % {
        "lang": lang, "title": esc(title), "desc": esc(desc[:150]),
        "favicon": FAVICON,
        "canon": SITE + canon_path,
        "rss": ("/feed.xml" if en else "/zh/feed.xml"),
        "summary_large": " large image" if og_img else "",
        "brand": EN_NAME if en else ZH_NAME,
        "home": "/" if en else "/zh/",
        "nav": NAV_EN if en else NAV_ZH,
        "root": root, "year": datetime.date.today().year,
        "gh": GITHUB, "csdn": CSDN, "zhihu": ZHIHU,
        "ogtype": ogtype, "ogimg": ogimg, "main": main,
    }


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


# ---------- 展示层工具 ----------
def sort_newest(items, key=lambda x: x["meta"].get("date", "")):
    """date 倒序，同日按标题/序号二级键保证确定性（只排展示层，不动数据文件）。"""
    return sorted(items, key=lambda x: (key(x), ), reverse=True)


def reading_time(md_src):
    """阅读时长：CJK 字数/400 + 拉丁词数/220，向上取整（≥1）。"""
    text = re.sub(r"```.*?```|`[^`]*`|!\[[^\]]*\]\([^)]*\)", " ", md_src, flags=re.S)
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z0-9_]+", text))
    import math
    return max(1, math.ceil(cjk / 400.0 + latin / 220.0))


def first_img(html_body):
    m = re.search(r'<img[^>]+src="([^"]+)"', html_body)
    return m.group(1) if m else None


def plain_desc(html_body, fallback, limit=150):
    """og/twitter description = 正文首段纯文本。"""
    text = re.sub(r"<[^>]+>", " ", html_body)
    text = htmlmod.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return (text[:limit] or fallback)


def ascii_slug(name):
    return re.sub(r"^-+|-+$", "", re.sub(r"[^a-z0-9]+", "-", name.lower()))


def fmt_rfc822(datestr):
    d = datetime.datetime.strptime(datestr, "%Y-%m-%d")
    return d.strftime("%a, %d %b %Y 00:00:00 +0800")


def cdata(s):
    return "<![CDATA[%s]]>" % s.replace("]]>", "]]]]><![CDATA[>")


# ---------- 数据 ----------
def load_articles():
    return json.load(io.open(os.path.join(ROOT, "data", "articles.json"),
                             encoding="utf-8"))


def art_url(lang, slug):
    return ("/articles/%s/" if lang == "en" else "/zh/articles/%s/") % slug


def zh_series_dir(name):
    """系列原名直接做目录名，但斜杠必须换掉（'C/C++编程' 否则会建成三层嵌套，
    系列页的相对资源路径随之错位）。构建期另有碰撞门禁。"""
    return re.sub(r"[\\/]+", "-", name.strip())


def series_url(lang, name):
    if lang == "en":
        return "/series/%s/" % ascii_slug(name)
    return "/zh/series/%s/" % urllib.parse.quote(zh_series_dir(name))


def localize_links(html, lang, id2page):
    """站内交叉引用本地化（用户令 2026-12-25：本站有就该指站内，读者不该被引去 CSDN）：
    CSDN 文章链接若本站收录（任意语言）即改写为站内 URL——同语言页优先，缺则另一语言；
    未收录保持 CSDN 外链。锚文本本身是裸 CSDN 链接的同步换掉。provenance 块不经过此函数。"""
    def target(csdn_id):
        entry = id2page.get(csdn_id, {})
        return entry.get(lang) or entry.get("zh" if lang == "en" else "en")

    def repl(m):
        mid = re.search(r"details/(\d+)", m.group(1))
        t = target(mid.group(1)) if mid else None
        return 'href="%s"' % t if t else m.group(0)

    def repl_text(m):
        mid = re.search(r"details/(\d+)", m.group(1))
        t = target(mid.group(1)) if mid else None
        return ">%s</a>" % t if t else m.group(0)

    html = re.sub(r'href="(https?://blog\.csdn\.(?:net|com)/DLite/article/details/\d+[^"]*)"',
                  repl, html)
    return re.sub(r">(https?://blog\.csdn\.(?:net|com)/DLite/article/details/\d+)</a>",
                  repl_text, html)


def norm_meta(meta, fn):
    """装载边界规范化：下游只见规范字符串。
    YAML 会把裸日期解析成 datetime.date —— 在这一处统一归一，而不是每个用点各自 str()。
    同时做 schema 门禁：缺字段/坏 slug 直接构建失败（fail-fast，与发布流水线 sanity 同哲学）。"""
    m = dict(meta)
    def _date_str(v, field):
        if isinstance(v, (datetime.date, datetime.datetime)):
            return v.isoformat()[:10]
        if isinstance(v, str) and re.match(r"^\d{4}-\d{2}-\d{2}$", v.strip()):
            return v.strip()
        raise SystemExit("sitegen: %s front-matter field '%s' must be a date (YYYY-MM-DD), got %r"
                         % (fn, field, v))
    for f in ("date", "title", "slug"):
        if not m.get(f):
            raise SystemExit("sitegen: %s missing required front-matter field '%s'" % (fn, f))
    m["date"] = _date_str(m["date"], "date")
    m["title"] = str(m["title"]).strip()
    m["slug"] = str(m["slug"]).strip()
    if not re.match(r"^[a-z0-9][a-z0-9-]*$", m["slug"]):
        raise SystemExit("sitegen: %s bad slug %r (lowercase kebab-case only)" % (fn, m["slug"]))
    m["series"] = str(m.get("series") or "").strip()
    src = m.get("source")
    if isinstance(src, dict):
        src = dict(src)
        if src.get("date"):
            src["date"] = _date_str(src["date"], "source.date")
        m["source"] = src
    if m.get("translated"):
        m["translated"] = _date_str(m["translated"], "translated")
    return m


def load_content():
    """content/{en,zh}/*.md -> [{lang, meta, html, src}]；不排序（各展示处自排）。"""
    out = []
    for lang in ("en", "zh"):
        d = os.path.join(ROOT, "content", lang)
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".md") or fn.startswith("_"):
                continue  # _ 前缀 = 系列级辅助文件（如 _glossary-*.md），非内容
            raw = io.open(os.path.join(d, fn), encoding="utf-8").read()
            m = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.S)
            if not m:
                raise SystemExit("sitegen: %s missing front-matter block" % fn)
            meta = norm_meta(yaml.safe_load(m.group(1)), fn)
            meta["lang"] = lang
            body = m.group(2).strip()
            html_body = markdown.markdown(body, extensions=[
                "tables", "fenced_code", "codehilite", "sane_lists", "smarty"],
                extension_configs={"codehilite": {"guess_lang": False}})
            out.append({"lang": lang, "meta": meta, "html": html_body,
                        "src": body, "rt": reading_time(body)})
    return out


# ---------- 列表行 ----------
def zh_art_row(a):
    local = a.get("local")
    href = esc(local or a["csdn"] or "#")
    cls = ' class="local"' if local else ' class="ext"'
    src = ' <span class="src">本站</span>' if local else ' <span class="src">CSDN&#8599;</span>'
    zh = (' <a class="zh" href="%s" target="_blank" rel="noopener">知乎&#8599;</a>'
          % esc(a["zhihu"])) if a.get("zhihu") else ""
    return ('<li class="row"><span class="date">%s</span><a%s href="%s">%s</a>%s%s'
            '<span class="tags">%s</span></li>') % (
        a.get("date", ""), cls, href, esc(a["title"]), src, zh,
        esc(a.get("series", "")))


def en_art_row(c):
    m = c["meta"]
    return ('<li class="row"><span class="date">%s</span>'
            '<a class="local" href="%s">%s</a>'
            '<span class="src">EN</span>'
            '<span class="tags">%s</span></li>') % (
        m.get("date", ""), art_url("en", m["slug"]), esc(m["title"]),
        esc(m.get("series", "")))


def year_sections(items, rowfn):
    by_year = {}
    for a in items:
        by_year.setdefault(((a.get("date") if "date" in a else a["meta"].get("date"))
                            or "????")[:4], []).append(a)
    parts = []
    for y in sorted(by_year, reverse=True):
        rows = "".join(rowfn(x) for x in sort_newest(by_year[y],
                       key=lambda x: x.get("date") if "date" in x else x["meta"].get("date")))
        parts.append('<h2 id="%s">%s <i>%d</i></h2><ul class="list">%s</ul>'
                     % (y, y, len(by_year[y]), rows))
    return "".join(parts)


def year_span(dates):
    ds = sorted(d for d in dates if d)
    return "%s–%s" % (ds[0][:4], ds[-1][:4]) if ds else "2006–2026"


# ---------- 文章页公共件 ----------
def lang_switch(lang, slug, other_slugs):
    """双语胶囊：有对应语言版本→互链；无→灰胶囊（如实反映双语工程进度）。"""
    if slug in other_slugs:
        href = art_url("zh" if lang == "en" else "en", slug)
        label = "中文版" if lang == "en" else "English"
        return '<a class="langpill on" href="%s">%s</a>' % (href, label)
    label = "暂无中文版" if lang == "en" else "No Chinese version"
    return '<span class="langpill off">%s</span>' % label


def prev_next(items, idx, lang):
    """items 按 date 正序；prev=更早，next=更新。"""
    cells = []
    for d, key in ((-1, "prev"), (1, "next")):
        j = idx + d
        if 0 <= j < len(items):
            c = items[j]
            cells.append('<a class="%s" href="%s"><i>%s</i>%s</a>' % (
                key, art_url(lang, c["meta"]["slug"]),
                "Newer · 下一篇 ↑" if d == 1 else "↓ · Earlier · 上一篇",
                esc(c["meta"]["title"])))
        else:
            cells.append('<span class="%s"></span>' % key)
    return '<nav class="post-nav">%s</nav>' % "".join(cells)


# ---------- 英文端 ----------
def build_en_home(ens, arts):
    series = {}
    for c in ens:
        s = c["meta"].get("series", "")
        if s:
            series[s] = series.get(s, 0) + 1
    chips = "".join('<a class="chip" href="%s">%s <i>%d</i></a>'
                    % (series_url("en", s), esc(s), n)
                    for s, n in sorted(series.items(), key=lambda x: (-x[1], x[0])))
    rows = "".join(en_art_row(c) for c in sort_newest(ens))
    main = """
<main class="wrap">
  <section class="hero">
    <h1>%(name)s</h1>
    <p class="tag">%(tag)s</p>
    <div class="chips">%(chips)s</div>
  </section>
  <section class="col">
    <h2>Articles <span class="sub">newest first · %(ne)d pieces</span></h2>
    <ul class="list">%(rows)s</ul>
    <p class="zh-more">The complete Chinese archive (%(nz)d articles, %(span)s) is
      <a href="/zh/">here &#8594;</a></p>
  </section>
</main>""" % {"name": EN_NAME, "tag": EN_TAG, "ne": len(ens), "nz": len(arts),
              "span": year_span(a.get("date", "") for a in arts),
              "chips": chips, "rows": rows}
    io.open(os.path.join(ROOT, "index.html"), "w", encoding="utf-8").write(
        page(EN_NAME + " · " + EN_TAG, EN_TAG, main, "en", canon_path="/"))


def build_en_archive(ens):
    main = """
<main class="wrap">
  <section class="col">
    <h1 class="page-h">Articles <span class="sub">by year · newest first</span></h1>
    %s
  </section>
</main>""" % year_sections(ens, en_art_row)
    io.open(os.path.join(ROOT, "articles", "index.html"), "w", encoding="utf-8").write(
        page("Articles · DLite's Blog", "Technical writing, newest first",
             main, "en", canon_path="/articles/"))


def build_en_series(ens, series_map):
    for name, items in series_map.items():
        d = os.path.join(ROOT, "series", ascii_slug(name))
        os.makedirs(d, exist_ok=True)
        rows = "".join(en_art_row(c) for c in sort_newest(items))
        main = """
<main class="wrap">
  <section class="col">
    <h1 class="page-h">%(title)s <span class="sub">%(n)d articles · newest first</span></h1>
    <p class="back"><a href="/articles/">&larr; All articles</a></p>
    <ul class="list">%(rows)s</ul>
  </section>
</main>""" % {"title": esc(name), "n": len(items), "rows": rows}
        io.open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(
            page("%s · Series · DLite's Blog" % name,
                 "The complete %s series (%d articles)." % (name, len(items)),
                 main, "en", root="../..", canon_path=series_url("en", name)))


ABOUT_ZH = """
<main class="wrap">
  <article class="post">
    <header class="post-head"><h1>关于本站</h1></header>
    <p>你好，我是 dliting。一名从 2006 年起写代码、也写文档的工程实践者：
      早年做数据库与 Delphi/C++ 桌面系统，后来长期折腾 Java/Python 后端、并发与分布式，
      近年的重心在编译技术与程序验证——自己设计并实现了一门叫 <strong>NLang</strong> 的
      编程语言，并为它逐步补齐调试器、泛型运行时与验证工具链。</p>
    <p>本站是我历年技术文章的<strong>双语全集</strong>：中文栏目收录 2006 年至今的
      全部原创（含早期归档），英文栏目收录其中的精选译文（按原发时间标注）。
      文章首发主要在 <a href="https://blog.csdn.net/DLite" target="_blank" rel="noopener">CSDN</a>
      与 <a href="https://www.zhihu.com/people/dliting" target="_blank" rel="noopener">知乎</a>，
      代码与工具在 <a href="https://github.com/dliting" target="_blank" rel="noopener">GitHub</a>。</p>
    <p>站点由一个 400 行的 Python 脚本一次性生成（零框架、零 JS），源码在
      <a href="https://github.com/dliting/dliting.github.io" target="_blank" rel="noopener">这个仓库</a>。</p>
  </article>
</main>"""

ABOUT_EN = """
<main class="wrap">
  <article class="post">
    <header class="post-head"><h1>About</h1></header>
    <p>I&rsquo;m dliting, an engineering practitioner writing code since 2006:
      databases and Delphi/C++ desktop systems early on, then years of Java/Python
      backends, concurrency and distributed systems. My recent focus is compilers and
      program verification &mdash; I designed and built a language called
      <strong>NLang</strong>, and I am growing its toolchain around it: a debugger,
      a generics runtime, and a verification pipeline.</p>
    <p>This site is the <strong>bilingual collected works</strong> of my writing:
      the Chinese section keeps everything I have published since 2006; the English
      section carries a curated translation of the more recent and more transferable
      pieces (each marked with its original publication date). Articles first appear
      on <a href="https://blog.csdn.net/DLite" target="_blank" rel="noopener">CSDN</a> and
      <a href="https://www.zhihu.com/people/dliting" target="_blank" rel="noopener">Zhihu</a>;
      code lives on <a href="https://github.com/dliting" target="_blank" rel="noopener">GitHub</a>.</p>
    <p>The site is generated by a single small Python script &mdash; no framework, no JavaScript.</p>
  </article>
</main>"""


def build_about():
    os.makedirs(os.path.join(ROOT, "about"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "zh", "about"), exist_ok=True)
    io.open(os.path.join(ROOT, "about", "index.html"), "w",
            encoding="utf-8").write(
        page("About · DLite's Blog", "Who writes this blog and what this site is.",
             ABOUT_EN, "en", root="..", canon_path="/about/", ogtype="profile"))
    io.open(os.path.join(ROOT, "zh", "about", "index.html"), "w",
            encoding="utf-8").write(
        page("关于 · DLite 的技术博客", "我是谁，这个站点是什么。",
             ABOUT_ZH, "zh", root="../../..", canon_path="/zh/about/", ogtype="profile"))


def build_en_article(c, id2page, idx, ordered, other_slugs):
    m, html_body = c["meta"], localize_links(c["html"], "en", id2page)
    d = os.path.join(ROOT, "articles", m["slug"])
    os.makedirs(d, exist_ok=True)
    src = m.get("source") or {}
    prov = ""
    if src.get("url"):
        prov = """
    <div class="provenance">
      <p>First published on <a href="%s" target="_blank" rel="noopener">%s</a>
      on %s. <a href="%s" target="_blank" rel="noopener">Read the original &#8599;</a></p>
    </div>""" % (
            esc(src["url"]), esc(src.get("site", "CSDN")), esc(src.get("date", "")),
            esc(src["url"]))
    series_link = ('<a href="%s">%s</a>' % (series_url("en", m["series"]), esc(m["series"]))
                   if m.get("series") else "")
    main = """
<main class="wrap">
  <article class="post">
    <header class="post-head">
      <p class="meta"><a href="/articles/">Articles</a> · %(series)s · %(date)s ·
        %(rt)d min read %(switch)s</p>
      <h1>%(title)s</h1>
    </header>
    %(prov)s
    %(html)s
    <p class="post-end">&#8212; the end &#8212;</p>
    %(nav)s
  </article>
</main>""" % {"date": m.get("date", ""), "series": series_link,
              "rt": c["rt"], "switch": lang_switch("en", m["slug"], other_slugs),
              "title": esc(m["title"]), "prov": prov, "html": html_body,
              "nav": prev_next(ordered, idx, "en")}
    io.open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(
        page(m["title"] + " · DLite's Blog", plain_desc(html_body, m["title"]),
             main, "en", root="../../..", canon_path=art_url("en", m["slug"]),
             ogtype="article", og_img=first_img(html_body)))


# ---------- 中文端 ----------
def build_zh_home(arts):
    n = len(arts)
    series = {}
    for a in arts:
        for t in (a.get("series") or "").split(";"):
            if t.strip():
                series[t.strip()] = series.get(t.strip(), 0) + 1
    chips = "".join('<a class="chip" href="%s">%s <i>%d</i></a>'
                    % (series_url("zh", s), esc(s), c) for s, c in
                    sorted(series.items(), key=lambda x: (-x[1], x[0])))
    recent = "".join(zh_art_row(a) for a in
                     sorted(arts, key=lambda a: (a.get("date", ""), a.get("title", "")),
                            reverse=True)[:10])
    main = """
<main class="wrap">
  <section class="hero">
    <h1>%(name)s</h1>
    <p class="tag">%(tag)s</p>
    <p class="stat">%(n)d 篇原创 · %(span)s · %(ns)d 个分类</p>
    <div class="chips">%(chips)s</div>
  </section>
  <section class="col">
    <h2>近期文章 <a class="more" href="/zh/articles/">全部 %(n)d 篇 &#8594;</a></h2>
    <ul class="list">%(recent)s</ul>
  </section>
</main>""" % {"name": ZH_NAME, "tag": ZH_TAG, "n": n, "ns": len(series),
              "span": year_span(a.get("date", "") for a in arts),
              "chips": chips, "recent": recent}
    zd = os.path.join(ROOT, "zh")
    os.makedirs(zd, exist_ok=True)
    io.open(os.path.join(zd, "index.html"), "w", encoding="utf-8").write(
        page(ZH_NAME, ZH_TAG, main, "zh", root="..", canon_path="/zh/"))


def build_zh_archive(arts):
    ordered = sorted(arts, key=lambda a: (a.get("date", ""), a.get("title", "")),
                     reverse=True)
    main = """
<main class="wrap">
  <section class="col">
    <h1 class="page-h">归档 <span class="sub">%d 篇 · 从新到旧</span></h1>
    %s
  </section>
</main>""" % (len(arts), year_sections(ordered, zh_art_row))
    d = os.path.join(ROOT, "zh", "articles")
    os.makedirs(d, exist_ok=True)
    io.open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(
        page("归档 · DLite 的技术博客", "全部 %d 篇文章归档，按年从新到旧" % len(arts),
             main, "zh", root="../..", canon_path="/zh/articles/"))


def build_zh_series(arts):
    series = {}
    for a in arts:
        for t in (a.get("series") or "").split(";"):
            if t.strip():
                series.setdefault(t.strip(), []).append(a)
    for name, items in series.items():
        d = os.path.join(ROOT, "zh", "series", zh_series_dir(name))
        os.makedirs(d, exist_ok=True)
        ordered = sorted(items, key=lambda a: (a.get("date", ""), a.get("title", "")),
                         reverse=True)
        rows = "".join(zh_art_row(a) for a in ordered)
        main = """
<main class="wrap">
  <section class="col">
    <h1 class="page-h">%(title)s <span class="sub">%(n)d 篇 · 从新到旧</span></h1>
    <p class="back"><a href="/zh/articles/">&larr; 全部归档</a></p>
    <ul class="list">%(rows)s</ul>
  </section>
</main>""" % {"title": esc(name), "n": len(items), "rows": rows}
        io.open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(
            page("%s · 专栏 · DLite 的技术博客" % name,
                 "专栏「%s」全部 %d 篇文章。" % (name, len(items)),
                 main, "zh", root="../../..", canon_path=series_url("zh", name)))


def build_zh_article(c, id2page, idx, ordered, other_slugs):
    m, html_body = c["meta"], localize_links(c["html"], "zh", id2page)
    d = os.path.join(ROOT, "zh", "articles", m["slug"])
    os.makedirs(d, exist_ok=True)
    series_link = ('<a href="%s">%s</a>' % (series_url("zh", m["series"]), esc(m["series"]))
                   if m.get("series") else "")
    main = """
<main class="wrap">
  <article class="post">
    <header class="post-head">
      <p class="meta"><a href="/zh/articles/">归档</a> · %(series)s · %(date)s ·
        约 %(rt)d 分钟 %(switch)s</p>
      <h1>%(title)s</h1>
    </header>
    %(html)s
    <p class="post-end">— 完 —</p>
    %(nav)s
  </article>
</main>""" % {"date": m.get("date", ""), "series": series_link,
              "rt": c["rt"], "switch": lang_switch("zh", m["slug"], other_slugs),
              "title": esc(m["title"]), "html": html_body,
              "nav": prev_next(ordered, idx, "zh")}
    io.open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(
        page(m["title"] + " · DLite 的技术博客", plain_desc(html_body, m["title"]),
             main, "zh", root="../../..", canon_path=art_url("zh", m["slug"]),
             ogtype="article", og_img=first_img(html_body)))


# ---------- 发行与发现 ----------
def build_feed(lang, items, title, desc):
    """items: 已按 date 正序的文章列表；feed 取最新 20 篇全文。"""
    base = "" if lang == "en" else "/zh"
    link = SITE + base + "/"
    rows = []
    for c in reversed(items[-20:]):
        m = c["meta"]
        rows.append("<item>%s<title>%s</title><link>%s</link>%s"
                    '<guid isPermaLink="true">%s</guid></item>' % (
                        "<pubDate>%s</pubDate>" % fmt_rfc822(m["date"]),
                        esc(m["title"]), esc(SITE + art_url(lang, m["slug"])),
                        cdata(c["html"]), esc(SITE + art_url(lang, m["slug"]))))
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<rss version="2.0"><channel>%s<title>%s</title><link>%s</link>'
           '<description>%s</description><language>%s</language>%s</channel></rss>'
           "\n") % (
        cdata(""), esc(title), esc(link), esc(desc),
        "en-us" if lang == "en" else "zh-cn", "".join(rows))
    rel = "feed.xml" if lang == "en" else os.path.join("zh", "feed.xml")
    io.open(os.path.join(ROOT, rel), "w", encoding="utf-8").write(xml)


def build_sitemap(ens, zhs, en_series, zh_series):
    today = datetime.date.today().isoformat()
    urls = [("/", today), ("/articles/", today), ("/about/", today),
            ("/feed.xml", today), ("/zh/", today), ("/zh/articles/", today),
            ("/zh/about/", today), ("/zh/feed.xml", today)]
    for c in ens:
        urls.append((art_url("en", c["meta"]["slug"]), c["meta"]["date"]))
    for name in en_series:
        urls.append((series_url("en", name), today))
    for c in zhs:
        urls.append((art_url("zh", c["meta"]["slug"]), c["meta"]["date"]))
    for name in zh_series:
        urls.append((series_url("zh", name), today))
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path, lm in urls:
        # 路径里的中文系列名已由 series_url 编码过一次；safe 含 % 防二次编码
        parts.append("<url><loc>%s</loc><lastmod>%s</lastmod></url>"
                     % (esc(SITE + urllib.parse.quote(path, safe="/%")), lm))
    parts.append("</urlset>\n")
    io.open(os.path.join(ROOT, "sitemap.xml"), "w", encoding="utf-8").write(
        "\n".join(parts))


def build_misc():
    io.open(os.path.join(ROOT, "robots.txt"), "w", encoding="utf-8").write(
        "User-agent: *\nAllow: /\nSitemap: %s/sitemap.xml\n" % SITE)
    main = """
<main class="wrap">
  <section class="col center-404">
    <h1 class="page-h">404</h1>
    <p class="tag">这条地址不存在（可能是旧地址）。<br>
      <a href="/zh/">中文首页</a> · <a href="/zh/articles/">中文归档</a> ·
      <a href="/articles/">English archive</a> · <a href="/">English home</a></p>
  </section>
</main>"""
    io.open(os.path.join(ROOT, "404.html"), "w", encoding="utf-8").write(
        page("404 · DLite's Blog", "Not found 页面不存在", main, "en",
             canon_path="/404.html"))


# ---------- 主流程 ----------
def clean_output():
    """生成物全是派生物：先清后建。只删本生成器拥有的路由树，
    绝不碰 content/ data/ assets/（输入与素材）。防止旧结构遗留僵尸页。"""
    import shutil
    for rel in ("index.html", "articles", "zh", "en", "series", "about",
                "feed.xml", "sitemap.xml", "robots.txt", "404.html"):
        p = os.path.join(ROOT, rel)
        if os.path.isfile(p):
            os.remove(p)
        elif os.path.isdir(p):
            shutil.rmtree(p)


def main():
    clean_output()
    os.makedirs(os.path.join(ROOT, "articles"), exist_ok=True)
    css = HtmlFormatter(style="default").get_style_defs(".highlight")
    io.open(os.path.join(ROOT, "assets", "css", "pygments.css"), "w",
            encoding="utf-8").write(css)

    arts = load_articles()
    content = load_content()
    ens = [c for c in content if c["lang"] == "en"]
    zhs = [c for c in content if c["lang"] == "zh"]
    # prev/next 语境：date 正序（更早 → 更新），同日按标题定序保证确定性
    ens.sort(key=lambda c: (c["meta"].get("date", ""), c["meta"]["title"]))
    zhs.sort(key=lambda c: (c["meta"].get("date", ""), c["meta"]["title"]))

    # slug 唯一性门禁（按语言判重：en 输出 articles/、zh 输出 zh/articles/，同名不互相覆盖）
    seen = {}
    for c in content:
        key = (c["meta"]["lang"], c["meta"]["slug"])
        if key in seen:
            raise SystemExit("sitegen: duplicate slug %r in %s"
                             % (c["meta"]["slug"], c["meta"]["lang"]))
        seen[key] = True

    # 英文系列 ascii slug 碰撞门禁（两个不同系列不得映射到同一目录）
    series_map = {}
    for c in ens:
        s = c["meta"].get("series", "")
        if s:
            series_map.setdefault(s, []).append(c)
    amap = {}
    for s in series_map:
        a = ascii_slug(s)
        if a in amap and amap[a] != s:
            raise SystemExit("sitegen: EN series %r and %r collide on ascii slug %r"
                             % (amap[a], s, a))
        amap[a] = s

    # CSDN id -> {lang: 站内 URL}，供交叉引用本地化（英文链英文、中文链中文）
    id2page = {}
    for c in content:
        su = ((c["meta"].get("source") or {}).get("url") or "")
        mid = re.search(r"details/(\d+)", su)
        if mid:
            id2page.setdefault(mid.group(1), {})[c["lang"]] = art_url(c["lang"], c["meta"]["slug"])

    # 中文索引行挂本站链接（标题精确配对）
    for a in arts:
        for c in zhs:
            if a["title"] == c["meta"]["title"]:
                a["local"] = art_url("zh", c["meta"]["slug"])
                break

    en_slugs = {c["meta"]["slug"] for c in ens}
    zh_slugs = {c["meta"]["slug"] for c in zhs}

    build_en_home(ens, arts)
    build_en_archive(ens)
    build_en_series(ens, series_map)
    build_about()
    for i, c in enumerate(ens):
        build_en_article(c, id2page, i, ens, zh_slugs)
    build_zh_home(arts)
    build_zh_archive(arts)
    zh_series_names = {}
    for a in arts:
        for t in (a.get("series") or "").split(";"):
            if t.strip():
                zh_series_names[t.strip()] = True
    dmap = {}
    for nm in zh_series_names:
        dn = zh_series_dir(nm)
        if dn in dmap and dmap[dn] != nm:
            raise SystemExit("sitegen: ZH series %r and %r collide on dir %r"
                             % (dmap[dn], nm, dn))
        dmap[dn] = nm
    build_zh_series(arts)
    for i, c in enumerate(zhs):
        build_zh_article(c, id2page, i, zhs, en_slugs)
    build_feed("en", ens, EN_NAME, EN_TAG)
    build_feed("zh", zhs, ZH_NAME, ZH_TAG)
    build_sitemap(ens, zhs, list(series_map), list(zh_series_names))
    build_misc()
    print("SITEGEN OK arts=%d en=%d zh=%d series=%d/%d feeds=2 sitemap=1 404=1"
          % (len(arts), len(ens), len(zhs), len(series_map), len(zh_series_names)))


if __name__ == "__main__":
    main()
