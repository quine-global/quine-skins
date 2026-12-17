# Skins (quine-skins)

Reskins Plasma in one click: window borders, the taskbar and popups, colors,
wallpaper, icons, cursors and widget style, from a skin package (`.zip`) or
any KDE theme package off the KDE Store. In the spirit of the desktop skinning
apps of the early 2000s, with four over-the-top skins of its own:

| | |
|---|---|
| ![Molten Chrome](skins/molten-chrome/preview.png) | ![Neon Arcade](skins/neon-arcade/preview.png) |
| **Molten Chrome**: liquid-metal title bars, gemstone buttons | **Neon Arcade**: magenta and cyan tubes, a synthwave sunset |
| ![Toxic Slime](skins/toxic-slime/preview.png) | ![Rich Mahogany](skins/rich-mahogany/preview.png) |
| **Toxic Slime**: dripping goo, hazard stripes, radioactive buttons | **Rich Mahogany**: '70s wood paneling and brass knobs |

Part of [Quine Linux](https://forge.in.quineglobal.com/quine-global/quine-linux),
which installs it from the forge's `quine` RPM group. A Kirigami window
(`qml/Main.qml`) on a Python backend (`bin/quine-skins`, Fedora's PyQt6), like
System Update; the work is in `lib/quine_skins.py`, which has no Qt.

## Using it

- **Apply** on a skin's card. Its parts go on, and every part it doesn't have
  goes back to the original look, so one skin never leaves another's behind.
- **Install Skin…**, or drop a package on the window, or `quine-skins FILE`
  (also "Open With" on a file): adds a package to the list.
- **Restore Original Look** puts back the look from before the first skin,
  which Skins saved then.
- **Remove…** (a card's menu) deletes an installed skin and the themes it put
  on the computer. The bundled ones stay.

Apps that are already open take the colors at once, the widget style and
icons when they restart.

From a terminal (or over SSH, in the user's session):

    quine-skins --list             the skins (* marks the one in use)
    quine-skins --install FILE     add a package
    quine-skins --apply ID         apply a skin
    quine-skins --restore          put the original look back
    quine-skins --remove ID        remove an installed skin

## Skins

A skin is a `.zip` (or tarball) of a directory:

    skin.json            {"name": …, "author": …, "description": …, "version": …}
    preview.png          shown on its card (also preview.jpg, preview.svg)
    colors/<X>.colors    a KDE color scheme
    aurorae/<X>/         window borders: an SVG Aurorae theme
    plasma/<X>/          the taskbar and popups: a Plasma theme
    icons/<X>/           an icon theme
    cursors/<X>/         a cursor theme
    kvantum/<X>/         a Kvantum widget style (applied if Kvantum is installed)
    wallpaper.<ext>      .png, .jpg, .jpeg or .webp

Every part is optional, and `<X>` is the theme's name: it's installed under
that name in your home folder (`~/.local/share/aurorae/themes/<X>`, …), where
System Settings sees it too.

**Any other package works too.** Without a `skin.json`, Skins looks inside
for what it knows, wherever it is: an Aurorae theme (a folder with
`metadata.desktop` and `decoration.svg`), a Plasma theme (`widgets/` or
`dialogs/`), `.colors` files, icon and cursor themes (`index.theme`), Kvantum
styles (`<X>/<X>.kvconfig`), and as the wallpaper, the biggest image that
isn't part of a theme or a screenshot. The skin is named after the file. A
package with several of one kind uses the first and says so on its card.

**Left out, on purpose:** window decorations written in QML and global themes
(look-and-feel packages). Both run code: QML inside the window manager,
global themes' scripts on the desktop's layout (which on Quine Linux is
locked). The themes a global theme carries are used. SVG themes, color
schemes and images are only drawn.

**Unpacking is careful:** nothing is written outside the skin's folder (no
absolute paths, no `..`), links are skipped, and a package over 768 MB or
50,000 files unpacked is refused.

## How applying works

Plasma's own tools, as System Settings would: `plasma-apply-colorscheme`,
`plasma-apply-desktoptheme`, `plasma-apply-cursortheme`,
`plasma-apply-wallpaperimage`, `/usr/libexec/plasma-changeicons`, KWin's
`kwin-applywindowdecoration` (window borders, by the Aurorae theme's name
`__aurorae__svg__<X>`), and for Kvantum `kvantummanager --set` with the
`kvantum` widget style. Nothing touches the taskbar's layout.

The original look is read before the first skin goes on, into
`~/.local/state/quine-skins/original.json`: the color scheme, Plasma theme,
window decoration, icons, cursor, widget style, and the wallpaper if it's an
image (a slideshow or other wallpaper plugin is left as it is). Which skin is
on is `current.json`, the theme copies Skins made are `installed.json` (a
theme already there under the same name, not put there by Skins, is used as
it is, never overwritten). Installed skins are in
`~/.local/share/quine-skins/skins/`; the bundled ones in
`/usr/share/quine-skins/skins/`.

## The bundled skins

`tools/make-skins.py` draws them, in code: each one's window borders,
buttons, taskbar, colors and wallpaper. `tools/render.py` then renders the
wallpapers to JPEG and each `preview.png`, from the skin's own files with
Qt's SVG renderer, cut up the way KDE cuts frames; it also checks every
element KDE asks for is there, a whole number of pixels, at the size the
theme's layout says. Commit what both write:

    python3 tools/make-skins.py
    uv run --with PyQt6 tools/render.py

Their SVG uses only what Qt's renderer draws (gradients, paths, opacity, no
filters, masks or patterns), and every element is a group whose first child
is an unfilled rect giving its exact size: Qt counts a stroke's width in an
element's size, so lines along an element's edge are thin rects instead.

The Plasma themes carry only the taskbar's background; everything else falls
back to Breeze, drawn in the theme's own `colors` (Rich Mahogany's taskbar is
dark wood, so its colors are too).

## Testing

    python3 -m unittest discover -s tests

Importing (skins, KDE Store-style packages, tarballs, QML decorations and
global themes left out, path escapes, links, oversized archives) and
applying (Plasma's tools faked: which run, with what, and what's restored).

The skins themselves are CC0; the code is Apache-2.0.
