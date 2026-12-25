# -*- coding: utf-8 -*-
"""One-shot sync: write Chinese originals from E:\\cases\\Blog\\articles into content/zh/
with front matter, localize csdnimg images into assets/img/<slug>/, report per article."""
import csv, io, os, re, sys, json, urllib.request

BLOG = r"E:\cases\Blog"
SITE = os.path.join(BLOG, "dliting.github.io")
sys.path.insert(0, os.path.join(SITE, "tools"))
import zh_slugs  # COINED: {seq: slug}

# en slug by csdn id (front-matter source.url only)
EN = {}
for fn in os.listdir(os.path.join(SITE, "content", "en")):
    if not fn.endswith(".md") or fn.startswith("_"):
        continue
    fm = io.open(os.path.join(SITE, "content", "en", fn), encoding="utf-8").read(900).split("---")[1]
    m = re.search(r"details/(\d+)", fm)
    if m:
        EN[m.group(1)] = fn[:-3]
# EN articles published without source block (sync first-release) — pair manually
EN["172909473"] = "debugger-concurrency-impl-5"   # existing zh file keeps its own slug
EN["172951560"] = "nlang-0-14-0-release-notes"
EN["172981566"] = "debugger-impl-6-ide-communication"

# fallback bodies (manifest md missing)
FALLBACK = {
    "170657445": r"E:\cases\nlang\dev\blog\blog_generics_storage.md",
    "170770343": r"E:\cases\nlang\dev\blog\blog_generics_runtime.md",
    "170780587": r"E:\cases\nlang\dev\blog\blog_generics_minting.md",
    "170976511": r"E:\cases\nlang\dev\blog\blog_120.md",
}

IMG_RE = re.compile(r"(!\[[^\]]*\]\()\s*(https?://[^\s)]+?)(?:\s+\"[^\"]*\")?\s*(\))")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Referer": "https://blog.csdn.net/"}


def slug_for(r):
    cid = r["csdn_id"]
    if cid in EN:
        return EN[cid]
    return zh_slugs.COINED[r["seq"]]


PICS = r"E:\cases\nlang\dev\blog\pics"


def localize_pics(body, slug, log):
    """Rewrite relative pics/X refs (nlang sources) to local /assets paths."""
    def repl(m):
        name = m.group(2)
        dest = os.path.join(SITE, "assets", "img", slug, name)
        if not os.path.exists(dest):
            src = os.path.join(PICS, name)
            if not os.path.exists(src):
                log.append("PICS MISS %s" % name)
                return m.group(0)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            io.open(dest, "wb").write(io.open(src, "rb").read())
        return "%s/assets/img/%s/%s%s" % (m.group(1), slug, name, m.group(3))

    return re.sub(r"(!\[[^\]]*\]\()\s*pics/([^\s)]+?)(\))", repl, body)


def clean_body(t):
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    # drop leading H1 title line (front matter carries title)
    t = re.sub(r"^\ufeff?# [^\n]*\n+", "", t, count=1)
    lines = [l for l in t.split("\n")
             if not l.startswith("分类专栏") and not l.startswith("本文链接")
             and "【原文发布于 CSDN" not in l]
    t = "\n".join(lines)
    return t.strip() + "\n"


def yq(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def localize_images(body, slug, log):
    dl = os.path.join(SITE, "assets", "img", slug)
    os.makedirs(dl, exist_ok=True)
    n = [0]

    def repl(m):
        url = m.group(2)
        if not re.search(r"csdnimg\.cn|img\.blog\.csdn\.net", url):
            return m.group(0)
        path = url.split("?")[0].split("#")[0]
        name = os.path.basename(path)
        if not name or "." not in name:
            name = "img%d.png" % n[0]
        n[0] += 1
        dest = os.path.join(dl, name)
        if not os.path.exists(dest) or os.path.getsize(dest) == 0:
            try:
                req = urllib.request.Request(url, headers=UA)
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = r.read()
                io.open(dest, "wb").write(data)
                log.append("img ok %s %dB" % (name, len(data)))
            except Exception as e:
                log.append("IMG FAIL %s %s" % (url[:70], e))
                return m.group(0)
        return "%s/assets/img/%s/%s%s" % (m.group(1), slug, name, m.group(3))

    return IMG_RE.sub(repl, body)


def main():
    rows = [r for r in csv.DictReader(io.open(os.path.join(BLOG, "articles_manifest.csv"), encoding="utf-8-sig"))
            if r["publish_status"] == "已发布"]
    report = []
    for r in rows:
        cid = r["csdn_id"]
        slug = slug_for(r)
        out = os.path.join(SITE, "content", "zh", slug + ".md")
        if os.path.exists(out):
            report.append("SKIP-EXIST %s %s" % (r["seq"], slug))
            continue
        src = FALLBACK.get(cid)
        if not src:
            f = (r["md_file"] or "").split(";")[0]
            cands = [os.path.join(BLOG, "articles", x) for x in (f, f.split(".")[0] + "_" + r["title"] + ".md")]
            src = max((c for c in cands if os.path.exists(c)), key=os.path.getsize, default=None)
        if not src or not os.path.exists(src):
            report.append("NOSRC %s %s %s" % (r["seq"], cid, r["md_file"]))
            continue
        log = []
        body = clean_body(io.open(src, encoding="utf-8", errors="replace").read())
        body = localize_pics(body, slug, log)
        body = localize_images(body, slug, log)
        date = r["publish_date"][:10]
        series = (r["csdn_column"] or "").split(";")[0].strip()
        fm = ["---", "slug: " + slug, "title: " + yq(r["title"]), "date: " + date,
              "series: " + series, "lang: zh", "source:", "  site: CSDN",
              "  url: " + r["csdn_url"], "  date: " + date, "---", ""]
        io.open(out, "w", encoding="utf-8", newline="\n").write("\n".join(fm) + body)
        imgs = [x for x in log if x.startswith("IMG FAIL")]
        report.append("OK %s %s imgs=%d%s" % (r["seq"], slug, body.count("/assets/img/"),
                                              (" " + ";".join(imgs)) if imgs else ""))
    io.open(os.path.join(BLOG, "temp", "zh_sync_report.txt"), "w", encoding="utf-8").write("\n".join(report))
    ok = sum(1 for x in report if x.startswith("OK"))
    print("WROTE %d / %d, skipped %d, nosrc %d" % (
        ok, len(rows), sum(1 for x in report if x.startswith("SKIP")),
        sum(1 for x in report if x.startswith("NOSRC"))))
    for x in report:
        if not x.startswith("OK"):
            print(x)


if __name__ == "__main__":
    main()
