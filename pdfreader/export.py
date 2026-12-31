"""匯出 Markdown:把 PDF 的文字轉成 .md 檔(標題、段落、清單、粗斜體、表格)。

PDF 本身沒有「標題」「段落」這些結構,這裡是依字號、目錄、行距與行寬去推測,
複雜版面(多欄、浮動圖文框)轉出來通常需要再手動整理。圖片不會匯出。
"""
import collections
import os
import re
import unicodedata

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import pymupdf as fitz

from .busy import busy, guarded

# 新版 PyMuPDF 找表格時會印一行推薦訊息;打包版沒有主控台,關掉比較保險
if hasattr(fitz, "no_recommend_layout"):
    fitz.no_recommend_layout()

BULLETS = "•●○▪■◆‣⁃∙·–"
_BULLET_RE = re.compile(rf"^(?:[{re.escape(BULLETS)}]\s*|[-*]\s+)(?=\S)")
_NUMBER_RE = re.compile(r"^(\d{1,3})(?:[.)]\s+|、\s*)(?=\S)")
_PAGE_NUMBER_RE = re.compile(r"^(?:第\s*#\s*頁(?:\s*[,/]?\s*共\s*#\s*頁)?|(?:page\s*)?#(?:\s*(?:/|of)\s*#)?|-\s*#\s*-)$", re.I)


# ---------------------------------------------------------------------------
# 文字小工具
# ---------------------------------------------------------------------------
def escape(text):
    """跳脫行內會被 Markdown 當成語法的符號。"""
    return re.sub(r"([\\`*_\[\]<|])", r"\\\1", text)


def escape_start(text):
    """段落開頭的 # > + - = 會被當成標題、引言或清單,要跳脫。"""
    return "\\" + text if text[:1] in "#>+-=" else text


def is_wide(c):
    """是否為中日韓等全形字(接行時兩邊是全形字就不加空白)。"""
    return unicodedata.east_asian_width(c) in "WF"


def join_text(a, b):
    """把被換行切開的兩段接回去:中文直接相接,英文補空白,行尾的連字號接回單字。"""
    if not a:
        return b
    if re.search(r"[A-Za-z]-$", a) and b[:1].islower():
        return a[:-1] + b
    plain_a, plain_b = a.rstrip("*"), b.lstrip("*")
    if (plain_a and is_wide(plain_a[-1])) or (plain_b and is_wide(plain_b[0])):
        return a + b
    return a + " " + b


def squash(text):
    """比對目錄標題用:去掉所有空白。"""
    return re.sub(r"\s+", "", text)


def style_of(info):
    """由字型旗標與名稱判斷 (粗體, 斜體)。"""
    name = info.get("font", "").lower()
    return (bool(info["flags"] & 16) or "bold" in name,
            bool(info["flags"] & 2) or "italic" in name or "oblique" in name)


def styled_text(chars, styled=True):
    """把一行的字元組成 Markdown 文字;styled=True 時把粗體、斜體的部分標起來。"""
    runs = []   # [[樣式, 文字], ...]
    for ch in chars:
        st = style_of(ch["info"]) if styled else (False, False)
        if ch["c"].isspace() and runs:   # 空白跟著前一段,避免把標記切得很碎
            runs[-1][1] += " "
        elif runs and runs[-1][0] == st:
            runs[-1][1] += ch["c"]
        else:
            runs.append([st, ch["c"]])
    out = []
    for (bold, italic), text in runs:
        core = text.strip()
        if not core:
            out.append(text)
            continue
        mark = ("**" if bold else "") + ("*" if italic else "")
        lead = text[:len(text) - len(text.lstrip())]
        tail = text[len(text.rstrip()):]
        out.append(lead + mark + escape(core) + mark[::-1] + tail)   # 標記要貼著文字,空白放外面
    return "".join(out).strip()


def table_markdown(rows):
    """把表格(二維清單)轉成 Markdown 表格;第一列當表頭。"""
    def cell(v):
        text = ""
        for part in (v or "").split("\n"):
            text = join_text(text, part.strip())
        return escape(text)

    width = max(len(r) for r in rows)
    rows = [list(r) + [None] * (width - len(r)) for r in rows]
    keep = [c for c in range(width) if any((r[c] or "").strip() for r in rows)]   # 整欄空白的是誤判出來的欄
    rows = [[r[c] for c in keep] for r in rows]
    lines = []
    for n, row in enumerate(rows):
        cells = [cell(v) for v in row]
        lines.append("| " + " | ".join(cells) + " |")
        if n == 0:
            lines.append("|" + " --- |" * len(keep))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 版面分析
