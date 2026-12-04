#!/usr/bin/env python3
"""Unit tests for tools/check_release_notes.py."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

TOOLS_DIR = Path(__file__).resolve().parent
WEB_ROOT = TOOLS_DIR.parent
ANDROID_ROOT = WEB_ROOT.parent / "sabatku-android"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import check_release_notes as crn


class ReleaseNotesCheckTests(unittest.TestCase):
    def test_real_web_and_android_repos_pass(self) -> None:
        errors = crn.check_release_notes(
            WEB_ROOT,
            ANDROID_ROOT if ANDROID_ROOT.is_dir() else None,
        )
        self.assertEqual([], errors)

    def _copy_minimal_fixture(self, tmp: Path, include_android: bool = True) -> tuple[Path, Path | None]:
        web_dir = tmp / "web"
        (web_dir / "site").mkdir(parents=True)
        shutil.copy2(WEB_ROOT / "site" / "releases.json", web_dir / "site" / "releases.json")
        shutil.copy2(WEB_ROOT / "site" / "index.html", web_dir / "site" / "index.html")
        if not include_android:
            return web_dir, None
        android_dir = tmp / "android"
        update_dir = android_dir / "app/src/main/java/id/sabatku/app/update"
        update_dir.mkdir(parents=True)
        feed = json.loads((web_dir / "site/releases.json").read_text(encoding="utf-8"))
        version, code = feed["latestVersion"], feed["latestVersionCode"]
        (android_dir / "app/build.gradle.kts").write_text(
            f'versionName = providers.gradleProperty("sabatku.versionName").orElse("{version}").get()\n'
            f'versionCode = providers.gradleProperty("sabatku.versionCode").map(String::toInt).orElse({code}).get()\n',
            encoding="utf-8",
        )
        (update_dir / "AppReleaseNotes.kt").write_text(
            f'val release = AppReleaseEntry(versionName = "{version}", versionCode = {code})\n'
            'val feed = "https://aiwerek-tech.github.io/sabatku-web/releases.json"\n',
            encoding="utf-8",
        )
        return web_dir, android_dir

    def test_rejects_apk_link_or_untrusted_host(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            web_dir, _ = self._copy_minimal_fixture(Path(td), include_android=False)
            payload = json.loads((web_dir / "site" / "releases.json").read_text(encoding="utf-8"))
            payload["releases"][0]["url"] = "https://github.com/AiWerek-Tech/sabatku-web/releases/download/v1.0.2/sabatku.apk"
            (web_dir / "site" / "releases.json").write_text(json.dumps(payload), encoding="utf-8")

            errors = crn.check_release_notes(web_dir)
            self.assertTrue(any("untrusted or APK" in e for e in errors), errors)

    def test_rejects_mismatched_android_default_version(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            web_dir, android_dir = self._copy_minimal_fixture(Path(td))
            gradle_path = android_dir / "app" / "build.gradle.kts"
            feed = json.loads((web_dir / "site/releases.json").read_text(encoding="utf-8"))
            gradle_text = gradle_path.read_text(encoding="utf-8").replace(
                f'.orElse("{feed["latestVersion"]}")', '.orElse("mismatched-version")'
            )
            gradle_path.write_text(gradle_text, encoding="utf-8")

            errors = crn.check_release_notes(web_dir, android_dir)
            self.assertTrue(any("conflicts with releases.json" in e for e in errors), errors)

    def test_allows_newer_web_release_than_android_default(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            web_dir, android_dir = self._copy_minimal_fixture(Path(td))
            payload = json.loads((web_dir / "site" / "releases.json").read_text(encoding="utf-8"))
            future = copy.deepcopy(payload["releases"][0])
            current_code = payload["latestVersionCode"]
            future["versionName"] = "9.9.9"
            future["versionCode"] = current_code + 1
            future["date"] = "2026-12-08"
            payload["latestVersion"] = future["versionName"]
            payload["latestVersionCode"] = future["versionCode"]
            payload["releases"].insert(0, future)
            (web_dir / "site" / "releases.json").write_text(json.dumps(payload), encoding="utf-8")

            html_path = web_dir / "site" / "index.html"
            html = html_path.read_text(encoding="utf-8")
            current_card = f'<article class="changelog-card" data-version-code="{current_code}">'
            html = html.replace(current_card, f'<article class="changelog-card" data-version-code="{current_code + 1}">9.9.9</article>\n{current_card}')
            html_path.write_text(html, encoding="utf-8")

            errors = crn.check_release_notes(web_dir, android_dir)
            self.assertEqual([], errors)


if __name__ == "__main__":
    unittest.main()
