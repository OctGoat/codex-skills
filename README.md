# weekly-literature-report

把论文 PDF 一键生成「周报文献汇报」PPTX 的 Codex 技能。
样式完全来自用户认可的周报范本（封面 Weekly Report + Yifan Wu + 下一个周六日期）。

## 功能

- 封面：Weekly Report / Yifan Wu / 下一个周六日期（北京时间，MM/DD/YYYY）
- Literature Report 分隔页（下方留白，不写文献信息）
- 每篇文献：论文首页页（中文主题标题 + PDF 标题区截图 + 底部引用行）+ 逐图讲解页
- 图 + Fig 标号 + 原文图注整块裁剪进同一张图片；编号按正文引用顺序自动核对修正
- 中文微软雅黑 / 西文 Arial，正文 18pt、1.5 倍行距
- 引用行格式：期刊缩写（斜体）, 年份（加粗）, 卷号（斜体）, 页码
- 无演讲备注；可为讲解要点添加红/蓝 1.5pt 椭圆/矩形标记

## 安装

把本仓库完整放到 Codex 技能目录：

- Windows：C:\Users\<用户名>\.codex\skills\weekly-literature-report\
- macOS / Linux：~/.codex/skills/weekly-literature-report/

重启 Codex 后，在会话中说「用 weekly-literature-report 把这篇论文做成文献汇报 PPT」并提供论文 PDF 即可。

## 手动执行

1. 提取论文素材：
   python scripts/extract_paper.py --pdf paper.pdf --out work/paper [--poppler-prefix <pdftoppm目录>]
   依赖：Python 3、pdfplumber、Pillow、poppler（pdftoppm）。
2. 依据 work/paper/papers.json 撰写中文标题与逐图描述（字段 schema 见 references/workflow.md，样式规则见 references/style.md）。
3. 生成 PPTX：
   node scripts/build_deck.mjs --template assets/base-template.pptx --manifest work/paper/papers.json --assets-dir work/paper --out deck.pptx [--date MM/DD/YYYY]
   依赖：Node.js、官方 presentations 插件（可用环境变量 PRESENTATIONS_SKILL_DIR 指向插件目录）。

## 目录结构

- SKILL.md — 技能主说明
- agents/openai.yaml — 展示信息
- scripts/extract_paper.py — PDF 图/图注/标题提取
- scripts/build_deck.mjs — PPTX 生成
- assets/base-template.pptx — 样式基座（用户认可的范本）
- references/style.md、references/workflow.md — 样式规范与工作流

## License

MIT
