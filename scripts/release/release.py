"""Prepare public release notes, verified asset names and Steam Workshop copy."""

import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import string
import subprocess
import zipfile

VERSION = r"\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)?"
REQUIREMENTS = "[b]需求 / Requirements[/b]"
CREDITS = "[b]制作人员 / Credits[/b]"
UPDATES = r"(?m)^\[b\]v?\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)? 更新 / Update\[/b\]\n"


def plain(value, lang):
    language = r"[\u3400-\u9fff]" if lang == "zh" else r"[A-Za-z]{2,}"
    if (
        not isinstance(value, str)
        or not re.search(language, value)
        or any(c in value for c in "\r\n[]{}<>")
    ):
        raise ValueError(
            f"Fill the {lang} field with a single paragraph of plain text: {value!r}"
        )
    return value.strip()


def metadata(root, tag, repository):
    (manifest,) = [p for p in root.glob("*.json") if p.name != "global.json"]
    data = json.loads(manifest.read_text())
    version = data["version"]
    if (
        not re.fullmatch(VERSION, version)
        or tag != "v" + version
        or data["id"] != manifest.stem
    ):
        raise ValueError("Tag, manifest version and ID must match")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("Invalid repository")
    pairs = subprocess.check_output(
        ["python3", root / "scripts/distribution/manifest.py", "--package-targets"],
        text=True,
    )
    beta, stable = [line.split()[0] for line in pairs.splitlines()]
    (dep,) = [
        dep["min_version"]
        for dep in data["dependencies"]
        if dep["id"] == "STS2-RitsuLib"
    ]
    if (
        not all(re.fullmatch(VERSION, x) for x in (stable, beta, dep))
        or stable != data["min_game_version"]
    ):
        raise ValueError("Package target and manifest compatibility mismatch")
    fields = json.loads((root / "docs/workshop/profile.json").read_text())
    if set(fields) != {"tagline_zh", "gameplay_zh", "character_and_gameplay_en"}:
        raise ValueError(
            "Expected tagline_zh, gameplay_zh and character_and_gameplay_en"
        )
    fields = {k: plain(v, k[-2:]) for k, v in fields.items()}
    character_zh = plain(data["name"].split("|")[0].strip(), "zh")
    return dict(
        character_zh=character_zh,
        intro_zh=f"将《原神》中的{character_zh}带入《杀戮尖塔2》，{fields['gameplay_zh']}",
        intro_en="Playable character mod featuring "
        + fields["character_and_gameplay_en"],
        mod_id=data["id"],
        version=version,
        repository=repository,
        stable=stable,
        beta=beta,
        ritsu=dep,
        **fields,
    )


def changes(root, ctx):
    text = (root / "CHANGELOG.md").read_text()
    version = ctx["version"]
    blocks = re.findall(
        rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## |\Z)", text, re.M | re.S
    )
    if len(blocks) != 1 or not blocks[0].strip():
        raise ValueError(f"Expected a nonempty CHANGELOG section for {version}")
    body = blocks[0].strip()
    summary = root / "docs/workshop/updates" / f"{version}.json"
    if summary.is_file():
        short = json.loads(summary.read_text())
    else:
        heading = "### 工坊摘要 / Workshop summary"
        if heading not in body:
            raise ValueError(
                f"Add {heading} and its two plain-text paragraphs to CHANGELOG"
            )
        section = re.split(r"(?m)^### ", body.split(heading, 1)[1])[0]
        zh, en = [line.strip() for line in section.splitlines() if line.strip()]
        short = dict(zh=zh, en=en)
    return body, {f"update_{lang}": plain(short[lang], lang) for lang in ("zh", "en")}


def description(ctx, baseline=None, refresh=False):
    template = Path(__file__).with_name("description.bbcode").read_text()
    new = string.Template(template).substitute(ctx)
    if baseline is None:
        return new
    # Existing authorised exceptions (translations, historical notes, attribution) are copied verbatim.
    old = baseline.read_text()
    if old.count(REQUIREMENTS) != 1 or old.count(CREDITS) != 1:
        raise ValueError("Unrecognised live layout; inspect baseline")
    new_req = new.split(REQUIREMENTS)[1].split("[/list]", 1)[0]
    before, after = old.split(REQUIREMENTS)
    old_req, tail = after.split("[/list]", 1)
    if not refresh:
        if old_req != new_req:
            raise ValueError(
                "Requirements changed; review an explicit --refresh-description preview"
            )
        return old
    matches = list(re.finditer(UPDATES, before))
    if not matches:
        raise ValueError("Existing item has no recognised update section")
    prefix = before[: matches[-1].start()]
    lines = prefix.splitlines(keepends=True)
    english = lines.index("[b]English[/b]\n") + 1
    if english >= len(lines) or len(lines) < 4 or lines[1].strip():
        raise ValueError("Unrecognised introduction layout; review baseline")
    for index, key in [(0, "tagline_zh"), (2, "intro_zh"), (english, "intro_en")]:
        if key == "intro_zh":
            lead = re.match(r"将.*?带入《杀戮尖塔2》[，：]", lines[index])
            if not lead:
                raise ValueError("Unrecognised Chinese introduction")
            lines[index] = lead[0] + ctx["gameplay_zh"] + "\n"
        else:
            lines[index] = ctx[key] + "\n"
    prefix = "".join(lines)
    new_update = new[re.search(UPDATES, new).start() : new.index(REQUIREMENTS)]
    return prefix + new_update + REQUIREMENTS + new_req + "[/list]" + tail


