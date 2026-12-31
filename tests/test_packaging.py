"""What the packages and releases are made of: versions, change log, pinned files, workflows. Downloads nothing."""
from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "packaging"))
import changelog  # noqa: E402
import pack  # noqa: E402
import release_info  # noqa: E402

LOG = "# x\n\n## [未发布]\n\n## [1.1.0] - 2027-01-02\n\n### 新增\n\n- 甲\n\n## [1.0.0]\n\n- 乙\n\n[1.1.0]: https://a\n"


def project(tmp_path: Path, program: str = "1.1.0", python: str = "1.1.0") -> Path:
    (tmp_path / "frontend").mkdir()
    (tmp_path / "frontend" / "Directory.Build.props").write_text(f"<Project><Version>{program}</Version></Project>", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{python}"\n', encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text(LOG, encoding="utf-8")
    return tmp_path


def test_a_section_ends_where_the_next_begins():
    assert changelog.section(LOG, "1.1.0") == ("2027-01-02", "### 新增\n\n- 甲")
    assert changelog.section(LOG, "1.0.0") == (None, "- 乙")
    assert changelog.section(LOG, "未发布") == (None, "") == changelog.section(LOG, "9.9.9")


def test_a_tag_is_only_ready_if_everything_says_the_same(tmp_path):
    root = project(tmp_path)
    assert changelog.problems("v1.1.0", root) == []
    assert len(changelog.problems("v1.0.0", root)) == 3               # no date, both versions differ
    assert changelog.problems("1.1.0", root) and changelog.problems("v1.1", root)


def test_this_version_is_the_same_everywhere():
    ours = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert changelog.version_of_the_program() == ours


def test_the_page_is_told_only_about_installers():
    asset = lambda n: {"name": n, "browser_download_url": f"https://x/{n}", "size": 5}  # noqa: E731
    found = release_info.info({"tag_name": "v1.2.3", "assets": [asset("b.msi"), asset("a.dmg"), asset("SHA256SUMS.txt"), asset("c.AppImage")]})
    assert found["version"] == "1.2.3" and [(f["system"], f["name"]) for f in found["files"]] == [("macos", "a.dmg"), ("windows", "b.msi"), ("linux", "c.AppImage")]
    assert release_info.info({}) is None and release_info.info({"tag_name": "v1", "assets": []}) is None


def test_everything_that_is_required_is_pinned():
    name = lambda line: re.split(r"[<>=!~ ;\[]", line.strip())[0].lower().replace("_", "-")  # noqa: E731
    lines = lambda f: [x for x in (ROOT / f).read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]  # noqa: E731
    lock = lines("packaging/requirements.lock")
    assert {name(x) for x in lines("requirements.txt")} <= {name(x) for x in lock}
    assert all(re.match(r"^[\w-]+==[\w.]+( ;|$)", x) for x in lock)


def test_every_target_has_a_python_with_a_digest():
    pins = json.loads((ROOT / "packaging" / "python-runtime.json").read_text(encoding="utf-8"))
    assert set(pins["files"]) == set(pack.NAMES) and pins["version"].startswith("3.12.")
    assert all(re.fullmatch(r"[0-9a-f]{64}", digest) for _, digest in pins["files"].values())


def test_a_python_with_another_digest_is_refused_and_removed(tmp_path):
    pins = json.loads((ROOT / "packaging" / "python-runtime.json").read_text(encoding="utf-8"))
    file = tmp_path / f"cpython-{pins['version']}+{pins['release']}-{pins['files']['win-x64'][0]}-install_only_stripped.tar.gz"
    file.write_bytes(b"something else")
    with pytest.raises(SystemExit, match="digest"):
        pack.python_of("win-x64", tmp_path)
    assert not file.exists()


def test_the_models_that_come_along_are_checked_file_by_file(tmp_path, monkeypatch):
    import hashlib
    import io
    import tarfile

    import packed_models
    assert [m["folder"].split("-")[0] for m in packed_models.listed()] == ["sherpa", "sherpa", "lingxi"]
    assert all(re.fullmatch(r"[0-9a-f]{64}", d) for m in packed_models.listed() for d in m["files"].values())
    right = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
    archive, loose = {"folder": "a", "from": "https://x/a.tar.bz2", "files": {"e.onnx": right(b"E")}}, {"folder": "v", "from": "https://x", "files": {"t.gguf": right(b"T")}}
    monkeypatch.setattr(packed_models, "listed", lambda: [archive, loose])
    asked = []

    def get(address, to, good=b"T"):
        asked.append(address)
        if not address.endswith(".tar.bz2"):
            to.write_bytes(good)
            return
        with tarfile.open(to, "w:bz2") as t:
            for name, data in (("a/e.onnx", b"E"), ("a/test_wavs/x.wav", b"not wanted")):
                info = tarfile.TarInfo(name)
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))
    packed_models.pack_into(tmp_path / "one", tmp_path / "cache", get)
    assert asked == ["https://x/a.tar.bz2", "https://x/t.gguf"]
    assert sorted(p.relative_to(tmp_path / "one").as_posix() for p in (tmp_path / "one").rglob("*") if p.is_file()) == ["LICENSE-Apache-2.0.txt", "a/e.onnx", "v/t.gguf"]
    packed_models.pack_into(tmp_path / "two", tmp_path / "cache", get)
    assert len(asked) == 2                                                        # nothing is downloaded twice
    (tmp_path / "cache" / "v" / "t.gguf").write_bytes(b"broken")
    with pytest.raises(SystemExit, match="digest"):
        packed_models.pack_into(tmp_path / "three", tmp_path / "cache", lambda a, to: get(a, to, b"X"))
    assert not (tmp_path / "cache" / "v" / "t.gguf").exists()


