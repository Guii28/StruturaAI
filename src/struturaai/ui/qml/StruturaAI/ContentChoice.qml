import QtQuick
import QtQuick.Layouts

// Escolha de um cadastro ({id,title}) ou de um texto sugerido, com opção vazia.
AppComboBox {
    id: control
    property var entries: []            // [{ id, title }]
    property string none: "—"
    property string value: ""
    readonly property var options: {
        const list = [{ id: "", title: none }].concat(entries)
        if (value && !list.some(o => o.id === value)) list.push({ id: value, title: value })
        return list
    }
    Layout.fillWidth: true
    model: options
    textRole: "title"
    function sync() { currentIndex = Math.max(0, options.findIndex(o => o.id === value)) }
    onValueChanged: sync()
    onOptionsChanged: Qt.callLater(sync)
    Component.onCompleted: sync()
    onActivated: (i) => value = options[i].id
}
