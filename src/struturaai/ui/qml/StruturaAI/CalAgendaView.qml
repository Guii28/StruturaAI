import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

ListView {
    id: list
    clip: true
    spacing: 14
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {}
    model: Cal.agendaDays
    delegate: RowLayout {
        id: dayRow
        required property var modelData
        width: list.width
        spacing: 16
        Label2 {
            Layout.preferredWidth: 130
            Layout.alignment: Qt.AlignTop
            text: dayRow.modelData.label + "\n" + dayRow.modelData.br
            color: dayRow.modelData.today ? Theme.accent : Theme.textSecondary
            font.pixelSize: Theme.fontSm
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 4
            Repeater {
                model: dayRow.modelData.items
                CalChip {
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: 30
                    item: modelData
                }
            }
        }
    }
    Label2 { anchors.centerIn: parent; visible: list.count === 0; muted: true
             text: "Nada marcado nos próximos 60 dias." }
}
