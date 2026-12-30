"""Resolve the three tested submodules to immutable GHCR references."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


def existing_digest(tag):
    result = subprocess.run(
        ["docker", "buildx", "imagetools", "inspect", tag, "--format", "{{.Manifest.Digest}}"],
        capture_output=True, text=True,
    )
    if result.returncode == 0:
        return result.stdout.strip()
    # Only a missing tag is a cache miss. An unreadable child manifest must fail the release.
    error = result.stderr.strip()
    if error.endswith(f"{tag}: not found"):
        return None
    raise RuntimeError(f"Cannot inspect {tag}: {error}")


def build_image(component, tag, source, revision, force):
    with tempfile.TemporaryDirectory() as directory:
        metadata = Path(directory) / "metadata.json"
        subprocess.run([
            "docker", "buildx", "build", "--platform", "linux/amd64",
            *(["--pull", "--no-cache"] if force else []),
            "--label", f"org.opencontainers.image.source={source}",
            "--label", f"org.opencontainers.image.revision={revision}",
            "--metadata-file", str(metadata), "--push", "--tag", tag, component,
        ], check=True)
        return json.loads(metadata.read_text(encoding="utf-8"))["containerimage.digest"]


def publish(repository, source, force, output, summary):
    for component in ("backend", "bot", "miniapp"):
        revision = subprocess.check_output(["git", "rev-parse", f"HEAD:{component}"], text=True).strip()
        image = f"ghcr.io/{repository.lower()}-{component}"
        tag = f"{image}:component-{revision}"
        digest = None if force else existing_digest(tag)
        if digest is None:
            digest = build_image(component, tag, source, revision, force)
            action = "собран"
        else:
            action = "использован готовый образ"
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise ValueError(f"Invalid digest for {tag}")
        print(f"{component}={image}@{digest}", file=output)
        print(f"- **{component}** (`{revision[:12]}`) — {action}, `{image}@{digest}`", file=summary)


if __name__ == "__main__":
    repo = os.environ["GITHUB_REPOSITORY"]
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as outputs, \
            open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as report:
        publish(repo, f"{os.environ['GITHUB_SERVER_URL']}/{repo}",
                os.environ["FORCE_REBUILD"] == "true", outputs, report)
