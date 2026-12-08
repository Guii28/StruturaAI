import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Pasta autorizada: total, fila, aviso da varredura, projeto e ações.
Rectangle {
    id: card
    property var folder: ({})
    readonly property bool selected: Documents.rootFilter === folder.id
    readonly property var projectOptions: [{ id: "", title: "Sem projeto" }].concat(Documents.projects)
    signal removeRequested()
    implicitHeight: col.implicitHeight + 20
    radius: Theme.radius
    color: selected ? Theme.selected : "transparent"
    border.color: selected ? Theme.accent : Theme.border

    function projectIndex() {
        for (let i = 0; i < projectOptions.length; i++)
            if (projectOptions[i].id === (folder.project_id || "")) return i
        return 0
    }

    ColumnLayout {
        id: col
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 10 }
        spacing: 6

        RowLayout {
            Layout.fillWidth: true
            spacing: 4
            AbstractButton {
                id: pick
                Layout.fillWidth: true
                hoverEnabled: true
                onClicked: Documents.setRootFilter(card.folder.id)
                background: null
                contentItem: RowLayout {
                    spacing: 8
                    Icon { name: "folder"; size: 16; color: card.selected ? Theme.accent : Theme.textSecondary }
                    Label2 { Layout.fillWidth: true; text: card.folder.name || card.folder.path || ""
                             textFormat: Text.PlainText; font.weight: Font.Medium }
                }
                ToolTip.visible: hovered
                ToolTip.delay: 500
                ToolTip.text: (card.folder.path || "") + (card.selected ? "\nClique para ver todas as pastas"
                                                                      : "\nClique para ver só esta pasta")
            }
            IconButton { iconName: "refresh"; iconSize: 14; implicitWidth: 26; implicitHeight: 26
                         tip: "Procurar mudanças agora"; onClicked: Documents.rescan(card.folder.id) }
            IconButton { iconName: "trash"; iconSize: 14; implicitWidth: 26; implicitHeight: 26
                         tip: "Remover a pasta"; onClicked: card.removeRequested() }
        }
        Label2 {
            Layout.fillWidth: true
            text: card.folder.total + (card.folder.total === 1 ? " documento" : " documentos")
                  + (card.folder.pending > 0 ? " · " + card.folder.pending + " na fila" : "")
                  + (!card.folder.last_scan_at ? " · aguardando a primeira leitura" : "")
            muted: true
            font.pixelSize: Theme.fontXs
        }
        RowLayout {
            visible: !!card.folder.error
            Layout.fillWidth: true
            spacing: 6
            Icon { name: "alert"; size: 14; color: Theme.attention; Layout.alignment: Qt.AlignTop }
            Label2 { Layout.fillWidth: true; text: card.folder.error || ""; wrapMode: Text.WordWrap
                     color: Theme.attention; font.pixelSize: Theme.fontXs }
        }
        AppComboBox {
            Layout.fillWidth: true
            implicitHeight: 30
            font.pixelSize: Theme.fontSm
            visible: Documents.projects.length > 0
            model: card.projectOptions
            textRole: "title"
            currentIndex: card.projectIndex()
            onActivated: (i) => Documents.setRootProject(card.folder.id, card.projectOptions[i].id)
        }
    }
}
