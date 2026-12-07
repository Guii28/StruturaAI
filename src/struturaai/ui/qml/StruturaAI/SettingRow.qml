import QtQuick
import QtQuick.Layouts

// Linha de configuração: título e descrição à esquerda, controle à direita.
RowLayout {
    id: row
    property string title
    property string description: ""
    default property alias control: holder.data
    Layout.fillWidth: true
    spacing: 24
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 3
        Label2 { text: row.title; font.weight: Font.Medium; Layout.fillWidth: true }
        Label2 { visible: row.description !== ""; text: row.description; secondary: true
                 font.pixelSize: Theme.fontSm; wrapMode: Text.WordWrap; Layout.fillWidth: true }
    }
    Item {
        id: holder
        Layout.alignment: Qt.AlignVCenter
        implicitWidth: childrenRect.width
        implicitHeight: childrenRect.height
    }
}
