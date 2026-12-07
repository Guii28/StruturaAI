import QtQuick
import QtQuick.Layouts

// Pedido de autorização para uma ação da IA (central de permissões: "exigir confirmação").
Rectangle {
    id: card
    property var operation: ({})
    implicitHeight: row.implicitHeight + 24
    radius: Theme.radius
    color: Theme.surface
    border.color: Theme.accent
    border.width: 1

    RowLayout {
        id: row
        anchors.fill: parent
        anchors.margins: 12
        anchors.leftMargin: 16
        spacing: 12
        Icon { name: "shield"; size: 20; color: Theme.accent; Layout.alignment: Qt.AlignVCenter }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Label2 { text: "O StruturaAI pede autorização"; font.weight: Font.DemiBold; font.pixelSize: Theme.fontSm }
            Label2 { text: card.operation.label || ""; Layout.fillWidth: true; wrapMode: Text.WordWrap }
        }
        AppButton { text: "Recusar"; onClicked: Actions.decide(card.operation.id, false) }
        AppButton { text: "Permitir"; kind: "primary"; onClicked: Actions.decide(card.operation.id, true) }
    }
}
