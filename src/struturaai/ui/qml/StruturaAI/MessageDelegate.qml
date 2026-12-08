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
    readonly property var toolList: model.tools || []
    readonly property var sourceList: model.sources || []
    readonly property bool hasExternalSource: sourceList.some(s => s.type === "document" || s.type === "web")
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

            // Roteamento: qual função vai responder
            Label2 {
                visible: root.isStreaming && (model.model_name || "") === ""
                text: "Escolhendo a melhor função…"
                muted: true
                font.pixelSize: Theme.fontSm
            }

            // Ferramentas usadas pela IA nesta resposta
            Flow {
                Layout.fillWidth: true
                visible: (model.tools || []).length > 0
                spacing: 6
                Repeater {
                    model: root.isUser ? [] : root.toolList
                    Rectangle {
                        readonly property string st: modelData.status || ""
                        height: 26
                        width: chipRow.implicitWidth + 18
                        radius: 13
                        color: st === "done" ? Theme.selected : st === "running" ? Theme.hover : Theme.accentSoft
                        Row {
                            id: chipRow
                            anchors.centerIn: parent
                            spacing: 6
                            Icon {
                                anchors.verticalCenter: parent.verticalCenter
                                size: 13
                                name: st === "done" ? "check" : st === "running" ? "tool"
                                      : st === "blocked" ? "block" : st === "denied" ? "close" : "alert"
                                color: st === "done" || st === "running" ? Theme.textSecondary : Theme.accent
                            }
                            Label2 {
                                anchors.verticalCenter: parent.verticalCenter
                                font.pixelSize: Theme.fontXs
                                secondary: true
                                text: (modelData.label || modelData.name)
                                      + (st === "blocked" ? " · bloqueada" : st === "denied" ? " · não autorizada"
                                         : st === "failed" || st === "invalid" ? " · falhou" : "")
                            }
                        }
                        ToolTip.visible: chipHover.hovered && (modelData.error || "") !== ""
                        ToolTip.text: modelData.error || ""
                        HoverHandler { id: chipHover }
                    }
                }
            }

            // Fontes: memória, documentos e páginas consultadas para esta resposta
            Flow {
                Layout.fillWidth: true
                visible: !root.isUser && root.sourceList.length > 0
                spacing: 6
                Label2 { text: root.hasExternalSource ? "Fontes consultadas:" : "Memória consultada:"; muted: true; font.pixelSize: Theme.fontXs; height: 24
                         verticalAlignment: Text.AlignVCenter }
                Repeater {
                    model: root.isUser ? [] : root.sourceList.slice(0, 24)
                    AbstractButton {
                        id: src
                        required property var modelData
                        required property int index
                        readonly property bool isDocument: modelData.type === "document"
                        readonly property bool isWeb: modelData.type === "web"
                        height: 24
                        width: srcRow.implicitWidth + 16
                        hoverEnabled: true
                        enabled: !modelData.deleted
                        onClicked: {
                            if (isDocument) Documents.openDocument(modelData.id)
                            else if (!isWeb) Memory.openNode(modelData.id)
                            else if (/^https?:\/\//.test(modelData.url || "")) Qt.openUrlExternally(modelData.url)
                        }
                        background: Rectangle { radius: 12; color: src.hovered ? Theme.hover : Theme.selected }
                        contentItem: Item {
                            Row {
                                id: srcRow
                                anchors.centerIn: parent
                                spacing: 5
                                Label2 { text: "[" + (src.isDocument || src.isWeb ? src.modelData.ref : src.index + 1) + "]"; font.pixelSize: Theme.fontXs; muted: true
                                         anchors.verticalCenter: parent.verticalCenter }
                                // título de arquivo ou de página: dado de fora, sempre texto puro
                                Label2 { text: src.modelData.label; font.pixelSize: Theme.fontXs; secondary: true
                                         textFormat: Text.PlainText; width: Math.min(implicitWidth, 320)
                                         anchors.verticalCenter: parent.verticalCenter }
                            }
                        }
                        // o trecho pode vir de um arquivo: texto puro (sem HTML nem imagens remotas)
                        ToolTip {
                            id: tip
                            visible: src.hovered && (src.modelData.text || "") !== ""
                            delay: 300
                            width: Math.min(implicitWidth, 420)
                            contentItem: Text {
                                text: src.modelData.text || ""
                                textFormat: Text.PlainText
                                wrapMode: Text.Wrap
                                font: tip.font
                                color: tip.palette.toolTipText
                            }
                        }
                    }
                }
            }

            // Indicador de espera
            Row {
                visible: root.isStreaming && (model.model_name || "") !== "" && model.content === ""
                         && (model.thinking || "") === ""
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
                    text: [model.function_label || "", model.model_name || "",
                           model.routed_by === "auto" ? "escolha automática" : "",
                           model.token_out ? model.token_out + " tokens" : ""].filter(x => x).join(" · ")
                    muted: true
                    font.pixelSize: Theme.fontXs
                    HoverHandler { id: footHover }
                    ToolTip.visible: footHover.hovered && (model.route_reason || "") !== ""
                    ToolTip.text: model.route_reason || ""
                }
                Label2 {
                    visible: (model.fallback_reason || "") !== ""
                    text: "Modelo de reserva"
                    font.pixelSize: Theme.fontXs
                    color: Theme.accent
                    HoverHandler { id: fbHover }
                    ToolTip.visible: fbHover.hovered
                    ToolTip.text: model.fallback_reason || ""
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
