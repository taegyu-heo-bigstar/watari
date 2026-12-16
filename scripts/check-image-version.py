"""Compare a built image's application version metadata to its actual image labels."""
import json,sys
from pathlib import Path
info,labels=(json.loads(Path(p).read_text()) for p in sys.argv[1:])
prefix="io.github.taegyu-heo-bigstar.watari."
assert info["schema_version"]==int(labels[prefix+"schema_version"])
assert info["project"]==labels[prefix+"project"]
assert info["image_component"]==labels[prefix+"image_component"]
assert info["version"]==labels["org.opencontainers.image.version"]
assert info["revision"]==(labels["org.opencontainers.image.revision"] or None)
assert info["dirty"]=={"true":True,"false":False,"unknown":None}[labels[prefix+"dirty"]]
assert all(json.loads(labels[prefix+"contracts"]).get(k)==v for k,v in info["contracts"].items())
assert info["revision"] and info["dirty"] is False
print("Image metadata matches application")