# ---------------------------------------------------------------------------
def table_rows(page, table):
    """依每個字的中心點落在哪一格,組出表格內容。

    不用 table.extract():它會把小數點這類矮小的符號排到別行(「1.2 公里」變成「12公里.」)。
    """
    lines = [[(c["c"], (c["bbox"][0] + c["bbox"][2]) / 2, (c["bbox"][1] + c["bbox"][3]) / 2)
              for sp in line["spans"] for c in sp["chars"]]
             for blk in page.get_text("rawdict", sort=True)["blocks"] if blk.get("type") == 0
             for line in blk["lines"]]

    def cell_text(box):
        if box is None:   # 合併儲存格
            return ""
        x0, y0, x1, y1 = box
        parts = ("".join(c for c, x, y in ln if x0 <= x < x1 and y0 <= y < y1).strip() for ln in lines)
        return "\n".join(s.replace("\xa0", " ") for s in parts if s)

    return [[cell_text(box) for box in row.cells] for row in table.rows]


def find_page_tables(page):
    """找出頁面上的表格,回傳 [(外框, markdown), ...]。沒有任何線條的頁面直接略過(找表格很慢)。"""
    try:
        if not page.get_cdrawings():
            return []
        found = []
        for t in page.find_tables().tables:
            rows = table_rows(page, t)
            if len(rows) >= 2 and sum(any(col) for col in zip(*rows)) >= 2:   # 至少兩列、兩欄有內容
                found.append((tuple(t.bbox), table_markdown(rows)))
        return found
    except Exception:   # 找表格失敗就當一般文字處理,不讓整份匯出中斷
        return []


def page_lines(chars, lines, lboxes, height, is_ocr):
    """把 page_chars 的結果整理成匯出用的行資料。"""
    out = []
    for lid, idxs in lines.items():
        cs = [dict(chars[k], c=" ") if chars[k]["c"] == "\xa0" else chars[k] for k in idxs]   # 不換行空白當一般空白
        plain = "".join(c["c"] for c in cs).strip()
        if not plain:
            continue
        box = lboxes[lid]
        out.append({"chars": cs, "plain": plain, "box": box, "ocr": is_ocr,
                    "size": max(c["info"]["size"] for c in cs if not c["c"].isspace()),
                    "margin": box[3] < height * 0.09 or box[1] > height * 0.91})   # 在頁首或頁尾區
    return out


def margin_key(line):
    """頁首頁尾比對用:數字換成 #。"""
    return re.sub(r"\d+", "#", line["plain"])


def drop_headers_footers(pages):
    """刪掉頁首頁尾:頁邊區裡的頁碼,或在一半以上頁面重複出現的文字(至少 3 頁才判斷重複)。"""
    seen = collections.Counter()
    for p in pages:
        seen.update({margin_key(ln) for ln in p["lines"] if ln["margin"]})
    need = max(3, (len(pages) + 1) // 2)
    for p in pages:
        p["lines"] = [ln for ln in p["lines"]
                      if not (ln["margin"] and (seen[margin_key(ln)] >= need
                                                or _PAGE_NUMBER_RE.match(margin_key(ln))))]


def heading_levels(pages):
    """回傳 (內文字號, {標題字號: 層級})。內文字號 = 全文字數最多的字號。"""
    count = collections.Counter()
    for p in pages:
        for ln in p["lines"]:
            if not ln["ocr"]:   # OCR 文字的字號是估出來的,忽大忽小,不能拿來判斷
                count[round(ln["size"])] += len(ln["plain"])
    if not count:
        return 0, {}
    body = count.most_common(1)[0][0]
    bigger = sorted((s for s in count if s >= body * 1.15), reverse=True)
    return body, {s: min(n, 3) for n, s in enumerate(bigger, 1)}


def build_markdown(pages, toc):
    """把各頁資料組成 Markdown 字串。

    pages -- [{"lines": [...], "tables": [(外框, md)], "empty": 是否沒有任何文字}, ...]
    toc   -- doc.get_toc() 的結果 [[層級, 標題, 頁碼(從 1 起)], ...]
    """
    drop_headers_footers(pages)
    body, levels = heading_levels(pages)
    titles = {}
    for level, title, pno, *_ in toc:
        titles[(pno - 1, squash(title))] = min(level, 6)

    blocks = []    # [{"kind": "h"/"p"/"li"/"raw", "text": ..., "level": ...}]
    prev = None    # 上一行(判斷要不要接在同一段)
    for i, page in enumerate(pages):
        if page["empty"]:
            blocks.append({"kind": "raw", "text": f"<!-- 第 {i + 1} 頁沒有文字(空白頁或掃描圖片,掃描頁請先用 OCR 辨識) -->"})
            prev = None
            continue
        tables = sorted(page["tables"], key=lambda t: t[0][1])
        right = max((ln["box"][2] for ln in page["lines"] if not ln["margin"]), default=0)
        for ln in page["lines"]:
            x0, y0, x1, y1 = ln["box"]
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b, _ in page["tables"]):
                continue   # 表格裡的字由表格輸出,不重複
            while tables and tables[0][0][1] < y0:
                blocks.append({"kind": "raw", "text": tables.pop(0)[1]})
                prev = None

            plain = ln["plain"]
            level = titles.get((i, squash(plain)))
            if level is None and not ln["ocr"] and len(plain) <= 80:
                level = levels.get(round(ln["size"]))
            if level:
                last = blocks[-1] if blocks else None
                if (last and prev and prev.get("level") == level and last["kind"] == "h"
                        and prev["page"] == i and y0 - prev["box"][3] < ln["size"] * 0.6):
                    last["text"] = join_text(last["text"], escape(plain))   # 標題折成兩行
                else:
                    blocks.append({"kind": "h", "level": level, "text": escape(plain)})
                prev = dict(ln, level=level, page=i)
                continue

            text = styled_text(ln["chars"])
            bullet = _BULLET_RE.match(plain)
            number = _NUMBER_RE.match(plain)
            if bullet or number:
                skip = (bullet or number).end()
                lead = len("".join(c["c"] for c in ln["chars"])) - len("".join(c["c"] for c in ln["chars"]).lstrip())
                text = styled_text(ln["chars"][lead + skip:])
                mark = "-" if bullet else f"{number.group(1)}."
                blocks.append({"kind": "li", "text": f"{mark} {text}"})
                prev = dict(ln, level=None, page=i)
                continue

            last = blocks[-1] if blocks else None
            same = (prev is not None and last is not None and last["kind"] in ("p", "li") and not prev.get("level")
                    and abs(prev["size"] - ln["size"]) <= 0.1 * ln["size"]
                    and prev["box"][2] >= right - 2.5 * prev["size"])          # 上一行寫到接近右邊界才算被折行
            if same and prev["page"] == i:
                gap = y0 - prev["box"][3]
                same = -0.5 * ln["size"] <= gap <= 0.8 * ln["size"]            # 行距正常(不是段落間距,也沒換欄)
            elif same:
                same = not re.search(r"[。!?.!?:：」』]$", prev["plain"])       # 跨頁:上一句還沒結束才接
            if same:
                last["text"] = join_text(last["text"], text)
            else:
                blocks.append({"kind": "p", "text": escape_start(text)})
            prev = dict(ln, level=None, page=i)
        for _, md in tables:   # 排在頁面最下方的表格
            blocks.append({"kind": "raw", "text": md})
            prev = None

    out = []
    for n, b in enumerate(blocks):
        if n:
            out.append("\n" if b["kind"] == "li" and blocks[n - 1]["kind"] == "li" else "\n\n")
        out.append("#" * b["level"] + " " + b["text"] if b["kind"] == "h" else b["text"])
    return "".join(out) + "\n"


