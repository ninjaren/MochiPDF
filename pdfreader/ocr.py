"""OCR:用 Windows 內建的文字辨識引擎,把掃描檔(只有圖片的頁面)辨識成可選取、可搜尋的文字。

做法:
    1. 把頁面渲染成圖片,交給 Windows OCR 辨識,得到每個字詞的文字與位置;
    2. 把辨識結果寫回 PDF,成為「隱形文字層」(畫面完全不變,但可以反白、複製、搜尋)。
注意:隱形文字層只用於選取、複製與搜尋;畫面上看到的仍是原本的圖片,
      所以掃描頁無法用「改字、改色、簡轉繁」修改畫面上的字。
需求:Windows 10 / 11,並且已安裝對應語言的 OCR 功能(繁體中文、簡體中文、英文通常都已內建)。
"""
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import tkinter as tk
from tkinter import messagebox
from tkinter import ttk

import pymupdf as fitz

from .busy import guarded, busy
from .fonts import ocr_font_paths

# 辨識語言選項:(顯示名稱, 語言代號);auto 代表依序挑繁中、簡中、英文
OCR_LANGS = [("自動(優先繁體中文)", "auto"), ("繁體中文", "zh-Hant-TW"),
             ("簡體中文", "zh-Hans-CN"), ("英文", "en-US")]
AUTO_ORDER = ["zh-Hant-TW", "zh-Hant-HK", "zh-Hant", "zh-Hans-CN", "zh-Hans", "en-US"]
OCR_MAX_DPI = 200          # 辨識用的渲染解析度;太低小字會認錯,太高只是變慢
OCR_MAX_SIDE = 8000        # 圖片最長邊的像素上限(Windows OCR 的上限約 10000)

# 常駐的 PowerShell 程式:每收到一行「頁碼|語言」就辨識 <Work>\p<頁碼>.png,
# 把結果寫成 <Work>\p<頁碼>.tsv(每個字詞一行:x、y、寬、高、文字,以 Tab 分隔;換行處留一個空行),
# 再回報一行 OK|耗時 或 ERR|原因。傳遞的內容全是英數字,不會有編碼問題。
PS_SERVER = r'''param([string]$Work)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq "IAsyncOperation``1" })[0]
function Await($op, $type) {
    $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result
}
function Say($s) { [Console]::Out.WriteLine($s); [Console]::Out.Flush() }
$engines = @{}
$tags = @([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object { $_.LanguageTag })
Say ("READY|" + ($tags -join ","))
$utf8 = New-Object System.Text.UTF8Encoding($false)
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line -or $line -eq "quit") { break }
    try {
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $p = $line.Split("|"); $idx = $p[0]; $tag = $p[1]
        if (-not $engines.ContainsKey($tag)) {
            $e = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($tag))
            if ($null -eq $e) { throw "no engine for $tag" }
            $engines[$tag] = $e
        }
        $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync("$Work\p$idx.png")) ([Windows.Storage.StorageFile])
        $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        $dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $res = Await ($engines[$tag].RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
        $sb = New-Object System.Text.StringBuilder
        foreach ($l in $res.Lines) {
            foreach ($w in $l.Words) {
                $r = $w.BoundingRect
                [void]$sb.Append(("{0}`t{1}`t{2}`t{3}`t{4}`n" -f $r.X, $r.Y, $r.Width, $r.Height, $w.Text))
            }
            [void]$sb.Append("`n")
        }
        [IO.File]::WriteAllText("$Work\p$idx.tsv", $sb.ToString(), $utf8)
        $stream.Dispose(); $bmp.Dispose()
        Say ("OK|" + $sw.ElapsedMilliseconds)
    } catch {
        Say ("ERR|" + ($_.Exception.Message -replace "[^\x20-\x7e]", "?"))
    }
}
'''


