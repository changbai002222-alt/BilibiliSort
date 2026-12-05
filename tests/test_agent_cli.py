import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import requests
from bilisort_agent import Agent, main, subtitle_excerpt
from bilibili_folder_manager import BilibiliFolderManager
from test_favorite_move import FakePlatform


class AgentCLI(unittest.TestCase):
    def setUp(self):
        self.folders = [{"id": 1, "title": "默认收藏夹", "attr": 0},
                        {"id": 2, "title": "工程", "attr": 1},
                        {"id": 3, "title": "公开", "attr": 0}]
        self.manager = Mock(csrf="test-only")
        self.manager.sync_client = SimpleNamespace(
            mid=123, check_login=Mock(return_value=True),
            session=requests.Session(), get_favorite_folders=lambda: self.folders,
        )
        self.manager.iter_folder_items.side_effect = lambda folder: iter([
            {"id": 10, "title": "ESP32 实作", "bvid": "BVexample01", "type": 2},
            {"id": 77, "title": "已失效视频", "type": 2},
            {"id": 20, "title": "字幕视频", "type": 2},
        ] if folder == 1 else [])
        self.manager.is_movable_video.side_effect = lambda row: row["title"] != "已失效视频"
        self.agent = Agent(self.manager)
        self.plan = [{"source_id": 1, "aid": 10, "target_id": 2}]

    def cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(args, manager_factory=lambda **_: self.manager)
        return code, json.loads(out.getvalue())

    def test_read_video_page(self):
        code, result = self.cli("videos", "1", "--limit", "1")
        self.assertEqual((code, result["next_offset"], result["videos"][0]["aid"]), (0, 1, 10))
        code, result = self.cli("videos", "1", "--limit", "1", "--offset", "1")
        self.assertEqual((code, result["next_offset"], result["videos"][0]["aid"]), (0, None, 20))
        self.manager.batch_move_to_folder.assert_not_called()

    def test_cli_preview_then_apply(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "plan.json"
            path.write_text(json.dumps(self.plan), encoding="utf-8")
            code, preview = self.cli("preview", str(path))
            self.assertEqual(code, 0)
            self.assertEqual(preview["moves"][0]["target"], "工程")
            self.manager.batch_move_to_folder.assert_not_called()
            self.assertEqual(self.cli("apply", str(path), "--confirm", "incorrect")[0], 2)
            self.manager.batch_move_to_folder.assert_not_called()
            self.assertEqual(self.cli("apply", str(path), "--confirm", preview["preview_id"])[0], 0)
            self.manager.batch_move_to_folder.assert_called_once_with(1, 2, [10])

    def test_plan_rejects_public_target_duplicate_and_invalid_video(self):
        for plan in ([dict(self.plan[0], target_id=3)], self.plan * 2, [dict(self.plan[0], aid=77)]):
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                self.agent.preview(plan)
        self.manager.create_folder.assert_not_called()
        self.manager.batch_move_to_folder.assert_not_called()

    @patch("bilibili_folder_manager.time.sleep")
    def test_apply_through_real_shared_move_logic(self, sleep):
        platform = FakePlatform()
        manager = BilibiliFolderManager.__new__(BilibiliFolderManager)
        manager.csrf = "test-only"
        manager.sync_client = SimpleNamespace(
            mid=123, session=platform, get_favorite_folders=lambda: [
                {"id": 100, "title": "默认收藏夹", "attr": 0},
                {"id": 200, "title": "硬件", "attr": 1},
            ],
        )
        agent = Agent(manager)
        plan = [{"source_id": 100, "aid": 10, "target_id": 200}]
        preview = agent.preview(plan)
        self.assertNotIn(("copy", {10}), platform.events)
        result = agent.apply(plan, preview["preview_id"])
        self.assertEqual(result["status"], "complete")
        self.assertEqual(platform.folders, {100: {20, 99}, 200: {10, 20}})

    def test_changed_account_or_stale_plan_rejected(self):
        digest = self.agent.preview(self.plan)["preview_id"]
        self.manager.sync_client.mid = 124
        with self.assertRaisesRegex(ValueError, "编号"):
            self.agent.apply(self.plan, digest)
        self.manager.sync_client.mid = 123
        self.manager.iter_folder_items.side_effect = lambda _: iter([])
        with self.assertRaisesRegex(ValueError, "不在"):
            self.agent.apply(self.plan, digest)
        self.manager.batch_move_to_folder.assert_not_called()

    def test_new_private_folder_before_move(self):
        plan = [{"source_id": 1, "aid": 10, "new_folder": "硬件实作"}]
        preview = self.agent.preview(plan)
        def create(name, **kwargs):
            self.folders.append({"id": 5, "title": name, "attr": 1})
            return 5
        self.manager.create_folder.side_effect = create
        result = self.agent.apply(plan, preview["preview_id"])
        self.assertEqual(result["created"], {"硬件实作": 5})
        self.manager.create_folder.assert_called_once_with("硬件实作", privacy=1,
                                                            track_created=False, reuse_existing=False)
        self.manager.batch_move_to_folder.assert_called_once_with(1, 5, [10])

    def test_created_public_folder_stops_without_moving(self):
        plan = [{"source_id": 1, "aid": 10, "new_folder": "硬件实作"}]
        preview = self.agent.preview(plan)
        def create(name, **kwargs):
            self.folders.append({"id": 5, "title": name, "attr": 0})
            return 5
        self.manager.create_folder.side_effect = create
        self.assertEqual(self.agent.apply(plan, preview["preview_id"])["status"], "incomplete")
        self.manager.batch_move_to_folder.assert_not_called()
        self.manager.delete_folder.assert_not_called()

    def test_unconfirmed_batch_stops_subsequent_writes(self):
        plan = self.plan + [{"source_id": 1, "aid": 20, "new_folder": "未创建"}]
        digest = self.agent.preview(plan)["preview_id"]
        self.manager.batch_move_to_folder.return_value = False
        result = self.agent.apply(plan, digest)
        self.assertEqual(result["status"], "incomplete")
        self.manager.create_folder.assert_not_called()

    @patch("bilisort_agent.requests.get")
    @patch("bilisort_agent.api_get")
    def test_subtitles_do_not_follow_foreign_url_or_forward_credentials(self, api, get):
        api.return_value = {"subtitle": {"subtitles": [
            {"lan": "zh", "subtitle_url": "https://foreign.invalid/"},
            {"lan": "en", "subtitle_url": "//cdn.hdslb.com/example"},
        ]}}
        response = get.return_value.__enter__.return_value
        response.status_code = 200
        response.iter_content.return_value = [b'{"body":[{"content":"hello"}]}']
        self.assertEqual(subtitle_excerpt(self.manager.sync_client.session, 10, 1, "BV")["excerpt"], "hello")
        get.assert_called_once_with("https://cdn.hdslb.com/example", allow_redirects=False, timeout=10, stream=True)


if __name__ == "__main__":
    unittest.main()
