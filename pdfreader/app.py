"""主程式:Reader 類別(介面建立、閱讀模式、狀態列),其餘功能由各 mixin 提供。"""
import os
import re
import sys

import tkinter as tk
from tkinter import ttk

import sv_ttk

from .deps import DND_FILES, TkinterDnD
from .constants import MODE_LABELS, CANVAS_BG, TEXT_COLORS
from .config import load_config
from .files import FileMixin
from .view import ViewMixin
from .selection import SelectionMixin
from .editing import EditMixin
from .search import SearchMixin
from .ocr import OcrMixin
from .export import ExportMixin
from .pages import PagesMixin


class Reader(FileMixin, ViewMixin, SelectionMixin, EditMixin, SearchMixin, OcrMixin, ExportMixin, PagesMixin):
    """PDF 閱讀器主體:負責介面、頁面渲染、檔案存取、文字選取與編輯、搜尋。"""

    def __init__(self, root, path=None):
        self.root = root
        # 使用專案內的 MochiPDF 圖示。以絕對路徑載入，從不同工作目錄啟動也能正常顯示。
        icon_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                 "assets", "mochi_pdf.ico")
        if os.path.exists(icon_path):
            try:
                root.iconbitmap(default=icon_path)
            except tk.TclError:
                # 某些非 Windows 的 Tk 版本不接受 .ico，閱讀器本身仍可正常啟動。
                pass
        self.cfg = load_config()   # 設定檔內容(最近開啟、閱讀進度…)
        self.doc = None            # 目前開啟的 PDF 文件(fitz.Document),None 表示尚未開啟
        self.path = None           # 目前檔案的路徑
        self.modified = False      # 是否有尚未存檔的修改
        self.undo_stack = []       # 復原用的歷史快照(整份 PDF 的位元組)
        self.zoom = 1.2            # 目前縮放倍率
        # 閱讀模式:沿用上次的設定(設定檔裡的值不合法就用日間)
        self.mode = self.cfg["mode"] if self.cfg["mode"] in {k for _, k in MODE_LABELS} else "light"
        self.edit_mode = False     # 是否處於編輯文字模式
        self.show_toc = False      # 目錄面板是否顯示
        self.dims = []             # 每一頁的原始大小 (寬, 高)(PDF 單位);只在開檔時算一次,縮放時不用重算
        self.cache = {}            # 頁面圖片快取:{(頁碼, 模式): (圖片, 佔用位元組數)}
        self.items = {}            # 畫布上目前存在的頁面物件:{頁碼: 畫布項目 id}
        self.offsets = []          # 每一頁頂端在畫布上的 y 座標
        self.sizes = []            # 每一頁縮放後的 (寬, 高)
        self.total_w = self.total_h = 0   # 所有頁面堆疊後的總寬、總高
        self.need_doc = []         # 需要「已開啟 PDF」才能使用的元件(沒開檔時會鎖定)
        self.menu_locks = []       # 需要鎖定的選單項目:[(選單, 項目索引)]
        self.edit_page_btns = []   # 編輯列裡「整頁/全文」的按鈕(需要開檔)
        self.sel_widgets = []      # 編輯列裡「針對選取文字」的元件(需要有選取才啟用)

        # ---- 文字選取相關狀態 ----
        self.chars_cache = {}      # 每頁的字元資料快取:{頁碼: (字元清單, 行對照, 行範圍)}
        self.sel = None            # 目前選取範圍 ((頁, 字序) 起點, (頁, 字序) 終點),None 表示沒有選取
        self.anchor = None         # 滑鼠按下時的起點 (頁, 字序)
        self.press_xy = (0, 0)     # 滑鼠按下的視窗座標,用來判斷是「點擊」還是「拖曳」
        self.moved = False         # 按下後是否已經拖曳

        # ---- 搜尋相關狀態 ----
        self.find_hits = []        # 搜尋結果 [(頁碼, Rect), ...](從目前頁開始往後排,到尾端再接回開頭)
        self.find_by_page = {}     # {頁碼: [(結果序號, Rect), ...]},畫標示框時用
        self.find_cur = -1         # 目前停在第幾筆結果(-1 表示還沒有)
        self.find_job = None       # 排程中的搜尋工作(用來取消)
        self._find_gen = 0         # 搜尋世代編號:輸入新關鍵字後,舊的搜尋會自動作廢
        self._find_pages = []      # 這次搜尋要掃描的頁碼順序
        self._find_pos = 0         # 已經掃描到 _find_pages 的第幾個
        self._find_variants = []   # 這次搜尋要比對的關鍵字寫法(原文、簡體、繁體…)

        self.password = None       # 加密 PDF 的密碼(只放在記憶體;復原與存檔縮小字型時重新開啟文件要用)
        self._busy = False         # 是否正在執行 OCR、全文轉換這類長作業(此時鎖住開檔、存檔、離開等動作)

        # ---- OCR 與字型相關 ----
        self._ocr_pages = {}       # 各頁是否為「OCR 隱形文字」頁的快取:{頁碼: True/False}(開檔、復原時清空)
        self._ocr_cancel = False   # 使用者是否按了取消
        self._export_cancel = False   # 匯出 Markdown 時是否按了取消
        self._fonts_added = False  # 這次是否寫入過系統字型(是的話存檔時要縮小字型,避免檔案暴增)

        # ---- 畫面更新相關 ----
        self._view_sig = None     # 上次畫面狀態(捲動位置與視窗大小),沒變就不用重畫
        self._draw_cw = None       # 上次畫選取/搜尋框時的畫布寬度(寬度變了要重畫)
        self._pf_queue = []        # 等待預先繪製的頁碼
        self._pf_job = None        # 預先繪製的排程工作

        self.build_ui()
        self.v_mode.set(self.mode)
        self.apply_theme()
        self.rebuild_recent_menu()
        if path:
            self.load(path)
        else:
            self.set_status()      # 啟動時不開檔,維持空白畫面

    # =====================================================================
    # 介面建立
    # =====================================================================
    def build_ui(self):
        """建立整個視窗:選單、工具列、目錄面板、畫布、狀態列,並綁定快捷鍵與滑鼠事件。"""
        r = self.root

        # 統一字型為微軟正黑體 UI,中文顯示比較順
        import tkinter.font as tkfont
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "SunValleyBodyFont", "SunValleyCaptionFont"):
            try:
                tkfont.nametofont(name).configure(family="Microsoft JhengHei UI", size=10)
            except tk.TclError:
                pass

        # 與介面元件綁定的狀態變數
        self.v_mode = tk.StringVar(value="light")   # 閱讀模式
        self.v_toc = tk.BooleanVar(value=False)     # 目錄是否開啟
        self.v_edit = tk.BooleanVar(value=False)    # 編輯模式是否開啟
        self.v_full = tk.BooleanVar(value=False)    # 是否全螢幕
        self.v_cross = tk.BooleanVar(value=True)    # 搜尋時是否簡繁互通
        self.find_var = tk.StringVar()              # 搜尋輸入框內容
        self.v_ocr_lang = tk.StringVar(value=self.cfg.get("ocr_lang", "auto"))   # OCR 辨識語言

        # ---- 選單列 ----
        menu = tk.Menu(r)
        f = tk.Menu(menu, tearoff=0)
        f.add_command(label="開啟…  Ctrl+O", command=self.open_dialog)
        self.recent_menu = tk.Menu(f, tearoff=0)          # 「最近開啟」子選單,內容由 rebuild_recent_menu 填入
        f.add_cascade(label="最近開啟", menu=self.recent_menu)
        f.add_command(label="存檔  Ctrl+S", command=self.save)
        f.add_command(label="另存新檔…  Ctrl+Shift+S", command=self.save_as)
        f.add_command(label="匯出成 Markdown…", command=self.export_markdown)
        f.add_separator()
        f.add_command(label="離開", command=self.quit)
        menu.add_cascade(label="檔案", menu=f)

        v = tk.Menu(menu, tearoff=0)
        v.add_checkbutton(label="目錄  F4", variable=self.v_toc, command=self.toggle_toc)
        for lab, key in MODE_LABELS:
            v.add_radiobutton(label=f"{lab}模式", value=key, variable=self.v_mode, command=self.on_mode)
        v.add_checkbutton(label="全螢幕  F11", variable=self.v_full, command=self.toggle_full)
        menu.add_cascade(label="檢視", menu=v)

        e = tk.Menu(menu, tearoff=0)
        e.add_checkbutton(label="編輯文字模式  E", variable=self.v_edit, command=self.toggle_edit)
        e.add_command(label="復原  Ctrl+Z", command=self.undo)
        e.add_separator()
        e.add_command(label="複製  Ctrl+C", command=self.copy_selection)
        e.add_command(label="全選  Ctrl+A", command=self.select_all)
        e.add_command(label="搜尋…  Ctrl+F", command=self.open_find)
        e.add_separator()
        e.add_cascade(label="OCR 辨識文字(掃描檔)", menu=self.make_ocr_menu(e))
        menu.add_cascade(label="編輯", menu=e)
        r.config(menu=menu)

        # 沒開檔時要鎖定的選單項目(索引對應上面加入的順序)
        self.menu_locks = [(f, 2), (f, 3), (f, 4), (v, 0), (e, 0), (e, 3), (e, 4), (e, 5), (e, 7)]
        self.undo_menu = (e, 1)   # 復原項目另外處理:要有歷史紀錄才啟用

        # ---- 第一列工具列 ----
        bar = ttk.Frame(r, padding=(10, 8))
        bar.pack(side="top", fill="x")
        self.toolbar = bar

        def btn(parent, text, cmd, style="TButton", width=None, need_doc=True):
            """建立一顆按鈕;need_doc=True 的按鈕在沒開檔時會被鎖定。"""
            b = ttk.Button(parent, text=text, command=cmd, style=style, width=width)
            b.pack(side="left", padx=1)
            if need_doc:
                self.need_doc.append(b)
            return b

        def sep():
            """工具列上的垂直分隔線。"""
            ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=3, pady=2)

        btn(bar, "開啟", self.open_dialog, style="Accent.TButton", need_doc=False)
        btn(bar, "存檔", self.save)
        btn(bar, "另存新檔", self.save_as)
        sep()
        btn(bar, "－", lambda: self.set_zoom(self.zoom / 1.15), width=3)
        self.zoom_label = ttk.Label(bar, text="120%", width=5, anchor="center")
        self.zoom_label.pack(side="left")
        btn(bar, "＋", lambda: self.set_zoom(self.zoom * 1.15), width=3)
        btn(bar, "符合寬度", self.fit_width)
        sep()
        btn(bar, "‹", lambda: self.goto_page(self.current_page() - 1), width=2)
        self.page_entry = ttk.Entry(bar, width=4, justify="center")   # 輸入頁碼後按 Enter 跳頁
        self.page_entry.pack(side="left", padx=2)
        self.page_entry.bind("<Return>", self.on_page_entry)
        self.need_doc.append(self.page_entry)
        self.page_total = ttk.Label(bar, text="/ 0")
        self.page_total.pack(side="left", padx=(2, 4))
        btn(bar, "›", lambda: self.goto_page(self.current_page() + 1), width=2)
        sep()
        # 切換型按鈕(按下會保持亮起)
        t1 = ttk.Checkbutton(bar, text="目錄", variable=self.v_toc, command=self.toggle_toc,
                             style="Toggle.TButton")
        t1.pack(side="left", padx=2)
        t2 = ttk.Checkbutton(bar, text="編輯文字", variable=self.v_edit, command=self.toggle_edit,
                             style="Toggle.TButton")
        t2.pack(side="left", padx=2)
        self.need_doc += [t1, t2]
        btn(bar, "搜尋", self.open_find)
        # OCR 按鈕:點開選單,選「辨識本頁」或「辨識全文」(用來處理掃描檔)
        mb = ttk.Menubutton(bar, text="OCR")
        mb["menu"] = self.make_ocr_menu(mb)
        mb.pack(side="left", padx=1)
        self.need_doc.append(mb)

        # ---- 工具列右側:閱讀模式與全螢幕(不需開檔,隨時可用)----
        right = ttk.Frame(bar)
        right.pack(side="right")
        ttk.Checkbutton(right, text="全螢幕", variable=self.v_full, command=self.toggle_full,
                        style="Toggle.TButton").pack(side="right", padx=(10, 0))
        for lab, key in reversed(MODE_LABELS):   # side="right" 會反向排列,所以先反轉
            ttk.Radiobutton(right, text=lab, value=key, variable=self.v_mode, command=self.on_mode,
                            style="Toggle.TButton").pack(side="right", padx=1)
        ttk.Label(right, text="閱讀模式").pack(side="right", padx=(0, 6))

        self.top_sep = ttk.Separator(r, orient="horizontal")
        self.top_sep.pack(side="top", fill="x")

        # ---- 狀態列(視窗最下方)----
        self.status = ttk.Label(r, anchor="w", padding=(10, 4))
        self.status.pack(side="bottom", fill="x")

        # ---- 第二列工具列(只在編輯模式出現)----
        self.edit_bar = ttk.Frame(r, padding=(10, 6))
        eb = self.edit_bar
        ttk.Label(eb, text="選取的文字").pack(side="left", padx=(0, 8))
        b_copy = ttk.Button(eb, text="複製", command=self.copy_selection)
        b_copy.pack(side="left", padx=2)
        self.sel_widgets.append(b_copy)
        # 一排常見顏色的色塊:點一下就把選取的文字改成該顏色
        self.swatches = []
        for name, hexcode in TEXT_COLORS:
            sw = tk.Button(eb, bg=hexcode, activebackground=hexcode, width=2, bd=1, relief="solid",
                           cursor="hand2", command=lambda h=hexcode: self.color_selection(h))
            sw.pack(side="left", padx=2)
            sw.hexcode = hexcode
            self.swatches.append(sw)
        self.sel_widgets += self.swatches
        for text, cmd in (("A＋", lambda: self.size_selection(1)), ("A－", lambda: self.size_selection(-1)),
                          ("簡→繁", self.trad_selection), ("取代…", self.replace_selection),
                          ("刪除", self.delete_selection)):
            b = ttk.Button(eb, text=text, command=cmd, width=len(text) + 1 if len(text) <= 2 else None)
            b.pack(side="left", padx=2)
            self.sel_widgets.append(b)
        ttk.Separator(eb, orient="vertical").pack(side="left", fill="y", padx=12, pady=2)
        ttk.Label(eb, text="整份文件").pack(side="left", padx=(0, 8))
        for text, cmd in (("本頁 簡→繁", self.convert_current_page), ("全文 簡→繁", self.convert_all_pages),
                          ("刪除本頁", self.delete_current_page)):
            b = ttk.Button(eb, text=text, command=cmd)
            b.pack(side="left", padx=2)
            self.edit_page_btns.append(b)
        ttk.Separator(eb, orient="vertical").pack(side="left", fill="y", padx=12, pady=2)
        # 復原按鈕放在編輯列:要有可復原的修改才會啟用(狀態由 refresh_ui_state 控制)
        self.undo_btn = ttk.Button(eb, text="復原", command=self.undo)
        self.undo_btn.pack(side="left", padx=2)

        # ---- 搜尋列(按 Ctrl+F 才會出現;出現時位於編輯列下方)----
        self.find_bar = ttk.Frame(r, padding=(10, 6))
        fb = self.find_bar
        ttk.Label(fb, text="搜尋").pack(side="left", padx=(0, 8))
        self.find_entry = ttk.Entry(fb, textvariable=self.find_var, width=32)
        self.find_entry.pack(side="left")
        self.find_entry.bind("<Return>", lambda e: self.find_nav(1))          # Enter = 下一筆
        self.find_entry.bind("<Shift-Return>", lambda e: self.find_nav(-1))   # Shift+Enter = 上一筆
        self.find_entry.bind("<Escape>", lambda e: self.close_find())
        self.find_var.trace_add("write", lambda *a: self.schedule_search())   # 打字停下來就自動搜尋
        ttk.Button(fb, text="上一筆", command=lambda: self.find_nav(-1)).pack(side="left", padx=(8, 2))
        ttk.Button(fb, text="下一筆", command=lambda: self.find_nav(1)).pack(side="left", padx=2)
        ttk.Checkbutton(fb, text="簡繁互通", variable=self.v_cross, command=self.start_search,
                        style="Toggle.TButton").pack(side="left", padx=8)
        self.find_label = ttk.Label(fb, text="")
        self.find_label.pack(side="left", padx=6)
        ttk.Button(fb, text="關閉", command=self.close_find).pack(side="right")

        self.build_ocr_bar()   # 掃描檔提示列(平常不顯示)

        # ---- 目錄面板(預設不顯示,按「目錄」才會 pack 進來)----
        self.toc_frame = ttk.Frame(r, width=260)
        self.toc = ttk.Treeview(self.toc_frame, show="tree", selectmode="browse")
        tsb = ttk.Scrollbar(self.toc_frame, command=self.toc.yview)
        self.toc.configure(yscrollcommand=tsb.set)
        tsb.pack(side="right", fill="y")
        self.toc.pack(side="left", fill="both", expand=True)
        self.toc.bind("<<TreeviewSelect>>", self.on_toc_select)
        self.toc_pages = {}   # 目錄項目 id → 頁碼(從 1 起算)

        # ---- 畫布(頁面實際顯示的地方)----
        self.canvas = tk.Canvas(r, highlightthickness=0)
        self.sb = ttk.Scrollbar(r, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.sb.set)
        self.sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        # ---- 事件與快捷鍵綁定 ----
        c = self.canvas
        c.bind("<Configure>", lambda e: self.render())        # 視窗大小改變時重畫
        c.bind("<MouseWheel>", self.on_wheel)                 # 滾輪捲動
        c.bind("<Button-1>", self.on_press)                   # 按下:選取起點
        c.bind("<B1-Motion>", self.on_drag)                   # 拖曳:延伸選取
        c.bind("<ButtonRelease-1>", self.on_release)          # 放開:完成選取
        c.bind("<Double-Button-1>", self.on_double)           # 雙擊:選一個詞
        c.bind("<Triple-Button-1>", self.on_triple)           # 三擊:選整行
        c.bind("<Button-3>", self.on_right_click)            # 右鍵:頁面選單(刪除頁面)
        r.bind("<Control-MouseWheel>", self.on_zoom_wheel)    # Ctrl+滾輪縮放
        r.bind("<Control-o>", lambda e: self.open_dialog())
        r.bind("<Control-s>", lambda e: self.save())
        r.bind("<Control-S>", lambda e: self.save_as())
        r.bind("<Control-z>", lambda e: self.undo())
        r.bind("<Control-c>", self.on_key_copy)
        r.bind("<Control-a>", self.on_key_select_all)
        r.bind("<Control-f>", self.on_key_find)
        r.bind("<F3>", lambda e: self.find_nav(1))
        r.bind("<Shift-F3>", lambda e: self.find_nav(-1))
        r.bind("<Delete>", self.on_key_delete)
        r.bind("<F4>", lambda e: self.flip(self.v_toc, self.toggle_toc, need_doc=True))
        r.bind("<F5>", lambda e: self.cycle_mode())
        r.bind("<F11>", lambda e: self.flip(self.v_full, self.toggle_full))
        r.bind("<Escape>", self.on_escape)
        # 按 E 切換編輯模式;但在輸入框裡打字時不要觸發
        r.bind("e", lambda e: not self.in_entry()
               and self.flip(self.v_edit, self.toggle_edit, need_doc=True))
        for k in ("plus", "equal", "KP_Add"):
            r.bind(f"<{k}>", lambda e: self.set_zoom(self.zoom * 1.15))
        for k in ("minus", "KP_Subtract"):
            r.bind(f"<{k}>", lambda e: self.set_zoom(self.zoom / 1.15))
        r.bind("<Next>", lambda e: c.yview_scroll(1, "pages"))     # PageDown
        r.bind("<Prior>", lambda e: c.yview_scroll(-1, "pages"))   # PageUp
        r.bind("<Home>", lambda e: c.yview_moveto(0))
        r.bind("<End>", lambda e: c.yview_moveto(1))
        r.protocol("WM_DELETE_WINDOW", self.quit)   # 按視窗右上角 X 時,先檢查是否未存檔

        # 拖放:把 PDF 檔案拖進視窗就開啟(需要 tkinterdnd2)
        if TkinterDnD is not None and hasattr(r, "drop_target_register"):
            r.drop_target_register(DND_FILES)
            r.dnd_bind("<<Drop>>", self.on_drop)

    def in_entry(self):
        """目前鍵盤焦點是否在輸入框裡(在輸入框打字或複製時,不要觸發全域快捷鍵)。"""
        w = self.root.focus_get()
        return w is not None and w.winfo_class() in ("TEntry", "Entry")

    def flip(self, var, fn, need_doc=False):
        """快捷鍵用:反轉某個切換變數,並執行對應動作。need_doc=True 時,沒開檔就不動作。"""
        if need_doc and not self.doc:
            return
        var.set(not var.get())
        fn()

    def refresh_ui_state(self):
        """依「是否已開啟 PDF」鎖定或解鎖按鈕與選單;復原則看有沒有歷史紀錄。"""
        has = self.doc is not None
        flag = ["!disabled"] if has else ["disabled"]
        for w in self.need_doc:
            w.state(flag)
        for w in self.edit_page_btns:
            w.state(flag)
        for menu, idx in self.menu_locks:
            menu.entryconfig(idx, state="normal" if has else "disabled")
        can_undo = has and bool(self.undo_stack)
        self.undo_btn.state(["!disabled"] if can_undo else ["disabled"])
        self.undo_menu[0].entryconfig(self.undo_menu[1], state="normal" if can_undo else "disabled")
        self.update_sel_state()

    def update_sel_state(self):
        """「針對選取文字」的按鈕:有選取才啟用,沒有選取就鎖定變灰。"""
        on = bool(self.sel) and self.doc is not None
        for w in self.sel_widgets:
            if isinstance(w, tk.Button):          # 色塊是一般 tk 按鈕
                w.config(state="normal" if on else "disabled",
                         bg=w.hexcode if on else "#d0d0d0")
            else:                                  # 其餘是 ttk 按鈕
                w.state(["!disabled"] if on else ["disabled"])

    # =====================================================================
    # 閱讀模式與佈景主題
    # =====================================================================
    def cycle_mode(self):
        """F5:依序切換 日間 → 護眼 → 夜間。"""
        keys = [k for _, k in MODE_LABELS]
        self.v_mode.set(keys[(keys.index(self.v_mode.get()) + 1) % len(keys)])
        self.on_mode()

    def on_mode(self):
        """切換閱讀模式後:套用佈景、清掉舊的頁面圖片並重畫(選取範圍會自動重畫)。"""
        self.mode = self.v_mode.get()
        self.apply_theme()
        self.cache.clear()
        self.canvas.delete("all")
        self.items.clear()
        self.render()

    def apply_theme(self):
        """套用介面佈景(夜間用深色,其餘用淺色)與畫布背景色。"""
        sv_ttk.set_theme("dark" if self.mode == "dark" else "light")
        self.canvas.configure(bg=CANVAS_BG[self.mode])
        ttk.Style().configure("Treeview", rowheight=28)   # 目錄每列高一點,比較好點

    def set_status(self, extra=""):
        """更新狀態列、視窗標題、縮放百分比,並同步按鈕的鎖定狀態。"""
        name = os.path.basename(self.path) if self.path else "(尚未開啟檔案)"
        mark = " *" if self.modified else ""   # 星號 = 有未存檔的修改
        mode = "    [編輯模式:先用滑鼠反白文字,再按上方工具處理]" if self.edit_mode else ""
        self.status.configure(text=f"{name}{mark}{mode}    {extra}")
        self.root.title(f"{name}{mark} - PDF 閱讀器")
        self.zoom_label.configure(text=f"{self.zoom:.0%}")
        self.refresh_ui_state()

    def refresh_view(self):
        """文件內容被修改後:清掉所有快取並重畫(頁面圖片與文字位置資料都要重新取得)。"""
        self.cache.clear()
        self.chars_cache.clear()
        self.canvas.delete("all")
        self.items.clear()
        self.render()
        self.find_refresh()   # 文字位置變了,搜尋結果要重新找


def main():
    """程式進入點:建立視窗、套用上次的視窗大小,命令列有帶檔名就直接開啟。"""
    cfg = load_config()
    root = TkinterDnD.Tk() if TkinterDnD else tk.Tk()   # 有 tkinterdnd2 就用支援拖放的視窗
    size = cfg.get("size", "1200x900")
    root.geometry(size if re.fullmatch(r"\d{3,5}x\d{3,5}", str(size)) else "1200x900")   # 沿用上次的視窗大小
    root.minsize(480, 360)
    # 命令列有帶檔名就直接開啟(在檔案總管對 PDF 按兩下就是這樣),否則以空白畫面啟動
    app = Reader(root, sys.argv[1] if len(sys.argv) > 1 else None)
    app.poll()
    root.mainloop()
