"""Test cho phần quản trị và chạy thử của máy chủ: quyền của key, model tạm dừng, lịch sử lượt gọi, báo lỗi /v1, lần chạy thử.

Không nạp model nào: các hàm gọi model thay bằng hàm giả, dữ liệu nằm ở thư mục tạm.
Chạy: python -m scripts.test_server
"""
import hashlib
import json
import os
import tempfile
import time

HOME = tempfile.mkdtemp(prefix="trat-test-")
os.environ.update(TRAT_HOME=HOME, TRAT_API_TOKEN="may-chu", TRAT_ADMIN_PASSWORD="", TRAT_UPSTREAM_URL="", TRAT_PROXY="1")

from fastapi.testclient import TestClient  # noqa: E402

from server import access, api_try, calls, playground, provider, releases, store  # noqa: E402
from server import main  # noqa: E402

provider.warmup = lambda: provider._warmed.set()
main.llm.keep_primed = lambda: None
asked: list[tuple[str, dict]] = []


def fake(model: str):
    def run(data: dict, images: list) -> dict:
        asked.append((model, data))
        if data.get("text") == "hỏng":
            raise RuntimeError("model hỏng")
        return {"ok": model}
    return run


for name in list(provider.HANDLERS):
    if name != "trat-search":
        provider.HANDLERS[name] = fake(name)
client = TestClient(main.app)


def say(model: str, content, key: str = "may-chu", **headers):
    return client.post("/v1/chat/completions", json={"model": model, "messages": [{"role": "user", "content": content}]},
                       headers={"Authorization": f"Bearer {key}", **headers})


def new_key(**limits) -> tuple[str, str]:
    made = client.post("/api/keys", json={"name": "thử", **limits})
    assert made.status_code == 200, made.text
    return made.json()["id"], made.json()["key"]


def test_errors_say_what_is_wrong():
    broken = say("trat-extract", '<du_lieu>{"text": "a"b"}</du_lieu>')
    assert broken.status_code == 400 and "bị hỏng" in broken.json()["error"]["message"], broken.text
    # chỗ xuống dòng để nguyên trong chuỗi vẫn nhận, vì client tự ghép chuỗi hay gặp
    assert say("trat-extract", '<du_lieu>{"text": "a\nb"}</du_lieu>').status_code == 200
    assert say("trat-extract", "<du_lieu> </du_lieu>").status_code == 200  # thẻ để trống là không có dữ liệu, không phải JSON hỏng
    picture = say("trat-ocr", [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}])
    assert picture.status_code == 400 and "ảnh thứ 1" in picture.json()["error"]["message"]
    link = say("trat-ocr", [{"type": "image_url", "image_url": {"url": "https://a.vn/x.png"}}])
    assert link.status_code == 400 and "địa chỉ web" in link.json()["error"]["message"]
    body = client.post("/v1/chat/completions", content=b"{hong", headers={"Authorization": "Bearer may-chu", "Content-Type": "application/json"})
    assert body.status_code == 400 and body.json()["error"]["type"] == "invalid_request_error"
    crash = say("trat-extract", '<du_lieu>{"text": "hỏng"}</du_lieu>')
    assert crash.status_code == 500 and "error" in crash.json()
    assert say("trat-abc", "x").status_code == 400
    assert say("trat-ocr", "x", key="sai").status_code == 401


def test_greeting_without_data_still_passes():
    hello = say("trat-extract", "xin chào")
    assert hello.status_code == 200 and "du_lieu" in hello.json()["warning"]


def test_key_rights():
    kid, raw = new_key(models=["trat-search"])
    assert say("trat-search", '<du_lieu>{"q": "công văn"}</du_lieu>', raw).status_code == 200
    assert say("trat-extract", '<du_lieu>{"text": "a"}</du_lieu>', raw).status_code == 403
    client.patch(f"/api/keys/{kid}", json={"models": None, "paused": True})
    assert "tạm khoá" in say("trat-extract", '<du_lieu>{"text": "a"}</du_lieu>', raw).json()["error"]["message"]
    client.patch(f"/api/keys/{kid}", json={"paused": False, "expires": time.time() - 5})
    assert "hết hạn" in say("trat-extract", '<du_lieu>{"text": "a"}</du_lieu>', raw).json()["error"]["message"]
    client.patch(f"/api/keys/{kid}", json={"expires": None, "ips": ["10.1.0.0/16"]})
    assert say("trat-extract", '<du_lieu>{"text": "a"}</du_lieu>', raw, **{"X-Real-IP": "10.1.2.3"}).status_code == 200
    assert say("trat-extract", '<du_lieu>{"text": "a"}</du_lieu>', raw, **{"X-Real-IP": "10.2.2.3"}).status_code == 403
    assert client.patch(f"/api/keys/{kid}", json={"ips": ["chỗ nào đó"]}).status_code == 400
    assert client.patch(f"/api/keys/{kid}", json={"models": []}).status_code == 400