def verify_assets(directory, ctx):
    sums = []
    names = []
    for suffix in (f"game-{ctx['stable']}", f"game-{ctx['beta']}", "workshop"):
        name = f"{ctx['mod_id']}-{ctx['version']}-{suffix}.zip"
        checksum = name + ".sha256"
        digest, recorded = (directory / checksum).read_text().strip().split()
        if recorded.lstrip("*") != name:
            raise ValueError(f"Incorrect checksum filename: {checksum}")
        with (directory / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"Checksum mismatch: {name}")
        mod_id = ctx["mod_id"]
        with zipfile.ZipFile(directory / name) as archive:
            manifest = json.loads(archive.read(f"{mod_id}/{mod_id}.json"))
            minimum = (
                ctx["stable"] if suffix == "workshop" else suffix.removeprefix("game-")
            )
            deps = {dep["id"]: dep["min_version"] for dep in manifest["dependencies"]}
            if (
                manifest["id"],
                manifest["version"],
                manifest["min_game_version"],
                deps.get("STS2-RitsuLib"),
            ) != (mod_id, ctx["version"], minimum, ctx["ritsu"]):
                raise ValueError(f"Package manifest mismatch: {name}")
            if suffix == "workshop":
                variants = json.loads(archive.read(f"{mod_id}/mod-variants.manifest"))[
                    "variants"
                ]
                if {v["minGameVersion"] for v in variants} != {
                    ctx["stable"],
                    ctx["beta"],
                }:
                    raise ValueError(f"Workshop target mismatch: {name}")
        names.extend((name, checksum))
        sums.append(f"{digest}  {name}")
    return names, sums


def prepare(root, tag, repository, assets, output, baseline=None, refresh=False):
    ctx = metadata(root, tag, repository)
    body, summary = changes(root, ctx)
    ctx.update(summary)
    names, sums = verify_assets(assets, ctx)
    page = description(ctx, baseline, refresh)
    url = f"https://github.com/{repository}/releases/tag/{tag}"
    notes = (
        f"## {ctx['mod_id']}\n\n{ctx['intro_zh']}\n\n{ctx['intro_en']}\n\n{body}\n\n"
        f"### 安装 / Installation\n\n正式版 / Stable `{names[0]}` · Beta `{names[2]}`\n\n"
        f"先安装 RitsuLib ≥ {ctx['ritsu']}，关闭游戏，将对应 ZIP 内的 `{ctx['mod_id']}/` 放入 `mods/`。\n"
        f"Install RitsuLib ≥ {ctx['ritsu']}, close the game and extract the matching mod folder into `mods/`.\n"
    )
    if (
        os.environ.get("REFS_COMMIT")
        and os.environ.get("ART_COMMIT")
        and os.environ.get("GITHUB_SHA")
    ):
        notes += "\nBuild: circle-refs@{} · art@{} · source@{}\n".format(
            os.environ["REFS_COMMIT"],
            os.environ["ART_COMMIT"],
            os.environ["GITHUB_SHA"][:8],
        )
    notes += "\n### SHA-256\n\n```\n" + "\n".join(sums) + "\n```\n"
    note = f"{tag}\n{ctx['update_zh']}\n{ctx['update_en']}\n{url}\n"
    delta = difflib.unified_diff(
        baseline.read_text().splitlines(True) if baseline else [],
        page.splitlines(True),
        fromfile="baseline",
        tofile=tag,
    )
    output.mkdir(parents=True, exist_ok=True)
    for name, value in [
        ("github.md", notes),
        ("description.bbcode", page),
        ("changenote.txt", note),
        ("description.diff", "".join(delta)),
        ("assets.txt", "\n".join(names) + "\n"),
    ]:
        (output / name).write_text(value)
    return ctx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY"))
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--refresh-description", action="store_true")
    args = parser.parse_args()
    root = args.repo.resolve()
    (manifest,) = [p for p in root.glob("*.json") if p.name != "global.json"]
    workshop = root / "local_dev/workshop"
    baseline = workshop / "baseline.bbcode"
    if (workshop / "publishedfileid.txt").exists() and not baseline.exists():
        parser.error("Existing item requires a verified online baseline")
    output = args.out or root / "local_dev/release-preview" / args.tag
    ctx = prepare(
        root,
        args.tag,
        args.repository or "SlayTheCircle/" + manifest.stem,
        args.assets or root / "mods-dist",
        output,
        baseline if baseline.exists() else None,
        args.refresh_description,
    )
    print(f"{ctx['mod_id']} {args.tag} · {ctx['stable']} / {ctx['beta']} · {output}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as err:
        raise SystemExit(str(err)) from err
