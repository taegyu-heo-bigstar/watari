"""Version discovery without camera/model access or runtime environment overrides."""
import json
from pathlib import Path
from ._product_version import VERSION, PROJECT, ROLES, IMAGES

def metadata(component):
    contracts = ROLES[component]
    result = dict(schema_version=1, project=PROJECT, image_component=None,
                  component=component, version=VERSION, revision=None,
                  dirty=None, contracts=dict(contracts))
    build_file = Path(__file__).with_name("_build_version.json")
    if build_file.is_file():
        build = json.loads(build_file.read_text())
        if (build["project"], build["version"], build["image_component"]) != (PROJECT, VERSION, IMAGES[component]):
            raise RuntimeError("inconsistent build metadata")
        result.update(image_component=build["image_component"], revision=build["revision"], dirty=build["dirty"])
    return result
