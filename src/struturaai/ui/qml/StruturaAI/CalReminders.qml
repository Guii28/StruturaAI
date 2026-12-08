import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Lembretes dentro do aplicativo (a notificação do Windows sai junto, pela bandeja).
Column {
    anchors.right: parent.right
    anchors.bottom: parent.bottom
    anchors.margins: 20
    spacing: 8
    z: 50
    Repeater {
        model: Cal.reminders.slice(-4)
        Rectangle {
            id: card
            required property var modelData
            width: 320
            height: box.implicitHeight + 24
            radius: Theme.radius
            color: Theme.raised
            border.color: Theme.accent
            ColumnLayout {
                id: box
                anchors.fill: parent
                anchors.margins: 12
                spacing: 4
                Label2 { text: card.modelData.title; font.weight: Font.DemiBold; Layout.fillWidth: true }
                Label2 { text: card.modelData.body; secondary: true; font.pixelSize: Theme.fontSm }
                RowLayout {
                    Layout.alignment: Qt.AlignRight
                    spacing: 6
                    AppButton { text: "Adiar 10 min"; kind: "ghost"
                                onClicked: Cal.snoozeReminder(card.modelData.id, 10) }
                    AppButton { text: "Ok"; onClicked: Cal.dismissReminder(card.modelData.id) }
                }
            }
        }
    }
}
