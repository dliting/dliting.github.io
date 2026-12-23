# dliting.github.io — DLite 的博客（本站）

本仓库是发布系统 v2 的 GitHub Pages 端（中文＋英文双语路由）。v2 总体设计见
`E:\cases\Blog\DESIGN-v2-multisite.md`：一份 canonical 源 → 按语言/平台构建方言产物 → 各站点适配器投递。

## 目录结构

```
sitegen.py              站点生成器（零框架依赖：Python markdown + pygments）
data/articles.json      全量文章索引（从 articles_manifest.csv 派生，只含原创）
content/zh/<slug>.md    本站原生文章（front-matter：slug/title/date/series/lang）
articles/…              生成的文章页与归档页（sitegen 产物，勿手改）
index.html  en/…        首页（zh 默认，en 在 /en/）
assets/                  样式与图片（插图 M4 起逐篇本地化进库）
```

## 日常操作

```bash
# 新文章（v2 构建层产出 content/zh/<slug>.md + 补 articles.json 后）：
python sitegen.py        # 幂等重建全部页面
git add -A && git commit -m "post: <slug>" && git push
```

- 发布即生效（GitHub Pages 自动构建，1–3 分钟）。
- 图片一律放 `assets/img/<slug>/`，正文引用 `/assets/img/<slug>/xxx.png`。
- 台账映射：本站行 = deliveries.csv 中 `target=github` 的记录。

## 现状（2026-12-23 建站）

- 首页/归档/英文首页上线；归档含 119 篇原创（2006–2026），
  未迁入本站的文章暂链 CSDN/知乎线上版，M4 批量迁文后逐篇翻转为本站页。
- 演示文章（本站原生渲染）：`/articles/debugger-concurrency-impl-5/`。
- 英文站待 v2 的 EN 通道（翻译流水线）产出后填充。
