import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

AbstractButton {
    id: tile
    property string title
    property string value
    property string detail
    property bool active: false
    implicitHeight: 92
    hoverEnabled: true
    background: Rectangle {
        radius: Theme.radiusLg
        color: tile.hovered ? Theme.hover : "transparent"
        border.color: Theme.border
        Behavior on color { ColorAnimation { duration: Theme.fast } }
    }
    contentItem: ColumnLayout {
        spacing: 4
        anchors.margins: 16
        RowLayout {
            Layout.leftMargin: 16; Layout.rightMargin: 16; Layout.topMargin: 14
            spacing: 8
            Rectangle { width: 7; height: 7; radius: 4; color: tile.active ? Theme.accent : Theme.textMuted }
            Label2 { text: tile.title; muted: true; font.pixelSize: Theme.fontSm; Layout.fillWidth: true }
        }
        Label2 { text: tile.value; font.pixelSize: Theme.fontLg; font.weight: Font.DemiBold
                 Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16 }
        Label2 { text: tile.detail; secondary: true; font.pixelSize: Theme.fontSm
                 Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; Layout.bottomMargin: 14 }
    }
}
