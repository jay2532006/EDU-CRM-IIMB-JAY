"""Runs EduCRM natively on Windows. Called by setup.ps1, demo.ps1, reset-demo.ps1 and stop.ps1."""

import base64
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from cryptography import x509
from dotenv import dotenv_values
from psycopg import sql
from sqlalchemy import create_engine

from . import certs, gate, seed, share
from .settings import (API_PORT, BROKER_PORT, CHECKPOINTS, DATABASE, LOCAL, MAILPIT_PORT, MAILPIT_SMTP_PORT, OFFICE_PORT, PG_PORT, PUBLIC_PORT, ROOT, SECRETS,
                       TUNNEL_METRICS_PORT, database_url)

DEMO_DEVICES = ("front-desk-1", "manager-desk")

TOOLS, PGDATA, LOGS, RUN, NGINX = (LOCAL / d for d in ("tools", "pgdata", "logs", "run", "nginx"))
QUIET = subprocess.CREATE_NO_WINDOW

DOWNLOADS = {
    "nginx": ("https://nginx.org/download/nginx-1.30.9.zip", "db2abd0f1a9fcee92a07ecaeb929a721fe40efe1171ea8cecb3317297791559a"),
    "cloudflared": ("https://github.com/cloudflare/cloudflared/releases/download/2026.12.2/cloudflared-windows-amd64.exe",
                    "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264"),
    "mailpit": ("https://github.com/axllent/mailpit/releases/download/v1.35.1/mailpit-windows-amd64.zip",
                "9d2c3cff5066130b4ec441a6d4e8bc53bc291ad9eaaab640ae120f912d708d27"),
}


def say(text: str) -> None:
    print(text, flush=True)


# ---------- setup ----------

def fetch_tool(name: str) -> None:
    url, digest = DOWNLOADS[name]
    folder = TOOLS / name
    if folder.exists():
        return
    say(f"Downloading {name}")
    with urllib.request.urlopen(url, timeout=60) as reply:
        data = reply.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise RuntimeError(f"{name}: the download does not match its pinned checksum, so it was not installed.")
    partial = TOOLS / f"{name}.partial"
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    if url.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            archive.extractall(partial)
    else:
        (partial / f"{name}.exe").write_bytes(data)
    partial.rename(folder)


def fetch_tools() -> None:
    with ThreadPoolExecutor() as pool:
        list(pool.map(fetch_tool, DOWNLOADS))


def tool(name: str) -> Path:
    found = next((TOOLS / name).rglob(f"{name}.exe"), None)
    if not found:
        raise SystemExit(f"{name} is missing. Run setup.ps1.")
    return found


def pg(name: str) -> str:
    folders = [Path(os.environ["PG_BIN"])] if os.environ.get("PG_BIN") else sorted(
        Path(os.environ["ProgramFiles"], "PostgreSQL").glob("*/bin"), key=lambda p: int(p.parent.name), reverse=True)
    if not folders:
        raise SystemExit("PostgreSQL is not installed. Get the Windows installer from postgresql.org, or set PG_BIN.")
    return str(folders[0] / f"{name}.exe")


def write_env(path: Path, values: dict[str, str]) -> None:
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), "utf-8")


def ensure_secrets() -> None:
    if (SECRETS / "owner.env").exists():
        return
    internal = secrets.token_hex(32)
    write_env(SECRETS / "api.env", {
        "CRM_DB_PASSWORD": secrets.token_hex(24), "EDGE_SECRET": secrets.token_hex(32), "INTERNAL_SECRET": internal})
    write_env(SECRETS / "broker.env", {
        "VAULT_DB_PASSWORD": secrets.token_hex(24), "INTERNAL_SECRET": internal,
        "VAULT_KEY": base64.b64encode(secrets.token_bytes(32)).decode(), "VAULT_MATCH_KEY": secrets.token_hex(32)})
    write_env(SECRETS / "owner.env", {"OWNER_DB_PASSWORD": secrets.token_hex(24)})


