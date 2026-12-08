import QtQuick
import QtQuick.Controls.Basic

// Filtro em forma de pílula (liga/desliga).
AbstractButton {
    id: chip
    property bool on: false
    property string iconName: ""
    property color dot: "transparent"
    implicitHeight: 28
    implicitWidth: row.implicitWidth + 20
    hoverEnabled: true
    background: Rectangle { radius: 14; color: chip.on ? Theme.accentSoft : chip.hovered ? Theme.hover : "transparent"
                            border.color: chip.on ? "transparent" : Theme.border }
    contentItem: Item {
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 6
            Rectangle { visible: chip.dot.a > 0; width: 8; height: 8; radius: 4; color: chip.dot
                        anchors.verticalCenter: parent.verticalCenter }
            Icon { visible: chip.iconName !== ""; name: chip.iconName; size: 13; anchors.verticalCenter: parent.verticalCenter
                   color: chip.on ? Theme.accent : Theme.textSecondary }
            Label2 { text: chip.text; font.pixelSize: Theme.fontSm; anchors.verticalCenter: parent.verticalCenter
                     color: chip.on ? Theme.accent : Theme.textSecondary }
        }
    }
}
