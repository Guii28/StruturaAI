import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Visões de dia e semana: faixa de dia inteiro no alto e grade de horas com os compromissos.
ColumnLayout {
    id: view
    spacing: 0
    readonly property int gutter: 52
    readonly property int hourHeight: 48
    readonly property real columnWidth: Cal.days.length ? (width - gutter) / Cal.days.length : 0

    function pad(n) { return (n < 10 ? "0" : "") + n }

    Row {
        Layout.fillWidth: true
        Layout.leftMargin: view.gutter
        Repeater {
            model: Cal.days
            Column {
                id: head
                required property var modelData
                width: view.columnWidth
                spacing: 2
                AbstractButton {
                    anchors.horizontalCenter: parent.horizontalCenter
                    onClicked: Cal.openDay(head.modelData.day)
                    background: null
                    contentItem: Label2 {
                        text: head.modelData.weekday + " " + head.modelData.number
                        font.weight: head.modelData.today ? Font.DemiBold : Font.Normal
                        color: head.modelData.today ? Theme.accent : Theme.textSecondary
                    }
                }
                Repeater {
                    model: head.modelData.all_day
                    CalChip { required property var modelData; width: head.width - 4; x: 2; item: modelData }
                }
            }
        }
    }
    Divider { Layout.fillWidth: true; Layout.topMargin: 4 }

    Flickable {
        id: flick
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentHeight: view.hourHeight * 24
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        Component.onCompleted: contentY = view.hourHeight * 7

        Repeater {
            model: 24
            Item {
                y: index * view.hourHeight
                width: flick.width
                height: view.hourHeight
                Rectangle { x: view.gutter; width: parent.width - view.gutter; height: 1; color: Theme.border }
                Label2 { text: view.pad(index) + ":00"; muted: true; font.pixelSize: Theme.fontXs; x: 6; y: 2 }
            }
        }

        Repeater {
            model: Cal.days
            Item {
                id: column
                required property var modelData
                required property int index
                x: view.gutter + index * view.columnWidth
                width: view.columnWidth
                height: flick.contentHeight
                Rectangle { width: 1; height: parent.height; color: Theme.border }
                TapHandler {
                    onDoubleTapped: (point) => Cal.newEvent(column.modelData.day,
                        view.pad(Math.min(23, Math.floor(point.position.y / view.hourHeight))) + ":00")
                }
                Repeater {
                    model: column.modelData.blocks
                    AbstractButton {
                        id: block
                        required property var modelData
                        readonly property color tone: modelData.color || Theme.accent
                        x: 2 + modelData.lane * (column.width - 4) / modelData.lanes
                        width: (column.width - 4) / modelData.lanes - 2
                        y: modelData.from_min / 60 * view.hourHeight + 1
                        height: (modelData.to_min - modelData.from_min) / 60 * view.hourHeight - 2
                        hoverEnabled: true
                        onClicked: Cal.editEvent(modelData.id, modelData.occurrence)
                        background: Rectangle {
                            radius: Theme.radiusSm
                            color: Qt.tint(Theme.bg, Theme.alpha(block.tone, block.hovered ? 0.40 : 0.28))
                            border.color: Theme.alpha(block.tone, 0.8)
                        }
                        contentItem: Item {
                            clip: true
                            Column {
                                x: 6; y: 2
                                width: parent.width - 8
                                Label2 { width: parent.width; text: block.modelData.title
                                         font.pixelSize: Theme.fontSm; font.weight: Font.Medium }
                                Label2 { width: parent.width; muted: true; font.pixelSize: Theme.fontXs
                                         visible: block.height > 34
                                         text: block.modelData.start_time + " – " + block.modelData.end_time }
                            }
                        }
                    }
                }
                Repeater {
                    model: column.modelData.timed_tasks
                    CalChip {
                        required property var modelData
                        item: modelData
                        x: column.width * 0.4
                        width: column.width * 0.6 - 2
                        y: (Number(modelData.due_time.slice(0, 2)) * 60 + Number(modelData.due_time.slice(3)))
                           / 60 * view.hourHeight
                    }
                }
            }
        }
    }
}
