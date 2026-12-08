import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Item {
    id: root
    signal openSettings()

    RowLayout {
        anchors.fill: parent
        spacing: 0

        ConversationList { Layout.fillHeight: true; Layout.preferredWidth: 264 }
        Divider { vertical: true; Layout.fillHeight: true }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // Cabeçalho
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: 56
                RowLayout {
                    anchors.left: parent.left; anchors.leftMargin: 28
                    anchors.right: parent.right; anchors.rightMargin: 28
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 12
                    Label2 {
                        Layout.fillWidth: true
                        text: Chat.currentId !== "" ? Chat.currentTitle : "Nova conversa"
                        font.pixelSize: Theme.fontLg
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                    // espaço da conversa: a IA prioriza o contexto dele
                    ChipButton {
                        id: spaceChip
                        objectName: "spaceChip"
                        iconName: "sectors"
                        on: Chat.currentSpaceId !== ""
                        text: Chat.currentSpaceId !== "" ? Chat.currentSpaceTitle : "Geral (todos os espaços)"
                        onClicked: spaceMenu.popup(spaceChip, 0, spaceChip.height + 4)
                        ToolTip.visible: hovered
                        ToolTip.text: Chat.currentSpaceId !== ""
                                      ? "A IA usa primeiro o que é deste espaço e não mistura com outros clientes."
                                      : "Conversa geral: a IA consulta a memória inteira."
                    }
                }
                Menu {
                    id: spaceMenu
                    MenuItem { text: "Geral (todos os espaços)"; onTriggered: Chat.moveToSpace("", "") }
                    MenuSeparator { }
                    Instantiator {
                        model: Org.allSpaces
                        delegate: MenuItem {
                            required property var modelData
                            text: modelData.title
                            checkable: true
                            checked: Chat.currentSpaceId === modelData.id
                            onTriggered: Chat.moveToSpace(modelData.id, modelData.title)
                        }
                        onObjectAdded: (i, o) => spaceMenu.insertItem(i + 2, o)
                        onObjectRemoved: (i, o) => spaceMenu.removeItem(o)
                    }
                }
                Divider { anchors.bottom: parent.bottom; width: parent.width }
            }

            // Avisos sobre o Ollama
            Banner {
                Layout.fillWidth: true
                visible: Ollama.state === "disconnected"
                text: "O Ollama não está acessível em " + Ollama.baseUrl + ". Abra o Ollama no computador ou ajuste o endereço."
                action: "Configurações"
                onTriggered: root.openSettings()
            }
            Banner {
                Layout.fillWidth: true
                visible: Ollama.state === "connected" && Ollama.modelNames.length === 0
                text: "Nenhum modelo instalado no Ollama. Instale um pelo terminal (por exemplo: ollama pull llama3.2:3b) e ele aparecerá aqui automaticamente."
            }

            // Mensagens
            ListView {
                id: list
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: Chat.messageModel
                spacing: 18
                topMargin: 28
                bottomMargin: 28
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                property bool stickToEnd: true
                onMovementEnded: stickToEnd = atYEnd
                delegate: MessageDelegate { width: list.width }

                Connections {
                    target: Chat
                    function onScrollToEnd() { if (list.stickToEnd) Qt.callLater(list.positionViewAtEnd) }
                    function onCurrentChanged() { list.stickToEnd = true }
                }

                // Estado vazio
                ColumnLayout {
                    anchors.centerIn: parent
                    visible: list.count === 0
                    spacing: 14
                    Image {
                        Layout.alignment: Qt.AlignHCenter
                        source: Theme.stateAvatar(Ollama.state === "connected" ? "repouso" : "esperando")
                        sourceSize: Qt.size(144, 144)
                        Layout.preferredWidth: 72; Layout.preferredHeight: 72
                        mipmap: true
                    }
                    Label2 { Layout.alignment: Qt.AlignHCenter; text: "Como posso ajudar?"
                             font.pixelSize: Theme.fontXl; font.weight: Font.DemiBold }
                    Label2 { Layout.alignment: Qt.AlignHCenter; secondary: true
                             text: Chat.modelOverride !== "" ? "Conversando com " + Chat.modelOverride
                           : Chat.function !== "" ? "Função escolhida: " + Chat.functions.find(f => f.code === Chat.function).label
                           : Ollama.modelNames.length ? "A melhor função é escolhida pela sua mensagem"
                           : "Instale um modelo no Ollama para começar" }
                }
            }

            Repeater {
                model: Actions.pending
                ConfirmActionCard {
                    operation: modelData
                    Layout.fillWidth: true
                    Layout.maximumWidth: 820
                    Layout.alignment: Qt.AlignHCenter
                    Layout.leftMargin: 28
                    Layout.rightMargin: 28
                    Layout.bottomMargin: 10
                }
            }

            Composer {
                Layout.fillWidth: true
                Layout.maximumWidth: 820
                Layout.alignment: Qt.AlignHCenter
                Layout.leftMargin: 28
                Layout.rightMargin: 28
                Layout.bottomMargin: 20
            }
        }
    }
}
