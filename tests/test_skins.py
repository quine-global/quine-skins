"""quine-skins' core, without Plasma: importing packages (skins, KDE Store
style packages, hostile archives) and applying (with Plasma's tools faked).

    python3 -m unittest discover -s tests
"""
import io
import json
import os
import shutil
import stat
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import quine_skins as qs  # noqa: E402

AURORAE_META = "[Desktop Entry]\nName=Groovy\n"
COLORS = "[General]\nName=Groovy\n[Colors:Window]\nBackgroundNormal=1,2,3\n"
ICON_INDEX = "[Icon Theme]\nName=Groovy\nDirectories=48x48/apps\n"


def make_zip(path, files, links=()):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
        for name, target in links:
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(info, target)
    return path


def make_tar(path, files, links=()):
    with tarfile.open(path, "w:gz") as t:
        for name, data in files.items():
            data = data.encode() if isinstance(data, str) else data
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
        for name, target in links:
            info = tarfile.TarInfo(name)
            info.type = tarfile.SYMTYPE
            info.linkname = target
            t.addfile(info)
    return path


class Env(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        patches = {"DATA": self.tmp / "data", "CONFIG": self.tmp / "config", "STATE": self.tmp / "state",
                   "LIBRARY": self.tmp / "data/quine-skins/skins", "BUNDLED": ROOT / "skins"}
        for k, v in patches.items():
            p = mock.patch.object(qs, k, v)
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        shutil.rmtree(self.tmp)


class Importing(Env):
    def test_bundled_skins_load_whole(self):
        found = {s.id: s for s in qs.skins()}
        for sid in ("molten-chrome", "neon-arcade", "toxic-slime", "rich-mahogany"):
            s = found[sid]
            self.assertTrue(s.bundled)
            self.assertEqual(set(s.parts), {"aurorae", "plasma", "colors", "wallpaper"}, sid)
            self.assertIsNotNone(s.preview, sid)

    def test_skin_zip_round_trip(self):
        src = ROOT / "skins" / "neon-arcade"
        z = self.tmp / "Neon.zip"
        with zipfile.ZipFile(z, "w") as zf:
            for f in src.rglob("*"):
                if f.is_file():
                    zf.write(f, "neon-arcade/" + str(f.relative_to(src)))
        skin = qs.install(z)
        self.assertEqual(skin.name, "Neon Arcade")
        self.assertEqual(skin.id, "neon-arcade-2")  # the bundled one has the plain id
        self.assertEqual(set(skin.parts), {"aurorae", "plasma", "colors", "wallpaper"})
        self.assertIsNotNone(skin.preview)

    def test_kde_store_packages(self):
        big = b"\x89PNG" + b"0" * 200_000
        z = make_zip(self.tmp / "groovy-theme_v2.zip", {
            "Groovy/metadata.desktop": AURORAE_META,
            "Groovy/decoration.svg": "<svg/>",
            "Groovy/close.svg": "<svg/>",
            "Groovy/preview.png": big,               # a screenshot inside the theme: not a wallpaper
            "plasma/GroovyPlasma/metadata.json": json.dumps({"KPlugin": {"Id": "GroovyPlasma"}}),
            "plasma/GroovyPlasma/widgets/panel-background.svg": "<svg/>",
            "Groovy.colors": COLORS,
            "icons/GroovyIcons/index.theme": ICON_INDEX,
            "icons/GroovyIcons/48x48/apps/a.png": big,
            "cursors/GroovyCursor/index.theme": "[Icon Theme]\nName=c\n",
            "cursors/GroovyCursor/cursors/left_ptr": "x",
            "Kv/Kv.kvconfig": "[General]\n",
            "Kv/Kv.svg": "<svg/>",
            "wallpapers/sunset.jpg": big + b"1",
            "screenshot.png": big + b"22",             # a screenshot: not a wallpaper
        })
        skin = qs.install(z)
        self.assertEqual(skin.name, "Groovy Theme V2")
        self.assertEqual(skin.parts, {"colors": "Groovy", "aurorae": "Groovy", "plasma": "GroovyPlasma",
                                      "icons": "GroovyIcons", "cursors": "GroovyCursor", "kvantum": "Kv",
                                      "wallpaper": "wallpaper.jpg"})

    def test_mac_extras_ignored(self):
        z = make_zip(self.tmp / "Mac.zip", {
            "__MACOSX/Mac/._G.colors": "junk",
            "Mac/._G.colors": "junk",
            "Mac/G.colors": COLORS,
            "Mac/Deco/metadata.desktop": AURORAE_META,
            "Mac/Deco/decoration.svg": "<svg/>",
            "Mac/Deco/._decoration.svg": "junk",
        })
        skin = qs.install(z)
        self.assertEqual(skin.parts, {"colors": "G", "aurorae": "Deco"})
        self.assertFalse(any(p.name.startswith("._") for p in skin.dir.rglob("*")))
        # And a skin directory with them in it still loads right.
        (skin.dir / "colors" / "._A.colors").write_text("junk")
        self.assertEqual(qs.Skin(skin.dir).parts["colors"], "G")

    def test_tarball_aurorae_only(self):
        t = make_tar(self.tmp / "Plastique.tar.xz", {"Plastique/metadata.desktop": AURORAE_META,
                                                    "Plastique/decoration.svgz": "x"})
        self.assertEqual(qs.install(t).parts, {"aurorae": "Plastique"})

    def test_qml_decoration_and_global_theme_left_out(self):
        z = make_zip(self.tmp / "evil.zip", {
            "deco/metadata.json": json.dumps({"KPackageStructure": "KWin/Decoration"}),
            "deco/contents/ui/main.qml": "import QtQuick; Item {}",
            "laf/metadata.json": json.dumps({"KPackageStructure": "Plasma/LookAndFeel"}),
            "laf/contents/layouts/org.kde.plasma.desktop-layout.js": "panels().forEach(...)",
            "laf/contents/colors/Inner.colors": COLORS,  # inside a global theme: still used
        })
        skin = qs.install(z)
        self.assertEqual(skin.parts, {"colors": "Inner"})
        self.assertTrue(any("QML" in n for n in skin.notes))
        self.assertTrue(any("global theme" in n for n in skin.notes))

    def test_nothing_useful(self):
        z = make_zip(self.tmp / "readme.zip", {"README.txt": "hello"})
        with self.assertRaisesRegex(qs.SkinError, "has no theme"):
            qs.install(z)

    def test_not_an_archive(self):
        f = self.tmp / "skin.zip"
        f.write_text("not a zip")
        with self.assertRaisesRegex(qs.SkinError, "isn't a .zip"):
            qs.install(f)


class Hostile(Env):
    def test_zip_path_escape(self):
        z = make_zip(self.tmp / "a.zip", {"../../outside.colors": COLORS})
        with self.assertRaisesRegex(qs.SkinError, "outside"):
            qs.install(z)
        self.assertFalse((self.tmp / "outside.colors").exists())

    def test_zip_absolute_path(self):
        z = make_zip(self.tmp / "a.zip", {"/etc/evil.colors": COLORS})
        with self.assertRaisesRegex(qs.SkinError, "absolute"):
            qs.install(z)

    def test_tar_path_escape(self):
        t = make_tar(self.tmp / "a.tar.gz", {"x/../../../escape.colors": COLORS})
        with self.assertRaisesRegex(qs.SkinError, "outside"):
            qs.install(t)

    def test_links_skipped(self):
        target = self.tmp / "secret"
        target.write_text("secret")
        z = make_zip(self.tmp / "l.zip", {"G.colors": COLORS}, links=[("link.colors", str(target))])
        t = make_tar(self.tmp / "l.tar.gz", {"G.colors": COLORS}, links=[("link.colors", str(target))])
        for archive in (z, t):
            skin = qs.install(archive)
            self.assertEqual(skin.parts, {"colors": "G"})
            self.assertFalse(any(p.is_symlink() for p in skin.dir.rglob("*")))

    def test_too_big(self):
        z = make_zip(self.tmp / "bomb.zip", {f"f{i}.colors": COLORS for i in range(20)})
        with mock.patch.object(qs, "MAX_FILES", 10), self.assertRaisesRegex(qs.SkinError, "too big"):
            qs.install(z)
        self.assertEqual(list((self.tmp / "data/quine-skins").glob(".import-*")), [])


class Applying(Env):
    def setUp(self):
        super().setUp()
        self.calls = []
        self.look = {"ColorScheme": "BreezeDark", "name": "default", "Theme": "breeze",
                     "cursorTheme": "breeze_cursors", "widgetStyle": "Breeze"}

        def fake_run(argv):
            self.calls.append(argv)
            if argv[0] == "kreadconfig6":
                return True, self.look.get(argv[argv.index("--key") + 1], "")
            return True, "done"

        for name, fake in (("run", fake_run), ("plasma_script", lambda js: "org.kde.image\nfile:///w/orig.png"),
                           ("current_decoration", lambda: "Breeze")):
            p = mock.patch.object(qs, name, fake)
            p.start()
            self.addCleanup(p.stop)

    def applied(self):
        return [c for c in self.calls if c[0] != "kreadconfig6"]

    def test_apply_then_another_then_restore(self):
        qs.apply("neon-arcade")
        self.assertEqual(qs.original()["colors"], "BreezeDark")
        self.assertEqual(qs.original()["wallpaper"], "/w/orig.png")
        cmds = self.applied()
        self.assertIn(["plasma-apply-colorscheme", "QuineNeonArcade"], cmds)
        self.assertIn(["plasma-apply-desktoptheme", "quine-neon-arcade"], cmds)
        self.assertIn([qs.KWIN_APPLY, "__aurorae__svg__quine-neon-arcade"], cmds)
        self.assertTrue((self.tmp / "data/aurorae/themes/quine-neon-arcade/decoration.svg").is_file())
        self.assertTrue((self.tmp / "data/color-schemes/QuineNeonArcade.colors").is_file())
        wall = self.tmp / "data/wallpapers/quine-skins/neon-arcade.jpg"
        self.assertIn(["plasma-apply-wallpaperimage", str(wall)], cmds)
        self.assertEqual(cmds[-1], ["busctl", "--user", "call", "org.kde.KWin", "/KWin", "org.kde.KWin", "reconfigure"])
        self.assertEqual(qs.current(), "neon-arcade")

        # A skin with colors only: the rest goes back to the original.
        z = make_zip(self.tmp / "Only Colors.zip", {"Only.colors": COLORS})
        only = qs.install(z)
        self.calls.clear()
        qs.apply(only.id)
        cmds = self.applied()
        self.assertIn(["plasma-apply-colorscheme", "Only"], cmds)
        self.assertIn(["plasma-apply-desktoptheme", "default"], cmds)
        self.assertFalse(any(c[0] in (qs.CHANGE_ICONS, "plasma-apply-cursortheme") for c in cmds))  # neither skin had them
        self.assertIn([qs.KWIN_APPLY, "Breeze"], cmds)
        self.assertIn(["plasma-apply-wallpaperimage", "/w/orig.png"], cmds)
        self.assertEqual(qs.original()["colors"], "BreezeDark")  # still the first one's

        self.calls.clear()
        qs.restore()
        cmds = self.applied()
        self.assertIn(["plasma-apply-colorscheme", "BreezeDark"], cmds)
        self.assertIsNone(qs.current())
        self.assertIsNone(qs.original())
        with self.assertRaisesRegex(qs.SkinError, "already on"):
            qs.restore()

    def test_existing_theme_of_ours_replaced_others_kept(self):
        theirs = self.tmp / "data/aurorae/themes/quine-neon-arcade"
        theirs.mkdir(parents=True)
        (theirs / "mine.txt").write_text("someone else's")
        qs.apply("neon-arcade")
        self.assertTrue((theirs / "mine.txt").exists())  # not ours: left alone

    def test_remove(self):
        z = make_zip(self.tmp / "R.zip", {"R.colors": COLORS})
        skin = qs.install(z)
        qs.apply(skin.id)
        with self.assertRaisesRegex(qs.SkinError, "in use"):
            qs.remove(skin.id)
        qs.restore()
        installed = self.tmp / "data/color-schemes/R.colors"
        self.assertTrue(installed.exists())
        qs.remove(skin.id)
        self.assertFalse(skin.dir.exists())
        self.assertFalse(installed.exists())
        with self.assertRaisesRegex(qs.SkinError, "comes with"):
            qs.remove("neon-arcade")


if __name__ == "__main__":
    unittest.main()
