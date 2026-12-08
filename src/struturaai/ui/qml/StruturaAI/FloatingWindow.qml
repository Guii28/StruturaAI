import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Assistente de desktop: janela compacta, sempre acima, aberta pelo atalho global ou pela bandeja.
Window {
    id: win
    objectName: "floatingWindow"
    width: 560
    height: card.implicitHeight
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
    color: "transparent"
    title: "Assistente StruturaAI"
    visible: false

    readonly property bool hasMessages: list.count > 0
    readonly property bool canSend: input.text.trim() !== "" && !FloatingChat.streaming
    readonly property var matches: Assistant.suggestions(input.text)
    property string notice: ""
    readonly property bool voiceBusy: voice.phase !== "idle"
    readonly property string avatarState: ({ "thinking": "trabalhando", "listening": "trabalhando",
        "waiting": "esperando", "done": "concluido", "error": "bloqueado" })[Assistant.state] || "repouso"

    function submit() {
        if (input.text.trim() === "" || FloatingChat.streaming && input.text.charAt(0) !== "/") return
        notice = ""
        if (Assistant.submit(input.text)) input.text = ""
    }

    function complete(command) {
        input.text = "/" + command.name + (command.hint ? " " : "")
        input.cursorPosition = input.text.length
        input.forceActiveFocus()
        if (!command.hint) submit()
    }

    Connections {
        target: Assistant
        function onShown() { input.forceActiveFocus() }
        function onNotice(text) { win.notice = text }
    }
    Connections {
        target: App
        function onToast(kind, text) { if (win.visible && (kind === "error" || win.active)) win.notice = text }
    }

    // durante a gravação, Esc cancela a voz (atalho do VoiceButton) em vez de fechar
    Shortcut { sequence: "Escape"; enabled: !win.voiceBusy; onActivated: Assistant.hide() }
    Shortcut { sequence: "Ctrl+N"; onActivated: FloatingChat.newConversation() }

    Rectangle {
        id: card
        width: parent.width
        implicitHeight: col.implicitHeight + 2
        height: implicitHeight
        radius: Theme.radiusLg
        color: Theme.bg
        border.color: Theme.borderStrong

        ColumnLayout {
            id: col
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 1
            spacing: 0

            // Cabeçalho: arraste para mover
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: 46
                DragHandler { target: null; onActiveChanged: if (active) win.startSystemMove() }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 14
                    anchors.rightMargin: 8
                    spacing: 8
                    Image {
                        source: Theme.stateAvatar(win.avatarState)
                        sourceSize: Qt.size(56, 56)
                        Layout.preferredWidth: 26; Layout.preferredHeight: 26
                        mipmap: true
                    }
                    Label2 { text: "StruturaAI"; font.weight: Font.DemiBold }
                    Label2 {
                        objectName: "floatingModel"
                        Layout.fillWidth: true
                        muted: true
                        font.pixelSize: Theme.fontSm
                        text: Ollama.state === "disconnected" ? "Ollama desconectado" : FloatingChat.model
                    }
                    IconButton { iconName: "plus"; tip: "Nova conversa (Ctrl+N)"; visible: win.hasMessages
                                 onClicked: { FloatingChat.newConversation(); input.forceActiveFocus() } }
                    IconButton { iconName: "overview"; tip: "Abrir o painel principal"
                                 onClicked: Assistant.openConversationInMain() }
                    IconButton { iconName: "close"; tip: "Fechar (Esc)"; onClicked: Assistant.hide() }
                }
            }
            Divider { Layout.fillWidth: true }

            // Conversa (só ocupa espaço quando existe)
            ListView {
                id: list
                visible: count > 0
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(contentHeight + topMargin + bottomMargin, 380)
                clip: true
                model: FloatingChat.messageModel
                spacing: 14
                topMargin: 14
                bottomMargin: 14
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                property bool stickToEnd: true
                onMovementEnded: stickToEnd = atYEnd
                onContentHeightChanged: if (stickToEnd) Qt.callLater(list.positionViewAtEnd)
                delegate: MessageDelegate { width: list.width }
                Connections {
                    target: FloatingChat
                    function onScrollToEnd() { if (list.stickToEnd) Qt.callLater(list.positionViewAtEnd) }
                    function onCurrentChanged() { list.stickToEnd = true }
                }
            }

            Repeater {
                model: Actions.pending
                ConfirmActionCard {
                    operation: modelData
                    Layout.fillWidth: true
                    Layout.leftMargin: 10
                    Layout.rightMargin: 10
                    Layout.bottomMargin: 8
                }
            }

            Label2 {
                objectName: "floatingNotice"
                visible: win.notice !== ""
                text: win.notice
                color: Theme.accent
                font.pixelSize: Theme.fontSm
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
                Layout.leftMargin: 16
                Layout.rightMargin: 16
                Layout.topMargin: 8
            }

            // Campo de texto
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: 10
                Layout.rightMargin: 10
                Layout.topMargin: 8
                Layout.bottomMargin: 6
                spacing: 8
                ScrollView {
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(Math.max(input.implicitHeight, 38), 120)
                    TextArea {
                        id: input
                        objectName: "floatingInput"
                        placeholderText: "Pergunte ou peça algo…  ( / mostra os comandos)"
                        wrapMode: TextArea.Wrap
                        font.family: Theme.font
                        font.pixelSize: Theme.fontMd + 1
                        color: Theme.text
                        placeholderTextColor: Theme.textMuted
                        selectionColor: Theme.accentSoft
                        selectedTextColor: Theme.text
                        leftPadding: 6
                        background: null
                        onTextChanged: if (text !== "") win.notice = ""
                        Keys.onReturnPressed: (event) => {
                            if (event.modifiers & Qt.ShiftModifier) { event.accepted = false; return }
                            event.accepted = true
                            win.submit()
                        }
                        Keys.onEscapePressed: win.voiceBusy ? Voice.cancel() : Assistant.hide()
                        Keys.onEnterPressed: (event) => { event.accepted = true; win.submit() }
                        Keys.onTabPressed: (event) => {
                            if (win.matches.length) win.complete(win.matches[0]); else event.accepted = false
                        }
                    }
                }
                VoiceButton {
                    id: voice
                    owner: "floating"
                    chat: FloatingChat
                    target: input
                    popupHelp: false          // o aviso não caberia nesta janela
                    onHelpRequested: win.notice = "Falta o modelo de voz. Abra o painel em Configurações > Voz para instalar."
                    onSubmitRequested: if (win.visible) win.submit()
                }
                AbstractButton {
                    id: sendBtn
                    implicitWidth: 34
                    implicitHeight: 34
                    enabled: FloatingChat.streaming || win.canSend
                    hoverEnabled: true
                    onClicked: FloatingChat.streaming ? FloatingChat.stop() : win.submit()
                    background: Rectangle {
                        radius: 17
                        color: !sendBtn.enabled ? Theme.alpha(Theme.text, 0.12)
                               : FloatingChat.streaming ? Theme.text
                               : sendBtn.hovered ? Qt.lighter(Theme.accent, 1.06) : Theme.accent
                    }
                    contentItem: Item {
                        Icon { anchors.centerIn: parent; name: FloatingChat.streaming ? "stop" : "send"; size: 15
                               color: FloatingChat.streaming ? Theme.bg : Theme.textOnAccent }
                    }
                    ToolTip.visible: hovered
                    ToolTip.delay: 500
                    ToolTip.text: FloatingChat.streaming ? "Interromper" : "Enviar (Enter)"
                }
            }

            // Comandos rápidos: sugestões ao digitar "/", ou atalhos quando a conversa está vazia
            Flow {
                Layout.fillWidth: true
                Layout.leftMargin: 14
                Layout.rightMargin: 14
                Layout.bottomMargin: 10
                visible: win.matches.length > 0 || (!win.hasMessages && input.text === "")
                spacing: 6
                Repeater {
                    model: win.matches.length > 0 ? win.matches
                           : Assistant.suggestions("/").filter(c => ["anotar", "pendencias", "entrega", "buscar"].includes(c.name))
                    AppButton {
                        required property var modelData
                        implicitHeight: 28
                        text: win.matches.length > 0 ? "/" + modelData.name + " · " + modelData.description
                                                     : modelData.description
                        onClicked: win.complete(modelData)
                    }
                }
            }
        }
    }
}
