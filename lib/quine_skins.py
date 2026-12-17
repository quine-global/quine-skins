"""quine-skins' core: the skin library, importing packages into it, and
applying a skin to Plasma (and putting the original look back). No Qt here:
the window (bin/quine-skins), its command line and the tests all use it.

A skin is a directory (README "Skins"):

    skin.json            name, author, description, version
    preview.png          optional (also .jpg, .svg)
    colors/<X>.colors    a KDE color scheme
    aurorae/<X>/         window borders: an SVG Aurorae theme
    plasma/<X>/          the taskbar and popups: a Plasma theme
    icons/<X>/           an icon theme
    cursors/<X>/         a cursor theme
    kvantum/<X>/         a Kvantum widget style
    wallpaper.<ext>      .png, .jpg, .jpeg or .webp

Every part is optional. Applying a skin applies its parts and puts back the
original look's for the rest, so one skin never leaves another's behind.
"""
import configparser
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

HOME = Path.home()
DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
STATE = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state") / "quine-skins"
LIBRARY = DATA / "quine-skins" / "skins"
BUNDLED = Path(os.environ.get("QUINE_SKINS_BUNDLED", "/usr/share/quine-skins/skins"))

PARTS = ("aurorae", "plasma", "colors", "wallpaper", "icons", "cursors", "kvantum")
PART_LABELS = {"aurorae": "Window borders", "plasma": "Taskbar", "colors": "Colors",
               "wallpaper": "Wallpaper", "icons": "Icons", "cursors": "Cursor", "kvantum": "Widgets"}
WALLPAPER_EXT = (".png", ".jpg", ".jpeg", ".webp")
PREVIEW_NAMES = ("preview.png", "preview.jpg", "preview.svg")

# What an archive may hold, unpacked: a skin with big wallpapers and an icon
# theme fits; a zip bomb doesn't.
MAX_BYTES = 768 * 1024 * 1024
MAX_FILES = 50000
KWIN_APPLY = "/usr/libexec/kwin-applywindowdecoration"
CHANGE_ICONS = "/usr/libexec/plasma-changeicons"


def junk(path):
    """Hidden files and the extras archives made on a Mac carry (._* files,
    __MACOSX/): never a theme."""
    return any(p.startswith(".") or p == "__MACOSX" for p in Path(path).parts)


class SkinError(Exception):
    """Something to tell the person, as is."""


# --- skins ------------------------------------------------------------------

class Skin:
    def __init__(self, directory, bundled=False):
        self.dir = Path(directory)
        self.id = self.dir.name
        self.bundled = bundled
        try:
            meta = json.loads((self.dir / "skin.json").read_text())
        except (OSError, ValueError):
            meta = {}
        self.name = str(meta.get("name") or self.id)
        self.author = str(meta.get("author") or "")
        self.description = str(meta.get("description") or "")
        self.version = str(meta.get("version") or "")
        self.notes = [str(n) for n in meta.get("notes", [])]
        self.parts = {}
        colors = sorted(p for p in (self.dir / "colors").glob("*.colors") if not junk(p.name))
        if colors:
            self.parts["colors"] = colors[0].stem
        for part in ("aurorae", "plasma", "icons", "cursors", "kvantum"):
            subdirs = sorted(p.name for p in (self.dir / part).glob("*") if p.is_dir() and not junk(p.name))
            if subdirs:
                self.parts[part] = subdirs[0]
        walls = [p for p in self.dir.glob("wallpaper.*") if p.suffix.lower() in WALLPAPER_EXT and not junk(p.name)]
        if walls:
            self.parts["wallpaper"] = walls[0].name
        self.preview = next((self.dir / n for n in PREVIEW_NAMES if (self.dir / n).is_file()), None)

    def source(self, part):
        """Where the part is, in the skin."""
        name = self.parts[part]
        if part == "colors":
            return self.dir / "colors" / f"{name}.colors"
        if part == "wallpaper":
            return self.dir / name
        return self.dir / part / name

    def as_dict(self):
        return {"id": self.id, "name": self.name, "author": self.author,
                "description": self.description, "bundled": self.bundled,
                "parts": [PART_LABELS[p] for p in PARTS if p in self.parts],
                "preview": str(self.preview) if self.preview else "",
                "notes": self.notes}