class OcrEngine:
    """Windows OCR 的常駐子程序:啟動一次,之後每頁只要送一行指令,不必每頁重新啟動 PowerShell。"""

    def __init__(self, work):
        self.work = work
        self.script = os.path.join(work, "ocr_server.ps1")
        with open(self.script, "w", encoding="utf-8-sig") as fh:   # 帶 BOM,Windows PowerShell 才會用 UTF-8 讀
            fh.write(PS_SERVER)
        self.out = queue.Queue()   # 子程序輸出的每一行(由背景執行緒收進來,主程式才不會被卡住)
        self.err_path = os.path.join(work, "ocr_err.txt")
        self._err = open(self.err_path, "wb")   # 子程序的錯誤輸出存成檔案,啟動失敗時才看得到原因
        self.proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", self.script, "-Work", work],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._err,
            text=True, encoding="ascii", errors="replace", bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._thread = threading.Thread(target=self._pump, daemon=True)
        self._thread.start()
        self.langs = []            # 這台電腦可用的 OCR 語言代號

    def _pump(self):
        """背景執行緒:把子程序的輸出一行一行放進佇列。"""
        for line in self.proc.stdout:
            self.out.put(line.strip())
        self.out.put("EXIT|")      # 子程序結束的標記

    def poll(self):
        """取出一行輸出;目前沒有就回傳 None(不會卡住)。"""
        try:
            return self.out.get_nowait()
        except queue.Empty:
            return None

    def request(self, idx, tag):
        """要求辨識第 idx 張圖片(<work>\\p<idx>.png)。"""
        self.proc.stdin.write(f"{idx}|{tag}\n")
        self.proc.stdin.flush()

    def error_text(self):
        """子程序的錯誤輸出(整理成最多兩行的一段文字);沒有錯誤輸出就回傳空字串。"""
        try:
            self._err.flush()
            with open(self.err_path, "rb") as fh:
                raw = fh.read()
        except OSError:
            return ""
        txt = raw.decode("mbcs" if sys.platform == "win32" else "utf-8", errors="replace")
        txt = txt.replace("#< CLIXML", " ").replace("_x000D__x000A_", "\n")
        txt = re.sub(r"<[^>]+>", " ", txt)                 # 有時錯誤會包成 XML,把標籤去掉
        lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
        return " ".join(lines[:2])[:300]

    def close(self):
        """結束子程序並關閉錯誤輸出檔。"""
        try:
            self.proc.stdin.write("quit\n")
            self.proc.stdin.flush()
            self.proc.wait(timeout=2)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass
        self._thread.join(timeout=1)               # 等收輸出的執行緒結束,再關管線
        for f in (self.proc.stdin, self.proc.stdout, self._err):
            try:
                f.close()
            except Exception:
                pass


def parse_tsv(path):
    """讀取辨識結果,回傳字詞清單 [(x, y, 寬, 高, 文字, 後面要不要補空白), ...](座標是圖片像素)。

    英文單字之間 OCR 不會給空白,這裡依字詞間距補上,複製出來的英文才不會黏在一起。
    """
    words, line = [], []
    with open(path, encoding="utf-8") as fh:
        for raw in fh.read().split("\n"):
            if not raw:                       # 空行 = 一行文字結束
                if line:
                    words += _mark_spaces(line)
                line = []
                continue
            p = raw.split("\t")
            if len(p) >= 5 and p[4].strip():
                try:
                    line.append([float(p[0]), float(p[1]), float(p[2]), float(p[3]), p[4].strip(), False])
                except ValueError:
                    pass
    if line:
        words += _mark_spaces(line)
    return words


def _mark_spaces(line):
    """同一行裡,前後字詞有間隔且至少一邊是英數字時,在前一個字詞後面補一個空白。"""
    for a, b in zip(line, line[1:]):
        gap = b[0] - (a[0] + a[2])
        asc = (a[4][-1].isascii() and a[4][-1].isalnum()) or (b[4][0].isascii() and b[4][0].isalnum())
        if asc and gap > 0.12 * max(a[3], b[3]):
            a[5] = True
    return [tuple(w) for w in line]


