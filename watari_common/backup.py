"""Offline/admin only SQLite snapshot tooling. No network, overwrite, or live restore."""
import argparse
import json
import os
import sqlite3
import tempfile
from pathlib import Path

def open_readonly(path):
    return sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True,timeout=5)

def verify(path):
    with open_readonly(path) as c:
        if c.execute("PRAGMA integrity_check").fetchall()!=[("ok",)] or c.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("database validation failed")
        tables=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        counts={name:c.execute('SELECT count(*) FROM "'+name.replace('"','""')+'"').fetchone()[0] for name in tables}
        return {"ok":True,"user_version":c.execute("PRAGMA user_version").fetchone()[0],"counts":counts}

def snapshot(source,destination):
    source,destination=Path(source).resolve(),Path(destination).absolute()
    if source==destination.resolve() or not source.is_file():
        raise ValueError("source must be an existing database distinct from destination")
    destination.parent.mkdir(parents=True,exist_ok=True)
    # No overwrites: reserve output path and create a private, temporary validated snapshot.
    fd=os.open(destination,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    os.close(fd)
    tmp=None
    try:
        fd,tmp=tempfile.mkstemp(dir=destination.parent,prefix=".backup-")
        os.close(fd)
        with open_readonly(source) as src, sqlite3.connect(tmp) as dst:
            src.backup(dst)
        report=verify(tmp)
        os.replace(tmp,destination)
        return report
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    finally:
        if tmp:
            Path(tmp).unlink(missing_ok=True)

def verify_set(runtime,core,light,ryuzaki):
    reports={name:verify(path) for name,path in (("runtime",runtime),("core",core),("light",light),("ryuzaki",ryuzaki))}
    with open_readonly(runtime) as r, open_readonly(light) as l, open_readonly(core) as c, open_readonly(ryuzaki) as z:
        registrations={sid:did for sid,did in r.execute("SELECT service_id,docker_id FROM instances")}
        command_ids={x[0] for x in r.execute("SELECT command_id FROM commands")}
        issues=[]
        for sid,did in l.execute("SELECT target_id,docker_id FROM cases"):
            if registrations.get(sid)!=did: issues.append("case target identity not matched")
        for command,result in l.execute("SELECT command_id,result FROM death_note"):
            if result and command not in command_ids: issues.append("recorded execution missing Runtime command")
        for sid,did in r.execute("SELECT target_id,docker_id FROM quarantines WHERE released_at IS NULL"):
            if registrations.get(sid)!=did: issues.append("open quarantine identity mismatch")
        for (sid,) in c.execute("SELECT eyes_id FROM eyes_models"):
            if sid not in registrations: issues.append("Eyes observation without registration")
        for table in ("pending_reports","agent_pending_reports"):
            if z.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                for (payload,) in z.execute(f"SELECT payload FROM {table} WHERE delivered=0"):
                    event=json.loads(payload)
                    if registrations.get(event.get("target_id"))!=event.get("docker_id"): issues.append("pending report target mismatch")
        return {"ok":not issues,"databases":reports,"issues":sorted(set(issues)),
                "note":"Cross-reference review only; Docker state must be reconciled before live restore."}

def main():
    parser=argparse.ArgumentParser()
    subs=parser.add_subparsers(dest="command",required=True)
    for command in ("backup","restore-test"):
        p=subs.add_parser(command)
        p.add_argument("source");p.add_argument("destination")
    p=subs.add_parser("verify");p.add_argument("source")
    p=subs.add_parser("verify-set")
    for name in ("runtime","core","light","ryuzaki"):p.add_argument(name)
    a=parser.parse_args()
    if a.command=="verify":
        report=verify(a.source)
    elif a.command=="verify-set":
        report=verify_set(a.runtime,a.core,a.light,a.ryuzaki)
    else:
        report=snapshot(a.source,a.destination)
    print(json.dumps(report,sort_keys=True))
    return 0 if report["ok"] else 1
if __name__=="__main__":
    raise SystemExit(main())
