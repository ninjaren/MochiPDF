"""刪除頁面的測試。"""
import unittest
from tkinter import messagebox
from unittest import mock

from helpers import AppCase, fitz


def make_book(path):
    """4 頁,有兩層目錄,第 1 頁有一個連到第 2 頁的連結。"""
    d = fitz.open()
    for i in range(4):
        d.new_page().insert_text((72, 100), f"PAGE{i + 1}", fontsize=20)
    d.set_toc([[1, "A", 1], [1, "B", 2], [2, "B1", 2], [2, "B2", 3], [1, "C", 4]])
    d[0].insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(0, 0, 50, 50), "page": 1})
    d.save(path)
    return path


def texts(doc):
    return [p.get_text().strip() for p in doc]


class DeletePageTest(AppCase):
    def open_book(self):
        return self.open_app(make_book(self.path("book.pdf")))

    def delete(self, app, i, answer=True):
        with mock.patch.object(messagebox, "askyesno", return_value=answer) as ask:
            return app.delete_page(i), ask

    def test_delete_save_and_undo(self):
        app = self.open_book()
        ok, ask = self.delete(app, 1)
        self.assertTrue(ok)
        self.assertIn("第 2 頁", ask.call_args[0][1])
        self.assertTrue(app.modified)
        self.assertEqual(texts(app.doc), ["PAGE1", "PAGE3", "PAGE4"])
        self.assertEqual(len(app.dims), 3)
        self.assertEqual(len(app.offsets), 3)
        self.assertEqual(app.page_total.cget("text"), "/ 3")
        self.assertEqual([t[:3] for t in app.doc.get_toc()], [[1, "A", 1], [1, "B2", 2], [1, "C", 3]])
        self.assertEqual(app.doc[0].get_links(), [])

        app.save()
        with fitz.open(app.path) as saved:
            self.assertEqual(texts(saved), ["PAGE1", "PAGE3", "PAGE4"])

        app.undo()
        self.assertEqual(texts(app.doc), ["PAGE1", "PAGE2", "PAGE3", "PAGE4"])
        self.assertEqual(len(app.doc.get_toc()), 5)
        self.assertEqual(app.page_total.cget("text"), "/ 4")

    def test_cancel_and_keep_one_page(self):
        app = self.open_book()
        ok, _ = self.delete(app, 0, answer=False)
        self.assertFalse(ok)
        self.assertEqual((len(app.doc), app.modified, len(app.undo_stack)), (4, False, 0))
        for _ in range(3):
            self.assertTrue(self.delete(app, len(app.doc) - 1)[0])
        ok, ask = self.delete(app, 0)
        self.assertFalse(ok)
        ask.assert_not_called()
        self.assertEqual(texts(app.doc), ["PAGE1"])

    def test_current_page_and_right_click_target(self):
        app = self.open_book()
        app.goto_page(2)
        self.root.update()
        with mock.patch.object(messagebox, "askyesno", return_value=True):
            app.delete_current_page()
        self.assertEqual(texts(app.doc), ["PAGE1", "PAGE2", "PAGE4"])

        app.goto_page(0)
        self.root.update()
        mid = app.canvas.winfo_width() / 2
        y = app.offsets[0] - app.canvas.canvasy(0) + 20
        self.assertEqual(app.page_at(mid, y), 0)
        self.assertIsNone(app.page_at(2, y))                       # 頁面左邊的空白
        self.assertIsNone(app.page_at(mid, app.offsets[0] - 3))    # 第 1 頁上方的間距

    def test_blocked_while_busy(self):
        app = self.open_book()
        app._busy = True
        ok, ask = self.delete(app, 0)
        self.assertFalse(ok)
        ask.assert_not_called()
        app._busy = False


if __name__ == "__main__":
    unittest.main()