def skins():
    """Every skin: the bundled ones, then the ones people installed."""
    out = []
    for root, bundled in ((BUNDLED, True), (LIBRARY, False)):
        if root.is_dir():
            for d in sorted(root.iterdir()):
                if d.is_dir() and not d.name.startswith("."):
                    out.append(Skin(d, bundled))
    return out


def find(skin_id):
    for s in skins():
        if s.id == skin_id:
            return s
    raise SkinError(f"There's no skin called {skin_id}.")


# --- importing ----------------------------------------------------------------

def unpack(archive, dest):
    """Unpacks a .zip or tarball into dest, refusing anything that would
    write outside it, links, devices and archives too big to be a skin."""
    archive = Path(archive)
    total = count = 0

    def target(name):
        name = name.replace("\\", "/")
        if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
            raise SkinError(f"{archive.name} has a file with an absolute path ({name}): not unpacking it.")
        parts = [p for p in name.split("/") if p not in ("", ".")]
        if ".." in parts:
            raise SkinError(f"{archive.name} has a file that points outside it ({name}): not unpacking it.")
        return dest.joinpath(*parts) if parts else None

    def account(size):
        nonlocal total, count
        total += size
        count += 1
        if total > MAX_BYTES or count > MAX_FILES:
            raise SkinError(f"{archive.name} is too big to be a skin (over {MAX_BYTES // 2**20} MB "
                            f"or {MAX_FILES} files unpacked).")

    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                out = target(info.filename)
                if out is None:
                    continue
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    continue  # links could point anywhere: skipped
                if info.is_dir():
                    out.mkdir(parents=True, exist_ok=True)
                    continue
                account(info.file_size)
                out.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(out, "wb") as dst:
                    copied = 0
                    while chunk := src.read(1 << 20):
                        copied += len(chunk)
                        if copied > info.file_size:  # lying about its size
                            raise SkinError(f"{archive.name} is damaged.")
                        dst.write(chunk)
        return
    try:
        tar = tarfile.open(archive)
    except (tarfile.TarError, OSError):
        raise SkinError(f"{archive.name} isn't a .zip or a tarball (.tar.gz, .tar.xz, …).") from None
    with tar:
        for m in tar:
            out = target(m.name)
            if out is None:
                continue
            if m.isdir():
                out.mkdir(parents=True, exist_ok=True)
            elif m.isfile():
                account(m.size)
                out.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(m) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            # Links, devices and FIFOs are skipped.


def _ini(path):
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    try:
        cp.read(path, encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError):
        return None
    return cp


