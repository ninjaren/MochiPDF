"""對話框:取代文字(含簡轉繁按鈕與字體顏色)。"""
import tkinter as tk
from tkinter import messagebox
from tkinter import ttk

from .deps import _S2T
from .constants import TEXT_COLORS

def ask_edit_text(parent, initial):
    """彈出「取代文字」對話框,內含「簡 → 繁」按鈕與常用字體顏色。

    參數:
        parent  -- 父視窗
        initial -- 輸入框的初始文字
    回傳:
        按「確定」時回傳 (新文字, 顏色);取消則回傳 None。
        新文字可能是空字串(代表刪除);顏色是 "#rrggbb",選「原色」時為 None(沿用原本顏色)。
    """
    win = tk.Toplevel(parent)
    win.title("取代文字")
    win.transient(parent)          # 對話框跟著主視窗,不會跑到後面
    win.resizable(True, False)     # 只允許橫向拉寬
    result = {"v": None}           # 用字典存結果,內層函式才能修改

    frm = ttk.Frame(win, padding=16)
    frm.pack(fill="both", expand=True)
    ttk.Label(frm, text="把選取的文字改成(留空 = 刪除):").pack(anchor="w")
    var = tk.StringVar(value=initial)
    ent = ttk.Entry(frm, textvariable=var, width=56)
    ent.pack(fill="x", pady=(8, 12))

    # ---- 字體顏色:「原色」加上幾種常見色塊,點選即可 ----
    color_var = tk.StringVar(value="")   # 空字串 = 沿用原色
    crow = ttk.Frame(frm)
    crow.pack(fill="x", pady=(0, 14))
    ttk.Label(crow, text="字體顏色").pack(side="left", padx=(0, 10))
    ttk.Radiobutton(crow, text="原色", value="", variable=color_var).pack(side="left", padx=(0, 8))
    for _name, hexcode in TEXT_COLORS:
        # indicatoron=False:不顯示圓點,整顆按鈕當色塊;被選中時會凹下去並有外框
        tk.Radiobutton(crow, value=hexcode, variable=color_var, indicatoron=False,
                       bg=hexcode, selectcolor=hexcode, activebackground=hexcode,
                       width=3, height=1, bd=3, relief="flat", offrelief="flat",
                       highlightthickness=2, highlightbackground="#bbbbbb",
                       cursor="hand2").pack(side="left", padx=3)

    def to_trad():
        """把輸入框裡的文字由簡體轉成繁體。"""
        if _S2T is None:
            messagebox.showinfo("需要安裝套件", "請先執行:pip install opencc-python-reimplemented", parent=win)
            return
        var.set(_S2T.convert(var.get()))
        ent.focus_set()

    def ok(_e=None):
        """按下確定:記錄文字與顏色,並關閉對話框。"""
        result["v"] = (var.get(), color_var.get() or None)
        win.destroy()

    row = ttk.Frame(frm)
    row.pack(fill="x")
    ttk.Button(row, text="簡 → 繁", command=to_trad).pack(side="left")
    ttk.Button(row, text="取消", command=win.destroy).pack(side="right")
    ttk.Button(row, text="確定", command=ok, style="Accent.TButton").pack(side="right", padx=6)
    win.bind("<Return>", ok)                          # Enter = 確定
    win.bind("<Escape>", lambda e: win.destroy())     # Esc = 取消

    # 把對話框置中在主視窗上方
    win.update_idletasks()
    x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_width()) // 2
    y = parent.winfo_rooty() + 120
    win.geometry(f"+{x}+{y}")
    ent.focus_set()
    ent.selection_range(0, "end")
    win.grab_set()             # 模態:對話框開著時不能操作主視窗
    parent.wait_window(win)    # 等待對話框關閉
    return result["v"]
