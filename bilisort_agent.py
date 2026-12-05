"""JSON command-line entry point; classification runs in the calling assistant."""
import argparse
from contextlib import redirect_stdout
import hashlib
from itertools import islice
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

import requests
from bilibili_folder_manager import BilibiliFolderManager

MAX_MOVES = 200


def api_get(session, path, **params):
    response = session.get(f"https://api.bilibili.com{path}", params=params, timeout=10)
    response.raise_for_status()
    data = response.json()
    if data.get("code") != 0:
        raise RuntimeError(f"无法读取 B 站数据（{path}，状态 {data.get('code')}）")
    return data.get("data")


def subtitle_excerpt(session, aid, cid, bvid):
    # Never pass credentials to the URL returned by the video endpoint.
    data = api_get(session, "/x/player/v2", aid=aid, cid=cid, bvid=bvid) or {}
    items = (data.get("subtitle") or {}).get("subtitles") or []
    for item in sorted(items, key=lambda x: not str(x.get("lan", "")).startswith(("zh", "ai-zh"))):
        url = item.get("subtitle_url") or ""
        if url.startswith("//"):
            url = "https:" + url
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if (parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443)
                or not (host.endswith(".bilivideo.com") or host.endswith(".hdslb.com") or host.endswith(".bilibili.com"))):
            continue
        with requests.get(url, allow_redirects=False, timeout=10, stream=True) as response:
            if response.status_code != 200:
                continue
            chunks = bytearray()
            for chunk in response.iter_content(chunk_size=65536):
                chunks.extend(chunk)
                if len(chunks) > 2_000_000:
                    return {"status": "too_large"}
        body = json.loads(chunks).get("body") or []
        excerpt = " ".join(str(row.get("content", "")).strip() for row in body).strip()
        if excerpt:
            return {"status": "available", "part": 1, "language": item.get("lan"), "excerpt": excerpt[:3000],
                    "truncated": len(excerpt) > 3000}
    return {"status": "unavailable"}


