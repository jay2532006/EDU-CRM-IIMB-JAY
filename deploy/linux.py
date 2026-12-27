"""Runs EduCRM natively on Linux (Ubuntu). Linux counterpart to backend/educrm/local.py."""

import base64
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import psycopg  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from cryptography import x509  # noqa: E402
from dotenv import dotenv_values  # noqa: E402
from psycopg import sql  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402

from educrm import certs, gate, seed, share  # noqa: E402
from educrm.settings import (  # noqa: E402
    API_PORT, BROKER_PORT, CHECKPOINTS, DATABASE, LOCAL, MAILPIT_PORT,
    MAILPIT_SMTP_PORT, OFFICE_PORT, PG_PORT, PUBLIC_PORT, SECRETS,
    TUNNEL_METRICS_PORT, database_url,
)

DEMO_DEVICES = ("front-desk-1", "manager-desk")
TOOLS, PGDATA, LOGS, RUN, NGINX = (LOCAL / d for d in ("tools", "pgdata", "logs", "run", "nginx"))

CLOUDFLARED_URL = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"
MAILPIT_URL = "https://github.com/axllent/mailpit/releases/download/v1.35.1/mailpit-linux-amd64.tar.gz"


def say(text: str) -> None:
    print(text, flush=True)


def fetch_tools() -> None:
    cf = TOOLS / "cloudflared" / "cloudflared"
    if not cf.exists():
        say("Downloading cloudflared")
        cf.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(CLOUDFLARED_URL, timeout=120) as r:
            cf.write_bytes(r.read())
        cf.chmod(0o755)

    mp = TOOLS / "mailpit" / "mailpit"
    if not mp.exists():
        say("Downloading mailpit")
        mp.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(MAILPIT_URL, timeout=120) as r:
            data = r.read()
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
            tf.extractall(mp.parent)
        mp.chmod(0o755)


def tool(name: str) -> Path:
    if name == "nginx":
        found = shutil.which("nginx")
        if not found:
            raise SystemExit("nginx is not installed. Run: sudo apt install -y nginx")
        return Path(found)
    found = TOOLS / name / name
    if not found.exists():
        raise SystemExit(f"{name} is missing. Run deploy/ubuntu-setup.sh.")
    return found


def pg(name: str) -> str:
    if os.environ.get("PG_BIN"):
        return str(Path(os.environ["PG_BIN"]) / name)
    folders = sorted(Path("/usr/lib/postgresql").glob("*/bin"), key=lambda p: int(p.parent.name), reverse=True)
    if not folders:
        raise SystemExit("PostgreSQL is not installed. Run: sudo apt install -y postgresql")
    return str(folders[0] / name)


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
    return database_url("educrm_owner", secret("owner", "OWNER_DB_PASSWORD"), database).replace("+psycopg", "")


def owner_engine():
    return create_engine(database_url("educrm_owner", secret("owner", "OWNER_DB_PASSWORD")), hide_parameters=True)


def demo_password() -> str:
    path = LOCAL / "demo-logins.txt"
    if not path.exists():
        path.write_text(f"Password for every demo account: {secrets.token_hex(4)}\n\n" + "\n".join(
            f"{role:<11} {username}" for username, _, role, *_ in seed.STAFF) + "\n", "utf-8")
    return path.read_text("utf-8").splitlines()[0].rsplit(" ", 1)[1]


def device_certificates() -> dict[str, str]:
    return {f.stem: gate.fingerprint(x509.load_pem_x509_certificate(f.read_bytes()))
            for f in sorted((certs.CERTS / "devices").glob("*.crt")) if f.stem in DEMO_DEVICES}