def ensure_mailpit_login() -> Path:
    """The test mailbox shows real addresses, so its web page needs a password that only the broker has."""
    path, login = SECRETS / "broker.env", SECRETS / "mailpit-login.txt"
    values = dotenv_values(path)
    if "MAILPIT_PASSWORD" not in values:
        values["MAILPIT_PASSWORD"] = secrets.token_hex(24)
        write_env(path, values)
    login.write_text(f"broker:{values['MAILPIT_PASSWORD']}\n", "utf-8")
    return login


def secret(process: str, key: str) -> str:
    return dotenv_values(SECRETS / f"{process}.env")[key]


def owner_url(database: str) -> str:
    """For psycopg. SQLAlchemy uses owner_engine()."""
    return database_url("educrm_owner", secret("owner", "OWNER_DB_PASSWORD"), database).replace("+psycopg", "")


def ensure_database() -> None:
    """A PostgreSQL data folder of our own, so existing databases on this PC are never touched."""
    if not (PGDATA / "PG_VERSION").exists():
        say("Creating the project database")
        password_file = SECRETS / "initdb.tmp"
        password_file.write_text(secret("owner", "OWNER_DB_PASSWORD"), "utf-8")
        try:
            subprocess.run([pg("initdb"), "-D", str(PGDATA), "-U", "educrm_owner", "-A", "scram-sha-256",
                            f"--pwfile={password_file}", "-E", "UTF8", "--locale=C"],
                           check=True, stdout=subprocess.DEVNULL, creationflags=QUIET)
        finally:
            password_file.unlink()
        with open(PGDATA / "postgresql.conf", "a", encoding="utf-8") as f:
            f.write(f"\nlisten_addresses = '127.0.0.1'\nport = {PG_PORT}\nmax_connections = 40\n")
    start_postgres()
    with psycopg.connect(owner_url("postgres"), autocommit=True) as db:
        for role, process, key in (("educrm_api", "api", "CRM_DB_PASSWORD"), ("educrm_broker", "broker", "VAULT_DB_PASSWORD")):
            if not db.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone():
                db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role), sql.Literal(secret(process, key))))
        name = sql.Identifier(DATABASE)
        if not db.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DATABASE,)).fetchone():
            db.execute(sql.SQL("CREATE DATABASE {}").format(name))
            db.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(name))
            db.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO educrm_api, educrm_broker").format(name))
    with psycopg.connect(owner_url(DATABASE)) as db:
        db.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
        db.execute("CREATE SCHEMA IF NOT EXISTS crm")
        db.execute("CREATE SCHEMA IF NOT EXISTS vault")
        db.execute("GRANT USAGE ON SCHEMA crm TO educrm_api")
        db.execute("GRANT USAGE ON SCHEMA vault TO educrm_broker")
    migrations = Config()
    migrations.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
    with owner_engine().begin() as db:
        migrations.attributes["connection"] = db
        command.upgrade(migrations, "head")
        if seed.is_empty(db):
            seed.fill(db, dotenv_values(SECRETS / "broker.env"), demo_password(), device_certificates())


def owner_engine():
    return create_engine(database_url("educrm_owner", secret("owner", "OWNER_DB_PASSWORD")), hide_parameters=True)


def demo_password() -> str:
    """One generated password for all demo staff, so none is ever committed."""
    path = LOCAL / "demo-logins.txt"
    if not path.exists():
        path.write_text(f"Password for every demo account: {secrets.token_hex(4)}\n\n" + "\n".join(
            f"{role:<11} {username}" for username, _, role, *_ in seed.STAFF) + "\n", "utf-8")
    return path.read_text("utf-8").splitlines()[0].rsplit(" ", 1)[1]


def device_certificates() -> dict[str, str]:
    """Name and fingerprint of the certificates already issued, so a reset keeps installed browsers working."""
    return {f.stem: gate.fingerprint(x509.load_pem_x509_certificate(f.read_bytes()))
            for f in sorted((certs.CERTS / "devices").glob("*.crt")) if f.stem in DEMO_DEVICES}


def lan_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # Picks the outgoing address. UDP connect sends nothing.
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def ensure_dotenv() -> None:
    path = ROOT / ".env"
    if not path.exists():
        shutil.copy(ROOT / ".env.example", path)
    text = path.read_text("utf-8")
    # Set once, at setup. Following the current network would make any cafe Wi-Fi "the office".
    filled = re.sub(r"(?m)^OFFICE_CIDRS=[ \t]*$", f"OFFICE_CIDRS=127.0.0.1/32,{lan_ip()}/32", text)
    if filled != text:
        path.write_text(filled, "utf-8")


