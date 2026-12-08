import QtQuick
import QtQuick.Layouts

// Linha "rótulo: controle" dos painéis de detalhes.
RowLayout {
    id: row
    property string label
    default property alias control: holder.data
    Layout.fillWidth: true
    spacing: 12
    Label2 { text: row.label; secondary: true; font.pixelSize: Theme.fontSm; Layout.preferredWidth: 96 }
    RowLayout { id: holder; Layout.fillWidth: true; spacing: 8 }
}
