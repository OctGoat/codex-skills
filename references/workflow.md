# 工作流与脚本说明

## 目录

1. 环境与依赖
2. `extract_paper.py`：PDF → 素材
3. manifest（papers.json）字段
4. `build_deck.mjs`：素材 → PPTX
5. QA 清单
6. 故障排查

## 1. 环境与依赖

- Python：`pdfplumber`、`Pillow`。
- Poppler `pdftoppm`（可选但推荐，用于 300 DPI 渲染裁剪）。通过 `--poppler-prefix <目录>` 或环境变量 `POPPLER_PDFTOPPM` 指定；缺失时回退为直接提取嵌入图（图注不会裁进图里，需用文本框补图注）。
- Node + presentations 插件的 artifact-tool。`build_deck.mjs` 默认读取
  `PRESENTATIONS_SKILL_DIR`（缺省为 OpenAI 桌面端 bundled presentations 技能路径）；在其它环境用
  `PRESENTATIONS_SKILL_DIR=/path/to/presentations/skill` 指定。

## 2. extract_paper.py

```bash
python scripts/extract_paper.py --pdf paper.pdf --out work/paper [--poppler-prefix <dir>]
```

产出：
- `work/paper/paper.json`：标题、期刊、年份、正文引用图号集合、每张图的页号/编号/原图注/修正标记/图片文件名/尺寸。
- `work/paper/title.png`：标题区截图。
- `work/paper/fig_<N>_caption.png`：以“分块拼接”方式组装的干净图——把页面上的每个图块与完整图注分别切出，再按行拼成一张图（排除两栏排版中的正文/表格等杂散文本）；若 `needsFix=true`，图注开头的编号已重绘为修正号。

说明：
- 图页判定：正文页中面积足够大的嵌入图 + 以 `Fig. N.` 开头的图注行。
- 图注定位：基于字符流查找，自动区分整行宽图注与单栏图注，完整截取多行图注。
- 编号修正：按图注出现顺序重新编号（1..N），并记录 `label`（原标号）与 `needsFix`；与正文引用集合做合理性校验。
- 若自动结果与论文实际不符（如图片误判、编号规则特殊），人工调整 paper.json 的 `number/label/needsFix` 即可。

## 3. manifest（papers.json）

```json
{
  "date": "08/15/2026",
  "papers": [
    {
      "title": "COC 微流控探针的模具化制备",
      "citation": { "journal": "Int. J. Mass Spectrom.", "year": "2026", "volume": null, "pages": "117672" },
      "titleImage": "title.png",
      "figures": [
        {
          "number": 1,
          "image": "fig_1_caption.png",
          "slideTitle": "模具设计：普通型与 V 型探针",
          "description": ["(a–c) …", "…"],
          "markers": [ { "kind": "ellipse", "color": "#1E5AA8", "rect": [x0, y0, x1, y1] } ],
          "hidePageNumber": false
        }
      ]
    }
  ]
}
```

字段：
- `date`：可选，MM/DD/YYYY；缺省自动取北京时间下一个周六。
- `papers[].title`：论文首页页的中文标题。
- `papers[].citation`：`journal`（缩写）、`year`、`volume`、`pages`；缺卷页时用 `pages` 放文章号。
- `papers[].titleImage`：相对 `--assets-dir` 的标题截图。
- `papers[].figures[]`：
  - `number`、`image`：图号与图注裁剪图。
  - `slideTitle`：该页中文标题。
  - `description`：2–4 条中文描述（数组，每条一段）。
  - `markers`：可选；`rect` 为图片像素坐标 [x0,y0,x1,y1]，`kind` 为 `ellipse`/`rect`。
  - `hidePageNumber`：可选，true 时删除该页页码。

## 4. build_deck.mjs

```bash
node scripts/build_deck.mjs \
  --template assets/base-template.pptx \
  --manifest work/paper/papers.json \
  --assets-dir work/paper \
  --out deck.pptx \
  [--date MM/DD/YYYY]
```

行为：
- 从 `assets/base-template.pptx` 按模板跟随方式复制：封面(源1)、分隔页(源15)、论文首页(源10)、图页(源 17/18/26/21/25/16/19 循环)。
- 主题字体设为西文 Arial、中文微软雅黑；正文 18pt/1.5；图页描述写入继承文本框；宽图模板的图下描述用新增文本框。
- 引用行按“期刊斜体 + 年份加粗 + 其余”写入。
- 全部页码按输出顺序重写；`hidePageNumber` 的页删除页码；不写任何备注。

## 5. QA 清单（交付前逐项检查）

- 逐页渲染：无内容越出画布、无元素重叠、标题不折行、描述不超框。
- 字体：中文微软雅黑、西文 Arial；正文 sz=1800、行距 spcPct=150000。
- 占位符：无空占位符、无“单击此处…”提示文本。
- 备注：无。
- 页码：顺序 1..N；结果页按用户要求隐藏。
- 图注：每页图内编号与标题/描述一致，且与论文正文引用顺序一致。
- 引用行：斜体/加粗正确，18pt Arial，居中，不越界。

## 6. 故障排查

- `extract_paper.py` 未裁到图注：检查 PDF 是否两栏、图注是否跨页；手动调整 `--poppler-prefix` 或改用嵌入图回退。
- `build_deck.mjs` 找不到图片/文本框：确认 manifest 中 `image/titleImage` 相对 `--assets-dir` 存在；确认模板源图名（`图片 3` 等）未被修改。
- 编号自动修正不符合论文实际：直接改 paper.json 的 `number/needsFix`，并重跑 extract 中仅渲染环节（或手动裁剪）。
- artifact-tool 未找到：设置 `PRESENTATIONS_SKILL_DIR` 指向 presentations 技能目录。
