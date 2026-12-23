# -*- coding: utf-8 -*-
"""dliting.github.io 站点生成器（v2 发布系统 · GitHub 端）

用法: python sitegen.py          # 在仓库根目录运行，幂等
输入: content/{zh,en}/<slug>.md（front-matter: slug/title/date/series/lang）＋ data/articles.json
输出: index.html、en/index.html、articles/index.html、articles/<slug>/index.html

设计要点：
- 零站点生成器依赖（Hugo/Jekyll 均不用），markdown+pygments 已在 py313 环境中；
- 站点数据源 data/articles.json 由 v2 流水线从 articles_manifest.csv 派生；
- 本站原生文章（content/ 下有对应 md）显示「本站」徽标并链到本地页，
  其余仍以 CSDN/知乎线上版为权威链接，M4 批量迁文后逐篇翻转。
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
BLOG_NAME = "DLite 的技术博客"
BLOG_TAG = "二十年工程手记 · 系统、编译与并发"
EN_NAME = "DLite's Blog"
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
<link rel="stylesheet" href="/assets/css/site.css">
<link rel="stylesheet" href="/assets/css/pygments.css">
</head>
<body>
<header class="site-head">
  <div class="wrap head-in">
    <a class="brand" href="/">%(brand)s</a>
    <nav>
      <a href="/">%(nav_home)s</a><a href="/articles/">%(nav_arch)s</a>
      <a href="/en/">%(nav_lang)s</a><a href="%(gh)s" target="_blank" rel="noopener">GitHub</a>
    </nav>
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


def page(title, desc, main, lang="zh", brand=None, en=False):
    now = datetime.date.today().year
    return HEAD % {
        "lang": lang, "title": title, "desc": desc,
        "brand": brand or BLOG_NAME, "year": now,
        "nav_home": "Home" if en else "首页",
        "nav_arch": "Archive" if en else "归档",
        "nav_lang": "English" if not en else "中文",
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


def load_content():
    """content/zh/*.md -> [meta, html]，按 date 倒序。"""
    out = []
    for lang in ("zh",):
        d = os.path.join(ROOT, "content", lang)
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".md"):
                continue
            raw = io.open(os.path.join(d, fn), encoding="utf-8").read()
            m = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.S)
            meta = yaml.safe_load(m.group(1))
            body_md = m.group(2).strip()
            html = markdown.markdown(body_md, extensions=[
                "tables", "fenced_code",
                "codehilite", "sane_lists", "smarty"],
                extension_configs={"codehilite": {"guess_lang": False}})
            out.append((meta, html))
    out.sort(key=lambda x: x[0].get("date", ""), reverse=True)
    return out


# ---------- 片段 ----------
def art_row(a):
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


# ---------- 页面 ----------
def build_index(arts):
    n = len(arts)
    series = {}
    for a in arts:
        for t in (a.get("series") or "").split(";"):
            if t.strip():
                series[t.strip()] = series.get(t.strip(), 0) + 1
    chips = "".join('<a class="chip" href="/articles/#%s">%s <i>%d</i></a>'
                    % (esc(s), esc(s), c) for s, c in
                    sorted(series.items(), key=lambda x: -x[1]))
    recent = "".join(art_row(a) for a in arts[:10])
    main = """
<main class="wrap">
  <section class="hero">
    <h1>%(name)s</h1>
    <p class="tag">%(tag)s</p>
    <p class="stat">%(n)d 篇原创 · 2006–2026 · %(ns)d 个分类</p>
    <div class="chips">%(chips)s</div>
  </section>
  <section class="col">
    <h2>近期文章 <a class="more" href="/articles/">全部 %(n)d 篇 &#8594;</a></h2>
    <ul class="list">%(recent)s</ul>
  </section>
</main>""" % {"name": BLOG_NAME, "tag": BLOG_TAG, "n": n, "ns": len(series),
              "chips": chips, "recent": recent}
    io.open(os.path.join(ROOT, "index.html"), "w", encoding="utf-8").write(
        page("DLite 的技术博客 · 系统、编译与并发", BLOG_TAG, main))


def build_archive(arts):
    by_year = {}
    for a in arts:
        by_year.setdefault((a.get("date") or "????")[:4], []).append(a)
    years = []
    for y in sorted(by_year, reverse=True):
        rows = "".join(art_row(a) for a in reversed(by_year[y]))
        years.append('<h2 id="%s">%s <i>%d 篇</i></h2><ul class="list">%s</ul>'
                     % (y, y, len(by_year[y]), rows))
    main = """
<main class="wrap">
  <section class="col">
    <h1 class="page-h">归档 <span class="sub">%d 篇 · 从新到旧</span></h1>
    %s
  </section>
</main>""" % (len(arts), "".join(years))
    io.open(os.path.join(ROOT, "articles", "index.html"), "w", encoding="utf-8").write(
        page("归档 · DLite 的技术博客", "全部文章归档", main))


def build_article(meta, html):
    d = os.path.join(ROOT, "articles", meta["slug"])
    os.makedirs(d, exist_ok=True)
    main = """
<main class="wrap">
  <article class="post">
    <header class="post-head">
      <p class="meta"><a href="/articles/">归档</a> · %s · %s</p>
      <h1>%s</h1>
    </header>
    %s
    <p class="post-end">— 完 —</p>
  </article>
</main>""" % (meta.get("date", ""), esc(meta.get("series", "")),
              esc(meta["title"]), html)
    io.open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(
        page(meta["title"] + " · DLite 的技术博客",
             meta["title"], main,
             brand='<a href="/">DLite 的技术博客</a>'))


def build_en(arts):
    main = """
<main class="wrap">
  <section class="hero">
    <h1>%(name)s</h1>
    <p class="tag">Systems, compilers, and the craft of debugging.</p>
    <p class="stat">%(n)d original articles since 2006, mostly in Chinese.</p>
    <p class="en-note">English translations are on the way &#8212; the publishing
    pipeline now builds this site, dev.to and Hashnode from one bilingual source.
    Meanwhile, the full archive is here:
    <a href="/articles/">browse the archive &#8594;</a></p>
  </section>
</main>""" % {"name": EN_NAME, "n": len(arts)}
    os.makedirs(os.path.join(ROOT, "en"), exist_ok=True)
    io.open(os.path.join(ROOT, "en", "index.html"), "w", encoding="utf-8").write(
        page("DLite's Blog", "Systems, compilers, and the craft of debugging.",
             main, lang="en", brand=EN_NAME, en=True))


def main():
    os.makedirs(os.path.join(ROOT, "articles"), exist_ok=True)
    # pygments 样式
    css = (HtmlFormatter(style="default").get_style_defs(".highlight"))
    io.open(os.path.join(ROOT, "assets", "css", "pygments.css"), "w",
            encoding="utf-8").write(css)
    arts = load_articles()
    content = load_content()
    local_slugs = {"/articles/%s/" % m["slug"] for m, _ in content}
    for a in arts:
        for m, _ in content:
            if a["title"] == m["title"]:
                a["local"] = "/articles/%s/" % m["slug"]
                break
    build_index(arts)
    build_archive(arts)
    for m, h in content:
        build_article(m, h)
    build_en(arts)
    print("SITEGEN OK arts=%d content=%d local=%d"
          % (len(arts), len(content), len(local_slugs)))


if __name__ == "__main__":
    main()
