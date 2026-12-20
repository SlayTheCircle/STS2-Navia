"""Submit the official Workshop archive with reviewed copy; verify a submitted item separately."""

import argparse
import fcntl
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlencode
from urllib.request import urlopen
import zipfile

from release import changes, description, metadata


def live(item, owner):
    query = urlencode({"itemcount": 1, "publishedfileids[0]": item}).encode()
    with urlopen(
        "https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/",
        query,
        timeout=30,
    ) as response:
        entry = json.load(response)["response"]["publishedfiledetails"][0]
    if (
        entry["result"],
        entry["publishedfileid"],
        entry["consumer_app_id"],
        entry["creator"],
    ) != (1, item, 2868840, owner):
        raise ValueError("Workshop item, app or owner mismatch")
    return entry


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def payload(tmp, ctx):
    name = f"{ctx['mod_id']}-{ctx['version']}-workshop.zip"
    subprocess.run(
        [
            "gh",
            "release",
            "download",
            "v" + ctx["version"],
            "--repo",
            ctx["repository"],
            "--dir",
            tmp,
            "--pattern",
            name,
            "--pattern",
            name + ".sha256",
        ],
        check=True,
    )
    checksum, recorded = (tmp / (name + ".sha256")).read_text().split()
    if recorded.lstrip("*") != name or digest(tmp / name) != checksum:
        raise ValueError("Release Workshop ZIP checksum mismatch")
    content = tmp / "content"
    hashes = {}
    with zipfile.ZipFile(tmp / name) as archive:
        for member in archive.infolist():
            parts = member.filename.split("/")
            if parts[0] != ctx["mod_id"] or ".." in parts or "\\" in member.filename:
                raise ValueError("Unexpected Workshop archive layout")
            if member.is_dir():
                continue
            key = "/".join(parts[1:])
            if not key or "" in parts or key in hashes:
                raise ValueError("Invalid Workshop entry")
            dest = content / key
            dest.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as src, dest.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            hashes[key] = digest(dest)
    data = json.loads((content / (ctx["mod_id"] + ".json")).read_text())
    if data["id"] != ctx["mod_id"] or data["version"] != ctx["version"]:
        raise ValueError("Unexpected Workshop manifest")
    return hashes


def steam(args, tmp, *commands):
    cmd = [
        args.steamcmd,
        "-tcp",
        "+@ShutdownOnFailedCommand",
        "1",
        "+@NoPromptForPassword",
        "1",
        "+force_install_dir",
        str(tmp),
        "+login",
        args.account,
        *commands,
        "+quit",
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True, errors="replace", timeout=900
    )
    if result.returncode or re.search(
        r"ERROR!|Failed to update|Failure", result.stdout, re.I
    ):
        raise ValueError(
            "SteamCMD failed. Inspect the item before retrying; check cached login."
        )
    return result.stdout


def normal(text):
    return text.replace("\r\n", "\n").strip()


def verify(args, tmp, item, ctx, pending, hashes):
    entry = live(item, args.owner)
    if normal(entry["description"]) != normal(pending["description"]):
        raise ValueError("Published description differs")
    for key, val in pending["preserve"].items():
        if entry.get(key) != val:
            raise ValueError("Unexpected change to " + key)
    with urlopen(
        f"https://steamcommunity.com/sharedfiles/filedetails/changelog/{item}",
        timeout=40,
    ) as response:
        page = html.unescape(re.sub("<[^>]+>", " ", response.read().decode()))
    if any(line not in page for line in pending["note"].splitlines()[:3]):
        raise ValueError("Published Change Notes not yet verified")
    # SteamCMD can use its own Workshop cache even with +force_install_dir.
    # Reclaim only an item created by this download in a known library.
    steam_roots = [
        Path.home() / "Steam",
        Path.home() / ".steam/steam",
        Path.home() / ".local/share/Steam",
        Path(args.steamcmd).resolve().parent,
    ]
    item_path = Path("steamapps/workshop/content/2868840") / item
    fresh = {
        (root / item_path).resolve()
        for root in steam_roots
        if not (root / item_path).exists() and not (root / item_path).is_symlink()
    }
    log = steam(args, tmp, "+workshop_download_item", "2868840", item, "validate")
    match = re.search(rf'Downloaded item {item} to "([^"]+)"', log)
    if not match:
        raise ValueError("SteamCMD did not report the downloaded directory")
    directory = Path(match[1])
    actual = {
        p.relative_to(directory).as_posix(): digest(p)
        for p in directory.rglob("*")
        if p.is_file()
    }
    if hashes != actual:
        raise ValueError("Downloaded Workshop files differ from the GitHub ZIP")
    reclaimed = directory.resolve() in fresh and not directory.is_symlink()
    if reclaimed:
        shutil.rmtree(directory)
    return {
        "external_download_reclaimed": reclaimed,
        "item": item,
        "version": ctx["version"],
        "files": hashes,
        "download_path": str(directory),
        "download_in_temporary_directory": directory.resolve().is_relative_to(
            tmp.resolve()
        ),
    }


