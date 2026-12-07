"""Drive the NMTLib hook from a normal Python process.

    python tools/probe.py --check                  # spawn, hook, verify, kill
    python tools/probe.py --list                   # module base of a running MoI
    python tools/probe.py --attach --out f.jsonl   # hook a running MoI
    python tools/probe.py --launch --out f.jsonl   # start MoI with the hook live

Run it with the Frida venv, not the shipped runtime:

    D:\\工具\\frida-env\\Scripts\\python.exe tools/probe.py --check

`--launch` and `--check` spawn their own MoI and kill only that pid on exit, so an
instance you already have open is never touched.  `--attach` and `--list` never
kill anything.  Every mode writes one JSON object per line; the first record is
always the module base, so a later read can tell ASLR reboots apart.

Module enumeration goes through the script (`Process.findModuleByName`) rather
than the Python session API: `Session.enumerate_modules` was removed in Frida 17,
and the in-target call is the form that also works on older agents.
"""
import argparse
import json
import pathlib
import queue
import sys
import time

try:
    import frida
except ImportError:
    sys.exit("frida is not importable -- use D:\\工具\\frida-env\\Scripts\\python.exe")

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE / "hooks" / "nmtlib_probe.js"
MOI = pathlib.Path(r"D:\Program Files\MoI 5.0 beta Jul-31-2024\MoI.exe")
TARGET = "MoI.exe"


class Collector:
    """Load the hook script into a session and collect what it reports."""

    def __init__(self, session, out=None):
        self.queue = queue.Queue()
        self.out = open(out, "w", encoding="utf-8") if out else None
        self.script = session.create_script(SCRIPT.read_text(encoding="utf-8"))
        self.script.on("message", self._on_message)
        self.script.load()

    def _on_message(self, message, data):
        if message.get("type") == "error":
            self.queue.put({"kind": "agent-error", "error": str(message.get("description"))[:200]})
            return
        payload = message.get("payload")
        if payload is None:
            return
        if self.out:
            self.out.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self.out.flush()
        self.queue.put(payload)

    def wait_for(self, kinds, seconds):
        """Drain messages until one of `kinds` arrives, printing the rest."""
        deadline = time.time() + seconds
        seen = []
        while time.time() < deadline:
            try:
                record = self.queue.get(timeout=max(0.05, deadline - time.time()))
            except queue.Empty:
                break
            seen.append(record)
            self._echo(record)
            if record.get("kind") in kinds:
                return record, seen
        return None, seen

    def _echo(self, record):
        # A Stalker summary carries thousands of counters; printing it whole would
        # drown the log, and it is already on disk.
        if record.get("kind") == "summary":
            totals = record.get("totals") or {}
            print('{"kind": "summary", "targets": %d, "base": "%s"}'
                  % (len(totals), record.get("base")))
            return
        print(json.dumps(record, ensure_ascii=False))

    def drain(self):
        while True:
            try:
                record = self.queue.get_nowait()
            except queue.Empty:
                return
            self._echo(record)

    def close(self):
        if self.out:
            self.out.close()


def running_pid():
    for process in frida.enumerate_processes():
        if process.name.lower() == TARGET.lower():
            return process.pid
    return None


def check():
    """Prove the instrument route end to end, leaving no process behind.

    Spawning our own MoI is what makes this safe to run while you have MoI open:
    the pid is ours, so killing it cannot lose anyone's work.
    """
    if not MOI.exists():
        print("!! MoI.exe missing at " + str(MOI))
        return 1
    pid = frida.spawn(str(MOI))
    print("# spawned MoI pid %d" % pid)
    try:
        session = frida.attach(pid)
        collector = Collector(session)
        frida.resume(pid)
        ready, seen = collector.wait_for(("ready", "agent-error"), 45)
        collector.drain()
        collector.close()
        session.detach()
    finally:
        try:
            frida.kill(pid)
        except Exception:  # noqa: BLE001 - the pid is ours; best effort
            pass
    if ready is None:
        print("\n!! the hook never reported ready")
        return 1
    hooked = [r for r in seen if r.get("kind") == "hooked"]
    errors = [r for r in seen if r.get("kind") == "error"]
    print("\n%d/%d hook points attached, %d refused" %
          (len(hooked), len(hooked) + len(errors), len(errors)))
    return 0 if not errors else 1


def list_modules():
    pid = running_pid()
    if pid is None:
        print("%s is not running" % TARGET)
        return 1
    session = frida.attach(pid)
    collector = Collector(session)
    collector.wait_for(("ready", "agent-error"), 20)
    collector.drain()
    collector.close()
    session.detach()
    print("# attached to pid %d and detached; MoI left running" % pid)
    return 0


def stream(launch):
    if launch:
        pid = frida.spawn(str(MOI))
        session = frida.attach(pid)
    else:
        pid = running_pid()
        if pid is None:
            print("%s is not running; use --launch" % TARGET)
            return 1
        session = frida.attach(pid)
    collector = Collector(session, out=ns.out)
    if launch:
        frida.resume(pid)
    print("# pid %d, Ctrl-C to stop" % pid)
    try:
        while True:
            time.sleep(0.5)
            collector.drain()
    except KeyboardInterrupt:
        pass
    finally:
        collector.close()
        session.detach()
        if launch:
            try:
                frida.kill(pid)
            except Exception:  # noqa: BLE001
                pass
    return 0


def main():
    global ns
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--attach", action="store_true")
    ap.add_argument("--launch", action="store_true")
    ap.add_argument("--out")
    ns = ap.parse_args()
    if ns.check:
        return check()
    if ns.list:
        return list_modules()
    if not (ns.attach or ns.launch):
        ap.error("pick --check, --list, --attach or --launch")
    return stream(ns.launch)


if __name__ == "__main__":
    sys.exit(main())