def _json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def detect(root):
    """Finds the KDE theme parts in an unpacked package, whatever its layout
    (a skin, or packages as the KDE Store has them). Returns (parts, notes):
    parts maps a part to its path, notes says what was left out and why."""
    root = Path(root)
    parts, notes, taken = {}, [], []

    def inside_taken(p):
        return any(p == t or t in p.parents for t in taken)

    def take(part, path, what):
        if part in parts:
            notes.append(f"Also had {what} ({path.name}): only the first is used.")
            return
        parts[part] = path
        if path.is_dir():
            taken.append(path)

    dirs = [p for p in root.rglob("*") if p.is_dir() and not junk(p.relative_to(root))]
    for d in sorted([root, *dirs], key=lambda p: len(p.parts)):
        if inside_taken(d):
            continue
        files = {p.name for p in d.iterdir() if p.is_file() and not junk(p.name)}
        meta = _json(d / "metadata.json") if "metadata.json" in files else None
        structure = str((meta or {}).get("KPackageStructure", "")) + str(
            (meta or {}).get("KPlugin", {}).get("ServiceTypes", "") if isinstance(meta, dict) else "")
        if "metadata.desktop" in files and ({"decoration.svg", "decoration.svgz"} & files):
            take("aurorae", d, "window borders")
        elif "KWin/Decoration" in structure or (d / "contents" / "ui").is_dir() and "Decoration" in structure:
            notes.append(f"Left out {d.name}: a window decoration written in QML, which runs code inside "
                         "the window manager. Only SVG window borders are used.")
            taken.append(d)
        elif "Plasma/LookAndFeel" in structure or (d / "contents" / "layouts").is_dir():
            notes.append(f"Left out {d.name}: a global theme, which carries scripts that rearrange "
                         "the desktop. The themes inside it are used.")
            # Its contents stay searchable: it often bundles the real themes.
        elif ("Plasma/Theme" in structure or "metadata.desktop" in files or "metadata.json" in files) and \
                ((d / "widgets").is_dir() or (d / "dialogs").is_dir()):
            take("plasma", d, "a Plasma theme")
        elif "index.theme" in files and (d / "cursors").is_dir():
            take("cursors", d, "a cursor theme")
        elif "index.theme" in files:
            ini = _ini(d / "index.theme")
            if ini and ini.has_section("Icon Theme") and ini.get("Icon Theme", "Directories", fallback=""):
                take("icons", d, "an icon theme")
        elif f"{d.name}.kvconfig" in files:
            take("kvantum", d, "a Kvantum style")
        if inside_taken(d):
            continue
        for f in sorted(files):
            p = d / f
            if f.endswith(".colors"):
                ini = _ini(p)
                if ini and ini.has_section("Colors:Window"):
                    take("colors", p, "a color scheme")
    # A wallpaper: the biggest image that's no part of a theme and isn't
    # a screenshot of one.
    images = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in WALLPAPER_EXT
              and not junk(p.relative_to(root)) and not inside_taken(p) and p.stat().st_size >= 100_000
              and not re.search(r"preview|screen ?shot|thumb", p.name, re.I)]
    if images:
        take("wallpaper", max(images, key=lambda p: p.stat().st_size), "a wallpaper")
    return parts, notes


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:48] or "skin"


def _archive_name(path):
    name = Path(path).name
    for ext in (".tar.gz", ".tar.xz", ".tar.bz2", ".tar.zst", ".tgz", ".txz", ".zip", ".tar"):
        if name.lower().endswith(ext):
            name = name[: -len(ext)]
            break
    return re.sub(r"[-_.]+", " ", name).strip().title() or "Skin"


def install(archive):
    """Adds a package (.zip or tarball, a skin or any KDE theme package) to
    the library. Returns the new Skin."""
    archive = Path(archive)
    if not archive.is_file():
        raise SkinError(f"Can't find {archive}.")
    LIBRARY.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=LIBRARY.parent, prefix=".import-") as tmp:
        unpacked = Path(tmp) / "unpacked"
        unpacked.mkdir()
        unpack(archive, unpacked)
        # A skin, perhaps inside one top-level folder.
        top = unpacked
        entries = [p for p in unpacked.iterdir() if not p.name.startswith(("__MACOSX", "."))]
        if len(entries) == 1 and entries[0].is_dir():
            top = entries[0]
        meta = _json(top / "skin.json") if (top / "skin.json").is_file() else None
        if isinstance(meta, dict):  # a skin: its layout says what's what
            given = Skin(top)
            parts, notes = {p: given.source(p) for p in given.parts}, []
        else:
            meta = None
            parts, notes = detect(top)
        if not parts:
            raise SkinError(f"{archive.name} has no theme in it that Skins knows: window borders "
                            "(Aurorae), Plasma themes, color schemes, icons, cursors, Kvantum styles "
                            "or a wallpaper." + (" " + " ".join(notes) if notes else ""))
        name = str((meta or {}).get("name") or _archive_name(archive))
        built = Path(tmp) / "skin"
        built.mkdir()
        for part, src in parts.items():
            if part == "colors":
                (built / "colors").mkdir()
                shutil.copy2(src, built / "colors" / src.name)
            elif part == "wallpaper":
                shutil.copy2(src, built / f"wallpaper{src.suffix.lower()}")
            else:
                shutil.copytree(src, built / part / src.name, symlinks=False,
                                ignore=lambda _d, names: [n for n in names if junk(n)])
        info = {"name": name, "author": str((meta or {}).get("author") or ""),
                "description": str((meta or {}).get("description") or ""),
                "version": str((meta or {}).get("version") or ""),
                "source": archive.name, "notes": notes}
        (built / "skin.json").write_text(json.dumps(info, indent=2) + "\n")
        for n in PREVIEW_NAMES:
            if (top / n).is_file():
                shutil.copy2(top / n, built / n)
                break
        sid, k = slug(name), 2
        taken = {s.id for s in skins()}
        base = sid
        while sid in taken:
            sid, k = f"{base}-{k}", k + 1
        os.replace(built, LIBRARY / sid)
    return Skin(LIBRARY / sid)


