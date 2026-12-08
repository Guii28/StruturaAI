import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Linha da lista de documentos ou de um resultado de busca (citação + trecho do arquivo).
AbstractButton {
    id: row
    property string title
    property string subtitle
    property string snippet: ""
    property string badge: ""
    property bool attention: false
    property bool selected: false
    implicitHeight: Math.max(56, texts.implicitHeight + 18)
    hoverEnabled: true
    background: Rectangle {
        color: row.selected ? Theme.selected : row.hovered ? Theme.hover : "transparent"
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
    }
    contentItem: RowLayout {
        spacing: 12
        Item { implicitWidth: 2 }
        Icon { name: "documents"; size: 18; color: row.selected ? Theme.accent : Theme.textSecondary }
        ColumnLayout {
            id: texts
            Layout.fillWidth: true
            spacing: 2
            // nomes e trechos vêm de arquivos: sempre como texto puro
            Label2 { Layout.fillWidth: true; text: row.title; textFormat: Text.PlainText; font.weight: Font.Medium }
            Label2 { Layout.fillWidth: true; text: row.subtitle; textFormat: Text.PlainText; muted: true
                     font.pixelSize: Theme.fontXs; elide: Text.ElideMiddle; visible: text !== "" }
            Label2 { Layout.fillWidth: true; text: row.snippet; textFormat: Text.PlainText; secondary: true
                     font.pixelSize: Theme.fontSm; wrapMode: Text.Wrap; maximumLineCount: 3; visible: text !== "" }
        }
        Tag { text: row.badge; accent: row.attention }
        Item { implicitWidth: 6 }
    }
}
