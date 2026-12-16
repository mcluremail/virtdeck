#!/usr/bin/env python3
"""Verify, sign, publish, and optionally deploy an existing draft release."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

FINGERPRINT = "117DEABD3EA48810B219BA6B401F700FB97DE8B8"
REPO = "mcluremail/virtdeck"


def required_assets(version: str) -> set[str]:
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/release.yml"
    fedora = re.findall(r"^\s+- fc: (\d+)\s*$", workflow.read_text(encoding="utf-8"), re.M)
    if len(fedora) != 2 or len(set(fedora)) != 2:
        raise ValueError(f"Expected exactly two Fedora release build targets, found {fedora}")
    return {
        f"virtdeck-{version}-py3-none-any.whl",
        f"virtdeck-{version}.tar.gz",
        f"virtdeck_{version}-1_all.deb",
        *(f"virtdeck-{version}-1.fc{release}.noarch.rpm" for release in fedora),
        "virtdeck-windows.zip",
        f"virtdeck-{version}-setup.exe",
    }


def run(*args: str, input_text: str | None = None, capture: bool = False) -> str:
    print("+", shlex.join(args), flush=True)
    result = subprocess.run(
        args,
        input=input_text,
        text=True,
        check=True,
        stdout=subprocess.PIPE if capture else None,
    )
    return result.stdout if capture else ""


def release_json(tag: str) -> dict:
    return json.loads(
        run("gh", "release", "view", tag, "-R", REPO, "--json", "tagName,isDraft,isPrerelease,body,assets", capture=True)
    )


def tag_commit(tag: str) -> str:
    ref = json.loads(run("gh", "api", f"repos/{REPO}/git/ref/tags/{tag}", capture=True))
    obj = ref["object"]
    if obj["type"] == "tag":
        obj = json.loads(run("gh", "api", f"repos/{REPO}/git/tags/{obj['sha']}", capture=True))["object"]
    if obj["type"] != "commit":
        raise ValueError(f"Tag {tag} does not resolve to a commit")
    return obj["sha"]


def verify_manifest(directory: Path, expected: set[str]) -> None:
    manifested = expected | {"build-info.txt"}
    listed: set[str] = set()
    for line in (directory / "checksums.txt").read_text(encoding="utf-8").splitlines():
        digest, name = line.split(maxsplit=1)
        name = name.removeprefix("*")
        if Path(name).name != name or name not in manifested:
            raise ValueError(f"Unexpected checksums entry: {name!r}")
        digest_file = hashlib.sha256()
        with (directory / name).open("rb") as artifact:
            for chunk in iter(lambda: artifact.read(1024 * 1024), b""):
                digest_file.update(chunk)
        actual = digest_file.hexdigest()
        if actual != digest:
            raise ValueError(f"SHA-256 mismatch for {name}")
        listed.add(name)
    if listed != manifested:
        raise ValueError(f"checksums.txt entries differ from required assets: {listed ^ manifested}")
    files = {p.name for p in directory.iterdir() if p.is_file()}
    base = manifested | {"checksums.txt"}
    signatures = {f"{name}.asc" for name in base}
    if files not in (base, base | signatures):
        raise ValueError(f"Unexpected downloaded assets: {files ^ base}")


def verify_key_and_signatures(directory: Path, gnupg: Path) -> None:
    key = gnupg.parent / "repo-signing-key.asc"
    with urllib.request.urlopen("https://repo.mclure.ru/KEY.gpg", timeout=30) as response:
        key.write_bytes(response.read())
    run("gpg", "--homedir", str(gnupg), "--batch", "--import", str(key))
    output = run("gpg", "--homedir", str(gnupg), "--with-colons", "--fingerprint", capture=True)
    fingerprints = {line.split(":")[9] for line in output.splitlines() if line.startswith("fpr:")}
    if FINGERPRINT not in fingerprints:
        raise ValueError(f"Signing key fingerprint mismatch: {fingerprints}")
    signatures = sorted(directory.glob("*.asc"))
    if len(signatures) != 9:
        raise ValueError(f"Expected 9 detached signatures, found {len(signatures)}")
    for signature in signatures:
        run("gpg", "--homedir", str(gnupg), "--batch", "--verify", str(signature), str(signature.with_suffix("")))


def compose_notes(tag: str, changelog: Path, draft_body: str, destination: Path) -> None:
    version = tag.removeprefix("v")
    match = re.search(
        rf"^## v{re.escape(version)}(?:\s+—[^\n]*)?\n(.*?)(?=^## |\Z)",
        changelog.read_text(encoding="utf-8"), re.M | re.S,
    )
    install = re.search(r"^### Install\s*\n.*", draft_body, re.M | re.S)
    if not match or not install:
        raise ValueError("Could not extract the changelog section or install instructions")
    body = f"## VirtDeck {tag}\n\n{match.group(1).strip()}\n\n{install.group(0).rstrip()}"
    body += "\n\n### Verify downloads\n\nDownload the asset and its `.asc` signature, `checksums.txt` and `checksums.txt.asc`. "
    body += "Compare the imported key fingerprint with the value above, then verify:\n\n```bash\n"
    body += "curl -fsSL https://repo.mclure.ru/KEY.gpg -o virtdeck-signing-key.asc\n"
    body += "gpg --show-keys --fingerprint virtdeck-signing-key.asc\n"
    body += "gpg --import virtdeck-signing-key.asc\n"
    body += "gpg --verify checksums.txt.asc checksums.txt\n"
    body += "gpg --verify <asset>.asc <asset>\nsha256sum --ignore-missing -c checksums.txt\n```\n"
    body += "Replace `<asset>` with a downloaded filename; signatures use the repository key.\n"
    body = body.replace(
        "curl -fsSL https://repo.mclure.ru/KEY.gpg | sudo gpg --dearmor -o /etc/apt/keyrings/virtdeck.gpg",
        "sudo install -d /etc/apt/keyrings\ncurl -fsSL https://repo.mclure.ru/KEY.gpg | sudo gpg --dearmor -o /etc/apt/keyrings/virtdeck.gpg",
    )
    destination.write_text(body, encoding="utf-8")


def stream_tar(source: Path, host: str, remote_dir: str) -> None:
    with tempfile.TemporaryFile() as archive:
        subprocess.run(["tar", "czf", "-", "-C", str(source), "."], stdout=archive, check=True)
        archive.seek(0)
        proc = subprocess.Popen(["ssh", host, f"tar xzf - -C {shlex.quote(remote_dir)}/"], stdin=subprocess.PIPE)
        assert proc.stdin is not None
        for chunk in iter(lambda: archive.read(1024 * 1024), b""):
            proc.stdin.write(chunk)
        proc.stdin.close()
        if proc.wait():
            raise subprocess.CalledProcessError(proc.returncode, ["ssh", host])


def deploy_site(site: Path, version: str, repo_root: Path, host: str) -> None:
    public = site / "public"
    index = public / "index.html"
    if not index.is_file():
        raise ValueError(f"Missing {index}")
    old = set(re.findall(r"/releases/download/v([^/]+)/", index.read_text(encoding="utf-8")))
    if len(old) != 1:
        raise ValueError(f"Expected one current website version, found {old}")
    env = os.environ.copy()
    env["SITE_DIR"] = str(public) + "/"
    subprocess.run([str(site / "update-version.sh"), old.pop(), version, os.environ.get("RELEASE_DATE", "")], env=env, check=True)
    for name in ("check-site.js", "check-contrast.js"):
        subprocess.run(["node", str(site / name)], env=env, check=True)
    run(sys.executable, str(repo_root / "scripts/check_release.py"), "--site-dir", str(site))
    stream_tar(site, host, "/home/taurus/virtdeck-site")
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = f"/home/taurus/virtdeck-site-backups/public-{stamp}.tar.gz"
    run(
        "ssh", host,
        "mkdir -p /home/taurus/virtdeck-site-backups && "
        f"tar czf {shlex.quote(backup)} -C /srv/virtdeck/public .",
    )
    stream_tar(public, host, "/srv/virtdeck/public")
    for name in ("", "i18n.js", "app.js", "style.css"):
        url = "https://virtdeck.mclure.ru/" + name
        with urllib.request.urlopen(url, timeout=40) as response:
            if response.read() != (public / (name or "index.html")).read_bytes():
                raise ValueError(f"Live site differs from {name or 'index.html'}")
    print(f"Live website v{version} matches the validated checkout")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="existing draft stable release tag, for example v3.2.0")
    parser.add_argument("--site-dir", type=Path, help="external site checkout; omit to deploy in a separate step")
    parser.add_argument("--site-host", default="virtdeck.mclure.ru")
    args = parser.parse_args()
    if not re.fullmatch(r"v\d+\.\d+\.\d+", args.version):
        raise ValueError("Version must be a stable vX.Y.Z tag")
    required = required_assets(args.version.removeprefix("v"))

    release = release_json(args.version)
    if release["tagName"] != args.version or release["isPrerelease"]:
        raise ValueError("Expected the matching stable release")
    with tempfile.TemporaryDirectory(prefix=f"virtdeck-{args.version}-") as temporary:
        work = Path(temporary)
        assets, gnupg = work / "assets", work / "gnupg"
        assets.mkdir()
        gnupg.mkdir(mode=0o700)
        run("gh", "release", "download", args.version, "-D", str(assets), "-R", REPO)
        verify_manifest(assets, required)
        base_assets = required | {"checksums.txt", "build-info.txt"}
        complete_assets = base_assets | {f"{name}.asc" for name in base_assets}
        release_assets = {item["name"] for item in release["assets"]}
        if release_assets not in (base_assets, complete_assets):
            raise ValueError(f"Release assets do not match checksums.txt: {release_assets ^ base_assets}")
        build_info = (assets / "build-info.txt").read_text(encoding="utf-8")
        source_match = re.search(r"^source_sha=([0-9a-f]{40})$", build_info, re.M)
        artifact_run = re.search(r"^artifact_run_id=(\d+)$", build_info, re.M)
        if f"tag={args.version}\n" not in build_info or not source_match or not artifact_run:
            raise ValueError("build-info.txt has an invalid release tag or source SHA")
        if source_match.group(1) != tag_commit(args.version):
            raise ValueError("Artifact source SHA does not match the release tag commit")
        artifact_metadata = json.loads(
            run("gh", "run", "view", artifact_run.group(1), "-R", REPO, "--json", "headSha,workflowName,jobs", capture=True)
        )
        if artifact_metadata["headSha"] != source_match.group(1) or artifact_metadata["workflowName"] != "Release":
            raise ValueError("Artifact run does not match the source SHA or Release workflow")
        successful_jobs = {job["name"] for job in artifact_metadata["jobs"] if job["conclusion"] == "success"}
        required_jobs = {
            "Build Python package", "Build .deb package", "Build .rpm package (fedora/43)",
            "Build .rpm package (fedora/44)", "Build Windows .zip", "Build Windows .exe installer",
        }
        if not required_jobs <= successful_jobs:
            raise ValueError(f"Artifact run has unsuccessful build jobs: {required_jobs - successful_jobs}")

        stage = f"/home/taurus/rel-{args.version}-{artifact_run.group(1)}"
        if release["isDraft"]:
            run("ssh", args.site_host, "mkdir -p " + shlex.quote(stage))
            run("scp", "-q", *map(str, sorted(p for p in assets.iterdir() if p.suffix != ".asc")), f"{args.site_host}:{stage}/")
            script = (
                "set -euo pipefail\n"
                f"cd {shlex.quote(stage)}\n"
                "sha256sum -c checksums.txt\n"
                "for f in *; do\n"
                "  case \"$f\" in *.asc) continue;; esac\n"
                f"  if [ -f \"$f.asc\" ]; then gpg --batch --verify \"$f.asc\" \"$f\"; "
                f"else gpg --batch --yes --armor --detach-sign --local-user {FINGERPRINT} \"$f\"; fi\n"
                "done\n"
            )
            run("ssh", args.site_host, "sudo -n bash -s", input_text=script)
            with tempfile.TemporaryDirectory(prefix="virtdeck-signatures-") as signed_temp:
                signed = Path(signed_temp)
                run("scp", "-q", f"{args.site_host}:{stage}/*.asc", str(signed) + "/")
                for signature in signed.glob("*.asc"):
                    (assets / signature.name).write_bytes(signature.read_bytes())
        verify_key_and_signatures(assets, gnupg)
        signatures = sorted(assets.glob("*.asc"))
        if release["isDraft"]:
            run("gh", "release", "upload", args.version, *map(str, signatures), "--clobber", "-R", REPO)
            current = release_json(args.version)
            if {item["name"] for item in current["assets"]} != complete_assets:
                raise ValueError("Draft release is missing one or more verified signatures")
            repo_root = Path(__file__).resolve().parents[1]
            notes = work / "release-notes.md"
            compose_notes(args.version, repo_root / "CHANGELOG.md", current["body"], notes)
            run("gh", "release", "edit", args.version, "--notes-file", str(notes), "--draft=false", "-R", REPO)
        if args.site_dir:
            deploy_site(args.site_dir.resolve(), args.version.removeprefix("v"), Path(__file__).resolve().parents[1], args.site_host)
        run("ssh", args.site_host, "sudo -n rm -rf " + shlex.quote(stage))
    print(f"{args.version}: signatures verified; release published")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
