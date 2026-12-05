import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from bilibili_folder_manager import BilibiliFolderManager


class FakePlatform:
    def __init__(self):
        self.folders = {100: {10, 20, 99}, 200: {20}}
        self.events = []
        self.copy_code = 0
        self.copy_noop = False
        self.cancel_code = 0
        self.read_failure = set()

    def get(self, url, *, params, timeout):
        fid = params["media_id"]
        self.events.append(("read", fid))
        if fid in self.read_failure:
            result = {"code": -101}
        else:
            vids = sorted(self.folders[fid])
            start = (params["pn"] - 1) * params["ps"]
            result = {"code": 0, "data": {
                "medias": [{"id": x, "type": 2} for x in vids[start:start + 20]] or None,
                "has_more": len(vids) > start + 20,
            }}
        return SimpleNamespace(json=lambda: result)

    def post(self, url, *, data, timeout):
        ids = {int(s.split(":")[0]) for s in data["resources"].split(",")}
        if url.endswith("/copy"):
            self.events.append(("copy", ids))
            if self.copy_code == 0 and not self.copy_noop:
                self.folders[data["tar_media_id"]].update(ids)
            result = {"code": self.copy_code}
        elif url.endswith("/batch-del"):
            self.events.append(("remove", data["media_id"], ids))
            if self.cancel_code == 0:
                self.folders[data["media_id"]].difference_update(ids)
            result = {"code": self.cancel_code}
        else:
            raise AssertionError(url)
        return SimpleNamespace(json=lambda: result)


class MoveTests(unittest.TestCase):
    def setUp(self):
        self.remote = FakePlatform()
        self.folder_info = [
            {"id": 100, "title": "source", "attr": 1},
            {"id": 200, "title": "target", "attr": 1},
        ]
        self.manager = BilibiliFolderManager.__new__(BilibiliFolderManager)
        self.manager.csrf = "test-only"
        self.manager.sync_client = SimpleNamespace(
            session=self.remote, mid=123, get_favorite_folders=lambda: self.folder_info,
        )
        sleep = patch("bilibili_folder_manager.time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def test_happy_path_and_only_requested_removals(self):
        self.assertTrue(self.manager.batch_move_to_folder(100, 200, [10, 20, 10]))
        self.assertEqual(self.remote.folders, {100: {99}, 200: {10, 20}})
        self.assertIn(("copy", {10}), self.remote.events)
        c = self.remote.events.index(("copy", {10}))
        d = self.remote.events.index(("remove", 100, {10, 20}))
        self.assertIn(("read", 200), self.remote.events[c+1:d])
        self.assertTrue(self.manager.batch_move_to_folder(100, 200, [10, 20]))

    def test_copy_error_preserves_source(self):
        self.remote.copy_code = -101
        self.assertFalse(self.manager.batch_move_to_folder(100, 200, [10]))
        self.assertEqual(self.remote.folders[100], {10, 20, 99})

    def test_success_response_without_copy_preserves_source(self):
        self.remote.copy_noop = True
        self.assertFalse(self.manager.batch_move_to_folder(100, 200, [10]))
        self.assertEqual(self.remote.folders[100], {10, 20, 99})

    def test_read_error_cannot_be_treated_as_empty(self):
        self.remote.read_failure.add(200)
        with self.assertRaisesRegex(RuntimeError, "无法校验"):
            self.manager.batch_move_to_folder(100, 200, [10])
        self.assertFalse(any(event[0] in {"copy", "remove"} for event in self.remote.events))

    def test_public_target_has_no_writes(self):
        self.folder_info[1]["attr"] = 0
        with self.assertRaisesRegex(RuntimeError, "私密"):
            self.manager.batch_move_to_folder(100, 200, [10])
        self.assertFalse(self.remote.events)

    def test_same_folder_and_empty_are_noops(self):
        self.assertTrue(self.manager.batch_move_to_folder(100, 100, [10]))
        self.assertTrue(self.manager.batch_move_to_folder(100, 200, []))
        self.assertFalse(self.remote.events)

    def test_batches_and_second_page(self):
        self.remote.folders = {100: set(range(1, 26)), 200: set()}
        self.assertTrue(self.manager.batch_move_to_folder(100, 200, list(range(1, 26))))
        self.assertEqual(self.remote.folders[100], set())
        self.assertEqual(self.remote.folders[200], set(range(1, 26)))
        chunks = [v[2] for v in self.remote.events if v[0] == "remove"]
        self.assertEqual(list(map(len, chunks)), [20, 5])

    def test_uncertain_removal_reports_failure_but_target_keeps_video(self):
        self.remote.cancel_code = -111
        self.assertFalse(self.manager.batch_move_to_folder(100, 200, [10]))
        self.assertIn(10, self.remote.folders[100])
        self.assertIn(10, self.remote.folders[200])

    def test_restore_does_not_delete_after_failed_copy_or_read(self):
        self.manager.delete_folder = Mock()
        self.remote.copy_noop = True
        self.assertEqual(self.manager.restore_and_delete_folders([100], 200)["deleted_folders"], 0)
        self.remote.read_failure.add(100)
        self.assertEqual(self.manager.restore_and_delete_folders([100], 200)["deleted_folders"], 0)
        self.manager.delete_folder.assert_not_called()


if __name__ == "__main__":
    unittest.main()