class Agent:
    def __init__(self, manager):
        self.manager = manager
        self.client = manager.sync_client

    def folders(self):
        raw = self.client.get_favorite_folders()
        if not isinstance(raw, list):
            raise RuntimeError("B 站未返回有效的收藏夹列表")
        return {
            row["id"]: {"id": row["id"], "title": row["title"], "count": row.get("media_count"),
                        "private": type(row.get("attr")) is int and bool(row["attr"] & 1)}
            for row in raw
        }

    def videos(self, folder, limit, offset):
        if folder not in self.folders():
            raise ValueError("未找到自己的源收藏夹")
        rows = (row for row in self.manager.iter_folder_items(folder) if self.manager.is_movable_video(row))
        page = list(islice(rows, offset, offset + limit + 1))
        return {"folder": folder, "offset": offset, "next_offset": offset + limit if len(page) > limit else None,
                "videos": [{"aid": row["id"], "bvid": row.get("bvid"), "title": row.get("title"),
                            "description": str(row.get("intro") or "")[:1000], "saved_at": row.get("fav_time")}
                           for row in page[:limit]]}

    def details(self, aid, subtitles):
        session = self.client.session
        video = api_get(session, "/x/web-interface/view", aid=aid)
        result = {"aid": aid, "bvid": video.get("bvid"), "title": video.get("title"),
                  "description": str(video.get("desc") or "")[:3000], "tags": None}
        try:
            tags = api_get(session, "/x/tag/archive/tags", aid=aid)
            if isinstance(tags, list):
                result["tags"] = [tag["tag_name"] for tag in tags if isinstance(tag.get("tag_name"), str)]
        except (requests.RequestException, RuntimeError, ValueError):
            pass
        if subtitles:
            try:
                result["subtitle"] = (subtitle_excerpt(session, aid, video["cid"], video["bvid"])
                                      if video.get("cid") and video.get("bvid") else {"status": "unavailable"})
            except (requests.RequestException, RuntimeError, ValueError, TypeError, AttributeError):
                result["subtitle"] = {"status": "unavailable"}
        return result

    def preview(self, plan):
        if not isinstance(plan, list) or not 1 <= len(plan) <= MAX_MOVES:
            raise ValueError(f"方案必须含 1 至 {MAX_MOVES} 条移动")
        folders = self.folders()
        source_ids = {}
        seen, moves = set(), []
        for row in plan:
            if not isinstance(row, dict) or set(row) not in (
                    {"source_id", "aid", "target_id"}, {"source_id", "aid", "new_folder"}):
                raise ValueError("每条只能包含 source_id、aid，以及 target_id 或 new_folder")
            src, aid = row["source_id"], row["aid"]
            if type(src) is not int or type(aid) is not int or aid < 1 or src not in folders:
                raise ValueError("源收藏夹或视频编号无效")
            if (src, aid) in seen:
                raise ValueError(f"重复移动：收藏夹 {src}、视频 {aid}")
            seen.add((src, aid))
            if src not in source_ids:
                source_ids[src] = {item["id"]: item.get("title") for item in self.manager.iter_folder_items(src)
                                   if self.manager.is_movable_video(item)}
            if aid not in source_ids[src]:
                raise ValueError(f"视频 {aid} 不在源收藏夹 {src}，请重新预览")
            dest = dict(row)
            dest.update(title=source_ids[src][aid], source=folders[src]["title"])
            if "target_id" in row:
                target = row["target_id"]
                if (type(target) is not int or target == src or target not in folders
                        or not folders[target]["private"]):
                    raise ValueError("目标必须是另一个已确认的自有私密收藏夹")
                dest["target"] = folders[target]["title"]
            else:
                name = row["new_folder"]
                if (not isinstance(name, str) or len(name) > 20 or not name or name != name.strip()
                        or any(ord(c) < 32 for c in name)):
                    raise ValueError("新收藏夹名称须为 1 至 20 个字符，不含控制字符或首尾空格")
                if any(f["title"] == name for f in folders.values()):
                    raise ValueError(f"收藏夹「{name}」已存在，请指定已确认的私密收藏夹 ID")
                dest["target"] = name
            moves.append(dest)
        scope = {"version": 1, "account": str(self.client.mid), "moves": moves}
        digest = hashlib.sha256(json.dumps(scope, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        return {**scope, "preview_id": digest}

    def apply(self, plan, preview_id):
        scope = self.preview(plan)
        if scope["preview_id"] != preview_id:
            raise ValueError("预览编号不匹配，必须重新预览与确认")
        if not self.manager.csrf:
            raise ValueError("登录缺少写入凭证，请重新登录")
        groups = {}
        for row in scope["moves"]:
            key = (row["source_id"], row.get("target_id") or row["new_folder"])
            groups.setdefault(key, []).append(row["aid"])
        created, results = {}, []
        for (source, destination), aids in groups.items():
            target = None
            try:
                if isinstance(destination, str) and destination not in created:
                    folder = self.manager.create_folder(destination, privacy=1, track_created=False,
                                                        reuse_existing=False)
                    if type(folder) is not int or folder < 1:
                        raise RuntimeError("创建收藏夹未获确认")
                    created[destination] = folder
                    current = self.folders().get(folder, {})
                    if not current.get("private") or current.get("title") != destination:
                        raise RuntimeError("新收藏夹名称或私密状态未获确认")
                target = created[destination] if isinstance(destination, str) else destination
                if not self.manager.batch_move_to_folder(source, target, aids):
                    raise RuntimeError("移动未获完整确认")
                results.append({"source_id": source, "target_id": target, "aids": aids, "status": "moved"})
            except Exception:
                results.append({"source_id": source, "target_id": target, "aids": aids,
                                "status": "unconfirmed"})
                return {"status": "incomplete", "created": created, "results": results,
                        "message": "已停止；本组可能部分写入。先重新读取源和目标再出新方案，不盲目重试。"}
        return {"status": "complete", "created": created, "results": results}


def main(argv=None, manager_factory=BilibiliFolderManager):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("login", help="由账号主人手动完成扫码登录")
    commands.add_parser("folders", help="列出自己的收藏夹")
    videos = commands.add_parser("videos", help="读取一个收藏夹的视频")
    videos.add_argument("folder", type=int)
    videos.add_argument("--limit", type=int, default=40)
    videos.add_argument("--offset", type=int, default=0)
    details = commands.add_parser("details", help="查询指定视频的简介、标签和可用字幕")
    details.add_argument("aid", type=int)
    details.add_argument("--subtitles", action="store_true")
    for cmd in ("preview", "apply"):
        sub = commands.add_parser(cmd)
        sub.add_argument("plan", type=Path)
        if cmd == "apply":
            sub.add_argument("--confirm", required=True, help="用户已确认的预览编号")
    args = parser.parse_args(argv)
    try:
        # Suppress legacy progress logs on JSON commands. login is interactive.
        with redirect_stdout(sys.stderr if args.command == "login" else _Quiet()):
            manager = manager_factory(with_classifier=False)
            cookie_jar = manager.sync_client.session.cookies
            for cookie in list(cookie_jar):
                if not cookie.domain:
                    cookie_jar.clear(cookie.domain, cookie.path, cookie.name)
                    cookie_jar.set(cookie.name, cookie.value, domain=".bilibili.com", path=cookie.path, secure=True)
            if args.command == "login":
                if not manager.ensure_login() or not manager.sync_client.check_login():
                    raise ValueError("登录未完成")
                result = {"status": "connected"}
            else:
                if not manager.sync_client.check_login():
                    raise ValueError("在运行此工具的电脑上执行 login，请账号主人扫码")
                agent = Agent(manager)
                if args.command == "folders":
                    result = {"folders": list(agent.folders().values())}
                elif args.command == "videos":
                    if not 1 <= args.limit <= 100 or args.offset < 0:
                        raise ValueError("limit 须为 1 至 100，offset 不得为负")
                    result = agent.videos(args.folder, args.limit, args.offset)
                elif args.command == "details":
                    if args.aid < 1:
                        raise ValueError("aid 须为正整数")
                    result = agent.details(args.aid, args.subtitles)
                else:
                    plan = json.loads(args.plan.read_text(encoding="utf-8"))
                    result = (agent.preview(plan) if args.command == "preview" else agent.apply(plan, args.confirm))
        print(json.dumps(result, ensure_ascii=True))
        return 3 if result.get("status") == "incomplete" else 0
    except (ValueError, OSError, RuntimeError) as exc:
        message = str(exc) if type(exc) in (ValueError, RuntimeError) else "无法读取文件、登录或连接 B 站"
        print(json.dumps({"status": "error", "message": message}))
        return 2
    except Exception:
        print(json.dumps({"status": "error", "message": "B 站返回异常，操作未确认；如已开始执行，请先重新读取。"}))
        return 2


class _Quiet:
    def write(self, value):
        return len(value)

    def flush(self):
        pass


if __name__ == "__main__":
    raise SystemExit(main())
