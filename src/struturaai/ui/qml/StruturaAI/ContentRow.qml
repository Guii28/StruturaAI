import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Linha de um conteúdo nas listas; com `approval`, mostra aprovar / pedir ajustes.
Rectangle {
    id: row
    property var item: ({})
    property bool approval: false
    implicitHeight: 58
    radius: Theme.radius
    color: Content.selectedId === item.id ? Theme.selected : area.containsMouse ? Theme.hover : "transparent"
    border.color: Theme.border

    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; onClicked: Content.select(row.item.id) }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 12
        spacing: 10
        Rectangle { width: 4; height: 32; radius: 2; color: row.item.stage_color || Theme.border }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Label2 { Layout.fillWidth: true; text: row.item.title || ""; font.weight: Font.Medium }
            Label2 { Layout.fillWidth: true; text: row.item.subtitle || "Sem cliente"; muted: true
                     font.pixelSize: Theme.fontXs }
        }
        Tag { text: row.item.overdue ? "Atrasado" : ""; accent: true; icon: "alert" }
        Tag { text: row.item.stage_label || "" }
        Label2 {
            text: row.item.is_published ? row.item.published_at_text : (row.item.publish_at_text || "sem data")
            secondary: true
            font.pixelSize: Theme.fontSm
        }
        AppButton { visible: row.approval && Content.selectedId === ""; text: "Aprovar"; implicitHeight: 30; onClicked: Content.approve(row.item.id) }
        AppButton { visible: row.approval && Content.selectedId === ""; text: "Pedir ajustes"; kind: "ghost"; implicitHeight: 30
                    onClicked: Content.select(row.item.id) }
    }
}
