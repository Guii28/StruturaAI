import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: control
    property string iconName
    property int iconSize: 18
    property string tip: ""
    property color iconColor: Theme.textSecondary
    implicitWidth: 32
    implicitHeight: 32
    hoverEnabled: true
    opacity: enabled ? 1 : 0.4
    background: Rectangle {
        radius: Theme.radiusSm + 2
        color: control.down ? Theme.pressed : control.hovered ? Theme.hover : "transparent"
        Behavior on color { ColorAnimation { duration: Theme.fast } }
    }
    contentItem: Item {
        Icon { anchors.centerIn: parent; name: control.iconName; size: control.iconSize
               color: control.hovered ? Theme.text : control.iconColor }
    }
    ToolTip.visible: tip !== "" && hovered
    ToolTip.delay: 500
    ToolTip.text: tip
}