def ensure_database() -> None:
    if not (PGDATA / "PG_VERSION").exists():
        say("Creating the project database")
        password_file = SECRETS / "initdb.tmp"
        password_file.write_text(secret("owner", "OWNER_DB_PASSWORD"), "utf-8")
        try:
            subprocess.run([pg("initdb"), "-D", str(PGDATA), "-U", "educrm_owner", "-A", "scram-sha-256",
                            f"--pwfile={password_file}", "-E", "UTF8", "--locale=C"],
                           check=True, stdout=subprocess.DEVNULL)
        finally:
            password_file.unlink()
        with open(PGDATA / "postgresql.conf", "a", encoding="utf-8") as f:
            f.write(f"\nlisten_addresses = '127.0.0.1'\nport = {PG_PORT}\nmax_connections = 40\n"
                    f"unix_socket_directories = '{PGDATA}'\n")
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


def ensure_dotenv() -> None:
    path = ROOT / ".env"
    if not path.exists():
        shutil.copy(ROOT / ".env.example", path)
    text = path.read_text("utf-8")
    # Default to 0.0.0.0/0 on cloud VMs so remote staff browsers can reach :8443 (tighten to your IP/32 in .env).
    filled = re.sub(r"(?m)^OFFICE_CIDRS=[ \t]*$", "OFFICE_CIDRS=127.0.0.1/32,0.0.0.0/0", text)
    if filled != text:
        path.write_text(filled, "utf-8")