def write_nginx_config() -> None:
    ip = lan_ip()
    certs.ensure_server(ip)
    values = {
        "MIME": (tool("nginx").parent / "conf" / "mime.types").as_posix(), "DIST": (ROOT / "web" / "dist").as_posix(),
        "CERTS": certs.CERTS.as_posix(), "EDGE_SECRET": secret("api", "EDGE_SECRET"),
        "PUBLIC_PORT": PUBLIC_PORT, "OFFICE_PORT": OFFICE_PORT, "API_PORT": API_PORT,
        "LAN_LISTEN": f"listen {ip}:{OFFICE_PORT} ssl;" if ip != "127.0.0.1" else "",
    }
    for folder in ("logs", "temp"):
        (NGINX / folder).mkdir(parents=True, exist_ok=True)
    for name in ("nginx.conf", "identity.conf", "visitor.conf"):
        text = (ROOT / "edge" / f"{name}.template").read_text("utf-8")
        for key, value in values.items():
            text = text.replace(f"@@{key}@@", str(value))
        (NGINX / name).write_text(text, "utf-8")


def init() -> None:
    for folder in (TOOLS, LOGS, RUN, SECRETS, certs.CERTS):
        folder.mkdir(parents=True, exist_ok=True)
    fetch_tools()
    ensure_secrets()
    ensure_dotenv()
    certs.ensure_ca()
    for name in DEMO_DEVICES:
        if not (certs.CERTS / "devices" / f"{name}.crt").exists():
            certs.issue_device(name)
    ensure_database()
    write_nginx_config()
    say("Setup finished. Add your keys to .env, then run demo.ps1.")


# ---------- processes ----------

