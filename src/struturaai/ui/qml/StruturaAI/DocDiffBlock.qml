import QtQuick
import QtQuick.Layouts

// Um trecho de um dos arquivos comparados.
ColumnLayout {
    id: block
    property string heading
    property var piece: ({})
    Layout.fillWidth: true
    spacing: 2
    Label2 { Layout.fillWidth: true; textFormat: Text.PlainText; muted: true; font.pixelSize: Theme.fontXs
             text: block.heading + (block.piece.page ? " · p. " + block.piece.page : "") }
    Label2 { Layout.fillWidth: true; textFormat: Text.PlainText; text: block.piece.text || ""
             wrapMode: Text.Wrap; font.pixelSize: Theme.fontSm }
}
