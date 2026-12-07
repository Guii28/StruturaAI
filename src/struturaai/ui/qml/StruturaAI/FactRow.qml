import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Uma informação da memória: clique no texto para corrigir; sugestões da IA podem ser aceitas ou recusadas.
Rectangle {
    id: row
    property var fact: ({})
    property bool editing: false
    readonly property bool old: fact.status === "superseded"
    readonly property bool suggested: fact.status === "suggested"
    implicitHeight: body.implicitHeight + 14
    radius: Theme.radiusSm
    color: suggested ? Theme.accentSoft : hover.hovered ? Theme.hover : "transparent"
    opacity: old ? 0.6 : 1
    HoverHandler { id: hover }

    ColumnLayout {
        id: body
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        anchors.leftMargin: 8
        anchors.rightMargin: 4
        spacing: 4
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            Text {
                visible: !row.editing
                Layout.fillWidth: true
                text: row.fact.text || ""
                wrapMode: Text.WordWrap
                font.family: Theme.font
                font.pixelSize: Theme.fontSm + 1
                font.strikeout: row.old
                color: Theme.text
                MouseArea { anchors.fill: parent; cursorShape: Qt.IBeamCursor
                            onClicked: { row.editing = true; editor.forceActiveFocus() } }
            }
            AppTextField {
                id: editor
                visible: row.editing
                Layout.fillWidth: true
                text: row.fact.text || ""
                font.pixelSize: Theme.fontSm + 1
                onAccepted: { Memory.updateFact(row.fact.id, text); row.editing = false }
                onActiveFocusChanged: if (!activeFocus) row.editing = false
                Keys.onEscapePressed: row.editing = false
            }
            IconButton { visible: hover.hovered && !row.editing; iconName: "graph"; iconSize: 13
                         implicitWidth: 24; implicitHeight: 24; tip: "Detalhes e origem"
                         onClicked: Memory.select(row.fact.id) }
            IconButton { visible: hover.hovered && !row.editing; iconName: "trash"; iconSize: 13
                         implicitWidth: 24; implicitHeight: 24; tip: "Excluir"
                         onClicked: Memory.deleteNode(row.fact.id) }
        }
        RowLayout {
            spacing: 6
            Label2 {
                text: [row.fact.kind_label,
                       row.old ? "versão antiga" : row.suggested ? "sugerida pela IA" : "",
                       (row.fact.locked_fields || []).length ? "corrigida por você"
                           : row.fact.created_by === "ai" ? "aprendida na conversa" : "registrada por você"]
                      .filter(x => x).join(" · ")
                muted: true
                font.pixelSize: Theme.fontXs
            }
            Icon { visible: (row.fact.locked_fields || []).length > 0; name: "lock"; size: 11; color: Theme.textMuted }
            Item { Layout.fillWidth: true }
            AppButton { visible: row.suggested; text: "Aceitar"; implicitHeight: 24; kind: "ghost"
                        onClicked: Memory.reviewFact(row.fact.id, true) }
            AppButton { visible: row.suggested; text: "Recusar"; implicitHeight: 24; kind: "ghost"
                        onClicked: Memory.reviewFact(row.fact.id, false) }
        }
    }
}
