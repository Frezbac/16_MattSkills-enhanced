"""Mattskills Enhanced: per-host setup and scoped handoff checks (Python 3.9+)."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT = Path.home() / ".mattskills-enhanced"
DATABASE = ROOT / "handoffs.sqlite3"
HANDLER = ROOT / "mattskills_handoff.py"
EVENTS = ("UserPromptSubmit", "Stop", "Interrupt")
HOSTS = ("codex", "claude", "deepseek")
DELAY = 300


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        f.write(content)
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def detect_host():
    markers = {
        "codex": ("CODEX_THREAD_ID", "CODEX_SESSION_ID"),
        "claude": ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID"),
        "deepseek": ("DSH_SESSION_ID",),
    }
    found = [host for host, names in markers.items() if any(os.getenv(k) for k in names)]
    return found[0] if len(found) == 1 else None


@contextlib.contextmanager
def install_lock():
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / "install.lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def ensure(host):
    if host != "codex":
        reasons = {
            "claude": "Claude Code Stop omits user interrupts; the adapter cannot cancel a pending independent check reliably.",
            "deepseek": "The supported DeepSeek bridge has no verified interrupt and idle/readback contract.",
        }
        return {"host": host, "mode": "manual", "reason": reasons.get(host, "Host identity is ambiguous.")}
    if os.name != "nt":
        return {"host": host, "mode": "manual", "reason": "Independent desktop reminders are implemented on Windows."}
    config = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "hooks.json"
    with install_lock():
        before = config.read_bytes() if config.exists() else None
        data = json.loads(before.decode("utf-8-sig")) if before is not None else {}
        hooks = data.setdefault("hooks", {})
        args = [Path(sys.executable).resolve().as_posix(), "-I", HANDLER.as_posix(), "event"]
        command = subprocess.list2cmdline(args) if os.name == "nt" else shlex.join(args)
        content = Path(__file__).read_bytes()
        updated = not HANDLER.exists() or HANDLER.read_bytes() != content
        changed = False
        for event in EVENTS:
            groups = hooks.setdefault(event, [])
            registered = False
            for group in groups:
                items = group["hooks"]
                if not isinstance(items, list):
                    raise ValueError("Invalid hook list")
                kept = []
                for item in items:
                    cmd = item.get("command", "")
                    owned = item.get("type") == "command" and re.search(
                        r'(?:^|[/\\])mattskills_handoff\.py["\x27]?\s+event\s*$', cmd
                    )
                    if not owned:
                        kept.append(item)
                    elif not registered and not group.get("matcher") and cmd == command:
                        kept.append(item)
                        registered = True
                    else:
                        changed = True
                items[:] = kept
            if not registered:
                groups.append({"hooks": [{"type": "command", "command": command}]})
                changed = True
        if before != (config.read_bytes() if config.exists() else None):
            raise ValueError("Hook configuration changed during installation; retry.")
        if updated:
            atomic_write(HANDLER, content)
        if changed:
            if before is not None:
                backup = ROOT / ("hooks-" + hashlib.sha256(before).hexdigest()[:16] + ".json.bak")
                if not backup.exists():
                    atomic_write(backup, before)
            atomic_write(config, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
    return {"host": host, "mode": "registered", "action": "installed/repaired" if changed or updated else "skipped",
            "config": str(config), "activation": "Check host trust/reload and registered-session event receipt; use manual handoff until active."}


def db():
    ROOT.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DATABASE, timeout=3, isolation_level="IMMEDIATE")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY, project TEXT NOT NULL, batch TEXT NOT NULL, cwd TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'work', detail TEXT NOT NULL DEFAULT '',
            busy INTEGER NOT NULL DEFAULT 0, seen TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS deliveries (
            leader TEXT, recipient TEXT, ref TEXT, version TEXT, due REAL,
            state TEXT NOT NULL, PRIMARY KEY(leader,recipient,ref)
        );
    """)
    return con


def canonical(path):
    return os.path.normcase(str(Path(path).resolve()))