# ---------------------------------------------------------------------------
# 介面
# ---------------------------------------------------------------------------
class ExportMixin:
    """匯出:目前開啟的 PDF → Markdown 檔。"""

    @guarded
    def export_markdown(self):
        """選檔名後匯出成 .md;過程顯示進度,可以取消。不會改動 PDF 本身。"""
        if not self.doc:
            return False
        stem = os.path.splitext(os.path.basename(self.path or "未命名.pdf"))[0]
        kw = {"initialdir": os.path.dirname(self.path)} if self.path else {}
        out = filedialog.asksaveasfilename(title="匯出成 Markdown", defaultextension=".md",
                                           filetypes=[("Markdown", "*.md")], initialfile=stem + ".md", **kw)
        if not out:
            return False

        total = len(self.doc)
        win = tk.Toplevel(self.root)
        win.title("匯出 Markdown")
        win.transient(self.root)
        frm = ttk.Frame(win, padding=20)
        frm.pack()
        lab = ttk.Label(frm, text="分析中…")
        lab.pack(anchor="w")
        bar = ttk.Progressbar(frm, length=320, maximum=total)
        bar.pack(pady=(10, 0))
        self._export_cancel = False

        def cancel():
            self._export_cancel = True

        ttk.Button(frm, text="取消", command=cancel).pack(anchor="e", pady=(10, 0))
        win.protocol("WM_DELETE_WINDOW", cancel)

        try:
            with busy(self, win):
                text, empty = self.make_markdown(lab, bar, win)
            if text is None:
                self.set_status("已取消匯出")
                return False
            with open(out, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        except Exception as ex:
            messagebox.showerror("匯出失敗", str(ex))
            return False
        finally:
            win.destroy()

        note = f"(有 {empty} 頁沒有文字,掃描頁請先 OCR)" if empty else ""
        self.set_status(f"已匯出 {os.path.basename(out)}{note}")
        return True

    def make_markdown(self, lab=None, bar=None, win=None):
        """逐頁分析整份文件,回傳 (markdown 字串, 沒有文字的頁數);中途取消回傳 (None, 0)。"""
        pages, total = [], len(self.doc)
        for i in range(total):
            if win is not None:
                lab.configure(text=f"分析中… 第 {i + 1} / {total} 頁")
                bar["value"] = i
                win.update()
                if self._export_cancel:
                    return None, 0
            cached = i in self.chars_cache
            page = self.doc[i]
            chars, lines, lboxes = self.page_chars(i)
            found = page_lines(chars, lines, lboxes, page.rect.height, self.is_ocr_page(i))
            pages.append({"lines": found, "empty": not found,
                          "tables": find_page_tables(page) if found else []})
            if not cached:
                self.chars_cache.pop(i, None)   # 大檔案不要把每頁的字元資料都留在記憶體
        empty = sum(p["empty"] for p in pages)
        return build_markdown(pages, self.doc.get_toc()), empty