def write_nginx_config(open_staff: bool = False) -> None:
    certs.ensure_server("127.0.0.1")
    values = {
        "MIME": "/etc/nginx/mime.types",
        "DIST": (ROOT / "web" / "dist").as_posix(),
        "CERTS": certs.CERTS.as_posix(),
        "EDGE_SECRET": secret("api", "EDGE_SECRET"),
        "PUBLIC_PORT": PUBLIC_PORT,
        "OFFICE_PORT": OFFICE_PORT,
        "API_PORT": API_PORT,
        "LAN_LISTEN": f"listen 0.0.0.0:{OFFICE_PORT} ssl;\n        listen 127.0.0.1:8444;" if open_staff else f"listen 0.0.0.0:{OFFICE_PORT} ssl;",
    }
    for folder in ("logs", "temp"):
        (NGINX / folder).mkdir(parents=True, exist_ok=True)
    for name in ("nginx.conf", "identity.conf", "visitor.conf"):
        text = (ROOT / "edge" / f"{name}.template").read_text("utf-8")
        for key, value in values.items():
            text = text.replace(f"@@{key}@@", str(value))
        if name == "nginx.conf":
            text = text.replace("listen 127.0.0.1:8443 ssl;\n", "")
            text = "pid " + (NGINX / "logs" / "nginx.pid").as_posix() + ";\n" + text.replace("pid logs/nginx.pid;\n", "")
        if name == "identity.conf" and open_staff:
            # Hackathon/review mode: present the approved front-desk-1 cert so judges don't need to install a .p12.
            encoded_cert = urllib.parse.quote((certs.CERTS / "devices" / "front-desk-1.crt").read_text("utf-8"))
            text = text.replace('proxy_set_header X-Edge-Verify $ssl_client_verify;', 'proxy_set_header X-Edge-Verify "SUCCESS";')
            text = text.replace('proxy_set_header X-Edge-Cert $ssl_client_escaped_cert;', f'proxy_set_header X-Edge-Cert "{encoded_cert}";')
        (NGINX / name).write_text(text, "utf-8")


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
        subprocess.run([pg("pg_ctl"), "start", "-w", "-D", str(PGDATA), "-l", str(LOGS / "postgres.log")],
                       check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def spawn(name: str, cmd: list[str], port: int) -> None:
    if port_open(port):
        raise SystemExit(f"Port {port} is already in use, so {name} cannot start. Run stop first.")
    with open(LOGS / f"{name}.log", "ab") as log:
        process = subprocess.Popen(cmd, cwd=ROOT / "backend", stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                   start_new_session=True)
    (RUN / f"{name}.pid").write_text(str(process.pid))
    wait_for(name, lambda: port_open(port))


def spawn_mailpit() -> None:
    spawn("mailpit", [str(tool("mailpit")), "--listen", f"127.0.0.1:{MAILPIT_PORT}", "--smtp", f"127.0.0.1:{MAILPIT_SMTP_PORT}",
                      "--ui-auth-file", str(ensure_mailpit_login()), "--disable-version-check", "--smtp-disable-rdns", "--quiet"], MAILPIT_PORT)


def tunnel_host(metrics_port: int = TUNNEL_METRICS_PORT) -> str | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{metrics_port}/quicktunnel", timeout=2) as r:
            return json.load(r)["hostname"] or None
    except OSError:
        return None


def public_ip() -> str:
    try:
        with urllib.request.urlopen("https://checkip.amazonaws.com", timeout=5) as r:
            return r.read().decode().strip()
    except OSError:
        return "127.0.0.1"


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
    say("Linux setup finished. Run: .venv/bin/python deploy/linux.py start")


def start(open_staff: bool = False) -> None:
    stop(database=False)
    start_postgres()
    write_nginx_config(open_staff=open_staff)
    nginx_bin = str(tool("nginx"))
    nginx = [nginx_bin, "-p", NGINX.as_posix() + "/", "-c", (NGINX / "nginx.conf").as_posix()]
    test = subprocess.run([*nginx, "-t"], capture_output=True, text=True)
    if test.returncode:
        raise SystemExit(test.stderr)
    spawn_mailpit()
    spawn("broker", [sys.executable, "-m", "educrm.broker"], BROKER_PORT)
    spawn("api", [sys.executable, "-m", "educrm.api"], API_PORT)
    spawn("nginx", nginx, OFFICE_PORT)
    spawn("tunnel", [str(tool("cloudflared")), "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{PUBLIC_PORT}",
                     "--metrics", f"127.0.0.1:{TUNNEL_METRICS_PORT}"], TUNNEL_METRICS_PORT)
    host = wait_for("tunnel", lambda: tunnel_host(TUNNEL_METRICS_PORT), 45)
    public = f"https://{host}"
    (LOCAL / "public-url.txt").write_text(public, "utf-8")
    page = share.write(public)
    if open_staff:
        staff_metrics = TUNNEL_METRICS_PORT + 1
        spawn("staff-tunnel", [str(tool("cloudflared")), "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:8444",
                               "--metrics", f"127.0.0.1:{staff_metrics}"], staff_metrics)
        staff_host = wait_for("staff-tunnel", lambda: tunnel_host(staff_metrics), 45)
        say(f"Public page   {public}\nStaff app     https://{staff_host}  (open review mode - no cert needed)\n"
            f"QR codes      {page}\n" + (LOCAL / "demo-logins.txt").read_text("utf-8").strip())
    else:
        ip = public_ip()
        say(f"Public page   {public}\nStaff app     https://{ip}:{OFFICE_PORT}\nQR codes      {page}\n"
            f"Logins        {LOCAL / 'demo-logins.txt'}\nDevice cert   {certs.CERTS / 'devices' / 'front-desk-1.p12'}")


def stop(database: bool = True, only: str = "") -> None:
    for p in list(RUN.glob("*.pid")):
        if only and p.stem != only:
            continue
        try:
            pid = int(p.read_text())
            os.killpg(pid, signal.SIGTERM)
        except (OSError, ValueError):
            pass
        p.unlink(missing_ok=True)
    if database and (PGDATA / "postmaster.pid").exists():
        subprocess.run([pg("pg_ctl"), "stop", "-D", str(PGDATA), "-m", "fast"], stdout=subprocess.DEVNULL)


def reset() -> None:
    start_postgres()
    was_running = port_open(API_PORT)
    for name in ("api", "mailpit"):
        stop(database=False, only=name)
    with psycopg.connect(owner_url("postgres"), autocommit=True) as db:
        db.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(DATABASE)))
    CHECKPOINTS.unlink(missing_ok=True)
    ensure_database()
    if was_running:
        spawn_mailpit()
        spawn("api", [sys.executable, "-m", "educrm.api"], API_PORT)
    say("Demo data restored.")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["init"]: init()
        case ["start"]: start()
        case ["start", "--open"]: start(open_staff=True)
        case ["stop"]: stop()
        case ["reset"]: reset()
        case _: raise SystemExit("Use: init, start [--open], stop, reset")