class OcrMixin:
    """OCR 功能:掃描頁偵測、辨識整頁或全文、辨識語言、提示列,以及掃描頁的編輯鎖定。"""

    # =====================================================================
    # 介面:選單、提示列
    # =====================================================================
    def make_ocr_menu(self, parent):
        """建立 OCR 選單(工具列的 OCR 按鈕與「編輯」選單共用同一份內容)。"""
        m = tk.Menu(parent, tearoff=0)
        m.add_command(label="辨識本頁文字", command=self.ocr_current_page)
        m.add_command(label="辨識全文(只處理沒有文字的頁面)", command=self.ocr_all_pages)
        m.add_separator()
        for label, tag in OCR_LANGS:
            m.add_radiobutton(label=f"語言:{label}", value=tag, variable=self.v_ocr_lang,
                              command=self.save_ocr_lang)
        return m

    def build_ocr_bar(self):
        """建立提示列:開啟疑似掃描檔時,出現在工具列下方,提供一鍵 OCR。"""
        self.ocr_bar = ttk.Frame(self.root, padding=(10, 6))
        self.ocr_label = ttk.Label(self.ocr_bar, text="")
        self.ocr_label.pack(side="left")
        ttk.Button(self.ocr_bar, text="關閉", command=self.hide_ocr_notice).pack(side="right")
        ttk.Button(self.ocr_bar, text="辨識本頁", command=self.ocr_current_page).pack(side="right", padx=6)
        ttk.Button(self.ocr_bar, text="辨識全文", command=self.ocr_all_pages,
                   style="Accent.TButton").pack(side="right")

    def save_ocr_lang(self):
        """記住使用者選的辨識語言。"""
        self.cfg["ocr_lang"] = self.v_ocr_lang.get()

    def show_ocr_notice(self, n_scanned, n_total):
        """顯示「這份 PDF 看起來是掃描檔」的提示列。"""
        self.ocr_label.configure(text=f"這份 PDF 看起來是掃描檔(約 {n_scanned} / {n_total} 頁沒有文字),"
                                      f"無法選取、複製或搜尋。要辨識文字嗎?")
        if not self.ocr_bar.winfo_ismapped():
            self.ocr_bar.pack(side="top", fill="x", after=self.top_sep)

    def hide_ocr_notice(self):
        """收起提示列。"""
        self.ocr_bar.pack_forget()

    # =====================================================================
    # 掃描頁偵測
    # =====================================================================
    @staticmethod
    def page_is_scanned(page):
        """這一頁是不是「只有圖片、沒有文字」(掃描頁)。"""
        try:
            return not page.get_text("text").strip() and bool(page.get_images())
        except Exception:
            return False

    def check_scanned(self):
        """開檔後抽樣檢查幾頁;多數頁面沒有文字就顯示提示列。"""
        self.hide_ocr_notice()
        if not self.doc or len(self.doc) == 0:
            return
        n = len(self.doc)
        sample = sorted({min(n - 1, round(i * (n - 1) / 4)) for i in range(5)})   # 平均抽 5 頁
        bad = sum(1 for i in sample if self.page_is_scanned(self.doc[i]))
        if bad * 2 >= len(sample):
            self.show_ocr_notice(round(bad / len(sample) * n), n)

    def is_ocr_page(self, i):
        """這一頁的文字是不是 OCR 產生的隱形文字(畫面上看到的是圖片,不能用改字功能修改)。"""
        if i not in self._ocr_pages:
            try:
                traces = self.doc[i].get_texttrace()
                self._ocr_pages[i] = bool(traces) and all(t.get("type") == 3 for t in traces)   # 3 = 隱形文字
            except Exception:
                self._ocr_pages[i] = False
        return self._ocr_pages[i]

    def warn_ocr_page(self):
        """編輯功能碰到掃描頁時的說明。"""
        messagebox.showinfo(
            "掃描頁無法修改文字",
            "這一頁的畫面是掃描圖片,文字是 OCR 辨識出來的「隱形文字層」。\n"
            "改字、改色、簡轉繁只會改到看不見的文字,畫面不會有變化,所以這裡不提供。\n\n"
            "仍然可以:反白選取、複製、搜尋。", parent=self.root)

    # =====================================================================
    # 辨識
    # =====================================================================
    def ocr_current_page(self):
        """辨識目前這一頁。"""
        if not self.doc:
            return
        i = self.current_page()
        if not self.page_is_scanned(self.doc[i]):
            self.set_status("這一頁已經有文字,不需要辨識")
            return
        self.ocr_pages([i])

    def ocr_all_pages(self):
        """辨識整份文件中「沒有文字、但有圖片」的頁面;已經有文字的頁面不會動。"""
        if not self.doc:
            return
        todo = [i for i in range(len(self.doc)) if self.page_is_scanned(self.doc[i])]
        if not todo:
            self.set_status("沒有需要辨識的頁面(所有頁面都已經有文字)")
            return
        self.ocr_pages(todo)

    def pick_lang(self, avail):
        """依選單設定與這台電腦可用的語言,決定這次用哪個辨識語言;沒有合適的回傳 None。"""
        want = self.v_ocr_lang.get()
        if want != "auto":
            return want if want in avail else None
        for t in AUTO_ORDER:
            if t in avail:
                return t
        return avail[0] if avail else None

    def ocr_font(self, text):
        """挑一個「每個字都有字形」的系統字型來寫隱形文字,回傳 (路徑, 字型物件);找不到回傳 (None, None)。"""
        fonts = self.__dict__.setdefault("_ocr_fonts", {})
        paths = ocr_font_paths()
        for p in paths:
            f = fonts.get(p) or fonts.setdefault(p, fitz.Font(fontfile=p))
            if all(f.has_glyph(ord(c)) or c.isspace() for c in text):
                return p, f
        if paths:                              # 沒有任何一個字型涵蓋全部字元:用第一個,少數缺字的字會抓不到
            return paths[0], fonts.setdefault(paths[0], fitz.Font(fontfile=paths[0]))
        return None, None

    def add_text_layer(self, page, words, k):
        """把辨識出的字詞寫成隱形文字層。

        參數:
            words -- parse_tsv 的結果(圖片像素座標)
            k     -- 像素換算成 PDF 點數的倍率(72 / 解析度)
        位置:字詞框的左下方當基線;橫向會依字詞框寬度縮放,選取時的反白框才會貼齊畫面上的字。
        """
        rot = page.rotation
        dm = page.derotation_matrix            # 把「顯示出來的座標」換回頁面本身的座標(頁面有旋轉時才不同)
        placed = set()                         # 這一頁已經嵌入的字型
        n = 0
        for x, y, w, h, text, space in words:
            path, font = self.ocr_font(text)
            if path is None:
                continue
            name = "ocr" + os.path.splitext(os.path.basename(path))[0]
            if (name, path) not in placed:
                page.insert_font(fontname=name, fontfile=path)
                placed.add((name, path))
            size = max(h * k * 0.85, 3.0)
            base = fitz.Point(x * k, (y + h * 0.82) * k)
            morph = None
            if rot == 0:
                nat = font.text_length(text, fontsize=size)
                sx = min(max(w * k / nat, 0.3), 3.0) if nat > 0 else 1.0
                morph = (base, fitz.Matrix(sx, 1))
            else:
                base = base * dm
            page.insert_text(base, text + (" " if space else ""), fontsize=size, fontname=name,
                             render_mode=3, rotate=rot, morph=morph)   # render_mode=3:隱形文字
            n += 1
        self._fonts_added = True               # 存檔時要把嵌入的字型縮小,不然檔案會多出幾十 MB
        return n

    @guarded
    def ocr_pages(self, indices):
        """辨識指定的頁面(頁碼清單,從 0 起算),過程顯示進度視窗,可以取消。

        辨識期間主視窗被鎖住(不能開別的檔、存檔或離開),避免辨識到一半文件被換掉。
        """
        if not self.doc or not indices:
            return
        if sys.platform != "win32":
            messagebox.showinfo("無法使用 OCR", "OCR 功能使用 Windows 內建的文字辨識,只能在 Windows 上使用。")
            return
        if not ocr_font_paths():
            messagebox.showerror("OCR 失敗", "找不到系統的中文字型(微軟正黑體等),無法寫入辨識出的文字。")
            return
        self.snapshot()                         # 先存快照,方便復原
        work = tempfile.mkdtemp(prefix="pdfreader_ocr_")
        self._ocr_cancel = False
        # ---- 進度視窗 ----
        win = tk.Toplevel(self.root)
        win.title("辨識文字(OCR)")
        win.transient(self.root)
        win.protocol("WM_DELETE_WINDOW", lambda: setattr(self, "_ocr_cancel", True))
        frm = ttk.Frame(win, padding=20)
        frm.pack()
        lab = ttk.Label(frm, text="正在啟動辨識引擎…")
        lab.pack(anchor="w")
        bar = ttk.Progressbar(frm, length=360, maximum=len(indices))
        bar.pack(pady=(10, 10))
        ttk.Button(frm, text="取消(已完成的頁面會保留)",
                   command=lambda: setattr(self, "_ocr_cancel", True)).pack(anchor="e")
        win.update()
        done = empty = 0
        error = None
        eng = None
        with busy(self, win):
            try:
                eng = OcrEngine(work)
                msg = self.ocr_wait(eng, win)   # 等引擎回報可用的語言
                if not msg or not msg.startswith("READY"):
                    raise RuntimeError(self.engine_failure(eng))
                eng.langs = [t for t in msg.split("|", 1)[1].split(",") if t]
                tag = self.pick_lang(eng.langs)
                if tag is None:
                    raise RuntimeError(
                        "這台電腦沒有可用的 OCR 語言。\n請到「設定 → 時間與語言 → 語言與區域」加入語言"
                        "(要勾選「光學字元辨識」功能),或在 OCR 選單換一個辨識語言。\n"
                        "目前可用:" + (", ".join(eng.langs) or "無"))
                for n, i in enumerate(indices, 1):
                    if self._ocr_cancel:
                        break
                    lab.configure(text=f"辨識中… 第 {i + 1} 頁 ({n}/{len(indices)})   語言:{tag}")
                    win.update()
                    page = self.doc[i]
                    r = page.rect
                    dpi = max(72, min(OCR_MAX_DPI, int(OCR_MAX_SIDE * 72 / max(r.width, r.height, 1))))
                    png = os.path.join(work, f"p{i}.png")
                    page.get_pixmap(dpi=dpi).save(png)
                    eng.request(i, tag)
                    res = self.ocr_wait(eng, win)
                    if res is None or res.startswith("EXIT"):
                        raise RuntimeError("辨識引擎意外結束" + self.engine_detail(eng))
                    if res.startswith("ERR"):
                        raise RuntimeError(res.split("|", 1)[1])
                    words = parse_tsv(os.path.join(work, f"p{i}.tsv"))
                    for f in (png, os.path.join(work, f"p{i}.tsv")):
                        try:
                            os.remove(f)
                        except OSError:
                            pass
                    if words:
                        self.add_text_layer(page, words, 72 / dpi)
                        self._ocr_pages[i] = True
                        done += 1
                    else:
                        empty += 1              # 這一頁沒認出任何文字(可能是空白頁或圖片)
                    bar["value"] = n
            except Exception as ex:
                error = str(ex)
            finally:
                if eng:
                    eng.close()
                shutil.rmtree(work, ignore_errors=True)
        win.destroy()
        if done == 0:
            self.undo_stack.pop()               # 沒有任何改變,丟掉剛存的快照
            if error:
                messagebox.showerror("OCR 失敗", error, parent=self.root)
            self.set_status("沒有辨識到任何文字" if not error else "OCR 失敗")
            return
        self.modified = True
        self.clear_selection()
        self.refresh_view()
        self.check_scanned()
        extra = f",{empty} 頁沒有認出文字" if empty else ""
        if error:
            messagebox.showwarning("OCR 中途停止", f"已完成 {done} 頁,之後發生錯誤:\n{error}", parent=self.root)
        self.set_status(f"已辨識 {done} 頁{extra}(記得存檔)" + (",已取消其餘頁面" if self._ocr_cancel else ""))

    @staticmethod
    def engine_detail(eng):
        """辨識引擎的錯誤輸出(第一行起),附在錯誤訊息後面,方便找出原因;沒有就回傳空字串。"""
        detail = eng.error_text()
        return f"\n原因:{detail}" if detail else ""

    def engine_failure(self, eng):
        """辨識引擎啟動失敗時的完整說明。"""
        return ("辨識引擎無法啟動。" + self.engine_detail(eng) +
                "\n\n若這是公司管理的電腦,PowerShell 可能被政策限制(受限語言模式),Windows OCR 就無法使用。")

    def ocr_wait(self, eng, win, timeout=120):
        """等引擎回一行訊息;等的時候持續更新視窗,按取消也不會卡住。逾時或引擎結束回傳 None。"""
        t0 = time.time()
        while time.time() - t0 < timeout:
            r = eng.poll()
            if r is not None:
                return r
            if eng.proc.poll() is not None and eng.out.empty():
                return None
            try:
                win.update()
            except tk.TclError:
                return None
            time.sleep(0.005)
        return None