def test_daily_limit_counts_only_calls_that_ran():
    kid, raw = new_key(daily_limit=2, models=["trat-search"])
    for _ in range(3):
        assert say("trat-extract", '<du_lieu>{"text": "a"}</du_lieu>', raw).status_code == 403
    assert [say("trat-search", '<du_lieu>{"q": "a"}</du_lieu>', raw).status_code for _ in range(3)] == [200, 200, 429]
    view = next(k for k in client.get("/api/keys").json()["keys"] if k["id"] == kid)
    assert view["used_today"] == 2


def test_rotate_and_revoke():
    kid, old = new_key()
    new = client.post(f"/api/keys/{kid}/rotate").json()["key"]
    q = '<du_lieu>{"q": "a"}</du_lieu>'
    assert say("trat-search", q, old).status_code == say("trat-search", q, new).status_code == 200
    store.update_key(kid, old_until=time.time() - 1)
    assert say("trat-search", q, old).status_code == 401
    client.delete(f"/api/keys/{kid}")
    assert say("trat-search", q, new).status_code == 401
    assert client.patch(f"/api/keys/{kid}", json={"name": "a"}).status_code == 404
    assert calls.key_names()[kid] == "thử"  # lịch sử vẫn gọi được tên key đã thu hồi
    assert all("hash" not in k and "old_hash" not in k for k in client.get("/api/keys").json()["keys"])


def test_pause_model():
    client.post("/api/models/trat-search/pause", json={"paused": True})
    stopped = say("trat-search", '<du_lieu>{"q": "a"}</du_lieu>')
    assert stopped.status_code == 503 and "tạm dừng" in stopped.json()["error"]["message"]
    client.post("/api/models/trat-search/pause", json={"paused": False})
    assert say("trat-search", '<du_lieu>{"q": "a"}</du_lieu>').status_code == 200


def test_content_is_kept_only_when_asked():
    kid, raw = new_key()
    secret = '<du_lieu>{"text": "văn bản mật"}</du_lieu>'
    say("trat-extract", secret, raw)
    first = client.get(f"/api/calls?key={kid}").json()["rows"][0]
    assert client.get(f"/api/calls/{first['id']}").json()["request"] is None
    assert b"\xc4\x83n b\xe1\xba\xa3n m" not in (store.DATA / "app.db").read_bytes()  # không lọt vào database
    client.patch(f"/api/keys/{kid}", json={"keep_content": True})
    image = {"type": "image_url", "image_url": {"url": "data:image/png;base64," + "A" * 4000}}
    say("trat-extract", [{"type": "text", "text": secret}, image], raw)
    say("trat-extract", secret, raw)
    kept = client.get(f"/api/calls/{client.get(f'/api/calls?key={kid}').json()['rows'][0]['id']}").json()
    assert "văn bản mật" in kept["request"] and "trat-extract" in kept["response"] and kept["keeps_content"]
    assert calls._strip_images([image])[0]["image_url"]["url"] == "data:image/png;base64,<ảnh 2 KB>"
    store._run("update api_contents set created = ?", (time.time() - 8 * 86400,))
    say("trat-extract", secret, raw)
    calls.clean()
    assert store._one("select count(*) as n from api_contents")["n"] == 1  # quá 7 ngày thì bỏ, lượt vừa gọi thì giữ


