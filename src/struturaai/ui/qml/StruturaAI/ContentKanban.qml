import QtQuick
import QtQuick.Controls.Basic

// Kanban de produção: uma coluna por etapa; arraste o cartão para mudar de etapa.
Flickable {
    id: board
    readonly property int columnWidth: 210
    readonly property int gap: 8
    clip: true
    contentWidth: row.width
    contentHeight: height
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.horizontal: ScrollBar { }

    Row {
        id: row
        height: board.height - 12
        spacing: board.gap
        Repeater {
            model: Content.columns
            Rectangle {
                id: column
                required property var modelData
                width: board.columnWidth
                height: row.height
                radius: Theme.radius
                color: "transparent"
                border.color: Theme.border

                Row {
                    id: header
                    x: 10; y: 10
                    spacing: 6
                    Rectangle { width: 8; height: 8; radius: 4; color: column.modelData.color
                                anchors.verticalCenter: parent.verticalCenter }
                    Label2 { text: column.modelData.label + "  " + column.modelData.items.length
                             width: board.columnWidth - 40; font.pixelSize: Theme.fontSm; font.weight: Font.DemiBold }
                }
                ListView {
                    id: cards
                    anchors.fill: parent
                    anchors.margins: 8
                    anchors.topMargin: 34
                    clip: true
                    spacing: 6
                    model: column.modelData.items
                    ScrollBar.vertical: ScrollBar { }
                    delegate: Item {
                        id: slot
                        required property var modelData
                        width: cards.width
                        height: 62
                        Rectangle {
                            id: card
                            width: slot.width
                            height: slot.height
                            radius: Theme.radiusSm
                            color: Content.selectedId === slot.modelData.id ? Theme.selected : Theme.raised
                            border.color: slot.modelData.overdue ? Theme.accent : Theme.border
                            Column {
                                anchors.fill: parent
                                anchors.margins: 8
                                spacing: 2
                                Label2 { width: parent.width; text: slot.modelData.title; font.pixelSize: Theme.fontSm
                                         font.weight: Font.Medium }
                                Label2 { width: parent.width; text: slot.modelData.client_title || "Sem cliente"
                                         muted: true; font.pixelSize: Theme.fontXs }
                                Label2 { width: parent.width
                                         text: (slot.modelData.publish_at_text || "sem data")
                                               + (slot.modelData.overdue ? " · atrasado" : "")
                                         color: slot.modelData.overdue ? Theme.accent : Theme.textMuted
                                         font.pixelSize: Theme.fontXs }
                            }
                        }
                        MouseArea {
                            id: drag
                            anchors.fill: parent
                            property point start
                            property bool moved: false
                            preventStealing: true
                            onPressed: (m) => { start = mapToItem(row, m.x, m.y); moved = false }
                            onPositionChanged: (m) => {
                                const p = mapToItem(row, m.x, m.y)
                                if (!moved && Math.abs(p.x - start.x) + Math.abs(p.y - start.y) < 8) return
                                moved = true
                                ghost.text = slot.modelData.title
                                ghost.x = p.x - ghost.width / 2
                                ghost.y = p.y - ghost.height / 2
                                ghost.visible = true
                            }
                            onReleased: (m) => {
                                ghost.visible = false
                                if (!moved) { Content.select(slot.modelData.id); return }
                                const p = mapToItem(row, m.x, m.y)
                                const target = Content.columns[Math.floor(p.x / (board.columnWidth + board.gap))]
                                if (target && target.id !== slot.modelData.stage_id)
                                    Content.move(slot.modelData.id, target.id)
                            }
                            onCanceled: ghost.visible = false
                        }
                    }
                }
            }
        }
    }

    Rectangle {
        id: ghost
        property alias text: ghostLabel.text
        visible: false
        z: 10
        width: board.columnWidth - 16
        height: 36
        radius: Theme.radiusSm
        color: Theme.raised
        border.color: Theme.accent
        opacity: 0.92
        Label2 { id: ghostLabel; anchors.fill: parent; anchors.margins: 8; font.pixelSize: Theme.fontSm }
    }
}
