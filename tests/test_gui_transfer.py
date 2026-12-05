import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app_gui import CuteBiliSortApp


class TransferEntryTests(unittest.TestCase):
    def make_app(self, mode):
        return SimpleNamespace(
            transfer_mode=SimpleNamespace(get=lambda: mode),
            preview_source={"id": 100, "title": "预览时的原收藏夹"},
            categorized_results={"硬件": [{"aid": 123}]},
            sync_btn=Mock(), analyze_btn=Mock(), restore_btn=Mock(),
            status_tip=Mock(), progress_bar=Mock(), log=Mock(),
            user_sync=SimpleNamespace(get_favorite_folders=lambda: [{"id": 200, "title": "硬件"}]),
            folder_manager=Mock(), after=lambda delay, callback: callback(),
        )

    def run_entry(self, app, *, confirmed=True):
        class InlineThread:
            def __init__(self, target, daemon):
                self.run = target

            def start(self):
                self.run()

        with patch("app_gui.threading.Thread", InlineThread), patch("app_gui.messagebox") as dialog:
            dialog.askyesno.return_value = confirmed
            CuteBiliSortApp.start_sync(app)
            return dialog

    def test_move_entry_uses_preview_source_and_reports_partial_failure(self):
        app = self.make_app("move")
        app.folder_manager.batch_move_to_folder.return_value = False
        dialog = self.run_entry(app)
        app.folder_manager.batch_move_to_folder.assert_called_once_with(100, 200, [123])
        app.folder_manager.batch_copy_to_folder.assert_not_called()
        dialog.showwarning.assert_called_once()
        dialog.showinfo.assert_not_called()
        self.assertEqual(app.categorized_results, {})

    def test_copy_entry_remains_available(self):
        app = self.make_app("copy")
        self.run_entry(app)
        app.folder_manager.batch_copy_to_folder.assert_called_once_with(100, 200, [123])
        app.folder_manager.batch_move_to_folder.assert_not_called()

    def test_move_needs_confirmation(self):
        app = self.make_app("move")
        self.run_entry(app, confirmed=False)
        self.assertFalse(app.folder_manager.mock_calls)
