"""檔案相關:開檔失敗不破壞狀態、密碼保護的 PDF、閱讀進度與最近開啟、拖放、處理中的鎖定。"""
import os
import tkinter as tk
import unittest

import pymupdf as fitz

from pdfreader.app import Reader
from pdfreader.config import save_config

from helpers import AppCase, make_digital, make_encrypted, make_mixed


class OpenFailureTests(AppCase):
    def test_bad_file_keeps_current_document(self):
        """打不開的檔案:跳出錯誤,原本開著的檔案與畫面不受影響。"""
        good = make_digital(self.path("good.pdf"))
        a = self.open_app(good)
        bad = self.path("bad.pdf")
        with open(bad, "wb") as fh:
            fh.write(b"this is not a pdf")
        a.load(bad)
        self.assertEqual(self.msgs[-1][0], "error")
        self.assertEqual(os.path.basename(a.path), "good.pdf")
        self.assertEqual(len(a.doc), 1)
        a.set_status()
        a.render()      # 之後正常操作不會出錯


class PasswordTests(AppCase):
    def test_wrong_then_cancel_keeps_current_document(self):
        """密碼輸入錯誤會提示並可重試;按取消就維持原本開著的檔案。"""
        a = self.open_app(make_digital(self.path("good.pdf")))
        enc = make_encrypted(self.path("enc.pdf"))
        self.answers = ["bad", None]           # 第一次打錯,第二次取消
        a.load(enc)
        self.assertEqual(os.path.basename(a.path), "good.pdf")
        self.assertTrue(any(m[0] == "error" and m[1] == "密碼錯誤" for m in self.msgs))
        self.assertIsNone(a.password)

    def test_open_edit_undo_save_keeps_password(self):
        """輸入正確密碼可開啟;改字、復原、存檔都正常,存出來的檔案仍然需要密碼。"""
        a = self.open_app(make_digital(self.path("good.pdf")))
        enc = make_encrypted(self.path("enc.pdf"))
        self.answers = ["bad", "u"]            # 先錯一次再輸入正確密碼
        a.load(enc)
        self.assertEqual(os.path.basename(a.path), "enc.pdf")
        self.assertEqual(a.password, "u")
        self.assertIn("secret", a.doc[0].get_text())
        self.select_chars(0, 0, 5)
        a.color_selection("#d32f2f")            # 修改
        self.assertTrue(a.modified)
        a.undo()                                # 復原要能重新開啟加密的快照
        self.assertIn("secret", a.doc[0].get_text())
        self.select_chars(0, 0, 5)
        a.color_selection("#1565c0")
        self.assertTrue(a.save())
        saved = fitz.open(enc)
        self.assertTrue(saved.needs_pass, "存檔後不能把密碼保護弄掉")
        self.assertTrue(saved.authenticate("u"))
        self.assertIn("secret", saved[0].get_text())


class PositionAndRecentTests(AppCase):
    def test_remember_position_and_recent(self):
        """關閉再開同一份檔案,回到上次的頁面與縮放;最近開啟列出該檔案。"""
        pdf = make_digital(self.path("long.pdf"), pages=30)
        a = self.open_app(pdf)
        a.goto_page(20)
        a.set_zoom(1.5)
        self.root.update()
        page = a.current_page()
        a.save_position()
        save_config(a.cfg)
        self.assertGreaterEqual(page, 19)
        self.root.destroy()             # 模擬「關掉程式再重開」(同時開兩個視窗會讓圖片快取搞混)
        root2 = tk.Tk()
        root2.geometry("1200x700+30+30")
        self.roots.append(root2)
        b = Reader(root2, pdf)
        root2.update()
        self.assertEqual(b.current_page(), page)
        self.assertAlmostEqual(b.zoom, 1.5, places=2)
        self.assertEqual(b.cfg["recent"][0], os.path.abspath(pdf))
        labels = [b.recent_menu.entrycget(i, "label") for i in range(b.recent_menu.index("end") + 1)
                  if b.recent_menu.type(i) != "separator"]
        self.assertTrue(any("long.pdf" in s for s in labels))


class DropTests(AppCase):
    def test_drop_pdf_and_ignore_other(self):
        """拖放:路徑有空格(Windows 會加大括號)可以開;非 PDF 保持原檔並提示。"""
        a = self.open_app(make_digital(self.path("a.pdf")))
        spaced = make_mixed(self.path("my file.pdf"))

        class Ev:
            pass
        e = Ev()
        e.data = "{" + spaced + "}"
        a.on_drop(e)
        self.assertEqual(os.path.basename(a.path), "my file.pdf")
        self.assertEqual(len(a.doc), 2)
        e.data = self.path("notes.txt")
        a.on_drop(e)
        self.assertEqual(os.path.basename(a.path), "my file.pdf")


class BusyTests(AppCase):
    def test_actions_blocked_during_long_job(self):
        """全文簡轉繁進行中:開別的檔、存檔、復原、離開都被擋下,轉換完成後恢復正常。"""
        a = self.open_app(make_digital(self.path("a.pdf"), pages=3))
        other = make_mixed(self.path("other.pdf"))
        seen = {}
        orig = a.convert_page_spans

        def hooked(page):
            res = orig(page)
            if "n" not in seen:
                seen["n"] = 1
                seen["busy"] = a._busy
                a.load(other)          # 使用者在這時想開別的檔
                a.undo()
                a.save()
                a.quit()
            return res
        a.convert_page_spans = hooked
        a.convert_all_pages()
        self.assertTrue(seen["busy"])
        self.assertEqual(os.path.basename(a.path), "a.pdf", "處理中開別的檔應該被擋下")
        self.assertEqual(len(a.doc), 3)
        self.assertTrue(a.modified)
        self.assertFalse(a._busy, "作業結束後要解除鎖定")
        a.convert_page_spans = orig
        a.load(other)                   # 結束後可以正常開檔
        self.assertEqual(os.path.basename(a.path), "other.pdf")


if __name__ == "__main__":
    unittest.main()
