#!/usr/bin/env node
/*
 * Build a weekly-literature-report PPTX from the base template + papers.json.
 *
 * Usage:
 *   node build_deck.mjs --template assets/base-template.pptx \
 *       --manifest papers.json --assets-dir <dir with figure images> \
 *       --out deck.pptx [--date MM/DD/YYYY]
 *
 * papers.json shape:
 * {
 *   "date": "08/15/2026",            // optional, defaults to next Saturday (Beijing)
 *   "papers": [{
 *     "title": "COC 微流控探针的模具化制备",          // overview slide title (Chinese)
 *     "citation": { "journal": "Int. J. Mass Spectrom.", "year": "2026", "pages": "117672" },
 *     "titleImage": "title.png",                     // relative to --assets-dir
 *     "figures": [{
 *       "number": 1,
 *       "image": "fig_1_caption.png",
 *       "slideTitle": "模具设计：普通型与 V 型探针",
 *       "description": ["(a–c) …", "…"],
 *       "markers": [ { "kind": "ellipse", "color": "#1E5AA8", "rect": [x0,y0,x1,y1] } ],
 *       "hidePageNumber": false
 *     }]
 *   }]
 * }
 */

import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

const PRESENTATIONS_SKILL_DIR =
  process.env.PRESENTATIONS_SKILL_DIR ||
  "C:/Users/13398/.codex/plugins/cache/openai-primary-runtime/presentations/26.805.11740/skills/presentations";
// The bundled artifact-tool utilities resolve the runtime cache via
// process.env.HOME; on Windows that variable is often unset when this script
// is launched from a non-home working directory. Fall back to USERPROFILE.
if (!process.env.HOME && process.env.USERPROFILE) {
  process.env.HOME = process.env.USERPROFILE;
}
const utilsUrl = pathToFileURL(path.join(PRESENTATIONS_SKILL_DIR, "container_tools/artifact_tool_utils.mjs"));
const { ensureArtifactToolWorkspace, importArtifactTool } = await import(utilsUrl.href);

