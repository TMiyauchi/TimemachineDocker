"""Check CIFS selection without mounting a NAS or reading local credentials."""
import json
import os
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
for mode in ("", "native", "disabled", "tdb"):
    for version in ("", "3.1.1"):
        config = json.loads(subprocess.check_output(
            ["docker", "compose", "-f", "compose.yaml", "-p", "mounttest",
             "--env-file", ".env.example", "config", "--format", "json"],
            cwd=root, env={"PATH": os.environ["PATH"], "HOME": os.environ["HOME"],
                           "TM_XATTR": mode, "NAS_SMB_VERSION": version},
        ))
        service = config["services"]["timemachine"]
        assert service["environment"]["TM_XATTR"] == (mode or "native")
        source, = [v["source"] for v in service["volumes"] if v["target"] == "/backups"]
        volume = config["volumes"][source]
        options = volume["driver_opts"]["o"].split(",")
        assert "vers=" + (version or "3.0") in options
        assert ("noserverino" in options) == (mode != "tdb")
        base = "mounttest_nas" + ("_" + version if version else "")
        assert volume["name"] == base + ("_noserverino" if mode != "tdb" else "")
print("8 Compose mount configurations passed")
