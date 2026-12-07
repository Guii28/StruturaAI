import QtQuick
import QtQuick.Controls.Basic

Slider {
    id: control
    implicitWidth: 240
    hoverEnabled: true
    background: Rectangle {
        x: control.leftPadding
        y: control.topPadding + control.availableHeight / 2 - height / 2
        width: control.availableWidth
        height: 4
        radius: 2
        color: Theme.alpha(Theme.text, 0.14)
        Rectangle {
            width: control.visualPosition * parent.width
            height: parent.height
            radius: 2
            color: Theme.accent
        }
    }
    handle: Rectangle {
        x: control.leftPadding + control.visualPosition * (control.availableWidth - width)
        y: control.topPadding + control.availableHeight / 2 - height / 2
        width: 18; height: 18; radius: 9
        color: Theme.branco
        border.color: control.pressed || control.hovered ? Theme.accent : Theme.borderStrong
        border.width: 1.5
    }
}
