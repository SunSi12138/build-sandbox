#!/usr/bin/env python3
"""Exercise a copied NativeAOT executable using only Python's standard library.

The executable runs beside a new temporary data directory, from a different CWD.
The script never points the application at an existing or user-owned database.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import datetime as dt
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile


# A complete 8 x 4 JPEG, generated once for this test. No image package is needed
# on the machine running the integration tests.
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/"
    "2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/"
    "wAARCAAEAAgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/"
    "8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDGooorM+PP/9k="
)


class SmokeFailure(AssertionError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeFailure(message)


def ids(items: list[dict]) -> set[str]:
    return {item["id"] for item in items}


def day(value: dt.date) -> str:
    return value.isoformat()


def database_rows(path: Path) -> dict:
    # Inspect a private copy, including WAL commits. A just-restored WAL-mode
    # database can lack sidecars; read-only opening it fails on some SQLite
    # builds. Never create inspection sidecars beside the live database.
    with tempfile.TemporaryDirectory(prefix="hbtool-test-snapshot-") as temporary:
        snapshot = Path(temporary) / "app.db"
        for suffix in ("", "-wal", "-journal"):
            source = Path(str(path) + suffix)
            if source.exists():
                shutil.copy2(source, Path(str(snapshot) + suffix))
        with contextlib.closing(sqlite3.connect(snapshot)) as database:
            tables = [row[0] for row in database.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            return {
                table: database.execute('SELECT * FROM "' + table.replace('"', '""') + '" ORDER BY 1').fetchall()
                for table in tables
            }


class ApiSmoke:
    def __init__(self, executable: Path, work_root: Path | None, timeout: float):
        self.temp = Path(tempfile.mkdtemp(prefix="street-eco-api-smoke-", dir=work_root)).resolve()
        self.install = self.temp / "application"
        self.install.mkdir()
        self.executable = self.install / executable.name
        shutil.copy2(executable, self.executable)
        self.cwd = self.temp / "unrelated-working-directory"
        self.cwd.mkdir()
        self.data = self.install / "data"
        self.log_path = self.temp / "server.log"
        self.log = self.log_path.open("ab", buffering=0)
        self.process: subprocess.Popen | None = None
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.timeout = timeout
        self.skip_listening = False
        self.origin = ""
        self.report = {"platform": sys.platform, "executable": executable.name, "cases": [], "requests": [], "processes": [], "passed": False}
        public = self.install / "wwwroot"
        (public / "_nuxt").mkdir(parents=True)
        for filename in ("index.html", "200.html", "404.html"):
            (public / filename).write_text("<!doctype html><html lang=zh-CN><body>API smoke fixture</body></html>", encoding="utf-8")
        (public / "_nuxt" / "smoke.0123456789.js").write_text("console.log('local fixture');", encoding="utf-8")

    def start(self, seed: bool = False, *, listen: list[str] | None = None, host: str = "127.0.0.1") -> None:
        require(self.process is None, "A previous test server is still running")
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.origin = f"http://{host}:{port}"
        command = [str(self.executable), "--no-browser", "--port", str(port)]
        for address in listen or []:
            command.extend(["--listen", address])
        if seed:
            command.append("--seed-demo")
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        self.process = subprocess.Popen(command, cwd=self.cwd, stdout=self.log, stderr=subprocess.STDOUT, creationflags=flags)
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise SmokeFailure(f"Server exited during startup ({self.process.returncode}); see server.log")
            try:
                self.bootstrap = self.json("GET", "/api/bootstrap")
                self.today = dt.date.fromisoformat(self.bootstrap["today"])
                self.report["processes"].append({"pid": self.process.pid, "origin": self.origin, "seedDemo": seed})
                return
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
                time.sleep(0.1)
        raise SmokeFailure("Server did not become ready within the startup timeout")

    def stop(self) -> None:
        if self.process is None:
            return
        process = self.process
        try:
            if process.poll() is None:
                process.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
                process.wait(timeout=15)
            require(process.returncode == 0, f"Server did not shut down cleanly: {process.returncode}")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            self.process = None

    def request(self, method: str, path: str, body=None, *, raw: bytes | None = None, content_type="application/json", expected=(200,)):
        require(path.startswith("/") and not path.startswith("//"), "Test requests must remain on the temporary local server")
        require(body is None or raw is None, "A test request cannot have both JSON and raw bytes")
        data = raw if raw is not None else (json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None)
        request = urllib.request.Request(self.origin + path, data=data, method=method, headers={"Content-Type": content_type})
        started = time.monotonic()
        try:
            response = self.opener.open(request, timeout=20)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            status, headers, payload = response.status, dict(response.headers.items()), response.read()
        self.report["requests"].append({"method": method, "path": path, "status": status, "ms": round((time.monotonic() - started) * 1000)})
        allowed = (expected,) if isinstance(expected, int) else expected
        if status not in allowed:
            raise SmokeFailure(f"{method} {path}: expected {allowed}, got {status}: {payload[:800].decode('utf-8', errors='replace')}")
        return headers, payload

    def json(self, method: str, path: str, body=None, **kwargs):
        _, payload = self.request(method, path, body, **kwargs)
        return json.loads(payload) if payload else None

    def case(self, name: str, action) -> None:
        started = time.monotonic()
        item = {"name": name, "passed": False}
        self.report["cases"].append(item)
        print(f"RUN {name}", flush=True)
        try:
            action()
            item["passed"] = True
            print(f"PASS {name}", flush=True)
        except Exception as error:
            item["failure"] = str(error)
            raise
        finally:
            item["seconds"] = round(time.monotonic() - started, 3)

    def fingerprint(self, photo_root: Path | None = None) -> dict:
        photo_root = photo_root or (self.install / "photos")
        return {
            "database": database_rows(self.data / "app.db"),
            "attachments": {path.relative_to(self.install / "attachments").as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                            for path in sorted((self.install / "attachments").rglob("*")) if path.is_file()},
            "photos": {path.relative_to(photo_root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                       for path in sorted(photo_root.rglob("*")) if path.is_file()},
        }

    def sql_rows(self, statement: str, parameters=()) -> list:
        with contextlib.closing(sqlite3.connect(self.data / "app.db")) as database:
            return database.execute(statement, parameters).fetchall()

    def point_body(self, name: str, frequency="irregular", disabled=False) -> dict:
        return {"name": name, "communityId": self.community["id"], "typeId": self.point_type["id"],
                "address": "测试路 88 号", "contact": "测试联系人", "phone": "13800000000", "frequency": frequency,
                "notes": "仅供自动验收", "disabled": disabled}

    def create_point(self, name: str, frequency="irregular", disabled=False) -> dict:
        return self.json("POST", "/api/points", self.point_body(name, frequency, disabled), expected=201)

    def inspection_body(self, point_id: str, *, date: dt.date | None = None, issues=None, photo_ids=None) -> dict:
        return {"pointId": point_id, "date": day(date or self.today), "inspector": "测试排查人", "result": "issues" if issues else "normal",
                "notes": "手机排查自动验收", "noticeNumber": "测试编号 O'Brien 001", "issues": issues or [], "photoIds": photo_ids or []}

    def create_inspection(self, point_id: str, **kwargs) -> dict:
        return self.json("POST", "/api/inspections", self.inspection_body(point_id, **kwargs), expected=201)

    def issue_body(self, description: str, deadline: dt.date, photo_ids=None, responsible=None) -> dict:
        return {"description": description, "requirement": "清理并拍照反馈", "deadline": day(deadline), "photoIds": photo_ids or [], "responsibleUnit": responsible, "issueTypeId": self.bootstrap["issueTypes"][0]["id"]}

    def upload(self, phase="site") -> dict:
        photo = self.json("PUT", "/api/photos?" + urllib.parse.urlencode({"phase": phase}), raw=JPEG, content_type="image/jpeg", expected=(200, 201))
        require((photo["width"], photo["height"]) == (8, 4), "Server did not parse the JPEG SOF dimensions")
        require(bool(photo["id"]), "The server did not assign a photo ID")
        headers, payload = self.request("GET", "/photos/" + photo["id"])
        require(headers.get("Content-Type", "").startswith("image/jpeg") and payload == JPEG, "Photo response changed the stored JPEG bytes or media type")
        return photo

    def reject_oversized_photo(self) -> None:
        # Kestrel correctly rejects a declared oversized body before reading it.
        # urllib would still transmit 10 MB and can hit BrokenPipe before seeing
        # the 413 response. Expect/continue lets us inspect the rejection itself.
        origin = urllib.parse.urlsplit(self.origin)
        started = time.monotonic()
        with contextlib.closing(http.client.HTTPConnection(origin.hostname, origin.port, timeout=20)) as connection:
            connection.putrequest("PUT", "/api/photos?phase=site")
            connection.putheader("Content-Type", "image/jpeg")
            connection.putheader("Content-Length", str(10 * 1024 * 1024 + 1))
            connection.putheader("Expect", "100-continue")
            connection.endheaders()
            response = connection.getresponse()
            payload = response.read()
            self.report["requests"].append({"method": "PUT", "path": "/api/photos?phase=site", "status": response.status,
                                            "declaredBytes": 10 * 1024 * 1024 + 1, "ms": round((time.monotonic() - started) * 1000)})
            require(response.status == 413, "Oversized photo must be rejected before its body is transmitted: " + payload[:500].decode("utf-8", errors="replace"))

    def test_startup_and_settings(self) -> None:
        require((self.data / "app.db").is_file(), "Database was not created next to the copied executable")
        require(not (self.cwd / "data").exists(), "Database incorrectly depends on the current working directory")
        require(self.sql_rows("PRAGMA journal_mode")[0][0].lower() == "wal", "WAL mode is not enabled")
        require(self.sql_rows("PRAGMA user_version")[0][0] == 7, "Current schema was not initialized")
        require(self.sql_rows("PRAGMA application_id")[0][0] == 1397048143, "Database application identifier is missing")
        require({"餐饮油烟", "工地扬尘", "河道水体", "垃圾堆放", "小散乱污", "其他"}.issubset({row["name"] for row in self.bootstrap["pointTypes"]}), "Default point types are incomplete")
        self.settings = {"streetName": "测试街道 O'Brien", "issuingUnit": "生态环境办公室", "defaultInspector": "默认排查员",
                         "noticeTemplate": "经{日期}对{点位}排查：\n{问题}\n请于{期限}前完成整改。", "jpegQuality": 75}
        self.json("PUT", "/api/settings", self.settings)
        require(self.json("GET", "/api/settings") == self.settings, "Settings did not persist exact Unicode/template content")
        self.json("PUT", "/api/settings", {**self.settings, "jpegQuality": 101}, expected=400)
        require(self.json("GET", "/api/settings") == self.settings, "Invalid settings mutated valid data")
        for filename in ("/", "/index.html", "/200.html", "/404.html"):
            headers, payload = self.request("GET", filename)
            require(b"API smoke fixture" in payload, "Static files are not read from AppContext.BaseDirectory/wwwroot")
            require("no-cache" in headers.get("Cache-Control", "") or "no-store" in headers.get("Cache-Control", ""), "HTML must not be cached")
        headers, _ = self.request("GET", "/_nuxt/smoke.0123456789.js")
        require("immutable" in headers.get("Cache-Control", ""), "Hashed frontend resources must use immutable caching")
        self.json("GET", "/api/does-not-exist", expected=404)

    def test_dictionaries_and_points(self) -> None:
        self.community = self.json("POST", "/api/communities", {"name": "测试社区", "title": "测试社区居民委员会"}, expected=201)
        self.point_type = self.json("POST", "/api/point-types", {"name": "测试点位类别"}, expected=201)
        self.json("PUT", "/api/communities/" + self.community["id"], {"name": "测试社区修订", "title": "测试社区居民委员会修订"})
        self.community = next(row for row in self.json("GET", "/api/communities") if row["id"] == self.community["id"])
        self.json("PUT", "/api/point-types/" + self.point_type["id"], {"name": "测试点位类别修订"})
        self.point_type = next(row for row in self.json("GET", "/api/point-types") if row["id"] == self.point_type["id"])
        require(self.community["name"].endswith("修订") and self.point_type["name"].endswith("修订"), "Dictionary updates were not visible")
        self.point = self.create_point("测试点位 O'Brien")
        for path in ("/api/communities/" + self.community["id"], "/api/point-types/" + self.point_type["id"]):
            self.json("DELETE", path + "?confirm=true", expected=409)
        detail = self.json("GET", "/api/points/" + self.point["id"])
        require(detail["point"]["name"] == self.point["name"] and detail["inspections"] == [], "Point detail is inconsistent")
        query = urllib.parse.urlencode({"q": "O'Brien", "communityId": self.community["id"], "typeId": self.point_type["id"]})
        require(ids(self.json("GET", "/api/points?" + query)["items"]) == {self.point["id"]}, "Combined point filters failed")
        injection = urllib.parse.urlencode({"q": "' OR 1=1 --"})
        require(self.json("GET", "/api/points?" + injection)["items"] == [], "Search text was interpreted as SQL")
        body = self.point_body("测试点位停用", disabled=True)
        self.json("PUT", "/api/points/" + self.point["id"], body)
        require(self.point["id"] not in ids(self.json("GET", "/api/points")["items"]), "Disabled points leaked into the default list")
        require(self.point["id"] in ids(self.json("GET", "/api/points?disabled=true")["items"]), "Disabled filter omitted the point")
        self.json("POST", "/api/inspections", self.inspection_body(self.point["id"]), expected=409)
        self.json("PUT", "/api/points/" + self.point["id"], self.point_body("测试点位 O'Brien"))
        unused = self.create_point("测试可删除点位")
        self.json("DELETE", "/api/points/" + unused["id"], expected=400)
        self.json("DELETE", "/api/points/" + unused["id"] + "?confirm=true", expected=(200, 204))
        self.json("GET", "/api/points/" + unused["id"], expected=404)
        for collection, body in (("communities", {"name": "测试可删除社区", "title": "测试居委会"}), ("point-types", {"name": "测试可删除类别"})):
            item = self.json("POST", "/api/" + collection, body, expected=201)
            self.json("DELETE", "/api/" + collection + "/" + item["id"], expected=400)
            self.json("DELETE", "/api/" + collection + "/" + item["id"] + "?confirm=true", expected=(200, 204))
            require(item["id"] not in ids(self.json("GET", "/api/" + collection)), "Dictionary deletion did not persist")

    def test_inspections_and_photos(self) -> None:
        self.normal_photo = self.upload()
        self.normal = self.create_inspection(self.point["id"], photo_ids=[self.normal_photo["id"]])
        require(self.normal["inspection"]["result"] == "normal" and self.normal["issues"] == [], "A normal inspection must still produce a complete record")
        require(self.normal_photo["id"] in ids(self.normal["photos"]), "Inspection-level photo was not associated")
        self.json("DELETE", "/api/points/" + self.point["id"] + "?confirm=true", expected=409)
        self.json("PUT", "/api/photos?phase=site", raw=b"not-a-jpeg", content_type="image/jpeg", expected=400)
        self.json("PUT", "/api/photos?phase=unknown", raw=JPEG, content_type="image/jpeg", expected=400)
        self.reject_oversized_photo()
        before = self.fingerprint()
        self.json("POST", "/api/inspections", self.inspection_body(self.point["id"], date=self.today + dt.timedelta(days=1)), expected=400)
        empty_issues = {**self.inspection_body(self.point["id"]), "result": "issues"}
        self.json("POST", "/api/inspections", empty_issues, expected=400)
        invalid_normal = self.inspection_body(self.point["id"], issues=[self.issue_body("不应保存", self.today)])
        invalid_normal["result"] = "normal"
        self.json("POST", "/api/inspections", invalid_normal, expected=400)
        require(self.fingerprint() == before, "Rejected inspections left partial data")
        photos = [self.upload(), self.upload(), self.upload()]
        self.multi = self.create_inspection(self.point["id"], photo_ids=[photos[0]["id"]], issues=[
            self.issue_body("测试垃圾堆放", self.today - dt.timedelta(days=1), [photos[1]["id"]]),
            self.issue_body("测试油烟净化", self.today + dt.timedelta(days=2), [photos[2]["id"]], "明确责任单位")])
        require(self.multi["inspection"]["issueCount"] == 2 and len(self.multi["issues"]) == 2, "Multi-issue inspection did not commit all issues")
        require(self.multi["issues"][0]["responsibleUnit"] == self.community["name"], "Responsible unit did not default to the community")
        require(self.multi["issues"][1]["responsibleUnit"] == "明确责任单位", "Explicit responsible unit was lost")
        require({photo["id"] for photo in photos}.issubset(ids(self.multi["photos"])), "The inspection detail did not include its problem photos")
        for issue, photo in zip(self.multi["issues"], photos[1:]):
            require(photo["id"] in ids(self.json("GET", "/api/issues/" + issue["id"])["photos"]), "A problem photo was associated with the wrong issue")
        unattached = self.upload()
        before = self.fingerprint()
        partial = self.inspection_body(self.point["id"], issues=[self.issue_body("应回滚", self.today, [unattached["id"]]), self.issue_body("不存在照片", self.today, ["0" * 32])])
        self.json("POST", "/api/inspections", partial, expected=(400, 404, 409))
        require(self.fingerprint() == before, "An invalid later photo left an inspection, issue or earlier photo association committed")
        self.json("POST", "/api/inspections", self.inspection_body(self.point["id"], photo_ids=[self.normal_photo["id"]]), expected=(400, 409))
        require(self.fingerprint() == before, "Reusing an associated photo corrupted its first association")
        self.json("PUT", "/api/points/" + self.point["id"], self.point_body("测试点位已更名"))
        self.json("PUT", "/api/communities/" + self.community["id"], {"name": "测试社区再更名", "title": "测试社区新抬头"})
        historic = self.json("GET", "/api/inspections/" + self.multi["inspection"]["id"])["inspection"]
        require(historic["pointName"] == self.point["name"] and historic["communityTitle"] == self.community["title"], "Editing current dictionaries changed historical evidence")
        self.community = next(row for row in self.json("GET", "/api/communities") if row["id"] == self.community["id"])
        self.json("DELETE", "/api/photos/" + unattached["id"], expected=400)
        self.json("DELETE", "/api/photos/" + unattached["id"] + "?confirm=true", expected=(200, 204))
        self.request("GET", "/photos/" + unattached["id"], expected=404)

    def test_state_transitions(self) -> None:
        first, second = self.multi["issues"]
        prefix = "/api/issues/" + first["id"]
        self.json("POST", prefix + "/review", {"date": day(self.today), "conclusion": "不可跳过社区反馈"}, expected=409)
        after = self.upload("after")
        feedback = self.json("POST", prefix + "/feedback", {"date": day(self.today), "notes": "已清理完成", "photoIds": [after["id"]]})
        require(feedback["issue"]["status"] == "feedback" and feedback["issue"]["feedbackDate"] == day(self.today), "Feedback did not update status and date")
        require(after["id"] in ids(feedback["photos"]), "After photo was not associated")
        self.json("POST", prefix + "/feedback", {"date": day(self.today), "notes": "重复反馈"}, expected=409)
        edited_issue = self.json("PUT", prefix, self.issue_body("已编辑的反馈问题", self.today, responsible=self.community["name"]))
        require(edited_issue["issue"]["status"] == "feedback" and edited_issue["issue"]["description"] == "已编辑的反馈问题",
                "Editing a problem after feedback must not reset its workflow status")
        feedback_action = feedback["actions"][-1]["id"]
        corrected = self.json("PUT", prefix + "/actions/" + feedback_action, {
            "date": day(self.today), "notes": "修改后的整改反馈", "photoIds": [after["id"]]
        })
        require(corrected["issue"]["feedbackNotes"] == "修改后的整改反馈" and
                corrected["actions"][-1]["notes"] == "修改后的整改反馈" and
                after["id"] in ids(corrected["actions"][-1]["photos"]),
                "Editing feedback must update the current summary and preserve linked photos")
        self.json("PUT", prefix + "/actions/" + feedback_action, {
            "date": day(self.today + dt.timedelta(days=1)), "notes": "未来日期"
        }, expected=400)
        self.json("PUT", prefix + "/actions/" + "0" * 32, {
            "date": day(self.today), "notes": "不存在的记录"
        }, expected=404)
        before = self.fingerprint()
        self.json("POST", prefix + "/review", {"date": day(self.today - dt.timedelta(days=1)), "conclusion": "日期错误"}, expected=400)
        require(self.fingerprint() == before, "Invalid review date changed the issue")
        closed = self.json("POST", prefix + "/review", {"date": day(self.today), "conclusion": "现场复查整改到位", "photoIds": []})
        require(closed["issue"]["status"] == "closed" and closed["issue"]["closedDate"] == day(self.today), "Review without photos must close the issue")
        review_action = closed["actions"][-1]["id"]
        corrected_review = self.json("PUT", prefix + "/actions/" + review_action, {
            "date": day(self.today), "notes": "复查确认已整改完成", "photoIds": []
        })
        require(corrected_review["issue"]["status"] == "closed" and
                corrected_review["issue"]["reviewConclusion"] == "复查确认已整改完成" and
                corrected_review["actions"][-1]["notes"] == "复查确认已整改完成",
                "Editing review must update the active closure without reopening the issue")
        self.json("PUT", prefix + "/actions/" + review_action, {
            "date": day(self.today + dt.timedelta(days=1)), "notes": "无效复查日期"
        }, expected=400)
        self.json("POST", prefix + "/review", {"date": day(self.today), "conclusion": "重复闭环"}, expected=409)
        returned = self.json("POST", prefix + "/return", {"reason": "需要补充清理"})
        require(returned["issue"]["status"] == "pending", "Return did not move the issue back to pending")
        for field in ("feedbackDate", "reviewDate", "closedDate"):
            require(returned["issue"][field] is None, "Return retained a stale current-round date: " + field)
        require(returned["issue"]["feedbackNotes"] == "" and returned["issue"]["reviewConclusion"] == "", "Return retained stale current-round text")
        require([action["kind"] for action in returned["actions"]] == ["feedback", "review", "return"], "Returning an issue lost audit history")
        require(after["id"] in ids(returned["photos"]), "Returning an issue deleted historical evidence photos")
        historic = self.json("PUT", prefix + "/actions/" + feedback_action, {
            "date": day(self.today), "notes": "补充旧轮整改说明"
        })
        require(historic["issue"]["status"] == "pending" and historic["issue"]["feedbackNotes"] == "" and
                historic["actions"][0]["notes"] == "补充旧轮整改说明",
                "Editing a historical action must not overwrite the reset current-round summary")
        self.json("PUT", prefix + "/actions/" + returned["actions"][-1]["id"], {
            "date": day(self.today), "notes": "不得修改退回"
        }, expected=409)
        self.json("POST", prefix + "/return", {}, expected=409)
        prefix = "/api/issues/" + second["id"]
        wrong_phase = self.upload("site")
        before = self.fingerprint()
        self.json("POST", prefix + "/feedback", {"date": day(self.today), "notes": "错误相位", "photoIds": [wrong_phase["id"]]}, expected=(400, 409))
        require(self.fingerprint() == before, "A wrong-phase photo left an action or status update committed")
        after2, review_photo = self.upload("after"), self.upload("review")
        self.json("POST", prefix + "/feedback", {"date": day(self.today), "notes": "已落实", "photoIds": [after2["id"]]})
        closed2 = self.json("POST", prefix + "/review", {"date": day(self.today), "conclusion": "复查合格", "photoIds": [review_photo["id"]]})
        require(closed2["issue"]["status"] == "closed" and review_photo["id"] in ids(closed2["photos"]), "Review photo was not retained on closure")
        replacement_photo = self.upload("review")
        latest_review = closed2["actions"][-1]["id"]
        updated = self.json("PUT", prefix + "/actions/" + latest_review, {
            "date": day(self.today), "notes": "复查补充照片", "photoIds": [replacement_photo["id"]]
        })
        require(replacement_photo["id"] in ids(updated["photos"]) and
                review_photo["id"] not in ids(updated["photos"]) and
                updated["issue"]["reviewConclusion"] == "复查补充照片",
                "Editing review photos must replace attachments and synchronize the summary")
        self.request("GET", "/photos/" + review_photo["id"], expected=404)
        changed_before = self.fingerprint()
        self.json("PUT", "/api/issues/" + first["id"] + "/actions/" + latest_review, {
            "date": day(self.today), "notes": "跨问题关联"
        }, expected=404)
        require(self.fingerprint() == changed_before, "Cross-issue action edit changed stored data")

    def test_dashboard(self) -> None:
        baseline = self.json("GET", "/api/dashboard")
        starts = {"weekly": self.today - dt.timedelta(days=self.today.weekday()), "monthly": self.today.replace(day=1),
                  "quarterly": self.today.replace(month=((self.today.month - 1) // 3) * 3 + 1, day=1)}
        due_points, satisfied_points = set(), set()
        for frequency, start in starts.items():
            missed = self.create_point("测试超周期-" + frequency, frequency)
            current = self.create_point("测试本周期-" + frequency, frequency)
            self.create_inspection(missed["id"], date=start - dt.timedelta(days=1))
            self.create_inspection(current["id"], date=start)
            due_points.add(missed["id"])
            satisfied_points.add(current["id"])
            count = self.json("GET", "/api/dashboard")["missedInspections"]["count"]
            require(count == baseline["missedInspections"]["count"] + len(due_points), frequency + " reminder did not distinguish previous and current calendar periods")
        never = self.create_point("测试从未排查", "weekly")
        disabled = self.create_point("测试停用提醒", "weekly", disabled=True)
        irregular = self.create_point("测试不定期提醒")
        due_points.add(never["id"])
        satisfied_points.update((disabled["id"], irregular["id"]))
        self.future_point = self.create_point("测试未来记录不充抵周期", "weekly")
        self.future_inspection = self.create_inspection(self.future_point["id"])
        satisfied_points.add(self.future_point["id"])
        deadline_point = self.create_point("测试期限边界")
        self.deadline_issues = {}
        for key, offset, status in (("overdue", -1, "pending"), ("today", 0, "pending"), ("third", 3, "pending"), ("fourth", 4, "pending"), ("feedback", -1, "feedback"), ("closed", -1, "closed")):
            issue = self.create_inspection(deadline_point["id"], issues=[self.issue_body("测试提醒-" + key, self.today + dt.timedelta(days=offset))])["issues"][0]
            if status in ("feedback", "closed"):
                self.json("POST", "/api/issues/" + issue["id"] + "/feedback", {"date": day(self.today), "notes": "测试反馈"})
            if status == "closed":
                self.json("POST", "/api/issues/" + issue["id"] + "/review", {"date": day(self.today), "conclusion": "测试闭环"})
            self.deadline_issues[key] = issue["id"]
        dashboard = self.json("GET", "/api/dashboard")
        require(dashboard["today"] == day(self.today), "Dashboard changed the local calendar date")
        for group in ("overdue", "dueSoon", "awaitingReview", "missedInspections"):
            require(dashboard[group]["count"] >= len(dashboard[group]["items"]) and len(dashboard[group]["items"]) <= 8, "Reminder counts disagree with the eight-item homepage preview")
        require(dashboard["missedInspections"]["count"] == baseline["missedInspections"]["count"] + len(due_points), "Missing-record, disabled or irregular inspection reminders are incorrect")
        require(not satisfied_points.intersection(ids(dashboard["missedInspections"]["items"])), "Current-period, disabled or irregular points generated false reminders")
        missed = self.json("GET", "/api/points?missed=true&pageSize=100")
        require(missed["total"] == dashboard["missedInspections"]["count"], "The missed-inspection list and homepage disagree")
        own_missed = self.json("GET", "/api/points?" + urllib.parse.urlencode({"missed": "true", "communityId": self.community["id"], "pageSize": 100}))
        require(ids(own_missed["items"]) == due_points, "The full reminder list omitted a scheduled point or included an ineligible one")
        fixture_ids = set(self.deadline_issues.values())
        # Homepage previews are capped at eight entries; complete counts and
        # filtered lists remain authoritative even when demo rows precede ours.
        for group, expected in (("overdue", {self.deadline_issues["overdue"], self.deadline_issues["feedback"]}),
                                ("dueSoon", {self.deadline_issues["today"], self.deadline_issues["third"]}),
                                ("awaitingReview", {self.deadline_issues["feedback"]})):
            require(dashboard[group]["count"] == baseline[group]["count"] + len(expected), group + " reminder count does not match deadline/status boundaries")
            require((ids(dashboard[group]["items"]) & fixture_ids).issubset(expected), group + " preview contains an ineligible issue")
        for query, expected in (({"overdue": "true"}, {self.deadline_issues["overdue"], self.deadline_issues["feedback"]}), ({"dueSoon": "true"}, {self.deadline_issues["today"], self.deadline_issues["third"]}), ({"status": "feedback"}, {self.deadline_issues["feedback"]})):
            query["communityId"] = self.community["id"]
            query["pageSize"] = 100
            actual = ids(self.json("GET", "/api/issues?" + urllib.parse.urlencode(query))["items"]) & fixture_ids
            require(actual == expected, "Issue list filters disagree with dashboard rules")

    def test_backups(self) -> None:
        overview = self.json("GET", "/api/backups")
        require(overview["retentionCount"] == 14, "Daily database backup retention is not 14")
        require(any(path.is_file() for path in (self.install / "backup").rglob("*.db")), "First startup did not create a daily database snapshot")
        require(any(item["date"] == day(self.today - dt.timedelta(days=1)) for item in overview["items"]), "Startup must snapshot the previous calendar day")
        require(not (self.data / "photos").exists() and not (self.data / "backup").exists(), "Version 2 data directory contains legacy photo or backup folders")
        baseline = self.fingerprint()
        headers, backup = self.request("GET", "/api/backups/download")
        require(headers.get("Content-Type", "").startswith("application/zip"), "Backup download has an unexpected content type")
        with zipfile.ZipFile(io.BytesIO(backup)) as archive:
            require("app.db" in archive.namelist(), "Backup ZIP has no database snapshot")
            self.backup_entries = {entry.filename: archive.read(entry) for entry in archive.infolist() if not entry.is_dir()}
        snapshot_path = self.temp / "exported-snapshot.db"
        snapshot_path.write_bytes(self.backup_entries["app.db"])
        with contextlib.closing(sqlite3.connect(snapshot_path)) as database:
            require(database.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "VACUUM snapshot failed SQLite integrity checking")
            require(database.execute("PRAGMA foreign_key_check").fetchall() == [], "Backup contains broken foreign keys")
            photo_rows = database.execute("SELECT relative_path FROM photos").fetchall()
        require(database_rows(snapshot_path) == baseline["database"], "Backup snapshot differs from the committed live database")
        for (relative,) in photo_rows:
            key = "photos/" + relative.replace("\\", "/")
            require(key in self.backup_entries, "Backup ZIP omitted a registered photo")
            require(hashlib.sha256(self.backup_entries[key]).hexdigest() == baseline["photos"][relative], "Backup photo bytes differ from stored evidence")
        for relative, digest in baseline["attachments"].items():
            require(hashlib.sha256(self.backup_entries["attachments/" + relative]).hexdigest() == digest, "Backup omitted or changed attachment bytes")
        changed_settings = {**self.settings, "streetName": "恢复前的当前数据，应自动归档"}
        self.json("PUT", "/api/settings", changed_settings)
        extra = self.create_point("测试快照之后新增点位")
        self.upload()
        current = self.fingerprint()
        preview = self.json("PUT", "/api/backups/restore/prepare", raw=backup, content_type="application/zip")
        require(preview["remediationCount"] == len(baseline["database"]["activity_remediations"]) and preview["activityCount"] == len(baseline["database"]["activities"]) and preview["matterCount"] == len(baseline["database"]["matters"]) and preview["attachmentCount"] == len(baseline["database"]["attachments"]) and preview["pointCount"] == len(baseline["database"]["points"]) and preview["photoCount"] == len(photo_rows), "Restore preview counts are incorrect")
        self.json("POST", "/api/backups/restore", {"token": preview["token"]}, expected=400)
        require(self.fingerprint() == current, "Restore without a second confirmation changed current data")
        self.json("POST", "/api/backups/restore", {"token": "0" * 32, "confirm": True}, expected=(404, 410))
        for label, entries in (
            ("zip-slip", {**self.backup_entries, "../escaped-api-smoke.txt": b"must not be extracted"}),
            ("invalid-database", {**self.backup_entries, "app.db": b"not a sqlite database"}),
            ("missing-photo", {key: value for key, value in self.backup_entries.items() if key != "photos/" + photo_rows[0][0].replace("\\", "/")}),
        ):
            invalid = self.make_zip(entries)
            self.json("PUT", "/api/backups/restore/prepare", raw=invalid, content_type="application/zip", expected=(400, 409))
            require(self.fingerprint() == current, label + " validation changed current data")
        self.json("PUT", "/api/backups/restore/prepare", raw=b"PK\x03\x04truncated", content_type="application/zip", expected=400)
        require(not list(self.temp.rglob("escaped-api-smoke.txt")), "ZIP traversal materialized a file outside its allowed path")
        require(self.fingerprint() == current, "Corrupt ZIP changed current data")
        # Simulate a write failure at the archive destination, without changing
        # filesystem permissions or risking another application's directories.
        backup_dir, held = self.install / "backup", self.install / "backup-held-by-test"
        backup_dir.rename(held)
        backup_dir.write_text("intentionally blocked by integration test", encoding="utf-8")
        try:
            self.json("POST", "/api/backups/restore", {"token": preview["token"], "confirm": True}, expected=500)
            require(self.fingerprint() == current, "Failure to preserve old data damaged the live database or photos")
            require(self.json("GET", "/api/settings") == changed_settings, "Server connection did not survive the backup failure")
        finally:
            backup_dir.unlink()
            held.rename(backup_dir)
        preview = self.json("PUT", "/api/backups/restore/prepare", raw=backup, content_type="application/zip")
        restored = self.json("POST", "/api/backups/restore", {"token": preview["token"], "confirm": True})
        require(restored["ok"] is True, "Restore did not report completion")
        require(self.fingerprint() == baseline, "Successful restore did not restore exactly the selected database and photos")
        require(self.json("GET", "/api/settings") == self.settings, "Restored settings are not served by the reopened connection")
        self.json("GET", "/api/points/" + extra["id"], expected=404)
        preserved = (self.install / restored["preservedBackup"]).resolve()
        backup_dir = (self.install / "backup").resolve()
        try:
            preserved.relative_to(backup_dir)
            inside_backup = True
        except ValueError:
            inside_backup = False
        require(inside_backup, "Preserved backup path escaped the backup directory")
        require(database_rows(preserved / "app.db") == current["database"], "Pre-restore database was not preserved intact")
        preserved_photos = {path.relative_to(preserved / "photos").as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                            for path in sorted((preserved / "photos").rglob("*")) if path.is_file()}
        require(preserved_photos == current["photos"], "Pre-restore photos were not preserved intact")
        preserved_attachments = {path.relative_to(preserved / "attachments").as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                                 for path in sorted((preserved / "attachments").rglob("*")) if path.is_file()}
        require(preserved_attachments == current["attachments"], "Pre-restore attachments were not preserved intact")
        _, attachment_bytes = self.request("GET", "/api/attachments/" + self.attachment_id)
        require(attachment_bytes == self.attachment_payload, "Restored attachment endpoint changed original bytes")

    @staticmethod
    def make_zip(entries: dict[str, bytes]) -> bytes:
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, payload in entries.items():
                archive.writestr(name, payload)
        return output.getvalue()

    def test_cleanup_and_restart(self) -> None:
        old_orphan, recent_orphan = self.upload(), self.upload()
        missed_before = self.json("GET", "/api/dashboard")["missedInspections"]["count"]
        photo_paths = {row[0]: self.install / "photos" / row[1] for row in self.sql_rows("SELECT id,relative_path FROM photos WHERE id IN (?, ?, ?)", (old_orphan["id"], recent_orphan["id"], self.normal_photo["id"]))}
        self.stop()
        old_stamp = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=8)).isoformat(timespec="seconds")
        recent_stamp = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=6)).isoformat(timespec="seconds")
        with contextlib.closing(sqlite3.connect(self.data / "app.db")) as database:
            database.execute("UPDATE photos SET uploaded_at=? WHERE id=?", (old_stamp, old_orphan["id"]))
            database.execute("UPDATE photos SET uploaded_at=? WHERE id=?", (recent_stamp, recent_orphan["id"]))
            database.execute("UPDATE photos SET uploaded_at=? WHERE id=?", (old_stamp, self.normal_photo["id"]))
            database.execute("UPDATE inspections SET inspection_date=? WHERE id=?", (day(self.today + dt.timedelta(days=1)), self.future_inspection["inspection"]["id"]))
            database.commit()
        self.start(seed=True)
        self.request("GET", "/photos/" + old_orphan["id"], expected=404)
        require(not photo_paths[old_orphan["id"]].exists(), "Startup cleanup removed the orphan row but left its JPEG file")
        require(not self.sql_rows("SELECT id FROM photos WHERE id=?", (old_orphan["id"],)), "Old orphan row survived startup cleanup")
        self.request("GET", "/photos/" + recent_orphan["id"])
        self.request("GET", "/photos/" + self.normal_photo["id"])
        require(photo_paths[recent_orphan["id"]].exists(), "Cleanup removed an orphan younger than seven days")
        require(photo_paths[self.normal_photo["id"]].exists(), "Cleanup removed an old associated evidence photo")
        require(self.json("GET", "/api/settings") == self.settings, "Restart lost persisted settings or --seed-demo overwrote them")
        missed_after = self.json("GET", "/api/dashboard")["missedInspections"]["count"]
        require(missed_after == missed_before + 1, "A future-dated imported record incorrectly satisfied this week's inspection")
        require(self.json("GET", "/api/points/" + self.future_point["id"])["point"]["lastInspectionDate"] is None, "Point history incorrectly uses a future record as the latest completed inspection")
        before = self.fingerprint()
        self.stop()
        self.start(seed=True)
        require(self.fingerprint() == before, "Restart or repeated --seed-demo duplicated or changed existing data")
        self.stop()

    def test_interrupted_restore(self) -> None:
        require(self.process is None, "Restore-crash fixtures require the test server to be stopped")
        for committed in (False, True):
            before = self.fingerprint()
            storage_root = self.install
            backup_name = "before-restore-smoke-" + "v2-" + ("committed" if committed else "uncommitted")
            previous = storage_root / "backup" / backup_name
            previous.mkdir()
            for suffix in ("", "-wal", "-shm"):
                source = self.data / ("app.db" + suffix)
                if source.exists():
                    source.rename(previous / source.name)
            (storage_root / "photos").rename(previous / "photos")
            (storage_root / "photos").mkdir()
            (storage_root / "attachments").rename(previous / "attachments")
            (storage_root / "attachments").mkdir()
            for name, payload in self.backup_entries.items():
                if name == "app.db" or name.startswith(("photos/", "attachments/")):
                    destination = self.data / name if name == "app.db" else storage_root / name
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(payload)
            marker = "恢复已提交的新数据" if committed else "尚未提交，不应覆盖旧数据"
            with contextlib.closing(sqlite3.connect(self.data / "app.db")) as database:
                database.execute("UPDATE settings SET street_name=? WHERE id=1", (marker,))
                database.commit()
            replacement = self.fingerprint(storage_root / "photos")
            journal = self.install / "temp" / "restore-journal.json"
            journal.parent.mkdir(exist_ok=True)
            journal.write_text(json.dumps({"backupName": backup_name, "committed": committed}), encoding="utf-8")
            self.start(seed=True)
            previous = self.install / "backup" / backup_name
            require(self.fingerprint() == (replacement if committed else before), "Startup recovered the wrong side of an interrupted restore transaction")
            require(not journal.exists(), "Startup left a processed restore journal behind")
            self.request("GET", "/photos/" + self.normal_photo["id"])
            if committed:
                require(self.json("GET", "/api/settings")["streetName"] == marker, "A committed restore was rolled back")
                require(database_rows(previous / "app.db") == before["database"], "Crash recovery discarded the preserved old database")
                preserved_photos = {path.relative_to(previous / "photos").as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                                    for path in sorted((previous / "photos").rglob("*")) if path.is_file()}
                require(preserved_photos == before["photos"], "Crash recovery discarded preserved old photos")
                preserved_attachments = {path.relative_to(previous / "attachments").as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                                         for path in sorted((previous / "attachments").rglob("*")) if path.is_file()}
                require(preserved_attachments == before["attachments"], "Crash recovery discarded preserved attachments")
            else:
                require(self.json("GET", "/api/settings")["streetName"] == before["database"]["settings"][0][1], "An uncommitted restore changed live settings")
            self.stop()

    def test_version2_workflows(self) -> None:
        point_photo = self.upload("point")
        self.request("GET", "/photos/" + point_photo["id"] + "?size=thumb")
        self.request("PUT", "/api/photos/" + point_photo["id"] + "/thumb", raw=JPEG, content_type="image/jpeg", expected=204)
        thumb_path = self.install / "photos" / self.sql_rows("SELECT relative_path FROM photos WHERE id=?", (point_photo["id"],))[0][0].replace(".jpg", ".thumb.jpg")
        require(thumb_path.is_file() and thumb_path.read_bytes() == JPEG, "Thumbnail was not stored next to its original")
        self.request("PUT", "/api/photos/" + point_photo["id"] + "/thumb", raw=b"invalid", content_type="image/jpeg", expected=400)
        temp_point = {**self.point_body("测试V2临时点位"), "longitude": 88.89342678, "latitude": 29.27433178, "photoIds": [point_photo["id"]]}
        body = {**self.inspection_body(""), "pointId": None, "newPoint": temp_point,
                "result": "issues", "issues": [self.issue_body("V2问题一", self.today - dt.timedelta(days=1)), self.issue_body("V2问题二", self.today + dt.timedelta(days=2))]}
        baseline = self.fingerprint()
        invalid = {**body, "issues": [self.issue_body("应回滚", self.today, ["0" * 32])]}
        self.json("POST", "/api/inspections", invalid, expected=(400, 409))
        require(self.fingerprint() == baseline, "Failed temporary-point inspection left an isolated point or attached point photo")
        self.json("POST", "/api/inspections", {**body, "pointId": self.point["id"]}, expected=400)
        self.json("POST", "/api/inspections", {**body, "newPoint": {**temp_point, "longitude": 29.274331, "latitude": 88.893426}}, expected=400)
        temporary = self.json("POST", "/api/inspections", body, expected=201)
        inspection_id = temporary["inspection"]["id"]
        point_id = temporary["inspection"]["pointId"]
        prefix = "/api/inspections/" + inspection_id
        require(temporary["inspection"]["pointTemporary"] and temporary["inspection"]["rectifyStatus"] == "pending", "Temporary inspection metadata is inconsistent")
        detail = self.json("GET", "/api/points/" + point_id)
        require(detail["point"]["frequency"] == "irregular" and detail["point"]["longitude"] == 88.893427 and detail["point"]["latitude"] == 29.274332, "Temporary-point frequency or coordinate rounding failed")
        require(detail["point"]["coverPhotoId"] == point_photo["id"] and detail["point"]["photoCount"] == 1 and detail["photos"][0]["hasThumb"], "Point cover/photo metadata is missing")
        require(point_id not in ids(self.json("GET", "/api/points?pageSize=100")["items"]), "Temporary point appeared in the default point list")
        require(point_id in ids(self.json("GET", "/api/points?temporary=true&pageSize=100")["items"]), "Temporary-point filter did not find the point")
        require(point_id not in ids(self.json("GET", "/api/points?temporary=all&missed=true&pageSize=100")["items"]), "Temporary point generated a cyclic reminder")
        filtered = self.json("GET", "/api/inspections?" + urllib.parse.urlencode({"q": "测试V2临时点位", "overdue": "true", "temporary": "true"}))
        require(filtered["total"] == 1 and filtered["matchingIssueCount"] == 1, "Inspection filter did not distinguish inspection and issue counts")
        counts = self.json("GET", "/api/inspections/counts?" + urllib.parse.urlencode({"q": "测试V2临时点位", "rectify": "closed"}))
        require(counts["all"] == 1 and counts["pending"] == 1 and counts["closed"] == 0, "State chip counts must ignore the rectify filter")
        self.request("GET", prefix + "/export/rectification", expected=400)
        self.json("PUT", prefix, {"date": day(self.today + dt.timedelta(days=1)), "inspector": "检查人"}, expected=400)
        edited = self.json("PUT", prefix, {"date": day(self.today), "inspector": "后补排查人", "noticeNumber": "后补编号-V2", "notes": "编辑备注"})
        require(edited["inspection"]["noticeNumber"] == "后补编号-V2", "Inspection notice number could not be completed after creation")
        first, second = temporary["issues"]
        after1, after2 = self.upload("after"), self.upload("after")
        before = self.fingerprint()
        self.json("POST", prefix + "/feedback", {"date": day(self.today), "items": [
            {"issueId": first["id"], "notes": "问题一已改", "photoIds": [after1["id"]]},
            {"issueId": second["id"], "notes": "问题二已改", "photoIds": ["0" * 32]}]}, expected=(400, 409))
        require(self.fingerprint() == before, "Failed batch feedback partially committed a state/action/photo association")
        feedback = self.json("POST", prefix + "/feedback", {"date": day(self.today), "items": [
            {"issueId": first["id"], "notes": "问题一已改", "photoIds": [after1["id"]]},
            {"issueId": second["id"], "notes": "问题二已改", "photoIds": [after2["id"]]}]})
        require(feedback["inspection"]["rectifyStatus"] == "feedback", "All-feedback inspection did not become awaiting review")
        for issue_id, photo in ((first["id"], after1), (second["id"], after2)):
            issue_detail = next(item for item in feedback["issueDetails"] if item["issue"]["id"] == issue_id)
            require(photo["id"] in ids(issue_detail["photos"]) and all(item["issueId"] == issue_id for item in issue_detail["photos"]), "Batch feedback bound a photo to the wrong issue")
        review_photo = self.upload("review")
        before = self.fingerprint()
        self.json("POST", prefix + "/review", {"date": day(self.today), "items": [
            {"issueId": first["id"], "conclusion": "通过", "photoIds": [review_photo["id"]]},
            {"issueId": second["id"], "conclusion": "通过", "photoIds": ["0" * 32]}]}, expected=(400, 409))
        require(self.fingerprint() == before, "Failed batch review partially committed a closure or review photo")
        closed = self.json("POST", prefix + "/review", {"date": day(self.today), "items": [
            {"issueId": first["id"], "conclusion": "通过", "photoIds": [review_photo["id"]]}, {"issueId": second["id"], "conclusion": "通过"}]})
        require(closed["inspection"]["rectifyStatus"] == "closed" and closed["inspection"]["closedCount"] == 2, "Batch review did not close every selected issue")
        for kind in ("record", "notice", "rectification"):
            self.assert_docx(prefix + "/export/" + kind)
        promoted = self.json("POST", "/api/points/" + point_id + "/promote", {"frequency": "monthly"})
        require(not promoted["temporary"] and promoted["frequency"] == "monthly", "Point promotion did not persist")
        require(not self.json("GET", prefix)["inspection"]["pointTemporary"], "Historical inspection did not reflect the point's current temporary flag")
        cleanup_photo = self.upload("site")
        final_temporary = self.json("POST", "/api/inspections", {**self.inspection_body("", photo_ids=[cleanup_photo["id"]]), "pointId": None,
            "newPoint": self.point_body("测试V2删除临时点位")}, expected=201)
        delete_id, delete_point = final_temporary["inspection"]["id"], final_temporary["inspection"]["pointId"]
        self.json("DELETE", "/api/inspections/" + delete_id, expected=400)
        self.json("DELETE", "/api/inspections/" + delete_id + "?confirm=true", expected=204)
        require(self.json("GET", "/api/points/" + delete_point)["point"]["temporary"], "Deleting the final inspection must preserve the temporary point")
        self.request("GET", "/photos/" + cleanup_photo["id"], expected=404)

        community = self.json("POST", "/api/communities", {"name": "V2整治社区", "title": "V2整治社区居民委员会"}, expected=201)
        campaign_type = self.json("POST", "/api/remediation-types", {"name": "V2整治类型"}, expected=201)
        require({"卫生大扫除", "垃圾清运", "河道清理", "乱堆乱放清理", "小广告清除", "绿化补种", "其他"}.issubset({item["name"] for item in self.json("GET", "/api/remediation-types")}), "Campaign default types are incomplete")
        before_photo, process_photo, after_photo = self.upload("before"), self.upload("process"), self.upload("after")
        campaign_body = {"name": "V2环境整治", "typeId": next(t["id"] for t in self.bootstrap["activityTypes"] if t["template"] == "remediation"), "pointId": None,
                         "newPoint": {**self.point_body("整治临时点"), "communityId": community["id"], "address": "V2整治路段"},
                         "date": day(self.today), "endDate": None, "organizer": "组织单位", "participants": "志愿者", "participantCount": 12,
                         "content": "清理路段", "outcome": "路面整洁", "notes": "备注",
                         "remediation": {"typeId": campaign_type["id"], "vehicleCount": 2, "garbageTons": 1.235, "areaSqm": 10.555,
                         "beforePhotoIds": [before_photo["id"]], "processPhotoIds": [process_photo["id"]], "afterPhotoIds": [after_photo["id"]]}}
        before = self.fingerprint()
        self.json("POST", "/api/activities", {**campaign_body, "participantCount": -1}, expected=400)
        self.json("POST", "/api/activities", {**campaign_body, "endDate": day(self.today - dt.timedelta(days=1))}, expected=400)
        require(self.fingerprint() == before, "Invalid campaign changed data or photo ownership")
        campaign = self.json("POST", "/api/activities", campaign_body, expected=201)
        campaign_id = campaign["activity"]["id"]
        require(campaign["activity"]["remediation"]["garbageTons"] == 1.24 and campaign["activity"]["remediation"]["areaSqm"] == 10.56 and len(campaign["photos"]) == 3, "Campaign rounding or three-phase photos failed")
        require(ids(self.json("GET", "/api/activities?" + urllib.parse.urlencode({"q": "V2环境整治", "communityId": community["id"], "template": "remediation", "remediationTypeId": campaign_type["id"], "from": day(self.today), "to": day(self.today)}))["items"]) == {campaign_id}, "Combined campaign filters failed")
        self.json("PUT", "/api/remediation-types/" + campaign_type["id"], {"name": "整治类别已更名"})
        self.json("PUT", "/api/communities/" + community["id"], {"name": "整治社区已更名", "title": "已更名居民委员会"})
        edited_campaign = self.json("PUT", "/api/activities/" + campaign_id, {**campaign_body, "pointId": campaign["activity"]["pointId"], "newPoint": None, "content": "修订整治内容"})
        require(edited_campaign["activity"]["communityName"] == community["name"] and edited_campaign["activity"]["remediation"]["typeName"] == campaign_type["name"], "Editing campaign text replaced historical dictionary snapshots")
        self.json("DELETE", "/api/remediation-types/" + campaign_type["id"] + "?confirm=true", expected=409)
        self.json("DELETE", "/api/communities/" + community["id"] + "?confirm=true", expected=409)
        self.assert_docx("/api/activities/" + campaign_id + "/export/record")
        period = "?" + urllib.parse.urlencode({"from": day(self.today.replace(day=1)), "to": day(self.today), "photos": "true"})
        for kind in ("rectification-ledger", "inspection-ledger", "remediation-ledger"):
            self.assert_docx("/api/exports/" + kind + period)
        self.json("DELETE", "/api/activities/" + campaign_id, expected=400)
        self.json("DELETE", "/api/activities/" + campaign_id + "?confirm=true", expected=204)
        self.json("GET", "/api/activities/" + campaign_id, expected=404)
        for photo in (before_photo, process_photo, after_photo):
            self.request("GET", "/photos/" + photo["id"], expected=404)
        self.json("DELETE", "/api/remediation-types/" + campaign_type["id"], expected=400)
        self.json("DELETE", "/api/remediation-types/" + campaign_type["id"] + "?confirm=true", expected=204)
        retained_point = campaign["activity"]["pointId"]
        retained = self.json("GET", "/api/points/" + retained_point)["point"]
        require(retained["temporary"], "Temporary point should remain after activity deletion")
        self.json("DELETE", "/api/communities/" + community["id"] + "?confirm=true", expected=409)
        self.json("DELETE", "/api/points/" + retained_point + "?confirm=true", expected=204)
        self.json("DELETE", "/api/communities/" + community["id"] + "?confirm=true", expected=204)
        require(self.sql_rows("PRAGMA foreign_key_check") == [], "Version 2 mutations broke foreign keys")

    def assert_docx(self, path: str) -> None:
        headers, payload = self.request("GET", path)
        require("wordprocessingml" in headers.get("Content-Type", ""), "Word export content type is incorrect")
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            require(archive.testzip() is None and {"[Content_Types].xml", "word/document.xml", "word/styles.xml"}.issubset(archive.namelist()), "Word export package is incomplete")

    def test_listening(self) -> None:
        info = self.json("GET", "/api/system")
        require(info["listen"] == ["127.0.0.1"] and info["canConfigure"], "The default listener must permit local configuration")
        require(info["addresses"] == [f"http://localhost:{info['port']}"], "Loopback-only configuration advertised an unreachable LAN address")
        before = self.fingerprint()
        config_path = self.install / "appsettings.json"
        original_config = config_path.read_bytes() if config_path.exists() else None
        for addresses in ([], ["0.0.0.0", "127.0.0.1"], ["not-an-ip"], ["203.0.113.9"]):
            self.json("PUT", "/api/system/listen", {"listen": addresses}, expected=400)
        require((config_path.read_bytes() if config_path.exists() else None) == original_config, "Invalid listening input changed persistent configuration")

        def remote_json(host: str, method: str, path: str, body=None, expected=200):
            connection = http.client.HTTPConnection(host, info["port"], timeout=10)
            payload = None if body is None else json.dumps(body).encode("utf-8")
            try:
                connection.request(method, path, body=payload, headers={"Content-Type": "application/json", "X-Forwarded-For": "127.0.0.1"})
                response = connection.getresponse()
                data = response.read()
                self.report["requests"].append({"method": method, "path": path, "host": host, "status": response.status})
                require(response.status == expected, f"{method} {host}{path}: expected {expected}, got {response.status}: {data[:200]!r}")
                return json.loads(data) if data else None
            finally:
                connection.close()

        def require_closed_listener(host: str, port: int) -> None:
            started = time.monotonic()
            try:
                with socket.create_connection((host, port), timeout=1.5):
                    pass
            except OSError as error:
                self.report.setdefault("rejectedListenerConnections", []).append({
                    "host": host, "port": port, "result": type(error).__name__,
                    "ms": round((time.monotonic() - started) * 1000),
                })
                return
            raise SmokeFailure(f"Unselected listener still accepts TCP connections: {host}:{port}")

        ipv6_available = False
        if socket.has_ipv6:
            try:
                with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
                    probe.bind(("::1", 0))
                ipv6_available = True
            except OSError:
                pass
        if ipv6_available:
            require(remote_json("::1", "GET", "/api/system")["canConfigure"], "IPv6 loopback listener is missing or read-only")
        self.report["ipv6LoopbackVerified"] = ipv6_available

        def wait_for_listen(addresses: list[str]) -> dict:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                require(self.process is not None and self.process.poll() is None, "Listener rebinding stopped the application process")
                try:
                    current = self.json("GET", "/api/system")
                    if current["listen"] == addresses and not current["switching"]:
                        return current
                except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
                    pass
                time.sleep(0.1)
            raise SmokeFailure("Listener did not switch within 15 seconds")

        pid = self.process.pid
        changed = self.json("PUT", "/api/system/listen", {"listen": ["0.0.0.0"]})
        require(changed["ok"] and changed["rebinding"], "Listener API did not acknowledge the accepted change")
        require(json.loads(config_path.read_text(encoding="utf-8"))["listen"] == ["0.0.0.0"], "Listener success arrived before configuration was persisted")
        active = wait_for_listen(["0.0.0.0"])
        require(self.process.pid == pid, "Rebinding replaced the process and lost single-instance ownership")
        require(all("0.0.0.0" not in address for address in active["addresses"]), "The listener advertised a wildcard as a usable URL")
        interfaces = active["interfaces"]
        require(interfaces, "The native integration host has no eligible IPv4 adapter to verify remote access")
        address = interfaces[0]["address"]
        remote = remote_json(address, "GET", "/api/system")
        require(remote["canConfigure"], "The host's own LAN address must remain configurable")
        # X-Forwarded-For is deliberately set to loopback by remote_json.
        # The server must use the real TCP peer, not trust that header.
        changed = remote_json(address, "PUT", "/api/system/listen", {"listen": ["127.0.0.1", address]})
        require(changed["ok"], "The host could not configure its own LAN adapter")
        multiple = wait_for_listen(["127.0.0.1", address])
        require(f"http://{address}:{info['port']}" in multiple["addresses"], "Explicit adapter listening did not advertise its actual URL")
        require(remote_json(address, "GET", "/api/system")["canConfigure"], "Explicit adapter binding incorrectly hid the local host's settings")

        # Regression: when localhost is removed from Kestrel listeners, the
        # host must be able to restore it through the configured LAN IP.
        self.json("PUT", "/api/system/listen", {"listen": [address]})
        self.origin = f"http://{address}:{info['port']}"
        lan_only = wait_for_listen([address])
        require(lan_only["canConfigure"], "LAN-only mode hid the listening editor on the host itself")
        expected_urls = [self.origin + "/mcp"]
        require(self.json("GET", "/api/system/mcp")["urls"] == expected_urls, "MCP did not follow the selected adapter")
        try:
            self.json("PUT", "/api/system/mcp", {"mode": "read", "tokenAction": "clear"})
            self.request("POST", "/mcp", {}, expected=403)
            saved = self.json("PUT", "/api/system/mcp", {"mode": "read", "tokenAction": "generate"})
            self.request("POST", "/mcp", {}, expected=401)
            connection = http.client.HTTPConnection(address, info["port"], timeout=10)
            try:
                connection.request("POST", "/mcp", body=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "hbtool-smoke", "version": "1"}}}),
                    headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                             "MCP-Protocol-Version": "2025-11-25", "Authorization": "Bearer " + saved["token"]})
                response = connection.getresponse()
                require(response.status == 200 and b"protocolVersion" in response.read(), "MCP initialization on the active adapter failed")
            finally:
                connection.close()
        finally:
            self.json("PUT", "/api/system/mcp", {"mode": "off", "tokenAction": "clear"})
        require_closed_listener("127.0.0.1", info["port"])
        changed_back = self.json("PUT", "/api/system/listen", {"listen": ["127.0.0.1"]})
        require(changed_back["ok"], "LAN-only mode could not restore loopback from the host's own LAN address")
        self.origin = f"http://127.0.0.1:{info['port']}"
        wait_for_listen(["127.0.0.1"])
        require_closed_listener(address, info["port"])
        require(self.process.pid == pid and self.fingerprint() == before, "Listener changes modified business data or restarted the process")

        # An adapter-only command line remains usable and overrides, without rewriting,
        # the saved loopback choice. This isolated process is then restarted normally.
        self.stop()
        saved_config = config_path.read_bytes()
        self.start(listen=[address], host=address)
        adapter_only = self.json("GET", "/api/system")
        require(adapter_only["listen"] == [address] and adapter_only["canConfigure"], "--listen did not keep host-local LAN configuration available")
        require(all("localhost" not in url and "127.0.0.1" not in url for url in adapter_only["addresses"]), "Adapter-only listener still advertised localhost")
        require(config_path.read_bytes() == saved_config, "The --listen override unexpectedly rewrote appsettings.json")
        require_closed_listener("127.0.0.1", adapter_only["port"])
        if ipv6_available:
            require_closed_listener("::1", adapter_only["port"])
        self.json("PUT", "/api/system/listen", {"listen": ["127.0.0.1"]})
        self.origin = f"http://127.0.0.1:{adapter_only['port']}"
        wait_for_listen(["127.0.0.1"])
        self.stop()

        config_path.write_text(json.dumps({"port": 5180, "listen": ["203.0.113.9"]}), encoding="utf-8")
        self.start()
        fallback = self.json("GET", "/api/system")
        require(fallback["listen"] == ["127.0.0.1"] and "203.0.113.9" in fallback["unavailableSaved"], "An unavailable saved adapter did not fall back to loopback")
        self.json("PUT", "/api/system/listen", {"listen": ["127.0.0.1"]})
        wait_for_listen(["127.0.0.1"])
        require(self.fingerprint() == before, "Listener restart and fallback lost business data")

    def test_unsupported_data_is_unchanged(self) -> None:
        require(self.process is None, "Unsupported fixtures require a stopped test server")
        database = self.data / "app.db"
        original = database.read_bytes()
        def hashes():
            return {str(path.relative_to(self.install)): hashlib.sha256(path.read_bytes()).hexdigest()
                    for folder in (self.data, self.install / "photos", self.install / "backup", self.install / "temp")
                    for path in folder.rglob("*") if path.is_file()}
        def rejected():
            before = hashes()
            result = subprocess.run([str(self.executable), "--no-browser", "--port", self.origin.rsplit(":", 1)[1]], cwd=self.temp,
                                    capture_output=True, timeout=15)
            require(result.returncode != 0, "Unsupported data started successfully")
            require(hashes() == before, "Refused data or photos were modified")
            text = (result.stdout + result.stderr).decode("utf-8", errors="replace")
            require("不支持" in text or "不受支持" in text, "Unsupported data needs an explicit explanation")
        for version in (2, 3, 4, 6):
            with contextlib.closing(sqlite3.connect(database)) as connection:
                connection.execute(f"PRAGMA user_version={version}")
                connection.commit()
            rejected()
            database.write_bytes(original)
        old = self.data / "photos"
        old.mkdir()
        (old / "preserve.jpg").write_bytes(b"do-not-delete")
        rejected()
        (old / "preserve.jpg").unlink(); old.rmdir()
        journal = self.data / ".restore-journal.json"
        journal.write_text('{"backupName":"before-restore-legacy","committed":false}')
        rejected(); journal.unlink()
        self.start()
        require(self.sql_rows("PRAGMA user_version")[0][0] == 7, "Current schema failed to reopen")
        self.stop()

    def test_activities_and_types(self) -> None:
        issue_types = self.json("GET", "/api/issue-types")
        require(bool(issue_types) and issue_types[0]["id"] == self.bootstrap["issueTypes"][0]["id"], "Missing problem dictionary")
        new_type = self.json("POST", "/api/issue-types", {"name": "特殊环保问题"}, expected=201)
        require(self.json("PUT", "/api/issue-types/" + new_type["id"], {"name": "特殊污染问题"})["name"] == "特殊污染问题", "Problem type rename failed")
        issue = {**self.issue_body("分类回归问题", self.today), "issueTypeId": new_type["id"]}
        invalid = self.inspection_body(self.point["id"], issues=[{**issue, "issueTypeId": ""}])
        self.json("POST", "/api/inspections", invalid, expected=400)
        classified = self.create_inspection(self.point["id"], issues=[issue])
        require(classified["issues"][0]["issueTypeName"] == "特殊污染问题", "Issue classification was not saved")
        self.json("DELETE", "/api/issue-types/" + new_type["id"] + "?confirm=true", expected=409)
        self.json("PUT", "/api/issue-types/" + new_type["id"], {"name": "分类改名"})
        detail = self.json("GET", "/api/inspections/" + classified["inspection"]["id"])
        require(detail["issues"][0]["issueTypeName"] == "特殊污染问题", "Issue history changed after dictionary rename")
        filtered = self.json("GET", "/api/inspections?issueTypeId=" + new_type["id"])
        require(ids(filtered["items"]) == {classified["inspection"]["id"]}, "Issue type filter matched wrong inspections")
        self.json("DELETE", "/api/inspections/" + classified["inspection"]["id"] + "?confirm=true", expected=204)
        self.json("DELETE", "/api/issue-types/" + new_type["id"] + "?confirm=true", expected=204)
        baseline_activity_ids = ids(self.json("GET", "/api/activities?pageSize=200")["items"])
        types = self.json("GET", "/api/activity-types")
        require(len(types) >= 6, "Default activity types are incomplete")
        custom = self.json("POST", "/api/activity-types", {"name": "专题部署"}, expected=201)
        photo = self.upload("activity")
        body = {"name": "环保工作部署会议", "typeId": custom["id"], "communityId": self.community["id"],
                "date": day(self.today), "location": "街道会议室", "organizer": "生态环境办公室",
                "participants": "各社区环保负责人", "participantCount": 12,
                "content": "部署近期环境卫生整治工作和宣传任务。", "outcome": "明确工作分工。", "notes": "会议记录",
                "photoIds": [photo["id"]]}
        created = self.json("POST", "/api/activities", body, expected=201)
        activity_id = created["activity"]["id"]
        require(created["activity"]["typeName"] == "专题部署" and len(created["photos"]) == 1, "Activity or photo was not saved")
        self.json("DELETE", "/api/activity-types/" + custom["id"] + "?confirm=true", expected=409)
        self.json("PUT", "/api/activity-types/" + custom["id"], {"name": "环保会议"})
        detail = self.json("GET", "/api/activities/" + activity_id)
        require(detail["activity"]["typeName"] == "专题部署", "Historical activity category was rewritten")
        listing = self.json("GET", "/api/activities?typeId=" + custom["id"])
        require(activity_id in ids(listing["items"]), "Activity type filter lost record")
        require(self.json("GET", "/api/activities?typeId=missing")["total"] == 0, "Invalid activity type matched unexpected records")
        for route in ("/api/activities/" + activity_id + "/export/record",
                      "/api/exports/activity-ledger?from=" + day(self.today) + "&to=" + day(self.today) + "&photos=true"):
            _, document = self.request("GET", route)
            with zipfile.ZipFile(io.BytesIO(document)) as archive:
                images = [name for name in archive.namelist() if name.startswith("word/media/")]
                require(len(images) == 1 and archive.read(images[0]) == JPEG, "Activity export lost the original photo")
                require("专题部署" in archive.read("word/document.xml").decode("utf-8"), "Activity export lost historical type name")
        _, backup = self.request("GET", "/api/backups/download")
        preview = self.json("PUT", "/api/backups/restore/prepare", raw=backup, content_type="application/zip")
        require(preview["activityCount"] == len(baseline_activity_ids) + 1, "Restore preview lost activity count")
        self.json("DELETE", "/api/activities/" + activity_id + "?confirm=true", expected=204)
        self.json("POST", "/api/backups/restore", {"token": preview["token"], "confirm": True})
        restored = self.json("GET", "/api/activities/" + activity_id)
        require(restored == detail, "Backup restore changed activity data or photos")
        edited = self.json("PUT", "/api/activities/" + activity_id, {**body, "name": "环保专题学习", "participantCount": 20, "photoIds": []})
        require(edited["activity"]["name"] == "环保专题学习" and edited["activity"]["participantCount"] == 20 and not edited["photos"], "Activity edit/photo removal failed")
        for path in ("/api/activities/" + activity_id + "/export/record",
                     "/api/exports/activity-ledger?from=" + day(self.today) + "&to=" + day(self.today) + "&photos=false"):
            headers, payload = self.request("GET", path)
            require(payload.startswith(b"PK") and len(payload) > 1000, "Activity Word document is not a DOCX package")
        self.json("DELETE", "/api/activities/" + activity_id + "?confirm=true", expected=204)
        require(ids(self.json("GET", "/api/activities?pageSize=200")["items"]) == baseline_activity_ids, "Activity deletion removed unrelated records or kept the deleted record")
        self.json("DELETE", "/api/activity-types/" + custom["id"] + "?confirm=true", expected=204)
        require(not self.sql_rows("PRAGMA foreign_key_check"), "Activity workflow violated foreign keys")

    def test_matters_tags_attachments(self) -> None:
        point = self.create_point("事项关联点位")
        a = self.json("POST", "/api/tags", {"name": "专项主题"}, expected=201)
        b = self.json("POST", "/api/tags", {"name": "重点办理"}, expected=201)
        self.json("POST", "/api/tags", {"name": " 专项主题 "}, expected=409)
        self.json("PUT", "/api/points/" + point["id"] + "/tags", {"tagIds": [a["id"], b["id"]]})
        body = {"title": "群众反映垃圾堆积", "source": "public", "receivedDate": day(self.today), "content": "请现场核实并处理", "pointId": point["id"],
                "handler": "经办人", "referenceNumber": "测试交办编号", "contact": "反映人", "phone": "13800000000", "deadline": day(self.today), "tagIds": [a["id"], b["id"]]}
        first = self.json("POST", "/api/matters", body, expected=201)
        second = self.json("POST", "/api/matters", {**body, "title": "热线转办油烟", "source": "hotline", "tagIds": [a["id"]]}, expected=201)
        require(first["status"] == "pending" and first["inspectionCount"] == 0 and first["openIssueCount"] == 0, "New matter state is incorrect")
        point_relations = "/api/points/" + point["id"] + "/relations"
        detached = self.json("POST", "/api/matters", {**body, "title": "待关联点位事项", "pointId": None, "tagIds": []}, expected=201)
        other_point = self.create_point("其他事项点位")
        other_matter = self.json("POST", "/api/matters", {**body, "title": "其他点位事项", "pointId": other_point["id"], "tagIds": []}, expected=201)
        self.json("PUT", point_relations, {"tagIds": [a["id"], b["id"]], "matterIds": [first["id"], detached["id"]]})
        linked = self.json("GET", "/api/points/" + point["id"])
        require(ids(linked["matters"]) == {first["id"], detached["id"]} and ids(linked["point"]["tags"]) == {a["id"], b["id"]}, "Point relation editing lost assignments")
        linked_matter = self.json("GET", "/api/matters/" + detached["id"])["matter"]
        require(linked_matter["pointId"] == point["id"] and linked_matter["status"] == "pending", "Point association altered matter state")
        require(self.json("GET", "/api/matters/" + second["id"])["matter"]["pointId"] is None, "Removed matter retained its point")
        self.json("PUT", point_relations, {"matterIds": [first["id"], detached["id"], other_matter["id"]]})
        shared = self.json("GET", "/api/matters/" + other_matter["id"])["matter"]
        require(set(ids(shared["points"])) == {point["id"], other_point["id"]}, "Both points should share a matter")
        self.json("PUT", "/api/matters/" + other_matter["id"] + "/relations", {"pointIds": [other_point["id"]]})
        self.json("PUT", point_relations, {"tagIds": [], "matterIds": ["missing"]}, expected=404)
        linked = self.json("GET", "/api/points/" + point["id"])
        require(ids(linked["matters"]) == {first["id"], detached["id"]} and ids(linked["point"]["tags"]) == {a["id"], b["id"]}, "Rejected point relation update changed assignments")
        require(self.json("GET", "/api/matters/" + other_matter["id"])["matter"]["pointId"] == other_point["id"], "Point association moved another point's matter")
        self.json("PUT", point_relations, {"tagIds": [a["id"], b["id"]]})
        require(ids(self.json("GET", "/api/points/" + point["id"])["matters"]) == {first["id"], detached["id"]}, "Tag-only editing removed point matters")
        self.json("PUT", point_relations, {"matterIds": []})
        require(not self.json("GET", "/api/points/" + point["id"])["matters"], "Explicit empty list did not unlink point matters")
        self.json("PUT", point_relations, {"matterIds": [first["id"], second["id"]]})
        self.json("DELETE", "/api/matters/" + detached["id"] + "?confirm=true", expected=204)
        self.json("DELETE", "/api/matters/" + other_matter["id"] + "?confirm=true", expected=204)
        self.json("DELETE", "/api/points/" + other_point["id"] + "?confirm=true", expected=204)
        self.json("POST", "/api/matters", {**body, "source": "invalid"}, expected=400)
        issue1 = {**self.issue_body("垃圾堆积", self.today), "matterIds": [first["id"]]}
        issue2 = {**self.issue_body("油烟扰民", self.today), "matterIds": [second["id"]]}
        inspection = self.json("POST", "/api/inspections", {**self.inspection_body(point["id"], issues=[issue1, issue2]),
            "source": "matter", "matterIds": [first["id"], second["id"]], "tagIds": [a["id"], b["id"]]}, expected=201)
        inspection_id = inspection["inspection"]["id"]
        issues_by_description = {issue["description"]: issue for issue in inspection["issues"]}
        first_issue, second_issue = issues_by_description["垃圾堆积"], issues_by_description["油烟扰民"]
        require(inspection["inspection"]["source"] == "matter" and ids(inspection["inspection"]["matters"]) == {first["id"], second["id"]}, "Inspection source/links lost")
        require(ids(first_issue["matters"]) == {first["id"]} and ids(second_issue["matters"]) == {second["id"]}, "Issue-specific matter links were mixed")
        detail = self.json("GET", "/api/matters/" + first["id"])
        require(detail["matter"]["status"] == "processing" and detail["matter"]["inspectionCount"] == 1 and detail["matter"]["issueCount"] == 1, "Reverse matter counts are incorrect")
        self.json("PUT", "/api/inspections/" + inspection_id + "/relations", {"tagIds": [a["id"], b["id"]], "matterIds": [first["id"], second["id"]]})
        require(ids(self.json("GET", "/api/inspections/" + inspection_id)["inspection"]["tags"]) == {a["id"], b["id"]}, "Combined relation endpoint lost tag assignments")
        self.json("PUT", "/api/issues/" + first_issue["id"] + "/matters", {"matterIds": [first["id"], "missing"]}, expected=404)
        require(ids(self.json("GET", "/api/issues/" + first_issue["id"])["issue"]["matters"]) == {first["id"]}, "Invalid link replacement was not atomic")
        self.json("POST", "/api/matters/" + first["id"] + "/actions", {"kind": "reply", "date": day(self.today), "notes": "已联系并告知办理进展"})
        self.json("POST", "/api/matters/" + first["id"] + "/actions", {"kind": "close", "date": day(self.today), "notes": "已解决", "outcome": "resolved"}, expected=409)
        self.json("POST", "/api/issues/" + first_issue["id"] + "/feedback", {"date": day(self.today), "notes": "垃圾已清理"})
        self.json("POST", "/api/issues/" + first_issue["id"] + "/review", {"date": day(self.today), "conclusion": "现场复查通过"})
        closed = self.json("POST", "/api/matters/" + first["id"] + "/actions", {"kind": "close", "date": day(self.today), "notes": "已完成处理", "outcome": "resolved"})
        require(closed["matter"]["status"] == "closed" and closed["matter"]["openIssueCount"] == 0, "Resolved matter failed to close")
        self.json("PUT", "/api/matters/" + first["id"], body, expected=409)
        reopened = self.json("POST", "/api/matters/" + first["id"] + "/actions", {"kind": "reopen", "date": day(self.today), "notes": "补充办理材料"})
        require([action["kind"] for action in reopened["actions"]] == ["reply", "close", "reopen"] and reopened["matter"]["closedDate"] is None, "Reopen erased history or retained close state")
        transferred = self.json("POST", "/api/matters/" + second["id"] + "/actions", {"kind": "close", "date": day(self.today), "notes": "移交相关部门", "outcome": "transferred"})
        require(transferred["matter"]["status"] == "closed" and transferred["matter"]["openIssueCount"] == 1, "Transfer incorrectly closed the outstanding issue")
        self.json("DELETE", "/api/matters/" + first["id"] + "?confirm=true", expected=409)

        general_type = next(t["id"] for t in self.bootstrap["activityTypes"] if t["template"] == "general")
        remediation_type = next(t for t in self.bootstrap["activityTypes"] if t["template"] == "remediation")
        self.json("DELETE", "/api/activity-types/" + remediation_type["id"] + "?confirm=true", expected=409)
        activity = self.json("POST", "/api/activities", {"name": "事项现场宣传", "typeId": general_type, "date": day(self.today), "content": "说明垃圾分类要求",
            "pointId": point["id"], "tagIds": [a["id"], b["id"]], "matterIds": [first["id"]], "issueIds": [first_issue["id"]]}, expected=201)
        require(activity["activity"]["template"] == "general" and activity["activity"]["pointId"] == point["id"] and ids(activity["activity"]["relatedIssues"]) == {first_issue["id"]}, "Unified activity links were not serialized")
        remediation = self.json("POST", "/api/activities", {"name": "事项清理整治", "typeId": remediation_type["id"], "date": day(self.today), "content": "开展清理",
            "pointId": point["id"], "tagIds": [a["id"]], "matterIds": [first["id"]], "remediation": {"typeId": self.bootstrap["remediationTypes"][0]["id"], "garbageTons": 1.25}}, expected=201)
        require(remediation["activity"]["template"] == "remediation" and remediation["activity"]["remediation"]["garbageTons"] == 1.25, "Nested remediation payload lost")
        self.json("PUT", "/api/activities/" + activity["activity"]["id"], {"name": "不允许转换", "typeId": remediation_type["id"], "date": day(self.today), "content": "内容", "pointId": point["id"], "remediation": {"typeId": self.bootstrap["remediationTypes"][0]["id"]}}, expected=409)
        tags_query = urllib.parse.urlencode({"tagId": [a["id"], b["id"]]}, doseq=True)
        require(ids(self.json("GET", "/api/matters?" + tags_query)["items"]) == {first["id"]}, "Matter tags use OR instead of AND")
        require(ids(self.json("GET", "/api/inspections?" + tags_query)["items"]) == {inspection_id}, "Inspection tag filtering incorrect")
        require(ids(self.json("GET", "/api/activities?" + tags_query)["items"]) == {activity["activity"]["id"]}, "Activity tag filtering incorrect")
        require(ids(self.json("GET", "/api/points?" + tags_query)["items"]) == {point["id"]}, "Point tag filtering incorrect")
        self.assert_docx("/api/exports/remediation-ledger?" + urllib.parse.urlencode({"from": day(self.today), "to": day(self.today), "scope": "current", "tagId": a["id"], "matterId": first["id"]}))
        self.json("PUT", "/api/tags/" + b["id"], {"name": "历史重点", "disabled": True})
        self.json("PUT", "/api/points/" + point["id"] + "/tags", {"tagIds": [a["id"], b["id"]]})
        self.json("PUT", "/api/matters/" + second["id"] + "/tags", {"tagIds": [a["id"], b["id"]]}, expected=400)
        self.json("DELETE", "/api/tags/" + a["id"] + "?confirm=true", expected=409)
        tag_usage = {tag["id"]: tag["usageCount"] for tag in self.json("GET", "/api/tags")}
        require(tag_usage[a["id"]] == 6 and tag_usage[b["id"]] == 4, "Cross-module tag usage counts inflated")

        payload = b"%PDF-1.7\noriginal attachment bytes\n%%EOF"
        upload_path = "/api/points/" + point["id"] + "/attachments?" + urllib.parse.urlencode({"name": "检测报告.pdf"})
        attachment = self.json("PUT", upload_path, raw=payload, content_type="application/pdf", expected=201)
        require(attachment["size"] == len(payload) and attachment["sha256"] == hashlib.sha256(payload).hexdigest() and attachment["canPreview"], "Attachment metadata is incomplete")
        headers, original = self.request("GET", "/api/attachments/" + attachment["id"] + "?preview=true")
        require(original == payload and headers.get("Content-Type", "").startswith("application/pdf") and "inline" in headers.get("Content-Disposition", ""), "Attachment preview altered bytes or disposition")
        require(headers.get("X-Content-Type-Options") == "nosniff" and "sandbox" in headers.get("Content-Security-Policy", ""), "Attachment preview hardening headers missing")
        self.json("PUT", "/api/attachments/" + attachment["id"], {"name": "复核报告.pdf", "notes": "签字原件"})
        self.json("PUT", "/api/attachments/" + attachment["id"], {"name": "错误.docx"}, expected=400)
        self.json("PUT", "/api/points/" + point["id"] + "/attachments?" + urllib.parse.urlencode({"name": "../escape.pdf"}), raw=payload, expected=400)
        self.json("PUT", upload_path, raw=b"not PDF", expected=400)
        self.json("DELETE", "/api/attachments/" + attachment["id"], expected=400)
        require(ids(self.json("GET", "/api/points/" + point["id"] + "/attachments")) == {attachment["id"]}, "Rejected attachment operations altered original")
        point_detail = self.json("GET", "/api/points/" + point["id"])
        require(ids(point_detail["attachments"]) == {attachment["id"]} and ids(point_detail["activities"]) == {activity["activity"]["id"], remediation["activity"]["id"]}, "Point detail omitted unified records")
        disposable = self.json("PUT", "/api/points/" + point["id"] + "/attachments?name=delete.txt", raw=b"temporary", expected=201)
        self.json("DELETE", "/api/attachments/" + disposable["id"] + "?confirm=true", expected=204)
        self.request("GET", "/api/attachments/" + disposable["id"], expected=404)
        # Leave the matter, relationships and PDF in place to exercise complete backup/restart below.
        self.attachment_id, self.attachment_payload = attachment["id"], payload
        require(not self.sql_rows("PRAGMA foreign_key_check"), "New-domain workflow violated referential integrity")

    def test_pmtiles_archive(self) -> None:
        settings = self.json("GET", "/api/map/settings")
        original = settings["providers"][0]
        provider = dict(original, id="", name="离线 PMTiles 文件", folder="smoke/maps.pmtiles",
                        scheme="xyz", format="pmtiles", urlTemplate="", forceRefresh=False, enabled=True)
        created = self.json("POST", "/api/map/settings", provider, expected=201)
        layer_id = created["id"]
        require(created["format"] == "pmtiles" and created["scheme"] == "xyz", "PMTiles format was not persisted")
        layers = self.json("GET", "/api/map/layers")
        require(any(layer["id"] == layer_id and layer["kind"] == "pmtiles" for layer in layers),
                "PMTiles layer was not announced to the browser")
        check = self.json("GET", "/api/map/settings/" + layer_id + "/check")
        require(check["status"] == "empty", "Missing offline PMTiles should be reported as empty")
        root = Path(settings["cacheRoot"])
        archive = root / "smoke" / "maps.pmtiles"
        archive.parent.mkdir(parents=True, exist_ok=True)
        data = bytearray(16384)
        data[:7] = b"PMTiles"
        data[7] = 3
        import gzip
        import struct
        tile = bytes([0x1a, 2, 0x78, 2])
        compressed = gzip.compress(tile)
        directory = bytes([1, 0, 1, len(compressed), 1])
        data[127:127 + len(directory)] = directory
        offset = 127 + len(directory)
        data[offset:offset + len(compressed)] = compressed
        struct.pack_into("<QQ", data, 8, 127, len(directory))
        struct.pack_into("<QQ", data, 56, offset, len(compressed))
        data[97:102] = bytes([1, 2, 1, 0, 0])
        archive.write_bytes(data)
        checked = self.json("GET", "/api/map/settings/" + layer_id + "/check")
        require(checked["status"] == "cached" and checked["hasCache"], "Local PMTiles header was not recognized")
        archive_url = self.origin + "/api/map/archive/" + layer_id
        request = urllib.request.Request(archive_url, headers={"Range": "bytes=0-126"})
        with self.opener.open(request, timeout=10) as response:
            require(response.status == 206, "PMTiles archive must support HTTP 206 range requests")
            require(response.headers.get("Content-Range") == "bytes 0-126/16384",
                    "PMTiles Content-Range is incorrect")
            require(response.read() == bytes(data[:127]), "PMTiles partial contents changed")
        self.request("GET", "/api/map/archive/" + layer_id, expected=416)
        oversized = urllib.request.Request(archive_url, headers={"Range": "bytes=0-20000000"})
        try:
            self.opener.open(oversized, timeout=10)
            raise SmokeFailure("Oversized PMTiles range must be refused")
        except urllib.error.HTTPError as error:
            require(error.code == 416, "Oversized PMTiles range must return HTTP 416")
        tile_path = "/api/map/tiles/" + layer_id + "/0/0/0"
        with self.opener.open(urllib.request.Request(self.origin + tile_path, headers={"Accept-Encoding": "gzip"}), timeout=10) as response:
            require(response.status == 200 and response.headers.get("Content-Encoding") == "gzip", "Archive must pass accepted compression through")
            require(response.headers.get("Vary") == "Accept-Encoding" and response.read() == compressed, "Compressed archive tile changed")
        with self.opener.open(urllib.request.Request(self.origin + tile_path, headers={"Accept-Encoding": "gzip;q=0, *;q=1"}), timeout=10) as response:
            require(response.headers.get("Content-Encoding") is None and response.read() == tile, "Rejected coding must decode to identity")
        self.request("GET", "/api/map/tiles/" + layer_id + "/1/0/0", expected=404)
        self.json("DELETE", "/api/map/settings/" + layer_id + "?confirm=true", expected=204)
        require(archive.exists(), "Deleting a PMTiles layer must not delete its local archive")
        archive.unlink()
        require("scheme IN ('xyz','tms')" in self.sql_rows(
            "SELECT sql FROM sqlite_master WHERE name='map_providers'")[0][0],
            "PMTiles support must not change the database schema")

    def test_mcp(self) -> None:
        def rpc(method, params=None, modern=True, extra_headers=None, expected=200):
            version = "2026-07-28" if modern else "2025-11-25"
            arguments = dict(params or {})
            headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": version}
            if modern:
                headers["Mcp-Method"] = method
                if method == "tools/call":
                    headers["Mcp-Name"] = arguments["name"]
                arguments["_meta"] = {"io.modelcontextprotocol/protocolVersion": version,
                    "io.modelcontextprotocol/clientInfo": {"name": "hbtool-smoke", "version": "1.0"},
                    "io.modelcontextprotocol/clientCapabilities": {}}
            headers.update(extra_headers or {})
            request = urllib.request.Request(self.origin + "/mcp", data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": arguments}).encode(), headers=headers, method="POST")
            try:
                response = self.opener.open(request, timeout=20)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                require(response.status == expected, f"MCP {method}: {response.status} != {expected}")
                if expected != 200:
                    return None
                text = response.read().decode("utf-8")
                if "text/event-stream" in response.headers.get("Content-Type", ""):
                    messages = [json.loads(line[5:].strip()) for line in text.splitlines() if line.startswith("data:") and line[5:].strip()]
                    value = next(message for message in messages if message.get("id") == 1)
                else:
                    value = json.loads(text)
            require("error" not in value, f"MCP {method}: {value}")
            return value["result"]

        settings_path = self.install / "appsettings.json"
        before = self.fingerprint()
        existing = json.loads(settings_path.read_text(encoding="utf-8-sig")) if settings_path.exists() else {}
        existing["mcpSmokeUnknown"] = {"keep": True}
        settings_path.write_text(json.dumps(existing), encoding="utf-8")
        config = self.json("GET", "/api/system/mcp")
        require(config["urls"] == [address.replace("://localhost:", "://127.0.0.1:") + "/mcp" for address in self.json("GET", "/api/system")["addresses"]], "MCP URLs diverged from active listeners")
        require(config["mode"] == "off" and config["canConfigure"] and config["available"], "Fresh MCP must be disabled")
        rpc("tools/list", expected=404)
        self.json("PUT", "/api/system/mcp", {"mode": "invalid"}, expected=400)
        saved = self.json("PUT", "/api/system/mcp", {"mode": "read"})
        require(saved["settings"]["mode"] == "read", "Read-only MCP setting not applied")
        updated = json.loads(settings_path.read_text(encoding="utf-8"))
        require(all(updated.get(key) == value for key, value in existing.items()), "MCP config overwrote existing settings")
        require(self.fingerprint() == before, "MCP permission changed business data")
        rpc("tools/list", extra_headers={"Origin": "https://untrusted.example"}, expected=403)
        rpc("tools/list", extra_headers={"Host": "untrusted.example"}, expected=403)
        discovery = rpc("server/discover")
        require("tools" in discovery["capabilities"], "Modern MCP discovery missing tools")
        legacy = rpc("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "legacy-smoke", "version": "1"}}, modern=False)
        require(legacy["protocolVersion"] == "2025-11-25", "Legacy negotiation failed")
        readonly = rpc("tools/list")["tools"]
        require(readonly and all(tool["annotations"]["readOnlyHint"] for tool in readonly), "Read-only discovery exposed writes")
        blocked = rpc("tools/call", {"name": "create_point", "arguments": {"body": {}}})
        require(blocked.get("isError"), "Cached write tool bypassed read-only mode")
        self.json("PUT", "/api/system/mcp", {"mode": "write"})
        tools = rpc("tools/list")["tools"]
        by_name = {tool["name"]: tool for tool in tools}
        required = {"get_bootstrap", "list_points", "get_issue", "create_inspection", "update_issue_action", "record_feedback", "review_issue", "set_point_relations", "upload_photo", "read_photo", "upload_attachment", "export_inspection_record"}
        require(required <= set(by_name), "MCP missing business tools")
        require(by_name["get_bootstrap"]["annotations"]["readOnlyHint"] and by_name["delete_point"]["annotations"]["destructiveHint"], "MCP hints incorrect")
        require(by_name["create_point"]["inputSchema"]["properties"]["body"]["properties"]["name"]["type"] == "string", "MCP DTO schema unavailable")

        def call(name, args=None, error=False):
            result = rpc("tools/call", {"name": name, "arguments": args or {}})
            require(bool(result.get("isError")) == error, f"MCP {name}: {result}")
            return result

        bootstrap = call("get_bootstrap")["structuredContent"]
        require(bootstrap["today"] == day(self.today), "MCP bootstrap incorrect")
        point = call("create_point", {"body": {"name": "MCP 临时验收", "communityId": bootstrap["communities"][0]["id"], "typeId": bootstrap["pointTypes"][0]["id"], "address": "测试地址"}})["structuredContent"]
        point_id = point["id"]
        require(any(item["id"] == point_id for item in call("list_points", {"query": {"q": "MCP 临时验收"}})["structuredContent"]["items"]), "MCP created point missing")
        photo = call("upload_photo", {"phase": "point", "base64": base64.b64encode(JPEG).decode()})["structuredContent"]
        call("attach_point_photos", {"id": point_id, "body": {"photoIds": [photo["id"]]}})
        require(call("read_photo", {"id": photo["id"]})["content"][0]["type"] == "image", "MCP photo not image content")
        require(self.json("GET", "/api/points/" + point_id)["photos"][0]["id"] == photo["id"], "MCP photo association not persisted")
        call("delete_point", {"id": point_id, "confirm": False}, error=True)
        require(call("get_point", {"id": point_id})["structuredContent"]["point"]["id"] == point_id, "Unconfirmed delete removed record")
        matter = call("create_matter", {"body": {"title": "MCP 事项验收", "source": "public", "receivedDate": day(self.today), "content": "临时测试"}})["structuredContent"]
        call("set_point_relations", {"id": point_id, "body": {"matterIds": [matter["id"]]}})
        require(call("get_matter", {"id": matter["id"]})["structuredContent"]["matter"]["pointId"] == point_id, "MCP point relation failed")
        site = call("upload_photo", {"phase": "site", "base64": base64.b64encode(JPEG).decode()})["structuredContent"]
        inspection = call("create_inspection", {"body": {"pointId": point_id, "date": day(self.today), "inspector": "MCP 验收员", "result": "issues",
            "issues": [{"issueTypeId": bootstrap["issueTypes"][0]["id"], "description": "临时问题", "requirement": "整改", "deadline": day(self.today), "responsibleUnit": "验收单位", "photoIds": [site["id"]]}]}})["structuredContent"]
        inspection_id, issue_id = inspection["inspection"]["id"], inspection["issues"][0]["id"]
        feedback = call("record_feedback", {"id": issue_id, "body": {"date": day(self.today), "notes": "已整改"}})["structuredContent"]
        action_id = feedback["actions"][0]["id"]
        call("update_issue_action", {"id": issue_id, "actionId": action_id, "body": {"date": day(self.today), "notes": "修订的整改反馈"}})
        require(call("get_issue", {"id": issue_id})["structuredContent"]["issue"]["feedbackNotes"] == "修订的整改反馈", "MCP action editing failed")
        reviewed = call("review_issue", {"id": issue_id, "body": {"date": day(self.today), "conclusion": "复查通过"}})["structuredContent"]
        require(reviewed["issue"]["status"] == "closed", "MCP review failed")
        export = call("export_rectification_record", {"id": inspection_id})
        require(any(content["type"] == "resource" for content in export["content"]), "MCP Word export did not return a resource")
        call("return_issue", {"id": issue_id, "body": {"reason": "验收退回"}})
        require(self.json("GET", "/api/issues/" + issue_id)["issue"]["status"] == "pending", "MCP return failed")
        call("delete_inspection", {"id": inspection_id, "confirm": True})
        call("set_point_relations", {"id": point_id, "body": {"matterIds": []}})
        call("delete_matter", {"id": matter["id"], "confirm": True})
        call("delete_point", {"id": point_id, "confirm": True})
        self.json("GET", "/api/points/" + point_id, expected=404)
        from mcp_catalog import exercise_catalog
        exercise_catalog(call, by_name, readonly, JPEG)
        # Generate a token, verify persistence and live revocation without a host restart.
        issued = self.json("PUT", "/api/system/mcp", {"mode": "read", "tokenAction": "generate"})
        token = issued["token"]
        require(len(token) == 64 and issued["settings"]["hasToken"], "Token generation failed")
        config = json.loads(settings_path.read_text(encoding="utf-8"))
        require(token not in settings_path.read_text(encoding="utf-8") and config["mcp"]["tokenHash"].lower() == hashlib.sha256(token.encode()).hexdigest(), "Raw MCP token was persisted")
        require("token" not in self.json("GET", "/api/system/mcp"), "Settings GET leaked token")
        rpc("tools/list", expected=401)
        auth = {"Authorization": "Bearer " + token}
        require(rpc("tools/list", extra_headers=auth)["tools"], "New MCP token rejected")
        self.stop()
        self.start()
        require(self.json("GET", "/api/system/mcp")["mode"] == "read", "MCP permission did not survive restart")
        require(rpc("tools/list", extra_headers=auth)["tools"], "MCP token did not survive restart")
        replacement = self.json("PUT", "/api/system/mcp", {"mode": "write", "tokenAction": "generate"})["token"]
        require(replacement != token, "Token rotation reused secret")
        rpc("tools/list", extra_headers=auth, expected=401)
        require(rpc("tools/list", extra_headers={"Authorization": "Bearer " + replacement})["tools"], "Rotated token rejected")
        self.json("PUT", "/api/system/mcp", {"mode": "off", "tokenAction": "clear"})
        rpc("tools/list", expected=404)

    def run(self) -> None:
        self.start(seed=True)
        for name, action in (
            ("startup, persistence location, settings and static-cache policy", self.test_startup_and_settings),
            ("modern and legacy MCP discovery, local access, schema, write and media", self.test_mcp),
            ("offline PMTiles archive ranges and schema compatibility", self.test_pmtiles_archive),
            ("dictionary and point CRUD, filters and reference protection", self.test_dictionaries_and_points),
            ("normal/multi-issue inspections, JPEG upload and transactional photo association", self.test_inspections_and_photos),
            ("feedback, optional-photo review, closure and return audit trail", self.test_state_transitions),
            ("calendar periods, deadline boundaries and dashboard/list agreement", self.test_dashboard),
            ("temporary points, thumbnails, batch rollback and unified remediation", self.test_version2_workflows),
            ("issue categories, activity CRUD, photos and activity exports", self.test_activities_and_types),
            ("matters, shared tags, point attachments and linked activities", self.test_matters_tags_attachments),
            ("host-local LAN listening, IPv6, live rebinding, command override and missing-adapter fallback", self.test_listening),
            ("consistent backup, restore confirmation, invalid ZIP and failed-preservation safety", self.test_backups),
            ("orphan cleanup, future-record reminders, graceful restart and idempotent demo seed", self.test_cleanup_and_restart),
            ("restart recovery before and after restore commit, with old evidence retained", self.test_interrupted_restore),
            ("unsupported versions and legacy layout are rejected without changing files", self.test_unsupported_data_is_unchanged),
        ):
            if self.skip_listening and action == self.test_listening:
                self.report["cases"].append({"name": name, "skipped": True, "reason": "Explicit --skip-listening: host non-loopback adapter checks unavailable; business API cases remain enabled."})
                print("SKIP " + name + " (explicit --skip-listening)", flush=True)
                continue
            self.case(name, action)
        self.report["passed"] = True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", required=True, type=Path, help="Published NativeAOT StreetEcoTool executable (not a production data directory)")
    parser.add_argument("--report", type=Path, default=Path("tests/artifacts/api-smoke-report.json"))
    parser.add_argument("--work-root", type=Path, help="Optional parent for the fresh temporary application directory")
    parser.add_argument("--startup-timeout", type=float, default=30)
    parser.add_argument("--keep-temp", action="store_true", help="Keep only this test's temporary installation for troubleshooting")
    parser.add_argument("--skip-listening", action="store_true", help="Exclude host adapter/rebinding integration checks; record an explicit skipped case")
    args = parser.parse_args()
    executable = args.executable.resolve()
    require(executable.is_file(), "The NativeAOT executable does not exist: " + str(executable))
    if args.work_root:
        args.work_root.mkdir(parents=True, exist_ok=True)
    report_path = args.report.resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    suite = ApiSmoke(executable, args.work_root, args.startup_timeout)
    suite.skip_listening = args.skip_listening
    result = 0
    try:
        suite.run()
    except Exception as error:
        result = 1
        suite.report["failure"] = str(error)
        suite.report["traceback"] = traceback.format_exc()
        print("FAIL " + str(error), file=sys.stderr, flush=True)
    finally:
        try:
            suite.stop()
        except Exception as error:
            result = 1
            suite.report["shutdownFailure"] = str(error)
        suite.log.close()
        shutil.copyfile(suite.log_path, report_path.with_suffix(".server.log"))
        suite.report["passed"] = result == 0
        if args.keep_temp:
            suite.report["temporaryDirectory"] = str(suite.temp)
        report_path.write_text(json.dumps(suite.report, ensure_ascii=False, indent=2), encoding="utf-8")
        if not args.keep_temp:
            shutil.rmtree(suite.temp)
    print(json.dumps({"passed": suite.report["passed"], "cases": len(suite.report["cases"]), "requests": len(suite.report["requests"]), "report": str(report_path)}, ensure_ascii=False), flush=True)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