def test_nothing_private_can_be_packed():
    files = pack.tracked("src", "config")
    assert "src/bridge/__main__.py" in files and "config/executor.toml" in files
    assert not [f for f in files if f.endswith(("local.json", "memory.json", ".log", ".gguf", ".onnx", ".pyc"))]


def test_only_our_own_icon_is_shipped():
    """The icon of Windows' installer may stand in for ours, but it is never copied into a package."""
    wix = (ROOT / "packaging" / "windows" / "Userdive.wxs").read_text(encoding="utf-8")
    project = (ROOT / "frontend" / "src" / "Userdive.Desktop" / "Userdive.Desktop.csproj").read_text(encoding="utf-8")
    assert re.findall(r'SourceFile="([^"]+)"', wix) == ["$(Icon)"]
    assert re.findall(r"<ApplicationIcon>([^<]+)<", project) == ["../../../packaging/icon/lingxi.ico"]


def test_one_picture_becomes_the_icon_of_every_system(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    import icon
    picture = tmp_path / "face.png"
    Image.new("RGBA", (1024, 1024), "#5B4BFF").save(picture)
    icon.make(picture, tmp_path / "out" / "lingxi")
    ico = Image.open(tmp_path / "out" / "lingxi.ico")
    assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= ico.info["sizes"]
    assert Image.open(tmp_path / "out" / "lingxi.icns").size[0] >= 512 and Image.open(tmp_path / "out" / "lingxi.png").size == (512, 512)
    assert Image.open(tmp_path / "out" / "lingxi.png").getpixel((0, 0))[3] == 0            # round corners
    with pytest.raises(SystemExit):
        icon.make(tmp_path / "out" / "lingxi.png", tmp_path / "small")                       # too small to start from


def test_dotnet_is_always_called_where_the_sdk_is_pinned():
    """dotnet looks for global.json from the folder it is started in, not from the project."""
    assert (ROOT / "frontend" / "global.json").exists()
    for name in ("package.yml", "pages.yml"):
        steps = re.split(r"\n      - ", (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
        ours = [s for s in steps if re.search(r"dotnet (run|publish|workload)", s)]
        assert ours and all("working-directory: frontend" in s for s in ours), name


def test_a_step_that_fails_now_and_then_is_tried_again(tmp_path, capfd):
    # fails until it has run twice
    fake = "import pathlib,sys; p=pathlib.Path(sys.argv[1]); n=len(p.read_text()) if p.exists() else 0; p.write_text('x'*(n+1)); sys.exit('Resource busy' if n<int(sys.argv[2]) else 0)"
    pack.patiently(sys.executable, "-c", fake, tmp_path / "a", 2, pause=0)
    assert (tmp_path / "a").read_text() == "xxx" and "Resource busy" in capfd.readouterr().out
    with pytest.raises(SystemExit, match="4 times: Resource busy"):
        pack.patiently(sys.executable, "-c", fake, tmp_path / "b", 99, pause=0)
