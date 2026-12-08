import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Campo para escolher uma pessoa, empresa ou projeto já cadastrado (busca enquanto digita).
AppTextField {
    id: field
    property var types: ["person", "organization"]
    property bool allowCreate: false
    signal picked(string id, string title)
    signal createRequested(string title)
    placeholderText: "Buscar cadastro…"
    Timer { id: delay; interval: 250; onTriggered: Org.pick(field.text, field.types) }
    onTextEdited: { delay.restart(); if (!pop.opened) pop.open() }
    onActiveFocusChanged: if (activeFocus) { Org.pick(text, types); pop.open() }
    Keys.onEscapePressed: pop.close()
    Popup {
        id: pop
        y: field.height + 4
        width: field.width
        padding: 4
        implicitHeight: Math.min(list.contentHeight + 8 + (createRow.visible ? 36 : 0), 300)
        background: Rectangle { radius: Theme.radius; color: Theme.raised; border.color: Theme.border }
        contentItem: ColumnLayout {
            spacing: 0
            ListView {
                id: list
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: Org.pickResults
                delegate: ItemDelegate {
                    required property var modelData
                    width: list.width
                    height: 34
                    onClicked: { field.picked(modelData.id, modelData.title); field.text = ""; pop.close() }
                    contentItem: RowLayout {
                        spacing: 8
                        Label2 { text: modelData.title; Layout.fillWidth: true; elide: Text.ElideRight }
                        Label2 { text: modelData.type_label; muted: true; font.pixelSize: Theme.fontXs }
                    }
                    background: Rectangle { radius: Theme.radiusSm; color: parent.hovered ? Theme.hover : "transparent" }
                }
            }
            ItemDelegate {
                id: createRow
                visible: field.allowCreate && field.text.trim() !== ""
                Layout.fillWidth: true
                height: 34
                onClicked: { field.createRequested(field.text.trim()); field.text = ""; pop.close() }
                contentItem: Label2 { text: "Cadastrar “" + field.text.trim() + "”"; color: Theme.accent }
                background: Rectangle { radius: Theme.radiusSm; color: parent.hovered ? Theme.hover : "transparent" }
            }
        }
    }
}
