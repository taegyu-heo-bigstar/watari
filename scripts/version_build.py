"""Generate metadata from validated build arguments, never from runtime env or .git."""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = 'watari'
ROLES = {'watari-core': {'watari.runtime-http': '1'}, 'kira-task-force': {'watari.runtime-http': '1'}, 'ryuzaki': {'watari.runtime-http': '1'}, 'light': {'watari.runtime-http': '1'}, 'mikami': {'watari.runtime-http': '1'}, 'matsuda': {'watari.runtime-http': '1'}}
IMAGES = {'watari-core': 'watari-runtime', 'kira-task-force': 'watari-runtime', 'ryuzaki': 'watari-runtime', 'light': 'watari-runtime', 'mikami': 'watari-runtime', 'matsuda': 'watari-runtime'}

def make(component, version, revision="", dirty="unknown", built=True):
    original = (ROOT / "VERSION").read_text().strip()
    if original != version or not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", version):
        raise ValueError("build version differs from VERSION")
    if revision and not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("revision must be a full Git SHA or empty")
    if dirty not in ("true", "false", "unknown") or (dirty == "false" and not revision):
        raise ValueError("invalid dirty/revision declaration")
    return dict(schema_version=1, project=PROJECT, image_component=IMAGES[component] if built else None,
                component=component, version=version, revision=revision or None,
                dirty={"true":True,"false":False,"unknown":None}[dirty], contracts=ROLES[component])

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("component", choices=ROLES)
    parser.add_argument("version")
    parser.add_argument("revision")
    parser.add_argument("dirty")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(make(args.component,args.version,args.revision,args.dirty),sort_keys=True)+"\n")

if __name__ == "__main__":
    main()