def remove(skin_id):
    skin = find(skin_id)
    if skin.bundled:
        raise SkinError(f"{skin.name} comes with Skins and can't be removed.")
    if current() == skin.id:
        raise SkinError(f"{skin.name} is in use: restore the original look or apply another skin first.")
    shutil.rmtree(skin.dir)
    installed = _load(STATE / "installed.json", {})
    for path, owner in list(installed.items()):
        if owner == skin.id:
            p = Path(path)
            shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
            del installed[path]
    _save(STATE / "installed.json", installed)


# --- the look: reading it, applying parts -------------------------------------

def _load(path, default):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def _save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, path)


def run(argv):
    """Runs a Plasma tool; returns (ok, what it said)."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        return False, f"{argv[0]} isn't installed"
    except subprocess.TimeoutExpired:
        return False, f"{argv[0]} didn't finish"
    said = (p.stdout + p.stderr).strip()
    ok = p.returncode == 0 or "already" in said.lower()
    return ok, said.splitlines()[-1] if said else ""


def kread(file, group, key):
    ok, out = run(["kreadconfig6", "--file", file, "--group", group, "--key", key])
    return out.strip() if ok else ""


def plasma_script(js):
    """Runs a script in plasmashell (its desktop scripting), returns what it prints."""
    p = subprocess.run(["busctl", "--user", "--json=short", "call", "org.kde.plasmashell", "/PlasmaShell",
                        "org.kde.PlasmaShell", "evaluateScript", "s", js],
                       capture_output=True, text=True, timeout=30)
    if p.returncode != 0:
        return None
    try:
        return json.loads(p.stdout)["data"][0]
    except (ValueError, KeyError, IndexError):
        return None


WALLPAPER_JS = """
var d = desktops()[0];
if (d) {
    d.currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
    print(d.wallpaperPlugin + "\\n" + d.readConfig("Image"));
}
"""


def current_decoration():
    ok, _ = run([KWIN_APPLY, "--help"])
    if ok:
        p = subprocess.run([KWIN_APPLY, "--list-themes"], capture_output=True, text=True, timeout=30)
        for line_ in p.stdout.splitlines():
            m = re.search(r"\(theme name: (.*) - current theme", line_)
            if m:
                return m.group(1)
    return kread("kwinrc", "org.kde.kdecoration2", "theme") or "Breeze"


def current_look():
    """The look now, in the terms apply_part() takes."""
    look = {
        "colors": kread("kdeglobals", "General", "ColorScheme") or "BreezeLight",
        "plasma": kread("plasmarc", "Theme", "name") or "default",
        "aurorae": current_decoration(),
        "icons": kread("kdeglobals", "Icons", "Theme") or "breeze",
        "cursors": kread("kcminputrc", "Mouse", "cursorTheme") or "breeze_cursors",
        "kvantum": kread("kdeglobals", "KDE", "widgetStyle") or "Breeze",
        "wallpaper": "",
    }
    out = plasma_script(WALLPAPER_JS)
    if out:
        plugin, _, image = out.partition("\n")
        if plugin.strip() == "org.kde.image" and image.strip():
            look["wallpaper"] = image.strip().removeprefix("file://")
    return look


def _install_dir(src, dest, owner):
    """Copies a theme into the place KDE looks for it. One already there
    that we didn't put there is left as it is (and used: it has the name)."""
    installed = _load(STATE / "installed.json", {})
    if dest.exists() and str(dest) not in installed:
        return
    if dest.exists():
        shutil.rmtree(dest) if dest.is_dir() else dest.unlink()
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dest, symlinks=False)
    else:
        shutil.copy2(src, dest)
    installed[str(dest)] = owner
    _save(STATE / "installed.json", installed)


