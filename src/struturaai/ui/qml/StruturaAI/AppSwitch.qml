import QtQuick
import QtQuick.Controls.Basic

Switch {
    id: control
    hoverEnabled: true
    indicator: Rectangle {
        implicitWidth: 38
        implicitHeight: 22
        x: control.leftPadding
        y: (control.height - height) / 2
        radius: 11
        color: control.checked ? Theme.accent : Theme.alpha(Theme.text, 0.18)
        Behavior on color { ColorAnimation { duration: Theme.normal } }
        Rectangle {
            width: 16; height: 16; radius: 8; y: 3
            x: control.checked ? parent.width - width - 3 : 3
            color: Theme.branco
            Behavior on x { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
        }
    }
    contentItem: Label2 { text: control.text; leftPadding: control.indicator.width + 10
                          verticalAlignment: Text.AlignVCenter }
}
