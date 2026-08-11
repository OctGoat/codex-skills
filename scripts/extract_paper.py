#!/usr/bin/env python3
"""Extract literature-report assets from a paper PDF.

Produces, in --out:
  paper.json          manifest consumed by build_deck.mjs
  title.png           title-block screenshot (journal/title/authors/DOI)
  fig_<N>_caption.png figure + original caption crop (label fixed when the
                      preprint numbering is inconsistent with in-text refs)

Usage:
  python extract_paper.py --pdf paper.pdf --out <dir> [--poppler-prefix <dir>]
"""

import argparse
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys

# Windows consoles often default to GBK/CP936; the final manifest dump contains
# Unicode characters (e.g. U+2011) that GBK cannot encode. Force UTF-8 stdout
# so the script does not crash after successfully writing paper.json.
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

try:
    import pdfplumber
except ImportError:
    sys.exit("pdfplumber is required")
try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    sys.exit("Pillow is required")


CAPTION_RE = re.compile(r"^\s*Fig(?:ure)?\.?\s*(\d+)\.")
CAPTION_ANY_RE = re.compile(r"Fig(?:ure)?\.?\s*(\d+)\s*\.")
IN_TEXT_RE = re.compile(r"Fig(?:ure)?\.?\s*(\d+)([a-z])?")
NOISE_TITLE = re.compile(r"^(manuscript|journal preprint|this article|doi|received|revised|accepted|to appear|please cite)", re.I)
HEADER_NOISE = re.compile(r"journal|pubs\.acs\.org|cite this|metrics", re.I)
JOURNAL_MAP = {
    "journal of the american chemical society": "J. Am. Chem. Soc.",
    "j am chem soc": "J. Am. Chem. Soc.",
    "angewandte chemie international edition": "Angew. Chem. Int. Ed.",
    "angewandte chemie international edition in english": "Angew. Chem. Int. Ed.",
    "nature communications": "Nat. Commun.",
    "analytical chemistry": "Anal. Chem.",
    "the journal of physical chemistry c": "J. Phys. Chem. C",
    "j phys chem c": "J. Phys. Chem. C",
    "international journal of mass spectrometry": "Int. J. Mass Spectrom.",
    "int j mass spectrom": "Int. J. Mass Spectrom.",
    "physical chemistry chemical physics": "Phys. Chem. Chem. Phys.",
    "phys chem chem phys": "Phys. Chem. Chem. Phys.",
    "nanoscale": "Nanoscale",
    "nano letters": "Nano Lett.",
    "journal of the american society for mass spectrometry": "J. Am. Soc. Mass Spectrom.",
    "j am soc mass spectrom": "J. Am. Soc. Mass Spectrom.",
}


def find_poppler(prefix):
    cands = []
    if prefix:
        cands += [
            os.path.join(prefix, "pdftoppm"),
            os.path.join(prefix, "pdftoppm.exe"),
            os.path.join(prefix, "pdftoppm.cmd"),
        ]
    cands += [
        os.environ.get("POPPLER_PDFTOPPM", ""),
        shutil.which("pdftoppm"),
        shutil.which("pdftoppm.exe"),
        shutil.which("pdftoppm.cmd"),
    ]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def render_page(pdf_path, page_index, out_png, dpi, poppler):
    if not poppler:
        return None
    prefix = out_png[:-4]
    cmd = [poppler, "-f", str(page_index + 1), "-l", str(page_index + 1), "-r", str(dpi), "-png", pdf_path, prefix]
    # On Windows, .cmd/.bat shims (e.g. the bundled Codex runtime overrides)
    # must be launched through the shell rather than as a bare executable.
    use_shell = poppler.lower().endswith((".cmd", ".bat"))
    subprocess.run(cmd, check=False, capture_output=True, shell=use_shell)
    for cand in sorted(glob.glob(prefix + "*.png")):
        if cand != out_png:
            os.replace(cand, out_png)
        if os.path.exists(out_png):
            return Image.open(out_png).convert("RGB")
    print(
        f"warning: pdftoppm produced no output for page {page_index + 1} ({poppler}); "
        "figure captions will not be cropped",
        file=sys.stderr,
    )
    return None


def embed_image_bytes(fig_img):
    stream = fig_img.get("stream")
    if stream is None:
        return None
    try:
        return stream.get_data()
    except Exception:
        return None


