import QtQuick
import QtQuick.Controls.Basic

TextField {
    id: control
    implicitHeight: 36
    font.family: Theme.font
    font.pixelSize: Theme.fontMd
    color: Theme.text
    placeholderTextColor: Theme.textMuted
    selectionColor: Theme.accentSoft
    selectedTextColor: Theme.text
    leftPadding: 12
    rightPadding: 12
    background: Rectangle {
        radius: Theme.radius
        color: Theme.surface
        border.width: 1
        border.color: control.activeFocus ? Theme.accent : control.hovered ? Theme.borderStrong : Theme.border
        Behavior on border.color { ColorAnimation { duration: Theme.fast } }
    }
}