def worker(leader, recipient, ref):
    flags = {}
    if os.name == "nt":
        flags["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        flags["start_new_session"] = True
    subprocess.Popen([sys.executable, "-I", str(HANDLER), "watch", leader, recipient, ref],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)


def notice(row):
    message = "Handoff %s (%s): check recipient %s for startup evidence. Leader: %s" % (
        row["ref"], row["version"], row["recipient"], row["leader"])
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxTimeoutW(None, message, "MattSkills-enhanced", 0x40, 0, 30000)


def check_due(con, leader, recipient, ref):
    keys = (leader, recipient, ref)
    with con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("""SELECT d.*, s.busy FROM deliveries d JOIN sessions s ON s.id=d.recipient
            WHERE leader=? AND recipient=? AND ref=? AND state='waiting'""", keys).fetchone()
        if not row or row["due"] > time.time() or row["busy"]:
            return
        con.execute("UPDATE deliveries SET state='reminder' WHERE leader=? AND recipient=? AND ref=?", keys)
    notice(row)


def event(payload):
    sid = payload.get("session_id")
    if not sid or not payload.get("cwd") or not DATABASE.exists():
        return
    kind = payload.get("hook_event_name")
    if kind not in EVENTS:
        return
    with contextlib.closing(db()) as con:
        return session_event(con, sid, kind, payload)


def session_event(con, sid, kind, payload):
    with con:
        con.execute("BEGIN IMMEDIATE")
        session = con.execute("SELECT * FROM sessions WHERE id=? AND cwd=?", (sid, canonical(payload["cwd"]))).fetchone()
        if not session:
            return
        if kind == "Interrupt":
            con.execute("UPDATE sessions SET status='paused',busy=0,seen=? WHERE id=?", (kind,sid))
            con.execute("UPDATE deliveries SET state='paused' WHERE (recipient=? OR leader=?) AND state IN ('waiting','reminder')", (sid,sid))
            return
        busy = kind == "UserPromptSubmit"
        con.execute("UPDATE sessions SET busy=?,seen=? WHERE id=?", (busy,kind,sid))
        if busy:
            return
        pending = con.execute("SELECT ref FROM deliveries WHERE leader=? AND state='reminder' LIMIT 1", (sid,)).fetchone()
        due = con.execute("SELECT leader,recipient,ref FROM deliveries WHERE recipient=? AND state='waiting' AND due<=?", (sid,time.time())).fetchall()
        continuation = session["status"] != "paused" and (session["status"] == "work" or pending)
        if continuation and not payload.get("stop_hook_active"):
            con.execute("UPDATE sessions SET busy=1 WHERE id=?", (sid,))
            return {"decision": "block", "reason": "核对本批组账，继续本票可做事项或未送达交接。完成、具体阻塞及接手人须登记。"
                    + (" 检查未开工交接 " + pending["ref"] if pending else "")}
    for row in due:
        worker(*row)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    install = sub.add_parser("ensure")
    install.add_argument("--host", choices=HOSTS)
    sub.add_parser("event")
    register = sub.add_parser("register")
    for field in ("session", "project", "batch", "cwd"):
        register.add_argument(field)
    state = sub.add_parser("state")
    state.add_argument("session")
    state.add_argument("status", choices=("work","done","blocked","paused"))
    state.add_argument("detail", help="ledger receipt, or concrete blocker and owner")
    for name in ("delivered","started","watch"):
        command = sub.add_parser(name)
        for field in ("leader","recipient","ref"):
            command.add_argument(field)
        if name != "watch":
            command.add_argument("version")
    sub.add_parser("status").add_argument("session")
    a = p.parse_args()
    if a.cmd == "ensure":
        return ensure(a.host or detect_host())
    if a.cmd == "event":
        return event(json.load(sys.stdin))
    with contextlib.closing(db()) as con:
        return ledger_command(con, a)


def ledger_command(con, a):
    with con:
        if a.cmd == "register":
            values = (a.session, canonical(a.project), a.batch, canonical(a.cwd))
            row = con.execute("SELECT id,project,batch,cwd FROM sessions WHERE id=?", (a.session,)).fetchone()
            if row and tuple(row) != values:
                prior = con.execute("SELECT status FROM sessions WHERE id=?", (a.session,)).fetchone()
                outstanding = con.execute("""SELECT 1 FROM deliveries WHERE (leader=? OR recipient=?)
                    AND state IN ('waiting','reminder') LIMIT 1""", (a.session,a.session)).fetchone()
                if prior["status"] != "done" or outstanding:
                    raise ValueError("Finish the current batch and its outstanding handoffs first")
                con.execute("UPDATE sessions SET project=?, batch=?, cwd=?, status='work', detail='', busy=0, seen='' WHERE id=?",
                            (*values[1:], a.session))
            con.execute("INSERT OR IGNORE INTO sessions(id,project,batch,cwd) VALUES(?,?,?,?)", values)
        elif a.cmd == "state":
            if not a.detail.strip():
                raise ValueError("Receipt or blocker and owner required")
            if not con.execute("UPDATE sessions SET status=?, detail=? WHERE id=?", (a.status,a.detail,a.session)).rowcount:
                raise ValueError("Unregistered session")
        elif a.cmd == "status":
            s = con.execute("SELECT * FROM sessions WHERE id=?", (a.session,)).fetchone()
            return {"session": dict(s) if s else None, "deliveries": [dict(i) for i in con.execute(
                "SELECT * FROM deliveries WHERE leader=? OR recipient=?", (a.session,a.session))]}
        else:
            keys = (a.leader,a.recipient,a.ref)
            if a.cmd == "watch":
                row = con.execute("SELECT due FROM deliveries WHERE leader=? AND recipient=? AND ref=?", keys).fetchone()
                if row:
                    time.sleep(max(0, row["due"] - time.time()))
                    check_due(con, *keys)
                return
            if a.cmd == "started":
                if not con.execute("UPDATE deliveries SET state='started' WHERE leader=? AND recipient=? AND ref=? AND version=?", (*keys,a.version)).rowcount:
                    raise ValueError("Unknown receipt/version")
                return
            con.execute("BEGIN IMMEDIATE")
            sessions = con.execute("SELECT project,batch,status FROM sessions WHERE id IN (?,?)", (a.leader,a.recipient)).fetchall()
            if len(sessions) != 2 or tuple(sessions[0])[:2] != tuple(sessions[1])[:2]:
                raise ValueError("Both sessions must be registered in the same project and batch")
            if any(session["status"] == "paused" for session in sessions):
                raise ValueError("A participant is paused; resume only on user instruction")
            con.execute("INSERT OR IGNORE INTO deliveries VALUES(?,?,?,?,?,'waiting')", (*keys,a.version,time.time()+DELAY))
            row = con.execute("SELECT version,state FROM deliveries WHERE leader=? AND recipient=? AND ref=?", keys).fetchone()
            if row["version"] != a.version:
                raise ValueError("Use a fresh handoff id for a new revision")
            if row["state"] == "waiting":
                con.commit()
                worker(*keys)


if __name__ == "__main__":
    try:
        result = main()
        if result is not None:
            print(json.dumps(result, ensure_ascii=True))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error) as exc:
        if sys.argv[1:2] == ["ensure"]:
            print(json.dumps({"mode":"manual","reason":str(exc)}))
        else:
            print(str(exc), file=sys.stderr)
            sys.exit(1)