def extract_title(page):
    """Best-effort title from the article/cover first page."""
    lines = page.extract_text_lines()
    candidates = []
    for ln in lines:
        t = ln["text"].strip()
        if not t or t.isdigit() or len(t) < 6:
            continue
        if NOISE_TITLE.search(t):
            continue
        if re.match(r"^(downloaded|from|via)\b", t, re.I):
            continue
        if "pubs.acs.org" in t or "cite this" in t.lower() or "metrics" in t.lower():
            continue
        candidates.append((ln["top"], t))
    if not candidates:
        return ""
    candidates.sort(key=lambda x: x[0])
    # title = first candidate plus following long lines close below it
    parts = [candidates[0][1]]
    y0 = candidates[0][0]
    for top, t in candidates[1:]:
        if (
            top - y0 < 30
            and 6 <= len(t) <= 70
            and not HEADER_NOISE.search(t)
            and "," not in t
            and not any(x in t for x in ("†", "∇", "*"))
        ):
            parts.append(t)
            y0 = top
        else:
            break
    return " ".join(parts)


def extract_citation(page1_text):
    """Parse journal/year/volume/pages from a 'CiteThis:' line or journal header."""
    m = re.search(r"Cite\s*This\s*:\s*([A-Za-z].*?)(?:\s+ReadOnline|\s*$)", page1_text, re.I)
    if m:
        raw = re.sub(r"\s+", " ", m.group(1)).strip()
        m2 = re.search(r"([A-Za-z][A-Za-z.\- ]*?)(\d{4}),?\s*(\d+)?,?\s*([\d−–-]+)?", raw)
        if m2:
            journal = m2.group(1).strip(" .,")
            year = m2.group(2)
            vol = m2.group(3)
            pages = m2.group(4)
            if len(journal) >= 4 and year.startswith("20"):
                return {"journal": journal, "year": year, "volume": vol, "pages": pages}
        return {"journal": raw, "year": None, "volume": None, "pages": None}
    return {}


def find_caption(page, y_min):
    """Char-based caption finder, grouped into lines; robust to two-column merges."""
    all_chars = [c for c in page.chars if c["top"] >= y_min - 4 and c["x0"] < page.width - 30 and c["text"].strip()]
    all_chars.sort(key=lambda c: (round(c["top"]), c["x0"]))
    text = "".join(c["text"] for c in all_chars)
    m = CAPTION_ANY_RE.search(text)
    if not m:
        return None
    start = m.start()
    label_num = int(m.group(1))
    fx = all_chars[start]["x0"]
    # pick the column that contains the caption label
    half = page.width * 0.5
    label_line = [c for c in all_chars if abs(c["top"] - all_chars[start]["top"]) <= 3]
    label_line_sorted = sorted(label_line, key=lambda c: c["x0"])
    label_line_x1 = max((c["x1"] for c in label_line), default=0)
    max_gap = 0
    prev = None
    for c in label_line_sorted:
        if prev is not None:
            max_gap = max(max_gap, c["x0"] - prev["x1"])
        prev = c
    if fx >= half:
        chars = [c for c in all_chars if c["x0"] >= half]
    elif max_gap > 12:
        chars = [c for c in all_chars if c["x0"] < half] if fx < half else [c for c in all_chars if c["x0"] >= half]
    elif label_line_x1 > half + 60:
        chars = all_chars
    else:
        chars = [c for c in all_chars if c["x0"] < half]
    text = "".join(c["text"] for c in chars)
    m = CAPTION_ANY_RE.search(text)
    if not m:
        return None
    start = m.start()
    label_num = int(m.group(1))
    fx = chars[start]["x0"]
    top = chars[start]["top"]
    # group chars into lines (bucket by rounded top)
    lines = []
    cur = []
    last_line = None
    for c in chars[start:]:
        if last_line is None or abs(c["top"] - last_line) <= 5:
            cur.append(c)
        else:
            lines.append(cur)
            cur = [c]
        last_line = c["top"]
    if cur:
        lines.append(cur)
    # take caption lines while gaps stay small and lines look like caption text
    cap_lines = []
    prev_top = None
    for ln in lines:
        if prev_top is None:
            cap_lines.append(ln)
            prev_top = ln[0]["top"]
            continue
        gap = ln[0]["top"] - prev_top
        if gap > 22 or len(cap_lines) >= 8:
            break
        t = "".join(c["text"] for c in ln).strip()
        if re.match(r"^\s*(Table\s*\d|■|Figure\s*\d)", t, re.I):
            break
        cap_lines.append(ln)
        prev_top = ln[0]["top"]
    flat = [c for ln in cap_lines for c in ln]
    caption = "".join(c["text"] for c in flat)
    cap_x0 = min(c["x0"] for c in flat)
    cap_x1 = max(c["x1"] for c in flat)
    cap_top = min(c["top"] for c in flat)
    cap_bottom = max(c.get("bottom", c["top"] + 12) for c in flat)
    return {
        "caption": caption,
        "label": label_num,
        "top": cap_top,
        "bottom": cap_bottom,
        "x0": cap_x0,
        "x1": cap_x1,
    }


