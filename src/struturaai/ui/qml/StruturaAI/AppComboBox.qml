import QtQuick
import QtQuick.Controls.Basic

ComboBox {
    id: control
    property string placeholder: ""
    implicitHeight: 36
    font.family: Theme.font
    font.pixelSize: Theme.fontMd
    hoverEnabled: true
    background: Rectangle {
        radius: Theme.radius
        color: control.hovered ? Theme.hover : Theme.surface
        border.width: 1
        border.color: control.visualFocus ? Theme.accent : Theme.border
    }
    contentItem: Label2 {
        leftPadding: 12
        rightPadding: 28
        verticalAlignment: Text.AlignVCenter
        text: control.currentIndex < 0 && control.placeholder ? control.placeholder : control.displayText
        muted: control.currentIndex < 0
    }
    indicator: Icon { name: "chevron-down"; size: 14; color: Theme.textSecondary
        x: control.width - width - 10; y: (control.height - height) / 2 }
    delegate: ItemDelegate {
        id: d
        width: control.width - 8
        x: 4
        height: 34
        highlighted: control.highlightedIndex === index
        contentItem: Label2 { text: control.textRole ? modelData[control.textRole] : modelData
                              verticalAlignment: Text.AlignVCenter; leftPadding: 4
                              font.weight: control.currentIndex === index ? Font.Medium : Font.Normal }
        background: Rectangle { radius: Theme.radiusSm; color: d.highlighted ? Theme.hover : "transparent" }
    }
    popup: Popup {
        y: control.height + 4
        width: control.width
        implicitHeight: Math.min(contentItem.implicitHeight + 8, 320)
        padding: 4
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
        }
        background: Rectangle { radius: Theme.radius; color: Theme.raised; border.color: Theme.border }
    }
}
