#!/usr/bin/env python3
"""Run Blanket Run on this computer, without AWS. One command:

    python3 scripts/local.py            # start everything, then open the address it prints
    python3 scripts/local.py --reset    # put the demo back to the start, then start

It (1) finds DynamoDB Local on 127.0.0.1 or starts it with Docker or Java, (2) creates the tables and the demo
data, (3) builds the website into frontend/dist-local, and (4) serves the real Lambda handlers and the website on
one port, which phones on the same Wi-Fi can open. Beginner steps: docs/LOCAL.md.

Local sign-in: this file alone turns a "local:<demo user>" token into the user id that API Gateway would have
put in the event. The handlers in backend/src know nothing about it (backend/tests/test_local_mode.py checks that).
"""
from __future__ import annotations

import sys

MIN_PYTHON = (3, 12)
if sys.version_info < MIN_PYTHON:
    sys.exit("Python %d.%d or newer is needed, and this is Python %d.%d.\n"
             "Install it from https://www.python.org/downloads/ (or: brew install python@3.12), "
             "then run: python3.12 scripts/local.py" % (MIN_PYTHON + sys.version_info[:2]))

import argparse
import errno
import importlib
import importlib.util
import json
import mimetypes
import os
import re
import shutil
import signal
import socket
import subprocess
import tarfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

PREFIX = "blanket-local-"
REGION = "ap-south-1"
DB_PORT = 8000
APP_PORT = 8080
CONTAINER = "blanket-run-dynamodb"
DYNAMODB_JAR_URL = "https://d1ni2b6xgvw0s0.cloudfront.net/v2.x/dynamodb_local_latest.tar.gz"
JAVA_HOME_DIR = ROOT / ".local" / "dynamodb-local"   # git-ignored
SITE_DIR = ROOT / "frontend" / "dist-local"           # git-ignored, never dist
TOKEN_PREFIX = "local:"
MAX_BODY = 1_000_000
SWEEP_EVERY = 60  # seconds
MIN_NODE = (20, 19)
HEADERS_FILE = ROOT / "customHttp.yml"  # the Amplify security headers; local mode sends the same ones
LOCAL_SKIPS = ("strict-transport-security",)  # HSTS only makes sense on https, and local mode is plain http


def security_headers(path=HEADERS_FILE):
    """The headers of customHttp.yml, read with a small pattern so local mode needs no YAML library."""
    text = Path(path).read_text()
    found = re.findall(r"- key: '([^']+)'\s*\n\s*value: (?:\"([^\"]*)\"|'([^']*)')", text)
    headers = {key: double or single for key, double, single in found}
    if "Content-Security-Policy" not in headers:
        raise SystemExit("customHttp.yml has no Content-Security-Policy. Restore it before starting.")
    return {key: value for key, value in headers.items() if key.lower() not in LOCAL_SKIPS}

# Things that mean "this is AWS". The local server refuses to start there.
AWS_MARKERS = ("AWS_LAMBDA_FUNCTION_NAME", "AWS_EXECUTION_ENV", "CODEBUILD_BUILD_ID", "AWS_AMPLIFY_APP_ID")


# ---------------------------------------------------------------- checks before anything starts

def node_version():
    try:
        out = subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=10).stdout
        return tuple(int(x) for x in out.strip().lstrip("v").split(".")[:2])
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def docker_ready():
    if not shutil.which("docker"):
        return False
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def java_ready():
    if not shutil.which("java"):
        return False
    try:
        out = subprocess.run(["java", "-version"], capture_output=True, text=True, timeout=20)
        match = re.search(r'version "(\d+)', out.stderr + out.stdout)
        return out.returncode == 0 and bool(match) and int(match.group(1)) >= 17
    except (OSError, subprocess.SubprocessError):
        return False


