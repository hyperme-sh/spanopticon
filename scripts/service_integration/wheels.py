"""Build only the checked out service and the exact Git sources in its lock."""
from pathlib import Path
import re
import subprocess
import tomllib
from urllib.parse import parse_qs, urlsplit

cache = Path.cwd().parent / "components"
packages = tomllib.loads(Path("uv.lock").read_text())["package"]
wheels = []
skip = []
for package in packages:
    source = package["source"]
    if "registry" in source:
        continue
    if "editable" in source:
        project = Path(source["editable"])
        output = Path.cwd() / "build-ci" / package["name"]
    else:
        url, sha = source["git"].split("#")
        repo = url.split("?")[0]
        if not re.fullmatch(r"https://github.com/hyperme-sh/[\w.-]+\.git", repo) or not re.fullmatch("[a-f0-9]{40}", sha):
            raise ValueError("Expected a pinned component checkout")
        skip.extend(["--no-install-package", package["name"]])
        project = cache / sha / "source"
        output = cache / sha / "dist" / package["name"]
        if not project.exists():
            subprocess.run(["git", "init", "-q", str(project)], check=True)
            subprocess.run(["git", "fetch", "-q", "--depth=1", repo, sha], cwd=project, check=True)
            subprocess.run(["git", "checkout", "-q", "--detach", sha], cwd=project, check=True)
        subdir = parse_qs(urlsplit(url).query).get("subdirectory", ["."])[0]
        project = project / subdir
    if not output.exists():
        subprocess.run(["uv", "build", "--python", "3.13", "--wheel", "--out-dir", str(output), str(project)],
                       check=True)
    wheel, = output.glob("*.whl")
    wheels.append(str(wheel))

subprocess.run(["uv", "sync", "--python", "3.13", "--all-packages", "--frozen", "--no-build",
                "--no-install-workspace", *skip], check=True)
subprocess.run(["uv", "pip", "install", "--no-config", "--python", ".venv/bin/python", "--no-deps",
                "--no-index", "--no-build", *wheels], check=True)
