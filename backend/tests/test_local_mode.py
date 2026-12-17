"""Local mode (scripts/local.py): the real handlers over HTTP, the demo story, and the guards that keep the
local sign-in out of production and off AWS."""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import local  # noqa: E402
import seed  # noqa: E402
from world import World, check_all, scan  # noqa: E402

FRONTEND = ROOT / "frontend"


# ---------------------------------------------------------------- the local sign-in stays out of production

LOCAL_SIGN_IN_WORDS = re.compile(r"local:|BLANKET_LOCAL|__local|localdev|local[_ -]?(sign|auth|token|user|login)", re.I)


def test_backend_src_has_no_local_sign_in_code():
    hits = []
    for path in (ROOT / "backend" / "src").rglob("*"):
        if path.is_file() and path.suffix in (".py", ".md", ".txt", ".json", ".yaml", ".yml"):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if LOCAL_SIGN_IN_WORDS.search(line):
                    hits.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    assert not hits, hits


def test_only_scripts_local_py_reads_the_local_token_on_the_server_side():
    readers = [p.relative_to(ROOT).as_posix() for p in (ROOT / "scripts").glob("*.py")
               if '"local:"' in p.read_text(encoding="utf-8") or "TOKEN_PREFIX" in p.read_text(encoding="utf-8")]
    assert readers == ["scripts/local.py"]


def test_aws_template_and_the_amplify_build_know_nothing_about_local_mode():
    template = (ROOT / "template.yaml").read_text(encoding="utf-8")
    assert not LOCAL_SIGN_IN_WORDS.search(template)
    assert "DYNAMODB_ENDPOINT" not in template  # the handlers could otherwise be pointed away from AWS
    amplify = (ROOT / "amplify.yml").read_text(encoding="utf-8")
    assert "npm run build\n" in amplify and "localdev" not in amplify and "dist-local" not in amplify
    assert "baseDirectory: dist\n" in amplify


def test_local_build_goes_to_a_git_ignored_folder_never_to_dist():
    config = (FRONTEND / "vite.config.ts").read_text(encoding="utf-8")
    assert 'mode === "localdev" ? "dist-local" : "dist"' in config
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").split()
    assert "dist-local/" in ignored and "dist/" in ignored and ".local/" in ignored
    assert local.SITE_DIR == FRONTEND / "dist-local"
    assert '"--outDir"' not in (ROOT / "scripts" / "local.py").read_text(encoding="utf-8")


