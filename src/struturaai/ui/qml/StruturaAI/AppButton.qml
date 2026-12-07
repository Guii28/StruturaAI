import QtQuick
import QtQuick.Controls.Basic

// Botão de texto. kind: "primary" (laranja), "secondary" (contorno), "ghost" (sem fundo)
AbstractButton {
    id: control
    property string kind: "secondary"
    property string iconName: ""
    implicitHeight: 34
    implicitWidth: row.implicitWidth + 28
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    opacity: enabled ? 1 : 0.45

    background: Rectangle {
        radius: Theme.radius
        color: control.kind === "primary"
               ? (control.down ? Qt.darker(Theme.accent, 1.12) : control.hovered ? Qt.lighter(Theme.accent, 1.06) : Theme.accent)
               : (control.down ? Theme.pressed : control.hovered ? Theme.hover : "transparent")
        border.width: control.kind === "secondary" ? 1 : 0
        border.color: control.visualFocus ? Theme.accent : Theme.border
        Behavior on color { ColorAnimation { duration: Theme.fast } }
    }
    contentItem: Item {
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 8
            Icon {
                visible: control.iconName !== ""
                name: control.iconName
                size: 16
                anchors.verticalCenter: parent.verticalCenter
                color: control.kind === "primary" ? Theme.textOnAccent : Theme.text
            }
            Label2 {
                text: control.text
                font.weight: Font.Medium
                anchors.verticalCenter: parent.verticalCenter
                color: control.kind === "primary" ? Theme.textOnAccent : Theme.text
            }
        }
    }
}