def problems(need_database_tool, need_site_build):
    """Everything that is missing, each with what to install. Empty list means go."""
    found = []
    if importlib.util.find_spec("boto3") is None:
        found.append("boto3 is not installed.\n    Install it:  python3 -m pip install boto3")
    if need_site_build:
        node = node_version()
        if node is None:
            found.append("Node.js is not installed (it builds the website).\n"
                         "    Install it from https://nodejs.org (the LTS version), or: brew install node")
        elif node < MIN_NODE:
            found.append("Node.js %d.%d is too old. Version %d.%d or newer is needed.\n"
                         "    Install the LTS version from https://nodejs.org, or: brew upgrade node" % (node + MIN_NODE))
    if need_database_tool and not docker_ready() and not java_ready():
        found.append("DynamoDB Local needs Docker or Java, and neither works here.\n"
                     "    Easiest: install Docker Desktop (https://www.docker.com/products/docker-desktop/), open it, wait until\n"
                     "    it says it is running, and run this again.\n"
                     "    Or install Java 17 or newer (brew install openjdk@17, or https://adoptium.net).")
    return found


def refuse_on_aws():
    for name in AWS_MARKERS:
        if os.environ.get(name):
            sys.exit("This script is for a laptop only, and %s is set. Local sign-in must never run on AWS." % name)


def point_boto3_at_local(db_port):
    """Dummy credentials and a loopback endpoint, so nothing here can ever reach real AWS."""
    for name in list(os.environ):
        if name.startswith("AWS_") and name not in ("AWS_DEFAULT_REGION",):
            del os.environ[name]
    os.environ.update({"AWS_ACCESS_KEY_ID": "local", "AWS_SECRET_ACCESS_KEY": "local", "AWS_DEFAULT_REGION": REGION,
                       "AWS_EC2_METADATA_DISABLED": "true", "TABLE_PREFIX": PREFIX,
                       "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost",
                       "DYNAMODB_ENDPOINT": "http://127.0.0.1:%d" % db_port})


# ---------------------------------------------------------------- DynamoDB Local

