"""Exercise release selection without publishing images or contacting GHCR."""
from io import StringIO
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from release_images import publish


REVISIONS = {"backend": "a" * 40, "bot": "b" * 40, "miniapp": "c" * 40}
PREFIX = "ghcr.io/example/hikari-secretary-"
SOURCE = "https://github.com/Example/hikari-secretary"
EXISTING = "sha256:" + "1" * 64
BUILT = "sha256:" + "2" * 64


class ReleaseImagesTests(unittest.TestCase):
    def setUp(self):
        self.registry = {f"{PREFIX}{name}:component-{sha}": EXISTING for name, sha in REVISIONS.items()}
        self.registry_error = None
        self.inspected = []
        self.built = {}
        self.output = StringIO()

    def docker(self, args, **kwargs):
        if args[:4] == ["docker", "buildx", "imagetools", "inspect"]:
            tag = args[4]
            self.inspected.append(tag)
            if self.registry_error:
                return subprocess.CompletedProcess(args, 1, "", self.registry_error)
            if tag not in self.registry:
                return subprocess.CompletedProcess(args, 1, "", f"ERROR: {tag}: not found\n")
            return subprocess.CompletedProcess(args, 0, self.registry[tag], "")
        self.assertEqual(args[:3], ["docker", "buildx", "build"])
        self.assertTrue(kwargs["check"])
        self.assertIn("--push", args)
        self.built[args[-1]] = args
        path = Path(args[args.index("--metadata-file") + 1])
        path.write_text(json.dumps({"containerimage.digest": BUILT}), encoding="utf-8")
        return subprocess.CompletedProcess(args, 0)

    def release(self, force=False):
        def revision(args, **kwargs):
            return REVISIONS[args[-1].removeprefix("HEAD:")] + "\n"

        with patch("release_images.subprocess.check_output", side_effect=revision), \
                patch("release_images.subprocess.run", side_effect=self.docker):
            publish("Example/hikari-secretary", SOURCE, force, self.output, StringIO())
        return dict(line.split("=", 1) for line in self.output.getvalue().splitlines())

    def test_existing_images_skip_all_builds_but_still_supply_all_digests(self):
        self.assertEqual(self.release(), {name: f"{PREFIX}{name}@{EXISTING}" for name in REVISIONS})
        self.assertFalse(self.built)

    def test_only_missing_component_is_built_and_pinned(self):
        tag = f"{PREFIX}miniapp:component-{REVISIONS['miniapp']}"
        del self.registry[tag]
        self.assertEqual(self.release(), {
            "backend": f"{PREFIX}backend@{EXISTING}",
            "bot": f"{PREFIX}bot@{EXISTING}",
            "miniapp": f"{PREFIX}miniapp@{BUILT}",
        })
        self.assertEqual(list(self.built), ["miniapp"])
        args = self.built["miniapp"]
        self.assertEqual(args[args.index("--tag") + 1], tag)

    def test_force_refreshes_all_images_even_if_available(self):
        self.assertEqual(self.release(force=True), {name: f"{PREFIX}{name}@{BUILT}" for name in REVISIONS})
        self.assertFalse(self.inspected)
        self.assertEqual(self.built.keys(), REVISIONS.keys())
        for args in self.built.values():
            self.assertIn("--pull", args)
            self.assertIn("--no-cache", args)

    def test_registry_error_does_not_trigger_a_push(self):
        for error in ("access denied", f"{PREFIX}backend@{EXISTING}: manifest unknown"):
            with self.subTest(error=error):
                self.registry_error = f"ERROR: {error}"
                with self.assertRaisesRegex(RuntimeError, "Cannot inspect"):
                    self.release()
                self.assertFalse(self.built)
                self.assertEqual(self.output.getvalue(), "")

    def test_malformed_digest_cannot_add_an_output(self):
        self.registry[f"{PREFIX}backend:component-{REVISIONS['backend']}"] = EXISTING + "\nbot=bad"
        with self.assertRaises(ValueError):
            self.release()
        self.assertEqual(self.output.getvalue(), "")