const args = {};
for (let i = 2; i < process.argv.length; i += 1) {
  const key = process.argv[i];
  if (!key.startsWith("--")) continue;
  const value = process.argv[i + 1];
  if (!value || value.startsWith("--")) {
    args[key.slice(2)] = true;
  } else {
    args[key.slice(2).replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = value;
    i += 1;
  }
}

const TEMPLATE = path.resolve(args.template);
const MANIFEST = path.resolve(args.manifest);
const ASSETS = path.resolve(args.assetsDir);
const OUT = path.resolve(args.out);

const work = await fs.mkdtemp(path.join(os.tmpdir(), "wlr-build-"));
await ensureArtifactToolWorkspace(work);
const { FileBlob, PresentationFile } = await importArtifactTool(work);

const manifest = JSON.parse(await fs.readFile(MANIFEST, "utf8"));

/* ---------- figure slide templates (source slide -> roles) ---------- */
const FIG_TEMPLATES = [
  { source: 17, imageName: "图片 3", frame: { left: 135.47, top: 171.04, width: 528, height: 377.92 },
    desc: { name: "文本框 5", frame: { left: 719.27, top: 200, width: 498.18, height: 430 } } },
  { source: 18, imageName: "图片 3", frame: { left: 134.93, top: 144.12, width: 519.8, height: 466.18 },
    desc: { name: "文本框 5", frame: { left: 626.38, top: 180.76, width: 616.53, height: 392.89 } } },
  { source: 26, imageName: "图片 3", frame: { left: 134.93, top: 208.52, width: 456.94, height: 302.96 },
    desc: { name: "文本框 6", frame: { left: 626.18, top: 202.33, width: 538.91, height: 315.34 } } },
  { source: 21, imageName: "图片 3", frame: { left: 120.39, top: 206.57, width: 594.99, height: 306.86 },
    desc: { name: "文本框 5", frame: { left: 715.38, top: 141.99, width: 502.55, height: 470.44 } } },
  { source: 25, imageName: "图片 3", frame: { left: 92.02, top: 220.52, width: 457.94, height: 278.97 },
    desc: { name: "文本框 4", frame: { left: 559.42, top: 202.33, width: 638.01, height: 315.34 } } },
  { source: 16, imageName: "图片 3", frame: { left: 178.91, top: 177.86, width: 922.18, height: 364.28 },
    desc: null, wide: true },
  { source: 19, imageName: "图片 3", frame: { left: 134.93, top: 206.52, width: 440.94, height: 306.96 },
    desc: { name: "文本框 5", frame: { left: 672, top: 180, width: 500, height: 380 } } },
];

const COVER = 1;
const DIVIDER = 15;
const OVERVIEW = 10;

/* ---------- helpers ---------- */
const LATIN_RE = /[A-Za-z0-9µ%$±−—\-·.,/()×°]+/;
function mixedRuns(text) {
  const parts = text.split(/([A-Za-z0-9µ%$±−—\-·.,/()×°]+)/g).filter(Boolean);
  return parts.map((part) =>
    LATIN_RE.test(part) ? { run: part, textStyle: { typeface: "Arial" } } : part,
  );
}
async function readImageBlob(filePath) {
  const bytes = await fs.readFile(filePath);
  return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
}
function shapes(slide) {
  return slide.shapes.items;
}
function findShape(slide, name) {
  return shapes(slide).find((sh) => sh.name === name);
}
function setShapeText(shape, text) {
  shape.text = text;
  const existing = (() => { try { return { ...shape.text.style }; } catch { return {}; } })();
  return { shape, existing };
}
function applyStyle(shape, style) {
  const existing = (() => { try { return { ...shape.text.style }; } catch { return {}; } })();
  shape.text.style = { ...existing, ...style };
}
function setTitle(slide, text, { fontSize, color } = {}) {
  const t = slide.placeholders.getItem("title");
  t.text = mixedRuns(text);
  const style = { lineSpacing: 1.5 };
  if (fontSize !== undefined) style.fontSize = fontSize;
  if (color !== undefined) style.color = color;
  applyStyle(t, style);
}
function setSubtitle(slide, text, { fontSize, color } = {}) {
  const sub = slide.placeholders.getItem("subtitle");
  sub.text = text;
  applyStyle(sub, { lineSpacing: 1.5, alignment: "center", verticalAlignment: "middle", fontSize, color });
}
function setDescription(shape, paragraphs, frame) {
  shape.text = paragraphs;
  if (frame) {
    try { shape.frame = frame; } catch { shape.position = frame; }
  }
  applyStyle(shape, {
    fontSize: 24, lineSpacing: 1.5, color: "#262626", alignment: "left",
    wrap: "square", autoFit: "none", verticalAlignment: "top",
  });
}
async function replaceImage(slide, imageName, filePath, altText) {
  const image = slide.images.items.find((item) => item.name === imageName);
  if (!image) throw new Error(`slide ${slide.id}: no image named ${imageName}`);
  const frame = { ...image.frame };
  image.replace({ blob: await readImageBlob(filePath), contentType: "image/png", alt: altText, fit: "contain" });
  image.frame = frame;
}
function addTextbox(slide, name, zone, text, style) {
  const box = slide.shapes.add({
    geometry: "textbox", name, position: zone, fill: "none",
    line: { style: "solid", fill: "none", width: 0 },
  });
  box.text = text;
  box.text.style = style;
  return box;
}
function mapToSlide(origRect, cropSize, frame) {
  const [ow, oh] = cropSize;
  const [x0, y0, x1, y1] = origRect;
  const scale = Math.min(frame.width / ow, frame.height / oh);
  const dw = ow * scale, dh = oh * scale;
  const dx = frame.left + (frame.width - dw) / 2;
  const dy = frame.top + (frame.height - dh) / 2;
  return { left: dx + x0 * scale, top: dy + y0 * scale, width: (x1 - x0) * scale, height: (y1 - y0) * scale };
}
function addMarker(slide, kind, color, rect, cropSize, frame) {
  const pos = mapToSlide(rect, cropSize, frame);
  slide.shapes.add({ geometry: kind, position: pos, fill: "none", line: { style: "solid", fill: color, width: 2 } });
}
function deleteSlideNumber(slide) {
  const num = shapes(slide).find((sh) => sh.placeholder && sh.placeholder.type === "slideNumber");
  if (num) num.delete();
}

/* ---------- next Saturday (Beijing) in MM/DD/YYYY ---------- */
function nextSaturdayDate() {
  const now = new Date();
  const day = now.getDay(); // 0 Sun .. 6 Sat
  let add = (6 - day + 7) % 7;
  if (add === 0) add = 7;
  const d = new Date(now.getTime() + add * 86400000);
  const p = (n) => String(n).padStart(2, "0");
  return `${p(d.getMonth() + 1)}/${p(d.getDate())}/${d.getFullYear()}`;
}

/* ---------- build ---------- */
const presentation = await PresentationFile.importPptx(await FileBlob.load(TEMPLATE));
const originals = [...presentation.slides.items];
const sourceOf = (n) => originals[n - 1];

const outputOrder = [COVER, DIVIDER];
for (const paper of manifest.papers) {
  outputOrder.push(OVERVIEW);
  for (let i = 0; i < paper.figures.length; i += 1) {
    outputOrder.push(FIG_TEMPLATES[i % FIG_TEMPLATES.length].source);
  }
}

const starterSlides = outputOrder.map((src) => sourceOf(src).duplicate());
for (const slide of originals) slide.delete();
starterSlides.forEach((slide, i) => slide.moveTo(i));

/* theme fonts: Arial + 微软雅黑 */
{
  const themeProto = presentation.theme.toProto();
  for (const key of ["majorFont", "minorFont"]) {
    themeProto.fontScheme[key].latinTypeface = "Arial";
    themeProto.fontScheme[key].eastAsianTypeface = "微软雅黑";
    themeProto.fontScheme[key].complexScriptTypeface = "Arial";
  }
  presentation.theme.replaceFromProto(themeProto);
}

const slides = () => presentation.slides.items;
let idx = 0;
const date = manifest.date || nextSaturdayDate();

/* cover */
{
  const s = slides()[idx++];
  setTitle(s, "Weekly Report", { fontSize: 96, color: "#FFFFFF" });
  setSubtitle(s, `Yifan Wu\n${date}`, { fontSize: 48, color: "#FFFFFF" });
}

/* divider */
{
  const s = slides()[idx++];
  setTitle(s, "Literature Report");
  const body = shapes(s).find((sh) => sh.placeholder && sh.placeholder.type === "body");
  if (body) body.delete();
}

/* papers */
for (const paper of manifest.papers) {
  /* overview */
  {
    const s = slides()[idx++];
    setTitle(s, paper.title);
    if (paper.titleImage) {
      const desc = shapes(s).find((sh) => sh.name === "文本框 3");
      if (desc) desc.delete();
      s.images.add({
        blob: await readImageBlob(path.join(ASSETS, paper.titleImage)),
        contentType: "image/png", alt: paper.title, fit: "contain",
        position: { left: 178.91, top: 177.86, width: 922.18, height: 364.28 },
      });
    }
    const cit = paper.citation || {};
    const journal = cit.journal || "";
    const year = cit.year || "";
    const rest = [cit.volume, cit.pages].filter(Boolean).join(", ");
    const box = addTextbox(s, "citation-line", { left: 320, top: 585, width: 640, height: 40 }, "", {});
    box.text.set([[
      { run: journal, textStyle: { italic: true } },
      { run: year ? ", " : "" },
      { run: String(year), textStyle: { bold: true } },
      { run: rest ? `, ${rest}` : "" },
    ]]);
    box.text.style = { fontSize: 24, lineSpacing: 1.5, color: "#595959", alignment: "center", typeface: "Arial" };
  }
  /* figures */
  for (let i = 0; i < paper.figures.length; i += 1) {
    const fig = paper.figures[i];
    const tpl = FIG_TEMPLATES[i % FIG_TEMPLATES.length];
    const s = slides()[idx++];
    setTitle(s, fig.slideTitle);
    if (fig.hidePageNumber) deleteSlideNumber(s);
    await replaceImage(s, tpl.imageName, path.join(ASSETS, fig.image), `Fig. ${fig.number} ${fig.slideTitle}`);
    if (tpl.desc && fig.description) {
      const descShape = findShape(s, tpl.desc.name);
      if (descShape) setDescription(descShape, fig.description, tpl.desc.frame);
    }
    if (tpl.wide && fig.description) {
      addTextbox(
        s, "fig-desc", { left: 120, top: 552, width: 1040, height: 100 },
        fig.description.join("\n"),
        { fontSize: 24, lineSpacing: 1.5, color: "#262626", alignment: "left", wrap: "square", autoFit: "none", verticalAlignment: "top" },
      );
    }
    if (fig.markers) {
      const size = fig.size || [1200, 1200];
      for (const mk of fig.markers) {
        addMarker(s, mk.kind, mk.color, mk.rect, size, tpl.frame);
      }
    }
  }
}

/* sequential slide numbers; no speaker notes anywhere */
slides().forEach((slide, i) => {
  const hasNum = shapes(slide).some((sh) => sh.placeholder && sh.placeholder.type === "slideNumber");
  if (hasNum) {
    const num = slide.placeholders.getItem("slideNumber");
    if (num) num.text = String(i + 1);
  }
  slide.speakerNotes.clear();
});

await fs.mkdir(path.dirname(OUT), { recursive: true });
const pptx = await PresentationFile.exportPptx(presentation);
await pptx.save(OUT);
console.log("saved", OUT, (await fs.stat(OUT)).size);
