# dliting.github.io — DLite 的博客（本站）

本仓库是发布系统 v2 的 GitHub Pages 端（中文＋英文双语路由）。v2 总体设计见
`E:\cases\Blog\DESIGN-v2-multisite.md`：一份 canonical 源 → 按语言/平台构建方言产物 → 各站点适配器投递。

## 目录结构

```
sitegen.py              站点生成器（零框架依赖：Python markdown + pygments）
data/articles.json      全量中文文章索引（从 articles_manifest.csv 派生）
content/en/<slug>.md    英文译文（front-matter 另含 source{site,url,date}/translated）
content/zh/<slug>.md    中文原文（front-matter：slug/title/date/series/lang）
index.html articles/… /series/… /about/ /feed.xml    英文路由（sitegen 产物，勿手改）
zh/…                    中文路由：首页/归档/文章/系列页/关于/RSS
sitemap.xml robots.txt 404.html                       发现与兜底（生成物）
assets/                  样式与图片（英文插图命名 <stem>-en.png，见 Blog 根目录台账）
```

> 站点框架 v3（2026-12-25）：双语系列页、语言互链、prev/next、阅读时长、
> canonical/og/RSS/sitemap/404、深色模式。设计文档 `E:\cases\Blog\DESIGN-site-ux.md`。

## 日常操作

```bash
# 新文章（v2 构建层产出 content/{en,zh}/<slug>.md + 更新 articles.json 后）：
python sitegen.py        # 幂等重建全部页面
git add -A && git commit -m "post: <slug>" && git push
```

- 发布即生效（GitHub Pages 自动构建，1–3 分钟）。
- 图片一律放 `assets/img/<slug>/`，正文引用 `/assets/img/<slug>/xxx.png`。
- 台账映射：本站行 = deliveries.csv 中 `target=github` 的记录。

## 现状（2026-12-25）

- 中文栏目 121 篇全部本站化（2006–2026）；英文栏目 62 篇译文。
- 双语 61 对文章页头部互链；系列页 en 11 个、zh 13 个。
- 早期未选入英文翻译的中文文（2006–2016 主体）不建英文页（见 en-translation-value-scope 决策）。
