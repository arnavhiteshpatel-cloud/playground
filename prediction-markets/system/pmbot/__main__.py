"""CLI:  python -m pmbot run --config config/paper.toml [--mode paper|live|collect]
        python -m pmbot report --config ...       python -m pmbot kill / resume
        python -m pmbot dashboard --config ... [--port 8765]   python -m pmbot status"""
from __future__ import annotations
import argparse, time
from . import config as C


def main():
    ap = argparse.ArgumentParser(prog="pmbot")
    ap.add_argument("cmd", choices=["run", "report", "kill", "resume", "dashboard", "status"])
    ap.add_argument("--config", default=None)
    ap.add_argument("--mode", default=None, choices=["paper", "live", "collect"])
    ap.add_argument("--cycles", type=int, default=None)
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    cfg = C.load(a.config)
    if a.mode:
        cfg.mode = a.mode
    if a.cmd == "kill":
        cfg.kill_switch_file.write_text(time.ctime()); print("KILL switch engaged:", cfg.kill_switch_file); return
    from .ledger import Ledger
    if a.cmd == "resume":
        cfg.kill_switch_file.unlink(missing_ok=True)
        lg = Ledger(cfg.db_path)
        for m in ("paper", "live"):
            lg.db.execute("DELETE FROM kv WHERE k=?", (f"halted:{m}",))
        print("kill switch removed and loss-limit halts cleared"); return
    if a.cmd == "report":
        from .report import daily
        lg = Ledger(cfg.db_path)
        for d in (1, 7, 30):
            print(daily(lg, "live" if cfg.mode == "live" else "paper", d)); return_ = None
        return
    if a.cmd == "status":
        lg = Ledger(cfg.db_path)
        for m in ("paper", "live"):
            hb = lg.kv_get(f"heartbeat:{m}")
            print(m, "heartbeat", f"{time.time() - hb:.0f}s ago" if hb else "never", "halted:", lg.kv_get(f"halted:{m}"))
        print("kill switch:", cfg.kill_switch_file.exists()); return
    if a.cmd == "dashboard":
        from .dashboard import serve
        serve(cfg, a.port); return
    if cfg.mode == "collect":
        from .collector import run
        run(cfg, a.cycles); return
    from .runner import Runner
    Runner(cfg).run(a.cycles)


if __name__ == "__main__":
    main()
