# -*- coding: utf-8 -*-
"""dliting.github.io 站点生成器（v2 发布系统 · GitHub 端）

用法: python sitegen.py          # 在仓库根目录运行，幂等
路由（2026-12-23 起：站点缺省英文展示）:
  /                          英文首页（全部英文译文文章，按原发时间排序）
  /articles/                 英文文章归档
  /articles/<slug>/          英文文章页（含原发时间与 CSDN 来源标注）
  /zh/                       中文首页
  /zh/articles/              中文归档（119 篇全量索引）
  /zh/articles/<slug>/       中文本站原生文章页

输入: content/en/<slug>.md 与 content/zh/<slug>.md
      （front-matter: slug/title/date/series/lang; 英文另含 source{site,url,date} 与 translated）
      ＋ data/articles.json（中文全量索引，源自 articles_manifest.csv）
"""
import io
import json
import os
import re
import datetime
import yaml
import markdown
from pygments.formatters import HtmlFormatter

ROOT = os.path.dirname(os.path.abspath(__file__))
EN_NAME = "DLite's Blog"
EN_TAG = "Systems, compilers, and the craft of debugging."
ZH_NAME = "DLite 的技术博客"
ZH_TAG = "二十年工程手记 · 系统、编译与并发"
GITHUB = "https://github.com/dliting"
CSDN = "https://blog.csdn.net/DLite"
ZHIHU = "https://www.zhihu.com/people/dliting"

# ---------- 公共模板 ----------
HEAD = """<!DOCTYPE html>
<html lang="%(lang)s">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%(title)s</title>
<meta name="description" content="%(desc)s">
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
  <div class="wrap">
    <p>&copy; 2006–%(year)s dliting ·
      <a href="%(gh)s" target="_blank" rel="noopener">GitHub</a> ·
      <a href="%(csdn)s" target="_blank" rel="noopener">CSDN</a> ·
      <a href="%(zhihu)s" target="_blank" rel="noopener">知乎</a></p>
  </div>
</footer>
</body>
</html>
"""

NAV_EN = ('<a href="/">Home</a><a href="/articles/">Articles</a>'
          '<a href="/zh/">中文</a>'
          '<a href="%s" target="_blank" rel="noopener">GitHub</a>' % GITHUB)
NAV_ZH = ('<a href="/zh/">首页</a><a href="/zh/articles/">归档</a>'
          '<a href="/">English</a>'
          '<a href="%s" target="_blank" rel="noopener">GitHub</a>' % GITHUB)


def page(title, desc, main, lang, root=""):
    """lang: 'en' 页面挂在根路由下（root=''），'zh' 页面挂在 /zh/ 下（root='..'）"""
    en = lang == "en"
    return HEAD % {
        "lang": lang, "title": title, "desc": desc,
        "brand": EN_NAME if en else ZH_NAME,
        "home": "/" if en else "/zh/",
        "nav": NAV_EN if en else NAV_ZH,
        "root": root, "year": datetime.date.today().year,
        "gh": GITHUB, "csdn": CSDN, "zhihu": ZHIHU,
        "main": main,
    }


