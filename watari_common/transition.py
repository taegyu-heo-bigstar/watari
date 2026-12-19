"""Offline migration checks. Sources are never opened for writing."""
import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from .backup import open_readonly, snapshot, verify, verify_set

TABLES = {
    "runtime": ("instances", "connections", "commands", "quarantines", "recovery_checks"),
    "core": ("eyes_models", "models", "analysis_events"),
    "light": ("cases", "reports", "death_note", "policy_versions"),
    "ryuzaki": ("pending_reports", "agent_pending_reports"),
    "mikami": ("reviews", "history"),
    "matsuda": ("oversight", "evidence", "assessments"),
}


def inspect(paths, governed):
    report = verify_set(*(paths[k] for k in ("runtime", "core", "light", "ryuzaki")))
    if not report["ok"]:
        raise ValueError(", ".join(report["issues"]))
    checks = {}
    for role, path in paths.items():
        counts = verify(path)["counts"]
        with open_readonly(path) as db:
            tables = list(TABLES[role])
            if role == "runtime":
                if db.execute("SELECT 1 FROM commands WHERE status IN ('RUNNING','UNKNOWN')").fetchone():
                    raise ValueError("reconcile runtime commands first")
                authority = ("NORMAL", 1)
                if governed or "light_authority" in counts:
                    authority = db.execute("SELECT state,epoch FROM light_authority WHERE singleton=1").fetchone()
                    if not authority or (not governed and authority != ("NORMAL", 1)):
                        raise ValueError("authority incompatible with classic mode")
                checks["authority"] = authority
                if governed:
                    tables += ["authority_history"]
                if "service_requests" in counts and db.execute(
                        "SELECT 1 FROM service_requests WHERE result IS NULL").fetchone():
                    raise ValueError("unfinished service change")
            if role == "light" and not governed and db.execute(
                    "SELECT 1 FROM death_note WHERE approval IN ('PENDING','APPROVED') AND result IS NULL").fetchone():
                raise ValueError("resolve classic approvals first")
            if role == "mikami" and db.execute("SELECT 1 FROM reviews WHERE state='DISPATCHING'").fetchone():
                raise ValueError("reconcile review dispatch first")
            if role == "matsuda" and db.execute(
                    "SELECT 1 FROM assessments WHERE transition IS NOT NULL AND receipt IS NULL").fetchone():
                raise ValueError("reconcile authority transition first")
            if role == "ryuzaki":
                tables += [name for name in counts if "review" in name]
            for table in tables:
                if table not in counts or not table.isidentifier():
                    raise ValueError(f"invalid or missing table in {role}")
                fingerprint = hashlib.sha256()
                for row in db.execute(f'SELECT * FROM "{table}" ORDER BY rowid'):
                    fingerprint.update(repr(row).encode() + b"\n")
                checks[role + "." + table] = (counts[table], fingerprint.hexdigest())
    return checks


def run(root, governed, destination, compare=False):
    roles = list(TABLES)[:6 if governed else 4]
    with tempfile.TemporaryDirectory() as tmp:
        paths = {}
        for role in roles:
            source = root / role / (("watari" if role == "core" else role) + ".db")
            if not source.is_file():
                raise ValueError(f"missing {role} database")
            # SQLite may need writable shared memory when opening a WAL database.
            paths[role] = Path(tmp) / (role + ".db")
            for suffix in ("", "-wal", "-journal"):
                file = Path(str(source) + suffix)
                if file.exists():
                    shutil.copyfile(file, str(paths[role]) + suffix)
        before = inspect(paths, governed)
        saved = {role: destination / path.name for role, path in paths.items()}
        if not compare:
            destination.mkdir(mode=0o700)
            for role, path in paths.items():
                snapshot(path, saved[role])
        after = inspect(saved, governed)
        if before != after:
            different = [k for k in before.keys() | after.keys() if before.get(k) != after.get(k)]
            raise ValueError("manual reconciliation required for " + ", ".join(sorted(different)))
        return {k: v if k == "authority" else v[0] for k, v in before.items()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", choices=["classic", "governed"])
    parser.add_argument("operation", choices=["snapshot", "compare"])
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(Path("/volumes"), args.source == "governed", args.directory,
                         args.operation == "compare"), sort_keys=True))


if __name__ == "__main__":
    main()
