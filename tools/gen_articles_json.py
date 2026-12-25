# -*- coding: utf-8 -*-
"""Rebuild data/articles.json from articles_manifest.csv (已发布 rows only).
Fields: seq(int), title, date, series(=first csdn_column), tags(list), csdn url, zhihu url."""
import csv, io, json, os

BLOG = r"E:\cases\Blog"
OUT = os.path.join(BLOG, "dliting.github.io", "data", "articles.json")

rows = []
for r in csv.DictReader(io.open(os.path.join(BLOG, "articles_manifest.csv"), encoding="utf-8-sig")):
    if r["publish_status"] != "已发布":
        continue
    rows.append({
        "seq": int(r["seq"]),
        "title": r["title"],
        "date": r["publish_date"][:10],
        "series": (r["csdn_column"] or "").split(";")[0].strip(),
        "tags": [t for t in (r["csdn_tags"] or "").split(";") if t],
        "csdn": r["csdn_url"],
        "zhihu": r["zhihu_url"],
    })
rows.sort(key=lambda a: a["seq"])
io.open(OUT, "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1) + "\n")
print("WROTE articles.json entries=%d" % len(rows))
