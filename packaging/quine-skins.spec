# Built by quine-global/app-build (kind noarch): installs straight from the
# checkout, nothing to compile (no %%prep/%%build).

Name:           quine-skins
Version:        %{version_}
Release:        %{release_}%{?dist}
Summary:        Skins: reskin Plasma with a package, WindowBlinds-style
License:        Apache-2.0 AND CC0-1.0
URL:            https://forge.in.quineglobal.com/quine-global/quine-skins
BuildArch:      noarch

# The window: Fedora's PyQt6, on Fedora's Qt, and Kirigami.
Requires:       python3
Requires:       python3-pyqt6
Requires:       kf6-kirigami
# What applying a skin drives (Plasma's own tools).
Requires:       /usr/bin/plasma-apply-colorscheme
Requires:       /usr/bin/plasma-apply-desktoptheme
Requires:       /usr/bin/plasma-apply-cursortheme
Requires:       /usr/bin/plasma-apply-wallpaperimage
Requires:       /usr/bin/kreadconfig6
Requires:       /usr/bin/kwriteconfig6
Requires:       /usr/bin/busctl

%description
Skins changes Plasma's whole look in one click: window borders, the taskbar,
colors, wallpaper, icons, cursors and widget style, from a skin package
(.zip) or any KDE theme package. Comes with four skins: Molten Chrome, Neon
Arcade, Toxic Slime and Rich Mahogany. Restore Original Look undoes it all.

%install
# %%license and %%doc read from the build directory, not the checkout.
cp -p %{srcdir}/LICENSE %{srcdir}/README.md .
install -D -m 0755 %{srcdir}/bin/quine-skins %{buildroot}%{_bindir}/quine-skins
install -D -m 0644 %{srcdir}/lib/quine_skins.py %{buildroot}%{_prefix}/lib/quine-skins/quine_skins.py
install -D -m 0644 %{srcdir}/qml/Main.qml %{buildroot}%{_datadir}/quine-skins/qml/Main.qml
mkdir -p %{buildroot}%{_datadir}/quine-skins
cp -r %{srcdir}/skins %{buildroot}%{_datadir}/quine-skins/skins
install -D -m 0644 %{srcdir}/desktop/com.quineglobal.Skins.desktop \
  %{buildroot}%{_datadir}/applications/com.quineglobal.Skins.desktop

%files
%license LICENSE
%doc README.md
%{_bindir}/quine-skins
%{_prefix}/lib/quine-skins/
%{_datadir}/quine-skins/
%{_datadir}/applications/com.quineglobal.Skins.desktop
