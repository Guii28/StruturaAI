import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Texto longo editável (descrição, observações). Salva ao sair do campo.
Rectangle {
    id: box
    property string value: ""
    property string placeholder: ""
    property int minHeight: 72
    signal committed(string text)
    Layout.fillWidth: true
    implicitHeight: Math.max(minHeight, area.contentHeight + 20)
    radius: Theme.radius
    color: Theme.surface
    border.color: area.activeFocus ? Theme.accent : Theme.border
    TextArea {
        id: area
        anchors.fill: parent
        anchors.margins: 2
        text: box.value
        placeholderText: box.placeholder
        placeholderTextColor: Theme.textMuted
        wrapMode: TextArea.Wrap
        font.family: Theme.font
        font.pixelSize: Theme.fontMd
        color: Theme.text
        selectionColor: Theme.accentSoft
        background: null
        onActiveFocusChanged: if (!activeFocus && text !== box.value) box.committed(text)
    }
}
