import QtQuick
import QtQuick.Controls.Basic

// Controle segmentado discreto: [{ v: valor, t: texto }]. O acento só marca a opção "perigosa".
Rectangle {
    id: seg
    property var options: []
    property string value: ""
    property string accentValue: ""
    signal picked(string value)
    implicitWidth: row.implicitWidth + 6
    implicitHeight: 32
    radius: Theme.radius
    color: "transparent"
    border.color: Theme.border
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 2
        Repeater {
            model: seg.options
            AbstractButton {
                id: b
                required property var modelData
                readonly property bool on: seg.value === modelData.v
                implicitHeight: 26
                implicitWidth: lbl.implicitWidth + 22
                hoverEnabled: true
                onClicked: if (!on) seg.picked(modelData.v)
                background: Rectangle {
                    radius: Theme.radiusSm
                    color: b.on ? Theme.selected : b.hovered ? Theme.hover : "transparent"
                }
                contentItem: Label2 {
                    id: lbl
                    text: b.modelData.t
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    font.pixelSize: Theme.fontSm
                    font.weight: b.on ? Font.DemiBold : Font.Normal
                    color: b.on && b.modelData.v === seg.accentValue ? Theme.accent
                           : b.on ? Theme.text : Theme.textSecondary
                }
            }
        }
    }
}
