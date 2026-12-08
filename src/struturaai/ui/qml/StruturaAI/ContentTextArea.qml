import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Campo de texto longo (descrição, roteiro, legenda, observações).
Rectangle {
    id: box
    property alias text: area.text
    property string placeholder: ""
    property int rows: 4
    Layout.fillWidth: true
    implicitHeight: rows * 20 + 16
    radius: Theme.radius
    color: Theme.surface
    border.color: area.activeFocus ? Theme.accent : Theme.border
    ScrollView {
        anchors.fill: parent
        anchors.margins: 2
        TextArea {
            id: area
            placeholderText: box.placeholder
            placeholderTextColor: Theme.textMuted
            wrapMode: TextArea.Wrap
            textFormat: TextEdit.PlainText
            selectByMouse: true
            font.family: Theme.font
            font.pixelSize: Theme.fontSm
            color: Theme.text
            background: null
        }
    }
}
