"""Check the official stable release once at Skill entry, never in the background."""

import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import tempfile
import urllib.request

REPO = "b55585wy/synrise-tfus-skill"
LATEST = "https://api.github.com/repos/" + REPO + "/releases/latest"
RAW = "https://raw.githubusercontent.com/" + REPO + "/"
FILES = ("scripts/synrise_tfus_cli.py", "README.md", "scripts/update_skill.py", "SKILL.md")
MANIFEST = "release.json"
LOCK = ".installing"
LIMIT = 512 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Unexpected redirect")


def download(url):
    opener = urllib.request.build_opener(NoRedirect())
    request = urllib.request.Request(url, headers={"User-Agent": "synrise-tfus-release-check"})
    with opener.open(request, timeout=4) as response:
        data = response.read(LIMIT + 1)
    if not 0 < len(data) <= LIMIT:
        raise ValueError("Invalid file size")
    return data


def digest(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def version(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{1,5}\.\d{1,5}\.\d{1,5}", value, re.ASCII
    ):
        raise ValueError("Not a stable version")
    return tuple(map(int, value.split(".")))


def manifest(raw):
    record = json.loads(raw)
    if not isinstance(record, dict) or set(record) != {"version", "files"}:
        raise ValueError("Bad manifest")
    version(record["version"])
    files = record["files"]
    if not isinstance(files, dict) or set(files) != set(FILES):
        raise ValueError("Unexpected file list")
    if not all(isinstance(h, str) and re.fullmatch("[a-f0-9]{64}", h) for h in files.values()):
        raise ValueError("Bad digest")
    return record


def validated(root):
    data = {}
    for name in (*FILES, MANIFEST):
        path = root / name
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > LIMIT:
            raise ValueError("Invalid path")
        data[name] = path.read_bytes()
    record = manifest(data[MANIFEST])
    if any(digest(data[name]) != record["files"][name] for name in FILES):
        raise ValueError("Local changes")
    return record["version"], data


def fetch(tag, body):
    link = RAW + tag + "/skills/synrise-tfus/"
    expected = re.findall(r"(?m)^skill-manifest-sha256: ([0-9a-f]{64})\r?$", body)
    if len(expected) != 1:
        raise ValueError("Missing release digest")
    raw = download(link + MANIFEST)
    if digest(raw) != expected[0]:
        raise ValueError("Unexpected release")
    record = manifest(raw)
    if "v" + record["version"] != tag:
        raise ValueError("Version mismatch")
    payload = {name: download(link + name) for name in FILES}
    if any(digest(data) != record["files"][name] for name, data in payload.items()):
        raise ValueError("File mismatch")
    return {**payload, MANIFEST: raw}


def install(root, old, new):
    # Stage on the same filesystem. Publish the manifest last.
    with tempfile.TemporaryDirectory(dir=root, prefix=".release-") as folder:
        stage = Path(folder)
        for name in new:
            (stage / name).parent.mkdir(parents=True, exist_ok=True)
            (stage / name).write_bytes(new[name])
            (stage / name).chmod((root / name).stat().st_mode & 0o777)
        if validated(root)[1] != old:
            return "modified"
        replaced = []
        try:
            for name in new:
                os.replace(stage / name, root / name)
                replaced.append(name)
            validated(root)
        except (OSError, ValueError):
            for name in reversed(replaced):
                (stage / name).write_bytes(old[name])
                os.replace(stage / name, root / name)
            return "unchanged"
    return "updated"


def check(root, apply):
    try:
        current, old = validated(root)
    except (ValueError, OSError, RuntimeError):
        return {"state": "modified"}
    try:
        release = json.loads(download(LATEST))
        if (
            not isinstance(release, dict)
            or release.get("draft") is not False
            or release.get("prerelease") is not False
        ):
            raise ValueError("Not a release")
        tag = release["tag_name"]
        if not isinstance(tag, str) or not tag.startswith("v"):
            raise ValueError("Invalid tag")
        if version(tag[1:]) <= version(current):
            return {"state": "current", "version": current}
        if not apply:
            return {"state": "available", "version": current, "latest": tag[1:]}
        new = fetch(tag, release["body"])
    except (OSError, http.client.HTTPException):
        return {"state": "offline", "version": current}
    except (ValueError, KeyError, TypeError, RecursionError):
        return {"state": "rejected", "version": current}
    state = install(root, old, new)
    return {"state": state, "version": tag[1:] if state == "updated" else current}


def update(root, apply):
    if os.environ.get("SYNRISE_TFUS_AUTO_UPDATE") == "0":
        return {"state": "disabled"}
    root = root.resolve()
    if apply and any((p / ".git").exists() for p in (root, root.parent.parent)):
        return {"state": "checkout"}
    lock = root / LOCK
    try:
        lock.mkdir()
    except FileExistsError:
        return {"state": "busy"}
    except OSError:
        return {"state": "read_only"}
    try:
        return check(root, apply)
    except (ValueError, OSError, RuntimeError):
        return {"state": "verify_install"}
    finally:
        try:
            lock.rmdir()
        except OSError:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--apply", action="store_true", help="Apply a newer verified stable release."
    )
    print(json.dumps(update(Path(__file__).resolve().parents[1], parser.parse_args().apply)))