def run(args):
    root = Path.cwd()
    w = root / "local_dev/workshop"
    w.mkdir(parents=True, exist_ok=True)
    ctx = metadata(root, args.tag, args.repository)
    _, summary = changes(root, ctx)
    ctx.update(summary)
    baseline = w / "baseline.bbcode"
    idfile = w / "publishedfileid.txt"
    state = w / "pending-submission.json"
    if not re.fullmatch(r"\d{17}", args.owner):
        raise ValueError("Expected owner SteamID64")
    item = idfile.read_text().strip() if idfile.exists() else "0"
    if idfile.exists() and not re.fullmatch(r"[1-9]\d*", item):
        raise ValueError("Invalid existing item ID")
    with tempfile.TemporaryDirectory(prefix="workshop-", dir=w) as stage:
        tmp = Path(stage)
        if args.action == "verify":
            pending = json.loads(state.read_text())
            if (
                item == "0"
                or pending["tag"] != args.tag
                or pending["item"] not in (item, "0")
            ):
                raise ValueError("Reconcile the submitted item ID and tag first")
            hashes = payload(tmp, ctx)
            if pending["hashes"] != hashes:
                raise ValueError("Release changed since submission")
            report = verify(args, tmp, item, ctx, pending, hashes)
            (w / f"verified-{args.tag}.json").write_text(
                json.dumps(report, indent=2) + "\n"
            )
            baseline.write_text(pending["description"])
            (w / "description.bbcode").write_text(pending["description"])
            state.unlink()
            return
        if state.exists():
            raise ValueError(
                "Previous submission is pending. Verify before resubmitting."
            )
        existing = item != "0"
        if not existing and baseline.exists():
            raise ValueError(
                "Existing baseline with missing item ID. Reconcile the online item before creation."
            )
        if existing == args.create:
            raise ValueError("Use --create only for a confirmed first publication")
        if existing:
            before = live(item, args.owner)
            if normal(before["description"]) != normal(baseline.read_text()):
                raise ValueError(
                    "Online description changed. Review baseline before proceeding."
                )
        page = description(
            ctx, baseline if existing else None, args.refresh_description
        )
        url = f"https://github.com/{args.repository}/releases/tag/{args.tag}"
        note = f"{args.tag}\n{ctx['update_zh']}\n{ctx['update_en']}\n{url}\n"
        preview = root / "local_dev/release-preview" / args.tag
        if (preview / "description.bbcode").read_text() != page or (
            preview / "changenote.txt"
        ).read_text() != note:
            raise ValueError(
                "Run release preview and review both Steam outputs before submission"
            )
        hashes = payload(tmp, ctx)
        checksum = digest(tmp / f"{ctx['mod_id']}-{ctx['version']}-workshop.zip")
        if checksum not in (preview / "github.md").read_text():
            raise ValueError("GitHub Workshop ZIP differs from preview")
        fields = dict(
            appid="2868840",
            publishedfileid=item,
            contentfolder=str(tmp / "content"),
            description=page,
            changenote=note,
        )
        if not existing:
            cover = w / "cover.jpg"
            if not cover.is_file() or not args.title:
                raise ValueError("First publication requires cover.jpg and --title")
            fields.update(previewfile=str(cover), visibility="0", title=args.title)

        def quote(s):
            return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'

        vdf = tmp / "item.vdf"
        vdf.write_text(
            '"workshopitem"\n{\n'
            + "".join(f"{quote(k)} {quote(v)}\n" for k, v in fields.items())
            + "}\n"
        )
        preserve = (
            {k: before[k] for k in ("title", "visibility", "preview_url")}
            if existing
            else {}
        )
        with state.open("x") as file:
            json.dump(
                dict(
                    tag=args.tag,
                    item=item,
                    description=page,
                    note=note,
                    hashes=hashes,
                    preserve=preserve,
                ),
                file,
                ensure_ascii=False,
            )
        try:
            result = steam(args, tmp, "+workshop_build_item", str(vdf))
        finally:
            if not existing:
                match = re.search(r'"publishedfileid"\s+"([1-9]\d*)"', vdf.read_text())
                if match:
                    idfile.write_text(match[1] + "\n")
        if "Success." not in result or not idfile.exists():
            raise ValueError(
                "Submission uncertain. Inspect the item and reconcile its ID."
            )
        print(
            "Submitted. Run verify after Steam makes the item and Change Notes visible."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("submit", "verify"))
    parser.add_argument("tag")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--account", required=True)
    parser.add_argument("--steamcmd", default=os.environ.get("STEAMCMD", "steamcmd"))
    parser.add_argument("--title")
    parser.add_argument("--create", action="store_true")
    parser.add_argument("--refresh-description", action="store_true")
    args = parser.parse_args()
    folder = Path("local_dev/workshop")
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / ".publish.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(args)