def apply_part(part, value, skin=None):
    """Sets one part of the look. value is a theme's name (or, for the
    wallpaper, a file); skin, if given, is where the theme comes from."""
    if skin is not None:
        src = skin.source(part)
        dests = {"colors": DATA / "color-schemes" / f"{value}.colors",
                 "aurorae": DATA / "aurorae" / "themes" / value,
                 "plasma": DATA / "plasma" / "desktoptheme" / value,
                 "icons": DATA / "icons" / value,
                 "cursors": DATA / "icons" / value,
                 "kvantum": CONFIG / "Kvantum" / value,
                 "wallpaper": DATA / "wallpapers" / "quine-skins" / f"{skin.id}{src.suffix.lower()}"}
        _install_dir(src, dests[part], skin.id)
        if part == "wallpaper":
            value = str(dests[part])
    if part == "colors":
        return run(["plasma-apply-colorscheme", value])
    if part == "plasma":
        return run(["plasma-apply-desktoptheme", value])
    if part == "aurorae":
        name = f"__aurorae__svg__{value}" if skin is not None else value
        return run([KWIN_APPLY, name])
    if part == "icons":
        return run([CHANGE_ICONS, value])
    if part == "cursors":
        return run(["plasma-apply-cursortheme", value])
    if part == "kvantum":
        if skin is not None:
            if not shutil.which("kvantummanager"):
                return False, "Kvantum isn't installed, so the widget style was left out"
            ok, said = run(["kvantummanager", "--set", value])
            if not ok:
                return ok, said
            value = "kvantum"
        return run(["kwriteconfig6", "--file", "kdeglobals", "--group", "KDE", "--key", "widgetStyle", value])
    if part == "wallpaper":
        if not value:
            return True, ""
        return run(["plasma-apply-wallpaperimage", value])
    raise ValueError(part)


def reload_kwin(results):
    """Has KWin reload, once everything's set. kwin-applywindowdecoration
    asks it too, but a color scheme applied at the same time makes KWin
    reload as well, and it can end up keeping the old window borders."""
    if any(part == "aurorae" for part, _, _ in results):
        run(["busctl", "--user", "call", "org.kde.KWin", "/KWin", "org.kde.KWin", "reconfigure"])


def current():
    return _load(STATE / "current.json", {}).get("skin")


def original():
    """The look from before the first skin, saved then."""
    return _load(STATE / "original.json", None)


def apply(skin_id, progress=lambda part, ok, said: None):
    """Applies a skin: its parts, and the original look's for the rest."""
    skin = find(skin_id)
    orig = original()
    if orig is None:
        orig = current_look()
        _save(STATE / "original.json", orig)
    before = set(_load(STATE / "current.json", {}).get("parts", []))
    results = []
    for part in PARTS:
        if part in skin.parts:
            ok, said = apply_part(part, skin.parts[part], skin)
        elif part in before and orig.get(part) is not None:
            ok, said = apply_part(part, orig[part])  # the last skin's part: back to the original
        else:
            continue
        results.append((part, ok, said))
        progress(part, ok, said)
    reload_kwin(results)
    _save(STATE / "current.json", {"skin": skin.id, "parts": sorted(skin.parts)})
    return results


def restore(progress=lambda part, ok, said: None):
    """Puts the original look back."""
    orig = original()
    if orig is None:
        raise SkinError("The original look is already on: no skin has been applied.")
    results = []
    for part in PARTS:
        if orig.get(part) is not None:
            ok, said = apply_part(part, orig[part])
            results.append((part, ok, said))
            progress(part, ok, said)
    reload_kwin(results)
    (STATE / "current.json").unlink(missing_ok=True)
    (STATE / "original.json").unlink(missing_ok=True)
    return results
