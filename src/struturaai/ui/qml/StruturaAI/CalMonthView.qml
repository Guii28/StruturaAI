import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

ColumnLayout {
    id: view
    spacing: 0
    RowLayout {
        Layout.fillWidth: true
        spacing: 0
        Repeater {
            model: ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"]
            Label2 { Layout.fillWidth: true; Layout.preferredWidth: 10; text: modelData; muted: true
                     font.pixelSize: Theme.fontSm; horizontalAlignment: Text.AlignHCenter; bottomPadding: 6 }
        }
    }
    Item {
        id: area
        Layout.fillWidth: true
        Layout.fillHeight: true
        Repeater {
            model: Cal.days
            Rectangle {
                id: cell
                required property var modelData
                required property int index
                readonly property int fits: Math.max(1, Math.floor((height - 30) / 22))
                width: area.width / 7
                height: area.height / 6
                x: (index % 7) * width
                y: Math.floor(index / 7) * height
                color: hover.hovered ? Theme.hover : "transparent"
                border.color: Theme.border
                opacity: Number(modelData.day.slice(5, 7)) === Cal.anchorMonth ? 1 : 0.55
                HoverHandler { id: hover }
                TapHandler { onDoubleTapped: Cal.newEvent(cell.modelData.day, "") }
                Column {
                    anchors.fill: parent
                    anchors.margins: 4
                    spacing: 2
                    AbstractButton {
                        width: 24; height: 20
                        onClicked: Cal.openDay(cell.modelData.day)
                        background: Rectangle { radius: 10
                            color: cell.modelData.today ? Theme.accent : "transparent" }
                        contentItem: Label2 { text: cell.modelData.number; font.pixelSize: Theme.fontSm
                            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                            color: cell.modelData.today ? Theme.textOnAccent : Theme.text }
                    }
                    Repeater {
                        model: cell.modelData.items.slice(0, cell.modelData.items.length > cell.fits
                                                              ? cell.fits - 1 : cell.fits)
                        CalChip { required property var modelData; width: cell.width - 8; item: modelData }
                    }
                    Label2 {
                        visible: cell.modelData.items.length > cell.fits
                        text: "mais " + (cell.modelData.items.length - cell.fits + 1)
                        muted: true
                        font.pixelSize: Theme.fontXs
                        TapHandler { onTapped: Cal.openDay(cell.modelData.day) }
                    }
                }
            }
        }
    }
}