def assemble_figure(page_img, scale, image_boxes, caption_box, fix_label=None, bold_font=None):
    """Build one clean figure image from image pieces + caption (row-packed, no stray text)."""
    items = [{"kind": "image", "box": b} for b in image_boxes]
    if caption_box:
        items.append({"kind": "caption", "box": caption_box})
    rows = []
    for it in sorted(items, key=lambda p: p["box"][1]):
        x0, y0, x1, y1 = it["box"]
        placed = False
        for row in rows:
            if y0 <= row["y1"] + 14 and row["y0"] <= y1 + 14:
                row["items"].append(it)
                row["y0"] = min(row["y0"], y0)
                row["y1"] = max(row["y1"], y1)
                placed = True
                break
        if not placed:
            rows.append({"items": [it], "y0": y0, "y1": y1})
    canvas_w = int(max(x1 - x0 for row in rows for it in row["items"] for x0, _, x1, _ in [it["box"]]) * scale) + 16
    total_h = int(sum(max(y1 - y0 for it in row["items"] for _, y0, _, y1 in [it["box"]]) * scale for row in rows) + 12 * len(rows) + 8)
    canvas = Image.new("RGB", (max(40, canvas_w), max(40, total_h)), "white")
    y = 6
    for row in rows:
        x = 6
        row_h = max(it["box"][3] - it["box"][1] for it in row["items"])
        for it in row["items"]:
            bx0, by0, bx1, by1 = it["box"]
            piece = page_img.crop((int(bx0 * scale), int(by0 * scale), int(bx1 * scale), int(by1 * scale)))
            if it["kind"] == "caption" and fix_label and bold_font:
                d = ImageDraw.Draw(piece)
                label_y = (fix_label["top"] - by0) * scale
                label_x = (fix_label["x0"] - bx0) * scale
                d.rectangle([label_x - 10, label_y - 10, label_x + 190, label_y + 70], fill="white")
                d.text((label_x, label_y), f"Fig. {fix_label['number']}.", font=bold_font, fill="black")
            canvas.paste(piece, (x, y))
            x += piece.width + 6
        y += int(row_h * scale) + 12
    return canvas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--poppler-prefix")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    poppler = find_poppler(args.poppler_prefix)
    if not poppler:
        print(
            "warning: pdftoppm not found (pass --poppler-prefix or set POPPLER_PDFTOPPM); "
            "figures will fall back to embedded images without cropped captions",
            file=sys.stderr,
        )
    scale = 300 / 72.0

    with pdfplumber.open(args.pdf) as pdf:
        meta = pdf.metadata or {}
        year = None
        for key in ("CreationDate", "ModDate"):
            m = re.search(r"(20\d\d)", meta.get(key) or "")
            if m:
                year = int(m.group(1))
                break
        title = (meta.get("Title") or "").strip()
        if not title or re.match(r"^manuscript|^\w+\s+1\.\.", title, re.I):
            title = extract_title(pdf.pages[0])
        journal = ""
        citation = {}
        page1_text = (pdf.pages[0].extract_text() or "")
        citation = extract_citation(page1_text)
        if citation.get("journal") and len(citation["journal"]) >= 4 and (citation.get("year") or "").startswith("20"):
            journal = citation["journal"]
        else:
            head_text = "\n".join((pdf.pages[i].extract_text() or "") for i in range(min(4, len(pdf.pages))))
            m = re.search(r"(Journal of the American Chemical Society|Angewandte Chemie[^\n]*|Nature Communications|Analytical Chemistry|International Journal of Mass Spectrometry|Physical Chemistry Chemical Physics|Nanoscale|Nano Letters|Journal of the American Society for Mass Spectrometry)", head_text, re.I)
            if m:
                journal = m.group(1).strip()
                citation = {"journal": journal, "year": str(year) if year else None, "volume": None, "pages": None}
        journal_key = re.sub(r"\.", " ", journal).lower().strip()
        journal_abbr = JOURNAL_MAP.get(journal_key, journal)
        citation["journal"] = journal_abbr

        # ---- title block screenshot ----
        title_img_path = None
        page_img = render_page(args.pdf, 0, os.path.join(args.out, "_page.png"), 300, poppler)
        if page_img is not None:
            lines = pdf.pages[0].extract_text_lines()
            title_top = None
            for ln in lines:
                t = ln["text"].strip()
                if t and not NOISE_TITLE.search(t) and not t.isdigit() and "pubs.acs.org" not in t and len(t) > 18:
                    title_top = ln["top"] - 8
                    break
            if title_top is not None:
                bottom = None
                for ln in lines:
                    if re.match(r"^\s*ABSTRACT", ln["text"], re.I):
                        bottom = ln["top"] - 6
                        break
                if bottom is None:
                    bottom = min(pdf.pages[0].height, title_top + 230)
                if bottom - title_top > 40:
                    x0, x1 = 45, pdf.pages[0].width - 45
                    y0, y1 = max(0, title_top), min(pdf.pages[0].height, bottom)
                    crop = page_img.crop((int(x0 * scale), int(y0 * scale), int(x1 * scale), int(y1 * scale)))
                    title_img_path = os.path.join(args.out, "title.png")
                    crop.save(title_img_path)

        # ---- detect figures on every page except the cover (page 1) ----
        figures = []
        for idx, page in enumerate(pdf.pages):
            if idx == 0:
                continue
            imgs = [im for im in page.images if (im["x1"] - im["x0"]) > 120 and (im["bottom"] - im["top"]) > 80]
            if not imgs:
                continue
            ymin = min(im["top"] for im in imgs)
            found = find_caption(page, ymin)
            if found is None:
                continue
            figures.append({
                "page": idx + 1,
                "caption": found["caption"],
                "label": found["label"],
                "fig_imgs": imgs,
                "caption_box": (
                    max(40, found["x0"] - 4),
                    max(40, found["top"] - 2),
                    min(page.width - 30, found["x1"] + 4),
                    min(page.height - 15, found["bottom"] + 2),
                ),
            })

        # ---- authoritative numbering: sequential; sanity-checked by in-text refs ----
        all_text = "\n".join((p.extract_text() or "") for p in pdf.pages)
        in_text_numbers = sorted({int(m.group(1)) for m in IN_TEXT_RE.finditer(all_text) if int(m.group(1)) <= 30})
        for i, f in enumerate(figures):
            f["number"] = i + 1
            f["needsFix"] = f["label"] != f["number"]

        bold_font = None
        if os.path.exists("C:/Windows/Fonts/timesbd.ttf"):
            bold_font = ImageFont.truetype("C:/Windows/Fonts/timesbd.ttf", 50)
        for f in figures:
            page = pdf.pages[f["page"] - 1]
            page_img = render_page(args.pdf, f["page"] - 1, os.path.join(args.out, "_page.png"), 300, poppler)
            image_boxes = [(im["x0"], im["top"], im["x1"], im["bottom"]) for im in f["fig_imgs"]]
            if page_img is None:
                # fallback: stack embedded images (no caption in image)
                data = embed_image_bytes(f["fig_imgs"][0])
                if data:
                    try:
                        crop = Image.open(io.BytesIO(data)).convert("RGB")
                    except Exception:
                        crop = None
                if crop is None:
                    f["image"] = None
                    continue
                out_name = os.path.join(args.out, f"fig_{f['number']}_caption.png")
                crop.save(out_name)
                f["image"] = os.path.basename(out_name)
                f["size"] = crop.size
                continue
            fix_label = None
            if f["needsFix"]:
                fix_label = {"number": f["number"], "top": f["caption_box"][1] + 2, "x0": f["caption_box"][0] + 4}
            crop = assemble_figure(
                page_img,
                scale,
                image_boxes,
                f["caption_box"],
                fix_label=fix_label,
                bold_font=bold_font,
            )
            out_name = os.path.join(args.out, f"fig_{f['number']}_caption.png")
            crop.save(out_name)
            f["image"] = os.path.basename(out_name)
            f["size"] = crop.size

        manifest = {
            "title": title,
            "journal": journal_abbr,
            "year": year,
            "citation": citation,
            "inTextFigureNumbers": in_text_numbers,
            "titleImage": os.path.basename(title_img_path) if title_img_path else None,
            "figures": [
                {
                    "number": f["number"],
                    "label": f["label"],
                    "needsFix": f["needsFix"],
                    "page": f["page"],
                    "caption": f["caption"],
                    "image": f["image"],
                    "size": f.get("size"),
                }
                for f in figures
            ],
        }
        with open(os.path.join(args.out, "paper.json"), "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, ensure_ascii=False, indent=2)
        print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
