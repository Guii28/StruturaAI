import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: control
    property string iconName
    property bool selected: false
    property bool collapsed: false
    implicitHeight: 36
    hoverEnabled: true
    background: Rectangle {
        radius: Theme.radius
        color: control.selected ? Theme.selected : control.hovered ? Theme.hover : "transparent"
        Behavior on color { ColorAnimation { duration: Theme.fast } }
        Rectangle {   // indicador de seção ativa (laranja = status ativo, conforme o guia)
            width: 3; height: 16; radius: 2
            anchors.left: parent.left; anchors.leftMargin: 2
            anchors.verticalCenter: parent.verticalCenter
            color: Theme.accent
            opacity: control.selected ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: Theme.normal } }
        }
    }
    contentItem: Item {
        Icon {
            id: ic
            name: control.iconName
            size: 18
            x: control.collapsed ? (parent.width - width) / 2 : 12
            anchors.verticalCenter: parent.verticalCenter
            color: control.selected ? Theme.text : Theme.textSecondary
        }
        Label2 {
            visible: !control.collapsed
            anchors.left: ic.right; anchors.leftMargin: 12
            anchors.right: parent.right; anchors.rightMargin: 8
            anchors.verticalCenter: parent.verticalCenter
            text: control.text
            font.weight: control.selected ? Font.DemiBold : Font.Medium
            color: control.selected ? Theme.text : Theme.textSecondary
        }
    }
    ToolTip.visible: collapsed && hovered
    ToolTip.delay: 300
    ToolTip.text: text
}
