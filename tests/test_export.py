"""匯出 Markdown 的測試。"""
import os
import unittest
from tkinter import filedialog
from unittest import mock

from helpers import FONT_TRAD, AppCase, fitz, make_digital

PARA = "這是一段很長的內文,寫到右邊界之後會自動換行,所以匯出時要能夠接回同一段,"


def make_report(path):
    """兩頁:標題、折行的段落、清單、粗體、表格、頁碼。"""
    d = fitz.open()
    cjk = dict(fontname="cjk", fontfile=FONT_TRAD)
    p = d.new_page()
    p.insert_text((72, 90), "年度報告", fontsize=24, **cjk)
    p.insert_text((72, 140), PARA, fontsize=12, **cjk)
    p.insert_text((72, 158), "中間不應該多出空白。", fontsize=12, **cjk)
    p.insert_text((72, 200), "• 第一項", fontsize=12, **cjk)
    p.insert_text((72, 218), "• 第二項", fontsize=12, **cjk)
    p.insert_text((72, 260), "Important note", fontsize=12, fontname="hebo")
    xs, ys = (72, 200, 328), (300, 324, 348)
    for y in ys:
        p.draw_line((xs[0], y), (xs[-1], y))
    for x in xs:
        p.draw_line((x, ys[0]), (x, ys[-1]))
    for r, row in enumerate((("名稱", "數量"), ("蘋果", "1.5 公斤"))):
        for c, text in enumerate(row):
            p.insert_text((xs[c] + 6, ys[r] + 16), text, fontsize=12, **cjk)
    p.insert_text((300, 815), "1", fontsize=10, fontname="helv")
    d.new_page().insert_text((300, 815), "2", fontsize=10, fontname="helv")
    d.new_page()   # 完全空白的頁面(像沒做 OCR 的掃描頁)
    d.save(path)
    return path


class ExportTest(AppCase):
    def export(self, src):
        app = self.open_app(src)
        out = os.path.join(self.tmp, "out.md")
        with mock.patch.object(filedialog, "asksaveasfilename", return_value=out):
            ok = app.export_markdown()
        self.assertTrue(ok)
        self.assertFalse(app.modified)
        self.assertFalse(app._busy)
        with open(out, encoding="utf-8") as fh:
            return fh.read()

    def test_structure(self):
        md = self.export(make_report(os.path.join(self.tmp, "r.pdf")))
        self.assertIn("# 年度報告\n", md)
        self.assertIn(PARA + "中間不應該多出空白。", md)
        self.assertIn("- 第一項\n- 第二項", md)
        self.assertIn("**Important note**", md)
        self.assertIn("| 名稱 | 數量 |\n| --- | --- |\n| 蘋果 | 1.5 公斤 |", md)
        self.assertEqual(md.count("蘋果"), 1)
        self.assertNotIn("第 2 頁沒有文字", md)  # 第 2 頁有頁碼,只是被去掉,不算沒有文字
        self.assertIn("第 3 頁沒有文字", md)
        self.assertNotIn("\n1\n", md)

    def test_digital_and_cancel(self):
        src = make_digital(os.path.join(self.tmp, "d.pdf"), pages=3)
        md = self.export(src)
        self.assertEqual(md.count("很好用"), 3)
        self.assertNotIn("\xa0", md)
        app = self.app
        out = os.path.join(self.tmp, "cancel.md")

        def cancel_at_once(lab, bar, win):
            return None, 0

        with mock.patch.object(filedialog, "asksaveasfilename", return_value=out), \
                mock.patch.object(app, "make_markdown", cancel_at_once):
            self.assertFalse(app.export_markdown())
        self.assertFalse(os.path.exists(out))


if __name__ == "__main__":
    unittest.main()