def _build(mode_args, out):
    npm = shutil.which("npm")
    if not npm or not (FRONTEND / "node_modules").exists():
        pytest.skip("SKIPPED: Node packages are not installed (cd frontend && npm ci), so the build check did not run")
    run = subprocess.run([npm, "exec", "--", "vite", "build", *mode_args, "--outDir", str(out), "--emptyOutDir"],
                         cwd=FRONTEND, capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr
    return "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in Path(out).rglob("*.js"))


def test_the_production_build_has_no_local_sign_in_and_the_local_build_has_it(tmp_path):
    production = _build([], tmp_path / "prod")
    for marker in ("blanket-local-signin", "blanket-local-user", "local:", "/__local/users", "Pick a demo user"):
        assert marker not in production, f"production build contains {marker!r}"
    local_build = _build(["--mode", "localdev"], tmp_path / "local")
    assert "blanket-local-signin" in local_build and "/__local/users" in local_build


def test_the_local_server_refuses_to_start_on_aws():
    for marker in local.AWS_MARKERS:
        run = subprocess.run([sys.executable, str(ROOT / "scripts" / "local.py")], capture_output=True, text=True,
                             env={**os.environ, marker: "x"}, timeout=60)
        assert run.returncode != 0 and "never run on AWS" in (run.stdout + run.stderr), marker


def test_boto3_is_pointed_at_this_computer_only(monkeypatch):
    for name, value in (("AWS_PROFILE", "real"), ("AWS_SESSION_TOKEN", "t"), ("AWS_ACCESS_KEY_ID", "AKIAREAL")):
        monkeypatch.setenv(name, value)
    local.point_boto3_at_local(8000)
    assert os.environ["DYNAMODB_ENDPOINT"] == "http://127.0.0.1:8000"
    assert os.environ["AWS_ACCESS_KEY_ID"] == "local" and "AWS_PROFILE" not in os.environ \
        and "AWS_SESSION_TOKEN" not in os.environ


# ---------------------------------------------------------------- clear messages when something is missing

def test_missing_tools_are_named_with_what_to_install(monkeypatch):
    monkeypatch.setattr(local.importlib.util, "find_spec", lambda name: None)
    monkeypatch.setattr(local, "node_version", lambda: None)
    monkeypatch.setattr(local, "docker_ready", lambda: False)
    monkeypatch.setattr(local, "java_ready", lambda: False)
    text = "\n".join(local.problems(need_database_tool=True, need_site_build=True))
    assert "pip install boto3" in text and "Node.js is not installed" in text and "nodejs.org" in text
    assert "Docker or Java" in text and "docker.com" in text and "adoptium.net" in text


def test_old_node_is_named_and_nothing_is_reported_when_all_is_present(monkeypatch):
    monkeypatch.setattr(local, "node_version", lambda: (18, 0))
    assert "too old" in "\n".join(local.problems(False, True))
    monkeypatch.setattr(local, "node_version", lambda: (22, 1))
    monkeypatch.setattr(local, "docker_ready", lambda: False)
    monkeypatch.setattr(local, "java_ready", lambda: True)
    assert local.problems(True, True) == []


def test_old_python_gets_a_clear_message_even_though_the_file_must_parse_there():
    import ast
    source = (ROOT / "scripts" / "local.py").read_text(encoding="utf-8")
    ast.parse(source, feature_version=(3, 8))            # an old Python can read the file far enough to print the message
    assert "Python %d.%d or newer is needed" in source and "MIN_PYTHON = (3, 12)" in source


def test_dynamodb_local_open_to_the_wifi_is_detected():
    with socket.socket() as everywhere, socket.socket() as only_here:
        everywhere.bind(("0.0.0.0", 0)); everywhere.listen()
        only_here.bind(("127.0.0.1", 0)); only_here.listen()
        # 127.0.0.2 stands in for the Wi-Fi address: it is reached only by a socket that listens on every address
        assert local.open_to_wifi(everywhere.getsockname()[1], "127.0.0.2")
        assert not local.open_to_wifi(only_here.getsockname()[1], "127.0.0.2")


# ---------------------------------------------------------------- the server

@pytest.fixture
def server(db, monkeypatch):
    from handlers import http
    monkeypatch.setattr(http, "_db", http._db)
    local.use_database(db.prefix, db.endpoint_url)
    seed.seed_data(db, local.demo_ids())
    httpd = local.make_server("127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def api(base, user, method, path, body=None, token=None):
    headers = {"Idempotency-Key": uuid.uuid4().hex, "Content-Type": "application/json"}
    if user or token:
        headers["Authorization"] = f"Bearer {token or 'local:' + user}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            return reply.status, json.loads(reply.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def test_routes_come_from_template_yaml_and_cover_every_http_event():
    template = (ROOT / "template.yaml").read_text(encoding="utf-8")
    assert len(local.load_routes()) == len(re.findall(r"^\s+Method: [A-Z]+$", template, re.M)) >= 25


def test_missing_or_wrong_tokens_get_401_like_api_gateway(server):
    for token in ("not-a-jwt", "local:nobody", "local:", "local:../admin", "local:admin2"):
        assert api(server, None, "GET", "/me", token=token)[0] == 401, token
    assert api(server, None, "POST", "/loads/ld_1/claim")[0] == 401      # a write without any token
    assert api(server, "volunteer1", "GET", "/nothing-here")[0] == 404
    assert api(server, "volunteer1", "GET", "/me")[0] == 200


def test_the_picker_lists_only_demo_users_and_nothing_needs_a_password(server):
    status, data = api(server, None, "GET", "/__local/users")
    assert status == 200
    assert [u["key"] for u in data["users"]] == list(seed.PEOPLE)
    assert {u["role"] for u in data["users"]} == {"admin", "keeper", "shelter", "volunteer"}


def test_the_website_is_served_for_browser_addresses(server, tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>app</html>")
    (tmp_path / "assets" / "a.js").write_text("1")
    httpd = local.make_server("127.0.0.1", 0, site_dir=tmp_path)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        for path, want in (("/", b"app"), ("/assets/a.js", b"1"), ("/some/screen", b"app"), ("/../../etc/passwd", b"app")):
            with urllib.request.urlopen(base + path, timeout=10) as reply:
                assert want in reply.read(), path
    finally:
        httpd.shutdown(); httpd.server_close()


def test_the_sweeper_runs_in_the_background(monkeypatch):
    from handlers import sweeper
    calls = []
    monkeypatch.setattr(sweeper, "handler", lambda event, context: calls.append(1) or {"released": 0})
    stop = threading.Event()
    thread = threading.Thread(target=local.sweep_forever, args=(stop, 0.05), daemon=True)
    thread.start()
    time.sleep(0.4)
    stop.set(); thread.join(2)
    assert len(calls) >= 3 and not thread.is_alive()
    assert local.SWEEP_EVERY == 60


def test_prepare_demo_creates_tables_seeds_and_resets_over_the_same_database(db):
    seed.seed_data(db, local.demo_ids())
    local.ensure_tables(db)                      # already there: nothing happens
    local.prepare_demo(db, reset=True)           # --reset works on a database that already has the demo
    assert len(scan(db, "Loads")) == 1 and len(scan(db, "Requests")) == 2


# ---------------------------------------------------------------- the full story over HTTP

def by_shelter(run, name):
    return next(s for s in run["stops"] if s["shelter_name"] == name)


def test_full_demo_story_over_http(server, db):
    world = World(db)
    world.total_added = 20

    # Two volunteers see the load and claim it at the same moment: one wins.
    status, listing = api(server, "volunteer1", "GET", "/loads")
    assert status == 200 and len(listing["loads"]) == 1
    load_id = listing["loads"][0]["load_id"]
    gate, results = threading.Barrier(2), {}

    def claim(user):
        gate.wait()
        results[user] = api(server, user, "POST", f"/loads/{load_id}/claim")

    threads = [threading.Thread(target=claim, args=(u,)) for u in ("volunteer1", "volunteer2")]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert sorted(r[0] for r in results.values()) == [200, 409], results
    winner = next(u for u, r in results.items() if r[0] == 200)
    loser = "volunteer2" if winner == "volunteer1" else "volunteer1"
    assert results[loser][1]["error"]["code"] in ("ALREADY_CLAIMED", "CONFLICT", "NOTHING_MATCHES")
    check_all(world, "after the race")

    # She picks it up: all 20 go to Lantern House, who needs 20 tonight.
    status, run = api(server, winner, "POST", f"/loads/{load_id}/pickup")
    assert status == 200 and run["status"] == "IN_TRANSIT"
    assert [(s["shelter_name"], s["qty"], s["status"]) for s in run["stops"]] == [("Lantern House", 20, "CONFIRMED")]

    # Lantern House cuts its need to 8 while she is driving.
    status, requests = api(server, "lantern", "GET", "/requests")
    request_id = requests["requests"][0]["request_id"]
    status, cut = api(server, "lantern", "PATCH", f"/requests/{request_id}", {"needed": 8})
    assert status == 200 and cut["needed"] == 8
    check_all(world, "after the cut")

    # The app proposes 8 to Lantern and 12 to the next shelter (waiting for her yes).
    status, mine = api(server, winner, "GET", "/my-runs")
    run = mine["active"]
    lantern, asha = by_shelter(run, "Lantern House"), by_shelter(run, "Asha Night Shelter")
    assert (lantern["qty"], lantern["status"]) == (8, "CONFIRMED")
    assert (asha["qty"], asha["status"]) == (12, "PROPOSED")
    assert any(n["type"] for n in api(server, winner, "GET", "/notices")[1]["notices"])

    # She accepts, then delivers both.
    assert api(server, winner, "POST", f"/stops/{asha['stop_id']}/accept")[0] == 200
    assert api(server, winner, "POST", f"/stops/{lantern['stop_id']}/deliver", {"qty": 8})[0] == 200
    status, done = api(server, winner, "POST", f"/stops/{asha['stop_id']}/deliver", {"qty": 12})
    assert status == 200 and done["status"] == "CLOSED" and done["delivered"] == 20

    # The ledger shows 8 + 12 = 20, and both equations hold.
    status, board = api(server, "admin", "GET", "/dashboard")
    assert status == 200 and board["totals"]["delivered"] == 20 and board["totals"]["on_the_road"] == 0
    assert sorted(s["delivered_qty"] for s in scan(db, "Stops") if s["status"] == "DELIVERED") == [8, 12]
    check_all(world, "end of the story")
    assert api(server, winner, "GET", "/my-runs")[1]["active"] is None
    # the volunteer who lost can claim again later; nobody is stuck holding a load
    assert all("active_load_id" not in p for p in scan(db, "Profiles"))