def test_history_filters_and_stats():
    kid, raw = new_key(models=["trat-search"])
    say("trat-search", '<du_lieu>{"q": "a"}</du_lieu>', raw)
    say("trat-extract", '<du_lieu>{"text": "a"}</du_lieu>', raw)
    assert client.get(f"/api/calls?key={kid}&status=rejected").json()["total"] == 1
    assert client.get(f"/api/calls?key={kid}&status=ok&model=trat-search").json()["total"] == 1
    assert client.get("/api/calls?status=x").status_code == 400 and client.get("/api/calls?period=x").status_code == 400
    s = client.get(f"/api/stats?key={kid}").json()
    assert (s["calls"], s["rejected"], sum(b["calls"] for b in s["buckets"]), len(s["buckets"])) == (2, 1, 2, 24)
    assert len(client.get("/api/stats?period=7d").json()["buckets"]) == 7
    sheet = client.get(f"/api/calls.csv?key={kid}").content.decode("utf-8")
    assert sheet.startswith("\ufeff") and sheet.count("\r\n") == 3
    assert "\"'=1+1\"" in calls.csv([{"id": 1, "ts": 0, "model": "", "version": None, "key_id": "?", "ip": None, "ms": 0, "status": 401, "note": "=1+1"}])


def test_p95_is_never_below_most_calls():
    rows = [{"ms": ms, "status": 200, "ts": ms} for ms in (10, 20, 9000)]
    assert calls._summary(rows)["p95_ms"] == 9000
    assert calls._summary([{"ms": ms, "status": 200, "ts": ms} for ms in range(1, 101)])["p95_ms"] == 95


def test_strangers_do_not_fill_the_disk():
    before = store.search_calls(0, key_id=calls.STRANGER)[0]
    for _ in range(80):
        say("trat-search", "x", key="do-key-lien-tuc-1234567")
    rows = store.search_calls(0, key_id=calls.STRANGER)
    assert rows[0] - before <= 60 and rows[1][0]["note"] == "do-key-li…"


def test_switch_version():
    folder = releases.MODEL / "releases" / "trat-ocr"
    for v in ("v1", "v2"):
        (folder / v).mkdir(parents=True)
        (folder / v / "a.pth").write_text("x")
    versions = [{"version": v, "date": "2026-12-25", "notes": "", "paths": {"recognizer": f"releases/trat-ocr/{v}/a.pth"}} for v in ("v1", "v2", "v3")]
    releases.PATH.write_text(json.dumps({"models": {"trat-ocr": {"active": "v2", "versions": versions}}}), encoding="utf-8")
    shown = {v["version"]: (v["can_run"], v["why"]) for v in next(m for m in client.get("/api/models").json() if m["id"] == "trat-ocr")["versions"]}
    assert shown == {"v1": (True, None), "v2": (False, "đang chạy"), "v3": (False, "đã xoá tệp")}, shown
    assert client.post("/api/models/trat-ocr/active", json={"version": "v3"}).status_code == 400
    time.sleep(0.02)
    assert client.post("/api/models/trat-ocr/active", json={"version": "v1"}).json()["active"] == "v1"


def wait(trial: dict) -> dict:
    for _ in range(200):
        trial = client.get(f"/api/trials/{trial['id']}").json()
        if trial["status"] != "running":
            return trial
        time.sleep(0.02)
    raise AssertionError("chờ quá lâu")


def test_trials_of_data_models():
    item = client.post("/api/inputs", json={"model": "trat-search", "name": " cv  bộ tài chính ", "data": {"q": "cv bộ tài chính tuần trước", "today": "2026-12-24"}}).json()
    assert item["name"] == "cv bộ tài chính"
    done = wait(client.post("/api/trials", json={"model": "trat-search", "input_id": item["id"]}).json())
    first = done["result"]["items"][0]
    assert {p["key"]: first["q"][p["start"]:p["end"]] for p in first["parts"]} == {"docType": "cv", "org": "bộ tài chính", "date": "tuần trước"}
    assert client.get("/api/trials/last?model=trat-search").json()[item["id"]]["ms"] >= 0
    assert client.put(f"/api/trials/{done['id']}/marks/org", json={"verdict": "wrong", "value": "Bộ Tài chính"}).json() == {"org": {"verdict": "wrong", "value": "Bộ Tài chính"}}
    assert client.put(f"/api/trials/{done['id']}/marks/org", json={"verdict": None}).json() == {}
    client.delete(f"/api/inputs/{item['id']}")
    assert client.get(f"/api/trials/{done['id']}").status_code == 404
    assert client.post("/api/inputs", json={"model": "trat-ocr", "name": "a", "data": {}}).status_code == 400


