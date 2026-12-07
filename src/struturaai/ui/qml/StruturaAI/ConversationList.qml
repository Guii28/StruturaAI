import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Rectangle {
    color: Theme.sidebar
    property string filter: ""

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: 8

        AppButton {
            Layout.fillWidth: true
            text: "Nova conversa"
            iconName: "plus"
            onClicked: Chat.newConversation()
        }
        AppTextField {
            id: search
            Layout.fillWidth: true
            placeholderText: "Filtrar conversas"
            onTextChanged: parent.parent.filter = text.toLowerCase()
        }

        ListView {
            id: convs
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.topMargin: 4
            clip: true
            spacing: 2
            model: Chat.conversationModel
            ScrollBar.vertical: ScrollBar {}
            delegate: AbstractButton {
                id: item
                property bool match: filter === "" || model.title.toLowerCase().indexOf(filter) >= 0
                property bool editing: false
                width: convs.width
                height: match ? 38 : 0
                visible: match
                hoverEnabled: true
                onClicked: Chat.open(model.id)
                background: Rectangle {
                    radius: Theme.radius
                    color: Chat.currentId === model.id ? Theme.selected : item.hovered ? Theme.hover : "transparent"
                }
                contentItem: RowLayout {
                    spacing: 4
                    Label2 {
                        visible: !item.editing
                        Layout.fillWidth: true
                        Layout.leftMargin: 10
                        text: model.title
                        font.weight: Chat.currentId === model.id ? Font.Medium : Font.Normal
                        secondary: Chat.currentId !== model.id
                    }
                    TextField {
                        id: edit
                        visible: item.editing
                        Layout.fillWidth: true
                        text: model.title
                        font.family: Theme.font
                        font.pixelSize: Theme.fontMd
                        color: Theme.text
                        background: Rectangle { radius: Theme.radiusSm; color: Theme.surface; border.color: Theme.accent }
                        onAccepted: { Chat.rename(model.id, text); item.editing = false }
                        Keys.onEscapePressed: item.editing = false
                        onActiveFocusChanged: if (!activeFocus) item.editing = false
                    }
                    IconButton {
                        visible: item.hovered && !item.editing
                        iconName: "edit"; iconSize: 14; implicitWidth: 26; implicitHeight: 26
                        tip: "Renomear"
                        onClicked: { item.editing = true; edit.forceActiveFocus(); edit.selectAll() }
                    }
                    IconButton {
                        visible: item.hovered && !item.editing
                        iconName: "trash"; iconSize: 14; implicitWidth: 26; implicitHeight: 26
                        tip: "Excluir"
                        onClicked: confirm.ask(model.id, model.title)
                    }
                }
            }
            Label2 {
                anchors.top: parent.top
                anchors.topMargin: 12
                anchors.horizontalCenter: parent.horizontalCenter
                visible: convs.count === 0
                text: "Suas conversas aparecem aqui."
                muted: true
                font.pixelSize: Theme.fontSm
            }
        }
    }

    ConfirmDialog {
        id: confirm
        property string targetId
        function ask(id, title) {
            targetId = id
            message = "A conversa \"" + title + "\" será removida da lista. Esta ação pode ser revertida apenas por um backup."
            open()
        }
        title: "Excluir conversa?"
        confirmText: "Excluir"
        onConfirmed: Chat.remove(targetId)
    }
}