def dynamo_answers(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            pass
        import boto3
        from botocore.config import Config
        client = boto3.client("dynamodb", endpoint_url="http://127.0.0.1:%d" % port, region_name=REGION,
                              config=Config(connect_timeout=2, read_timeout=3, retries={"max_attempts": 0}))
        client.list_tables(Limit=1)
        return True
    except Exception:
        return False


def lan_address():
    """This computer's address on the Wi-Fi, or None."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))  # no packet is sent
        address = probe.getsockname()[0]
        return None if address.startswith("127.") else address
    except OSError:
        return None
    finally:
        probe.close()


def open_to_wifi(port, address=None):
    address = address or lan_address()
    if not address:
        return False
    try:
        with socket.create_connection((address, port), timeout=1):
            return True
    except OSError:
        return False


def stop_exposed(port, how_to_fix):
    sys.exit("DynamoDB Local on port %d can be reached from the Wi-Fi. It must listen on this computer only.\n"
             "%s" % (port, how_to_fix))


def start_with_docker(port):
    subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True)
    command = ["docker", "run", "-d", "--rm", "--name", CONTAINER, "-p", "127.0.0.1:%d:8000" % port,
               "amazon/dynamodb-local", "-jar", "DynamoDBLocal.jar", "-sharedDb", "-inMemory"]
    started = subprocess.run(command, capture_output=True, text=True)
    if started.returncode != 0:
        sys.exit("Docker could not start DynamoDB Local:\n%s" % started.stderr.strip())
    return lambda: subprocess.run(["docker", "stop", CONTAINER], capture_output=True)


def fetch_jar():
    if (JAVA_HOME_DIR / "DynamoDBLocal.jar").exists():
        return
    JAVA_HOME_DIR.mkdir(parents=True, exist_ok=True)
    archive = JAVA_HOME_DIR / "download.tar.gz"
    print("Downloading DynamoDB Local once (about 50 MB) ...")
    try:
        urllib.request.urlretrieve(DYNAMODB_JAR_URL, archive)
        with tarfile.open(archive) as tar:
            tar.extractall(JAVA_HOME_DIR, filter="data")
    except Exception as error:
        shutil.rmtree(JAVA_HOME_DIR, ignore_errors=True)
        sys.exit("Could not download DynamoDB Local (%s).\nCheck the internet connection, or install Docker instead." % error)
    archive.unlink(missing_ok=True)


def start_with_java(port):
    """The stock jar has no host option and listens on every address (the Wi-Fi too). scripts/java/LoopbackDynamo.java
    starts the same server but binds it to 127.0.0.1. Java runs that one file directly, with no build step."""
    fetch_jar()
    classpath = os.pathsep.join([str(JAVA_HOME_DIR / "DynamoDBLocal.jar"), str(JAVA_HOME_DIR / "DynamoDBLocal_lib" / "*")])
    command = ["java", "-Djava.library.path=%s" % (JAVA_HOME_DIR / "DynamoDBLocal_lib"), "-cp", classpath,
               str(ROOT / "scripts" / "java" / "LoopbackDynamo.java"), "-inMemory", "-port", str(port), "-disableTelemetry"]
    process = subprocess.Popen(command, cwd=JAVA_HOME_DIR, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop():
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
    return stop


def ensure_database(port):
    """Use DynamoDB Local if it already answers on 127.0.0.1, else start it. Returns a function that stops
    what this script started (and nothing else)."""
    if dynamo_answers(port):
        if open_to_wifi(port):
            stop_exposed(port, "Stop it and start it again on this computer only. For Docker:\n"
                               "  docker rm -f $(docker ps -q --filter publish=%d)\n"
                               "  docker run -d --rm -p 127.0.0.1:%d:8000 amazon/dynamodb-local\n"
                               "or just stop it and let this script start its own." % (port, port))
        print("Using the DynamoDB Local that is already running on port %d." % port)
        return lambda: None
    with socket.socket() as probe:
        busy = probe.connect_ex(("127.0.0.1", port)) == 0
    if busy:
        sys.exit("Port %d is in use by something that is not DynamoDB Local. Stop it, or use --db-port." % port)
    if docker_ready():
        print("Starting DynamoDB Local with Docker (first time downloads the image) ...")
        stop = start_with_docker(port)
    else:
        print("Starting DynamoDB Local with Java ...")
        stop = start_with_java(port)
    for _ in range(90):
        if dynamo_answers(port):
            if open_to_wifi(port):
                stop()
                stop_exposed(port, "This way of starting it cannot be limited to this computer. Install Docker instead.")
            return stop
        time.sleep(1)
    stop()
    sys.exit("DynamoDB Local did not start within 90 seconds.")


# ---------------------------------------------------------------- tables and demo data

def make_db(port, prefix=PREFIX):
    from core.db import Db
    return Db(prefix=prefix, endpoint_url="http://127.0.0.1:%d" % port, region=REGION)


def demo_ids():
    import seed
    return {key: "local-" + key for key in seed.PEOPLE}


def ensure_tables(db):
    from core.db import KEYS
    from core.tables import create_tables, delete_tables
    have = set(db.client.list_tables()["TableNames"])
    ours = {db.name(t) for t in KEYS}
    if ours <= have:
        return
    if ours & have:  # half-made: start clean
        for table in KEYS:
            if db.name(table) in have:
                db.client.delete_table(TableName=db.name(table))
        time.sleep(0.5)
    create_tables(db)


def prepare_demo(db, reset):
    import seed
    ensure_tables(db)
    if reset:
        removed = seed.reset_demo(db, demo_ids())
        print("Reset done. Removed: " + ", ".join("%d %s" % (n, t) for t, n in removed.items()) + ".")
    else:
        seed.seed_data(db, demo_ids())


# ---------------------------------------------------------------- routes, read from template.yaml (no YAML package)

def load_routes(template=ROOT / "template.yaml"):
    """[(method, path, "handlers.module")] for every HTTP API event in template.yaml. Reads lines, not YAML."""
    routes, handler_name, path = [], None, None
    for line in Path(template).read_text(encoding="utf-8").splitlines():
        if re.match(r"^  \w+:\s*$", line):          # a new resource starts
            handler_name, path = None, None
        found = re.match(r"^\s+Handler:\s*(\S+)\.handler\s*$", line)
        if found:
            handler_name = found.group(1)
        found = re.match(r"^\s+Path:\s*(\S+)\s*$", line)
        if found:
            path = found.group(1)
        found = re.match(r"^\s+Method:\s*([A-Z]+)\s*$", line)
        if found and handler_name and path:
            routes.append((found.group(1), path, handler_name))
            path = None
    return routes


def compile_routes(routes):
    table = []
    for method, path, module in routes:
        pattern = re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", path)
        table.append((method, path, re.compile("^" + pattern + "$"), module))
    return table


def build_event(route_key, path_params, method, raw_path, query, headers, body, user_id):
    """The same shape API Gateway (HTTP API, payload 2.0) gives a Lambda after its JWT authorizer said yes."""
    return {"version": "2.0", "routeKey": route_key, "rawPath": raw_path, "headers": headers,
            "queryStringParameters": query or None, "pathParameters": path_params or None,
            "body": body or None, "isBase64Encoded": False,
            "requestContext": {"http": {"method": method, "path": raw_path},
                               "authorizer": {"jwt": {"claims": {"sub": user_id}}}}}


def user_of(authorization):
    """'Bearer local:volunteer1' -> 'local-volunteer1', or None. Only demo users are known."""
    import seed
    if not authorization or not authorization.startswith("Bearer " + TOKEN_PREFIX):
        return None
    key = authorization[len("Bearer " + TOKEN_PREFIX):]
    return "local-" + key if key in seed.PEOPLE else None


# ---------------------------------------------------------------- the web server

def make_server(host, port, site_dir=SITE_DIR):
    import seed
    table = compile_routes(load_routes())
    headers_for_all = security_headers()
    modules = {}

    def lambda_handler(name):
        if name not in modules:
            modules[name] = importlib.import_module(name).handler
        return modules[name]

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # one short line, never a token or a body
            sys.stderr.write("%s %s\n" % (self.command, urlsplit(self.path).path))

        def send(self, status, body, content_type="application/json", extra=None):
            self.send_response(status)
            if content_type:
                self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for name, value in headers_for_all.items():
                self.send_header(name, value)
            for name, value in (extra or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, status, data):
            self.send(status, json.dumps(data).encode())

        def find_route(self, method, path):
            for route_method, template, pattern, module in table:
                found = pattern.match(path)
                if route_method == method and found:
                    return "%s %s" % (method, template), found.groupdict(), module
            return None

        def serve_site(self, path):
            root = Path(site_dir).resolve()
            target = (root / path.lstrip("/")).resolve()
            if not (target == root or root in target.parents) or not target.is_file():
                target = root / "index.html"  # the page is one screen app: unknown address -> the app
            if not target.is_file():
                return self.send(503, b"The website has not been built yet.", "text/plain")
            kind = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            self.send(200, target.read_bytes(), kind)

        def handle_any(self):
            url = urlsplit(self.path)
            path = url.path.rstrip("/") or "/"
            if path == "/__local/users" and self.command == "GET":
                return self.send_json(200, {"users": [{"key": k, "name": v[2], "role": v[0]} for k, v in seed.PEOPLE.items()]})
            auth = self.headers.get("Authorization")
            if self.command == "GET" and auth is None:  # a browser opening an address: give it the website
                return self.serve_site(path)
            found = self.find_route(self.command, path)
            if found is None:
                return self.send_json(404, {"message": "Not Found"})
            user_id = user_of(auth)
            if user_id is None:  # what API Gateway answers when the token is missing or wrong
                return self.send_json(401, {"message": "Unauthorized"})
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                return self.send_json(413, {"message": "Too large"})
            body = self.rfile.read(length).decode("utf-8", "replace") if length else None
            headers = {k.lower(): v for k, v in self.headers.items()}
            route_key, params, module = found
            event = build_event(route_key, params, self.command, path, dict(parse_qsl(url.query)), headers, body, user_id)
            reply = lambda_handler(module)(event, None)
            if reply["statusCode"] == 204:  # no body, so no Content-Type either
                return self.send(204, b"", None)
            self.send(reply["statusCode"], reply["body"].encode(), reply.get("headers", {}).get("Content-Type", "application/json"))

        do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = handle_any

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def use_database(prefix, endpoint):
    """Point the real handlers at this database. Called once at start (and by the tests)."""
    from core.db import Db
    from handlers import http
    os.environ["TABLE_PREFIX"] = prefix
    os.environ["DYNAMODB_ENDPOINT"] = endpoint
    http._db = Db(prefix=prefix, endpoint_url=endpoint, region=REGION)


def port_answers(port):
    """Something on this computer already listens on the port (some systems let a second program bind it anyway)."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def make_server_on_free_port(host, first_port, tries=20):
    """Start on first_port, or on the next free port if it is busy. Returns (server, port)."""
    for port in range(first_port, first_port + tries):
        if port_answers(port):
            continue
        try:
            return make_server(host, port), port
        except OSError as error:
            if error.errno not in (errno.EADDRINUSE, errno.EACCES, 10048):  # 10048: "in use" on Windows
                raise
    sys.exit("Ports %d to %d are all busy. Close some programs, or choose a port: --port 9000" % (first_port, first_port + tries - 1))


def sweep_forever(stop_event, every=SWEEP_EVERY):
    """The sweeper handler, run in the background like EventBridge does on AWS (there: every 5 minutes)."""
    from handlers import sweeper
    while not stop_event.wait(every):
        try:
            done = sweeper.handler({}, None)
            if any(done.values() if isinstance(done, dict) else []):
                print("sweeper:", done)
        except Exception as error:  # keep the server alive; show what happened
            print("sweeper failed:", type(error).__name__)


# ---------------------------------------------------------------- the website

def site_is_stale():
    index = SITE_DIR / "index.html"
    if not index.exists():
        return True
    built = index.stat().st_mtime
    watched = [ROOT / "frontend" / n for n in ("package.json", "vite.config.ts", "index.html")]
    watched += [p for p in (ROOT / "frontend" / "src").rglob("*") if p.is_file()]
    return any(p.stat().st_mtime > built for p in watched)


def build_site(force):
    if not force and not site_is_stale():
        return
    frontend = ROOT / "frontend"
    npm = shutil.which("npm") or "npm"
    if not (frontend / "node_modules").exists():
        print("Installing the website's packages (first time only) ...")
        if subprocess.run([npm, "ci"], cwd=frontend).returncode != 0:
            sys.exit("npm could not install the packages. Check the internet connection and try again.")
    print("Building the website into frontend/dist-local ...")
    if subprocess.run([npm, "run", "build:local"], cwd=frontend).returncode != 0:
        sys.exit("The website did not build. The messages above say why.")


# ---------------------------------------------------------------- main

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true",
                        help="Put the demo back to the start (removes non-demo organisations, lets volunteers apply again)")
    parser.add_argument("--port", type=int, default=APP_PORT, help="Port of the app (default %d)" % APP_PORT)
    parser.add_argument("--db-port", type=int, default=DB_PORT, help="Port of DynamoDB Local (default %d)" % DB_PORT)
    parser.add_argument("--rebuild", action="store_true", help="Build the website again even if nothing changed")
    args = parser.parse_args()

    refuse_on_aws()
    point_boto3_at_local(args.db_port)
    have_boto3 = importlib.util.find_spec("boto3") is not None
    missing = problems(need_database_tool=not (have_boto3 and dynamo_answers(args.db_port)), need_site_build=True)
    if missing:
        print("Something needs installing first:\n")
        for item in missing:
            print(" * " + item + "\n")
        sys.exit(1)

    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))  # `kill` stops cleanly too
    stop_database = ensure_database(args.db_port)
    stop_sweeper = threading.Event()
    server = None
    try:
        db = make_db(args.db_port)
        prepare_demo(db, args.reset)
        use_database(PREFIX, "http://127.0.0.1:%d" % args.db_port)
        build_site(args.rebuild)
        server, port = make_server_on_free_port("0.0.0.0", args.port)
        if port != args.port:
            print("\nPort %d is busy, so Blanket Run uses port %d instead." % (args.port, port))
        threading.Thread(target=sweep_forever, args=(stop_sweeper,), daemon=True).start()
        address = lan_address()
        print("\nBlanket Run is running (local demo, simulated data).")
        print("  This computer:   http://localhost:%d" % port)
        if address:
            print("  Phones on the same Wi-Fi:   http://%s:%d" % (address, port))
        print("  Only port %d is open to the Wi-Fi. DynamoDB Local listens on this computer only." % port)
        print("  Press Ctrl+C to stop.\n")
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
    finally:
        stop_sweeper.set()
        if server:
            server.server_close()
        stop_database()


if __name__ == "__main__":
    main()
