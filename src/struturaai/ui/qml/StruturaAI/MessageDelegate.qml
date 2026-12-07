import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Item {
    id: root
    readonly property bool isUser: model.role === "user"
    readonly property bool isStreaming: model.status === "streaming"
    readonly property int maxWidth: Math.min(width - 56, 820)
    implicitHeight: isUser ? userBubble.height : assistantRow.implicitHeight
    height: implicitHeight
    property bool hovered: hover.hovered
    HoverHandler { id: hover }

    // Mensagem do usuário
    Rectangle {
        id: userBubble
        visible: root.isUser
        anchors.right: parent.right
        anchors.rightMargin: Math.max(28, (root.width - root.maxWidth) / 2)
        width: Math.min(userText.implicitWidth + 32, root.maxWidth * 0.78)
        height: userText.implicitHeight + 22
        radius: Theme.radiusLg
        color: Theme.userBubble
        TextEdit {
            id: userText
            anchors.fill: parent
            anchors.margins: 11
            anchors.leftMargin: 16
            anchors.rightMargin: 16
            text: root.isUser ? model.content : ""
            readOnly: true
            selectByMouse: true
            wrapMode: TextEdit.Wrap
            font.family: Theme.font
            font.pixelSize: Theme.fontMd
            color: Theme.text
            selectionColor: Theme.accentSoft
            selectedTextColor: Theme.text
        }
    }

    // Resposta do assistente
    RowLayout {
        id: assistantRow
        visible: !root.isUser
        x: Math.max(28, (root.width - root.maxWidth) / 2)
        width: root.maxWidth
        spacing: 14

        Image {
            Layout.alignment: Qt.AlignTop
            Layout.preferredWidth: 28
            Layout.preferredHeight: 28
            source: Theme.stateAvatar(root.isStreaming ? "trabalhando"
                                      : model.status === "error" ? "bloqueado" : "repouso")
            sourceSize: Qt.size(64, 64)
            mipmap: true
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 6

            // Raciocínio (modelos que pensam antes de responder)
            AbstractButton {
                id: thinkToggle
                visible: !root.isUser && (model.thinking || "") !== ""
                property bool expanded: false
                hoverEnabled: true
                onClicked: expanded = !expanded
                contentItem: RowLayout {
                    spacing: 6
                    Label2 { text: root.isStreaming && model.content === "" ? "Raciocinando…" : "Raciocínio"
                             muted: true; font.pixelSize: Theme.fontSm; font.weight: Font.Medium }
                    Icon { name: "chevron-down"; size: 12; color: Theme.textMuted
                           rotation: thinkToggle.expanded ? 180 : 0 }
                }
                background: null
            }
            Text {
                visible: thinkToggle.visible && thinkToggle.expanded
                Layout.fillWidth: true
                text: model.thinking || ""
                wrapMode: Text.Wrap
                font.family: Theme.font
                font.pixelSize: Theme.fontSm
                color: Theme.textMuted
                leftPadding: 10
                Rectangle { width: 2; height: parent.height; color: Theme.border }
            }

            // Indicador de espera
            Row {
                visible: root.isStreaming && model.content === "" && (model.thinking || "") === ""
                spacing: 5
                Layout.topMargin: 8
                Repeater {
                    model: 3
                    Rectangle {
                        width: 6; height: 6; radius: 3; color: Theme.textMuted
                        SequentialAnimation on opacity {
                            loops: Animation.Infinite
                            PauseAnimation { duration: index * 160 }
                            NumberAnimation { to: 0.2; duration: 400 }
                            NumberAnimation { to: 1; duration: 400 }
                        }
                    }
                }
            }

            TextEdit {
                id: body
                visible: model.content !== ""
                Layout.fillWidth: true
                text: root.isUser ? "" : model.content
                textFormat: TextEdit.MarkdownText
                readOnly: true
                selectByMouse: true
                wrapMode: TextEdit.Wrap
                font.family: Theme.font
                font.pixelSize: Theme.fontMd + 1
                color: Theme.text
                selectionColor: Theme.accentSoft
                selectedTextColor: Theme.text
                onLinkActivated: (link) => Qt.openUrlExternally(link)
            }

            // Rodapé: modelo, tokens, estado
            RowLayout {
                spacing: 10
                Layout.topMargin: 2
                visible: !root.isStreaming
                Label2 {
                    text: (model.model_name || "")
                          + (model.token_out ? " · " + model.token_out + " tokens" : "")
                    muted: true
                    font.pixelSize: Theme.fontXs
                }
                Label2 {
                    visible: model.status === "cancelled"
                    text: "Interrompida"
                    font.pixelSize: Theme.fontXs
                    color: Theme.accent
                }
                Label2 {
                    visible: model.status === "error"
                    text: model.error || "Erro"
                    font.pixelSize: Theme.fontXs
                    color: Theme.accent
                    Layout.maximumWidth: 480
                }
                IconButton {
                    visible: root.hovered && model.content !== ""
                    iconName: "copy"; iconSize: 13; implicitWidth: 24; implicitHeight: 24
                    tip: "Copiar resposta"
                    onClicked: { body.selectAll(); body.copy(); body.deselect() }
                }
            }
        }
    }
}