def test_failed_trial_keeps_its_reason():
    item = client.post("/api/inputs", json={"model": "trat-related", "name": "a", "data": {"text": "hỏng"}}).json()
    done = wait(client.post("/api/trials", json={"model": "trat-related", "input_id": item["id"]}).json())
    assert (done["status"], done["error"]) == ("error", "model hỏng")


def test_file_trials_reuse_ocr_and_stop():
    from PIL import Image
    import io
    packed = io.BytesIO()
    Image.new("RGB", (400, 500), "white").save(packed, "PNG")
    file = client.post("/api/files", files={"files": ("a.png", packed.getvalue(), "image/png")}).json()[0]
    reads = []

    def read(image):
        reads.append(1)
        time.sleep(0.05)
        return [{"text": "Hà Nội, ngày 04 tháng 9 năm 2025", "score": 0.9, "box": [40, 50, 360, 70]}], "Hà Nội, ngày 04 tháng 9 năm 2025"
    provider.read_page = read
    done = wait(client.post("/api/trials", json={"model": "trat-ocr", "file_id": file["id"]}).json())
    assert done["result"]["output"]["pages"][0]["quality"] == "GOOD" and done["result"]["regions"][0]["key"] == "line-0-0"
    wait(client.post("/api/trials", json={"model": "trat-extract", "file_id": file["id"]}).json())
    assert len(reads) == 1  # trích thông tin dùng lại chữ đã đọc
    assert asked[-1] == ("trat-extract", {"text": "Hà Nội, ngày 04 tháng 9 năm 2025"})
    running = client.post("/api/trials", json={"model": "trat-ocr", "file_id": file["id"]}).json()
    client.post(f"/api/trials/{running['id']}/stop")
    assert wait(running)["status"] == "stopped"
    assert client.patch(f"/api/files/{file['id']}", json={"name": "tên mới"}).json()["name"] == "tên mới.png"
    assert client.post("/api/trials", json={"model": "trat-form", "file_id": file["id"]}).status_code == 400
    client.delete(f"/api/files/{file['id']}")
    assert client.get("/api/trials?file_id=" + file["id"]).json() == []


def test_find_value():
    lines = [{"page": 0, "text": "báo cáo Thủ tướng Chính phủ trước ngày 15 tháng", "box": [10, 10, 90, 12]}, {"page": 0, "text": "9 năm 2025.", "box": [10, 13, 30, 15]},
             {"page": 1, "text": "Email: a@b.vn", "box": [10, 20, 50, 22]}]
    split = playground.find_value("2025-09-15", lines)
    assert [s["page"] for s in split] == [0, 0] and split[0]["box"][0] > 60 and split[1]["box"][1] == 13
    assert playground.find_value("a@b.vn", lines)[0]["box"][0] > 25
    assert playground.find_value("2025-10-15", lines) == [] and playground.find_value(None, lines) == []


def test_shared_lists():
    assert len(client.get("/api/shared/units").json()["value"]) == 12
    client.put("/api/shared/units", json={"value": [{"id": "a", "name": "A"}]})
    assert client.get("/api/shared/units").json() == {"value": [{"id": "a", "name": "A"}], "changed": True}
    assert client.put("/api/shared/units", json={"value": None}).json()["changed"] is False
    assert client.get("/api/shared/abc").status_code == 404
    schema = playground.form_schema(api_try.shared("templates")[0])
    assert schema["required"][-1] == "members" and "fullName" in schema["properties"]["members"]["items"]["required"]


def test_old_database_gets_new_columns():
    store._db.executescript("drop table api_calls; create table api_calls (id integer primary key autoincrement, ts real, key_id text, model text, ms integer, status integer);"
                            "insert into api_calls (ts, key_id, model, ms, status) values (1, 'env', 'trat-ocr', 5, 200);")
    store._db = store._connect()
    assert store.get_call(1)["version"] is None and store.add_call("env", "trat-ocr", 5, 200, "v1", "1.2.3.4") == 2


if __name__ == "__main__":
    for name, function in list(globals().items()):
        if name.startswith("test_"):
            function()
            print("qua", name)
    assert hashlib.sha256(b"may-chu").hexdigest() and access.day_start() <= time.time()
