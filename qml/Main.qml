// Skins' window (bin/quine-skins is its backend, `backend` here): a
// gallery of skins, each with its preview and what it changes, one click to
// apply; Install Skin… (or a .zip dropped on the window) adds one, Restore
// Original Look undoes them all.

import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import org.kde.kirigami as Kirigami

Kirigami.ApplicationWindow {
    id: root

    title: "Skins"
    width: Kirigami.Units.gridUnit * 52
    height: Kirigami.Units.gridUnit * 38
    minimumWidth: Kirigami.Units.gridUnit * 24
    minimumHeight: Kirigami.Units.gridUnit * 24
    pageStack.globalToolBar.style: Kirigami.ApplicationHeaderStyle.ToolBar

    property string problem: ""

    Connections {
        target: backend
        function onNotify(text) { root.problem = ""; root.showPassiveNotification(text, "long") }
        function onProblem(text) { root.problem = text }
        function onRaiseWindow() { root.show(); root.raise(); root.requestActivate() }
    }

    FileDialog {
        id: picker
        title: "Install a Skin"
        nameFilters: ["Skins and KDE theme packages (*.zip *.tar.gz *.tgz *.tar.xz *.txz *.tar.bz2 *.tar)",
                      "All files (*)"]
        onAccepted: backend.install(selectedFile.toString())
    }

    Kirigami.PromptDialog {
        id: removeDialog
        property string skinId: ""
        property string skinName: ""
        title: "Remove " + skinName + "?"
        subtitle: "It goes from this list, with the themes it put on this computer."
        standardButtons: Kirigami.Dialog.Cancel
        customFooterActions: Kirigami.Action {
            text: "Remove"
            icon.name: "edit-delete"
            onTriggered: { backend.remove(removeDialog.skinId); removeDialog.close() }
        }
    }

    pageStack.initialPage: Kirigami.ScrollablePage {
        id: page
        title: "Skins"

        actions: [
            Kirigami.Action {
                text: "Install Skin…"
                icon.name: "document-import"
                enabled: backend.busy === ""
                onTriggered: picker.open()
            },
            Kirigami.Action {
                text: "Restore Original Look"
                icon.name: "edit-undo"
                enabled: backend.busy === "" && backend.skinned
                onTriggered: backend.restore()
            }
        ]

        header: ColumnLayout {
            spacing: 0
            Kirigami.InlineMessage {
                Layout.fillWidth: true
                visible: backend.busy !== ""
                type: Kirigami.MessageType.Information
                text: backend.busy
                icon.source: "view-refresh"
            }
            Kirigami.InlineMessage {
                Layout.fillWidth: true
                visible: root.problem !== ""
                type: Kirigami.MessageType.Error
                text: root.problem
                showCloseButton: true
                onVisibleChanged: if (!visible) root.problem = ""
            }
        }

        DropArea {
            anchors.fill: parent
            keys: ["text/uri-list"]
            onDropped: drop => {
                if (drop.hasUrls) backend.install(drop.urls[0].toString())
            }
        }

        GridView {
            id: grid
            readonly property int columns: Math.max(1, Math.floor(width / (Kirigami.Units.gridUnit * 18)))
            cellWidth: Math.floor(width / columns)
            cellHeight: Kirigami.Units.gridUnit * 21
            model: backend.skins

            header: Kirigami.Heading {
                width: grid.width
                level: 4
                wrapMode: Text.Wrap
                bottomPadding: Kirigami.Units.largeSpacing
                opacity: 0.8
                text: "Pick a skin to change windows, the taskbar, colors and wallpaper at once. "
                      + "Install Skin… (or drop a .zip here) adds a skin, or any KDE theme package."
            }

            delegate: Item {
                required property var modelData
                width: grid.cellWidth
                height: grid.cellHeight
                readonly property bool inUse: backend.current === modelData.id

                Kirigami.Card {
                    anchors.fill: parent
                    anchors.margins: Kirigami.Units.smallSpacing
                    highlighted: inUse

                    banner {
                        source: modelData.preview ? "file://" + modelData.preview : ""
                        fillMode: Image.PreserveAspectCrop
                        implicitHeight: Kirigami.Units.gridUnit * 10
                        title: modelData.name
                        titleIcon: modelData.preview ? "" : "preferences-desktop-theme"
                    }

                    contentItem: ColumnLayout {
                        spacing: Kirigami.Units.smallSpacing
                        QQC2.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            maximumLineCount: 3
                            elide: Text.ElideRight
                            text: modelData.description || ("From " + (modelData.author || "a package"))
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: Kirigami.Units.smallSpacing
                            Repeater {
                                model: modelData.parts
                                Kirigami.Chip {
                                    required property string modelData
                                    text: modelData
                                    closable: false
                                    checkable: false
                                }
                            }
                        }
                        QQC2.Label {
                            Layout.fillWidth: true
                            visible: modelData.notes.length > 0
                            wrapMode: Text.Wrap
                            font: Kirigami.Theme.smallFont
                            opacity: 0.7
                            text: modelData.notes.join(" ")
                        }
                    }

                    actions: [
                        Kirigami.Action {
                            text: inUse ? "In Use" : "Apply"
                            icon.name: inUse ? "checkmark" : "dialog-ok-apply"
                            enabled: !inUse && backend.busy === ""
                            onTriggered: backend.apply(modelData.id)
                        },
                        Kirigami.Action {
                            text: "Remove…"
                            icon.name: "edit-delete"
                            visible: !modelData.bundled
                            enabled: !inUse && backend.busy === ""
                            displayHint: Kirigami.DisplayHint.AlwaysHide
                            onTriggered: {
                                removeDialog.skinId = modelData.id
                                removeDialog.skinName = modelData.name
                                removeDialog.open()
                            }
                        }
                    ]
                }
            }
        }
    }
}