def esc(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;"))


# ---------- 数据 ----------
def load_articles():
    return json.load(io.open(os.path.join(ROOT, "data", "articles.json"),
                             encoding="utf-8"))


def art_url(lang, slug):
    return ("/articles/%s/" if lang == "en" else "/zh/articles/%s/") % slug


def localize_links(html, lang, id2page):
    """站内交叉引用本地化：CSDN 文章链接若在本站有同语言页面则改写为站内 URL；
    无同语言版本保持原 CSDN 外链（英文链英文、中文链中文）。来源 provenance 块不经过此函数。"""
    def repl(m):
        mid = re.search(r"details/(\d+)", m.group(1))
        if not mid:
            return m.group(0)
        entry = id2page.get(mid.group(1), {})
        if lang in entry:
            return 'href="%s"' % entry[lang]
        return m.group(0)
    return re.sub(r'href="(https?://blog\.csdn\.(?:net|com)/DLite/article/details/\d+[^"]*)"',
                  repl, html)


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
    """content/{en,zh}/*.md -> [{lang, meta, html}]，en 与 zh 各按 date 倒序。"""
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
            html = markdown.markdown(m.group(2).strip(), extensions=[
                "tables", "fenced_code", "codehilite", "sane_lists", "smarty"],
                extension_configs={"codehilite": {"guess_lang": False}})
            out.append({"lang": lang, "meta": meta, "html": html})
    return out


# ---------- 片段 ----------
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


def series_chips(pairs):
    return "".join('<a class="chip" href="/articles/#%s">%s <i>%d</i></a>'
                   % (esc(s), esc(s), n) for s, n in pairs)


# ---------- 英文端 ----------
def build_en_home(ens, zh_total):
    series = {}
    for c in ens:
        s = c["meta"].get("series", "")
        if s:
            series[s] = series.get(s, 0) + 1
    chips = series_chips(sorted(series.items(), key=lambda x: (-x[1], x[0])))
    rows = "".join(en_art_row(c) for c in reversed(ens))  # 原发时间从旧到新
    main = """
<main class="wrap">
  <section class="hero">
    <h1>%(name)s</h1>
    <p class="tag">%(tag)s</p>
    <p class="stat">%(ne)d English articles · %(nz)d originals in Chinese since 2006</p>
    <div class="chips">%(chips)s</div>
  </section>
  <section class="col">
    <h2>Translated articles <span class="sub">in order of original publication</span></h2>
    <ul class="list">%(rows)s</ul>
    <p class="zh-more">The complete Chinese archive (%(nz)d articles, 2006–2026) is
      <a href="/zh/">here &#8594;</a></p>
  </section>
</main>""" % {"name": EN_NAME, "tag": EN_TAG, "ne": len(ens), "nz": zh_total,
              "chips": chips, "rows": rows}
    io.open(os.path.join(ROOT, "index.html"), "w", encoding="utf-8").write(
        page(EN_NAME + " · " + EN_TAG, EN_TAG, main, "en"))


def build_en_archive(ens):
    by_year = {}
    for c in ens:
        by_year.setdefault((c["meta"].get("date") or "????")[:4], []).append(c)
    parts = []
    for y in sorted(by_year, reverse=True):
        rows = "".join(en_art_row(c) for c in reversed(by_year[y]))
        parts.append('<h2 id="%s">%s <i>%d</i></h2><ul class="list">%s</ul>'
                     % (y, y, len(by_year[y]), rows))
    main = """
<main class="wrap">
  <section class="col">
    <h1 class="page-h">Articles <span class="sub">%d English translations</span></h1>
    %s
  </section>
</main>""" % (len(ens), "".join(parts))
    io.open(os.path.join(ROOT, "articles", "index.html"), "w", encoding="utf-8").write(
        page("Articles · DLite's Blog", "English translations, chronological", main, "en"))


def build_en_article(c, id2page):
    m, html = c["meta"], localize_links(c["html"], "en", id2page)
    d = os.path.join(ROOT, "articles", m["slug"])
    os.makedirs(d, exist_ok=True)
    src = m.get("source") or {}
    prov = ""
    if src.get("url"):
        prov = """
    <div class="provenance">
      <p>First published in Chinese on <a href="%s" target="_blank" rel="noopener">%s</a>
      on %s. English translation published on this site%s.
      <a href="%s" target="_blank" rel="noopener">Read the original &#8599;</a></p>
    </div>""" % (
            esc(src["url"]), esc(src.get("site", "CSDN")), esc(src.get("date", "")),
            (" " + m.get("translated", "")) if m.get("translated") else "",
            esc(src["url"]))
    main = """
<main class="wrap">
  <article class="post">
    <header class="post-head">
      <p class="meta"><a href="/articles/">Articles</a> · %s · %s</p>
      <h1>%s</h1>
    </header>
    %s
    %s
    <p class="post-end">&#8212; the end &#8212;</p>
  </article>
</main>""" % (m.get("date", ""), esc(m.get("series", "")), esc(m["title"]),
              prov, html)
    io.open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(
        page(m["title"] + " · DLite's Blog", m["title"], main, "en"))


# ---------- 中文端 ----------
def build_zh_home(arts):
    n = len(arts)
    series = {}
    for a in arts:
        for t in (a.get("series") or "").split(";"):
            if t.strip():
                series[t.strip()] = series.get(t.strip(), 0) + 1
    chips = "".join('<a class="chip" href="/zh/articles/#%s">%s <i>%d</i></a>'
                    % (esc(s), esc(s), c) for s, c in
                    sorted(series.items(), key=lambda x: -x[1]))
    recent = "".join(zh_art_row(a) for a in arts[:10])
    main = """
<main class="wrap">
  <section class="hero">
    <h1>%(name)s</h1>
    <p class="tag">%(tag)s</p>
    <p class="stat">%(n)d 篇原创 · 2006–2026 · %(ns)d 个分类</p>
    <div class="chips">%(chips)s</div>
  </section>
  <section class="col">
    <h2>近期文章 <a class="more" href="/zh/articles/">全部 %(n)d 篇 &#8594;</a></h2>
    <ul class="list">%(recent)s</ul>
  </section>
</main>""" % {"name": ZH_NAME, "tag": ZH_TAG, "n": n, "ns": len(series),
              "chips": chips, "recent": recent}
    zd = os.path.join(ROOT, "zh")
    os.makedirs(zd, exist_ok=True)
    io.open(os.path.join(zd, "index.html"), "w", encoding="utf-8").write(
        page(ZH_NAME, ZH_TAG, main, "zh", root=".."))


def build_zh_archive(arts):
    by_year = {}
    for a in arts:
        by_year.setdefault((a.get("date") or "????")[:4], []).append(a)
    years = []
    for y in sorted(by_year, reverse=True):
        rows = "".join(zh_art_row(a) for a in reversed(by_year[y]))
        years.append('<h2 id="%s">%s <i>%d 篇</i></h2><ul class="list">%s</ul>'
                     % (y, y, len(by_year[y]), rows))
    main = """
<main class="wrap">
  <section class="col">
    <h1 class="page-h">归档 <span class="sub">%d 篇 · 从新到旧</span></h1>
    %s
  </section>
</main>""" % (len(arts), "".join(years))
    d = os.path.join(ROOT, "zh", "articles")
    os.makedirs(d, exist_ok=True)
    io.open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(
        page("归档 · DLite 的技术博客", "全部文章归档", main, "zh", root="../.."))


def build_zh_article(c, id2page):
    m, html = c["meta"], localize_links(c["html"], "zh", id2page)
    d = os.path.join(ROOT, "zh", "articles", m["slug"])
    os.makedirs(d, exist_ok=True)
    main = """
<main class="wrap">
  <article class="post">
    <header class="post-head">
      <p class="meta"><a href="/zh/articles/">归档</a> · %s · %s</p>
      <h1>%s</h1>
    </header>
    %s
    <p class="post-end">— 完 —</p>
  </article>
</main>""" % (m.get("date", ""), esc(m.get("series", "")), esc(m["title"]), html)
    io.open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(
        page(m["title"] + " · DLite 的技术博客", m["title"], main, "zh",
             root="../../.."))


def clean_output():
    """生成物全是派生物：先清后建。只删本生成器拥有的路由树，
    绝不碰 content/ data/ assets/（输入与素材）。防止旧结构遗留僵尸页。"""
    import shutil
    for rel in ("index.html", "articles", "zh", "en"):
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
    ens.sort(key=lambda c: c["meta"].get("date", ""))
    zhs.sort(key=lambda c: c["meta"].get("date", ""), reverse=True)

    # slug 唯一性门禁（路由冲突 = 生成互相覆盖，构建期必须拦截）
    seen = {}
    for c in content:
        s = c["meta"]["slug"]
        if s in seen:
            raise SystemExit("sitegen: duplicate slug %r (%s vs %s)"
                             % (s, seen[s], c["meta"]["lang"]))
        seen[s] = c["meta"]["lang"]

    # CSDN id -> {lang: 站内 URL}，供交叉引用本地化（英文链英文、中文链中文）
    id2page = {}
    for c in content:
        su = ((c["meta"].get("source") or {}).get("url") or "")
        mid = re.search(r"details/(\d+)", su)
        if mid:
            id2page.setdefault(mid.group(1), {})[c["lang"]] = art_url(c["lang"], c["meta"]["slug"])

    # 中文索引行挂本站链接
    for a in arts:
        for c in zhs:
            if a["title"] == c["meta"]["title"]:
                a["local"] = art_url("zh", c["meta"]["slug"])
                break

    build_en_home(ens, len(arts))
    build_en_archive(ens)
    for c in ens:
        build_en_article(c, id2page)
    build_zh_home(arts)
    build_zh_archive(arts)
    for c in zhs:
        build_zh_article(c, id2page)
    print("SITEGEN OK arts=%d en=%d zh=%d" % (len(arts), len(ens), len(zhs)))


if __name__ == "__main__":
    main()
