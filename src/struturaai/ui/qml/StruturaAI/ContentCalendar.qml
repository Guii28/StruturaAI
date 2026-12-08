import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Calendário editorial do mês (segunda a domingo). Itálico = só a data de planejamento.
ColumnLayout {
    id: cal
    spacing: 8

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        AppButton { text: "‹"; implicitHeight: 30; onClicked: Content.shiftMonth(-1) }
        AppButton { text: "Hoje"; kind: "ghost"; implicitHeight: 30; onClicked: Content.shiftMonth(0) }
        AppButton { text: "›"; implicitHeight: 30; onClicked: Content.shiftMonth(1) }
        Label2 { text: Content.monthTitle; font.weight: Font.DemiBold; Layout.fillWidth: true }
    }

    GridLayout {
        Layout.fillWidth: true
        columns: 7
        columnSpacing: 4
        uniformCellWidths: true
        Repeater {
            model: ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
            SectionLabel { required property string modelData; text: modelData; Layout.fillWidth: true }
        }
    }

    GridLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        columns: 7
        columnSpacing: 4
        rowSpacing: 4
        uniformCellWidths: true
        uniformCellHeights: true
        Repeater {
            model: Content.days
            Rectangle {
                id: cell
                required property var modelData
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 40
                radius: Theme.radiusSm
                color: "transparent"
                border.color: modelData.today ? Theme.accent : Theme.border
                opacity: modelData.in_month ? 1 : 0.45
                clip: true

                MouseArea { anchors.fill: parent; onDoubleClicked: Content.startNew(cell.modelData.iso) }

                Column {
                    anchors.fill: parent
                    anchors.margins: 4
                    spacing: 2
                    Label2 { text: cell.modelData.day; font.pixelSize: Theme.fontXs; muted: !cell.modelData.today }
                    ListView {
                        width: parent.width
                        height: parent.height - 18
                        clip: true
                        spacing: 2
                        boundsBehavior: Flickable.StopAtBounds
                        model: cell.modelData.items
                        delegate: Rectangle {
                            id: chip
                            required property var modelData
                            width: ListView.view.width
                            height: 18
                            radius: 4
                            color: chipArea.containsMouse ? Theme.selected : Theme.hover
                            Rectangle { width: 3; height: parent.height; radius: 2; color: chip.modelData.stage_color }
                            Label2 {
                                anchors.fill: parent
                                anchors.leftMargin: 7
                                verticalAlignment: Text.AlignVCenter
                                text: (chip.modelData.time ? chip.modelData.time + " " : "") + chip.modelData.title
                                font.pixelSize: Theme.fontXs
                                font.italic: chip.modelData.planned_only
                                color: chip.modelData.overdue ? Theme.accent : Theme.text
                            }
                            MouseArea { id: chipArea; anchors.fill: parent; hoverEnabled: true
                                        onClicked: Content.select(chip.modelData.id) }
                            ToolTip.visible: chipArea.containsMouse
                            ToolTip.delay: 500
                            ToolTip.text: modelData.title + " · " + modelData.stage_label
                                          + (modelData.client_title ? " · " + modelData.client_title : "")
                        }
                    }
                }
            }
        }
    }
}