def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def wait_for(what: str, ready, seconds: int = 30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = ready()
        if result:
            return result
        time.sleep(0.3)
    raise SystemExit(f"{what} did not start. See {LOGS}.")


def start_postgres() -> None:
    if not port_open(PG_PORT):
        subprocess.run([pg("pg_ctl"), "start", "-w", "-D", str(PGDATA), "-l", str(LOGS / "postgres.log")], check=True,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=QUIET)


def spawn(name: str, command: list[str], port: int) -> None:
    if port_open(port):
        raise SystemExit(f"Port {port} is already in use, so {name} cannot start. Run stop.ps1 first.")
    with open(LOGS / f"{name}.log", "ab") as log:
        process = subprocess.Popen(command, cwd=ROOT / "backend", stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                   creationflags=QUIET | subprocess.CREATE_NEW_PROCESS_GROUP)
    (RUN / f"{name}.pid").write_text(str(process.pid))
    wait_for(name, lambda: port_open(port))


def spawn_api() -> None:
    spawn("api", [sys.executable, "-m", "educrm.api"], API_PORT)


def spawn_mailpit() -> None:
    """Kept in memory only, so stopping it deletes every message."""
    spawn("mailpit", [str(tool("mailpit")), "--listen", f"127.0.0.1:{MAILPIT_PORT}", "--smtp", f"127.0.0.1:{MAILPIT_SMTP_PORT}",
                      "--ui-auth-file", str(ensure_mailpit_login()), "--disable-version-check", "--smtp-disable-rdns", "--quiet"], MAILPIT_PORT)


def tunnel_host() -> str | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{TUNNEL_METRICS_PORT}/quicktunnel", timeout=2) as r:
            return json.load(r)["hostname"] or None
    except OSError:
        return None


def in_public_dns(host: str) -> bool:
    """Ask Cloudflare directly. Asking Windows too early makes it remember "does not exist"."""
    request = urllib.request.Request(f"https://cloudflare-dns.com/dns-query?name={host}&type=A",
                                     headers={"Accept": "application/dns-json"})
    try:
        with urllib.request.urlopen(request, timeout=5) as r:
            return "Answer" in json.load(r)
    except OSError:
        return False


def start() -> None:
    stop(database=False)
    start_postgres()
    write_nginx_config()
    nginx = [str(tool("nginx")), "-p", NGINX.as_posix() + "/", "-c", "nginx.conf"]
    test = subprocess.run([*nginx, "-t"], capture_output=True, text=True, creationflags=QUIET)
    if test.returncode:
        raise SystemExit(test.stderr)
    spawn_mailpit()
    spawn("broker", [sys.executable, "-m", "educrm.broker"], BROKER_PORT)
    spawn_api()
    spawn("nginx", nginx, OFFICE_PORT)
    spawn("tunnel", [str(tool("cloudflared")), "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{PUBLIC_PORT}",
                     "--metrics", f"127.0.0.1:{TUNNEL_METRICS_PORT}"], TUNNEL_METRICS_PORT)
    host = wait_for("tunnel", tunnel_host, 45)
    public = f"https://{host}"
    try:
        wait_for("tunnel address", lambda: in_public_dns(host), 45)
    except SystemExit:
        say("WARNING: could not confirm the public address yet. Open it yourself before showing the QR code.")
    (LOCAL / "public-url.txt").write_text(public, "utf-8")  # For call links.
    page = share.write(public)
    ip = lan_ip()
    if not gate.on_office_network(ip, dotenv_values(ROOT / ".env").get("OFFICE_CIDRS") or ""):
        say(f"WARNING: this PC is now at {ip}, which is not in OFFICE_CIDRS, so the staff app will refuse it over that address.")
    say(f"Public page   {public}\nStaff app     https://localhost:{OFFICE_PORT}\nQR codes      {page}")


def stop(database: bool = True, only: str = "") -> None:
    pids = {p.stem: int(p.read_text()) for p in RUN.glob("*.pid") if not only or p.stem == only}
    if pids:
        query = " or ".join(f"ProcessId={pid}" for pid in pids.values())
        found = subprocess.run(["powershell", "-NoProfile", "-Command",
                                f"Get-CimInstance Win32_Process -Filter '{query}' | % {{ \"$($_.ProcessId) $($_.CommandLine)\" }}"],
                               capture_output=True, text=True, creationflags=QUIET).stdout
        for name, pid in pids.items():
            # Windows reuses process ids, so only stop one whose command line is ours.
            if re.search(rf"(?m)^{pid} .*(educrm\.{name}|{re.escape(str(TOOLS))})", found):
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=QUIET)
            (RUN / f"{name}.pid").unlink()
    if database and (PGDATA / "postmaster.pid").exists():
        subprocess.run([pg("pg_ctl"), "stop", "-D", str(PGDATA), "-m", "fast"], stdout=subprocess.DEVNULL, creationflags=QUIET)


def reset() -> None:
    """Back to the seed data. Everything visitors typed is gone, and everyone is signed out."""
    start_postgres()
    was_running = port_open(API_PORT)
    for name in ("api", "mailpit"):  # Drops open connections and test emails. The tunnel keeps its address.
        stop(database=False, only=name)
    recreate_database()
    if was_running:
        spawn_mailpit()
        spawn_api()
    say("Demo data restored.")


def edit_log() -> None:
    """For the demo: changes a log row behind the app's back, as a database administrator could. Verify log should then name it."""
    with psycopg.connect(owner_url(DATABASE)) as db:
        row = db.execute("""UPDATE crm.audit_events SET reason = 'Nothing happened.'
                            WHERE id = (SELECT max(id) FROM crm.audit_events WHERE decision = 'refused') RETURNING id""").fetchone()
    say(f"Changed row {row[0]}. Now press Verify log." if row else "There is no refused attempt to change yet.")


def recreate_database() -> None:
    with psycopg.connect(owner_url("postgres"), autocommit=True) as db:
        db.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(DATABASE)))
    CHECKPOINTS.unlink(missing_ok=True)
    ensure_database()


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["init"]: init()
        case ["start"]: start()
        case ["stop"]: stop()
        case ["reset"]: reset()
        case ["edit-log"]: edit_log()
        case ["device", name]:
            say(f"Password: {certs.issue_device(name)[1]}\nCertificate: {certs.CERTS / 'devices' / (name + '.p12')}\n"
                "Open the staff app with it once, then a manager can approve it.")
        case _: raise SystemExit("Use: init, start, stop, reset, edit-log, device <name>")
