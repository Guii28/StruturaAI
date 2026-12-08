import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Rectangle {
    id: root
    implicitHeight: col.implicitHeight + 20
    radius: 18
    color: Theme.surface
    border.color: input.activeFocus ? Theme.borderStrong : Theme.border
    Behavior on border.color { ColorAnimation { duration: Theme.fast } }
    readonly property bool canSend: input.text.trim() !== "" && !Chat.streaming
                                    && Ollama.state === "connected" && Chat.modelAvailable

    function submit() {
        if (!canSend) return
        if (Chat.send(input.text)) input.text = ""
    }

    ColumnLayout {
        id: col
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 10
        spacing: 6

        ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(Math.max(input.implicitHeight, 44), 220)
            TextArea {
                id: input
                placeholderText: "Escreva para o StruturaAI…  (Enter envia, Shift+Enter quebra linha)"
                wrapMode: TextArea.Wrap
                font.family: Theme.font
                font.pixelSize: Theme.fontMd + 1
                color: Theme.text
                placeholderTextColor: Theme.textMuted
                selectionColor: Theme.accentSoft
                selectedTextColor: Theme.text
                leftPadding: 8
                background: null
                focus: true
                Keys.onReturnPressed: (event) => {
                    if (event.modifiers & Qt.ShiftModifier) { event.accepted = false; return }
                    event.accepted = true
                    root.submit()
                }
                Keys.onEnterPressed: (event) => { event.accepted = true; root.submit() }
                Keys.onEscapePressed: if (Chat.streaming) Chat.stop()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            AppComboBox {
                id: functionBox
                Layout.preferredWidth: 190
                implicitHeight: 32
                readonly property var codes: [""].concat(Chat.functions.map(f => f.code))
                model: ["Automático"].concat(Chat.functions.map(f => f.label))
                currentIndex: Math.max(0, codes.indexOf(Chat.function))
                onActivated: (i) => Chat.setFunction(codes[i])
                ToolTip.visible: hovered
                ToolTip.delay: 600
                ToolTip.text: "Função da IA. Automático escolhe pela intenção da mensagem; cada função usa o modelo definido no Gerenciador de Inteligência."
            }
            AppComboBox {
                id: modelBox
                Layout.preferredWidth: 210
                implicitHeight: 32
                readonly property var names: [""].concat(Ollama.modelNames)
                model: ["Modelo da função"].concat(Ollama.modelNames)
                currentIndex: Math.max(0, names.indexOf(Chat.modelOverride))
                onActivated: (i) => Chat.setModel(names[i])
                ToolTip.visible: hovered
                ToolTip.delay: 600
                ToolTip.text: "Forçar um modelo nesta conversa. Trocar de modelo mantém todo o histórico."
            }
            Item { Layout.fillWidth: true }
            Label2 {
                visible: Chat.streaming
                text: "Esc para interromper"
                muted: true
                font.pixelSize: Theme.fontXs
            }
            VoiceButton {
                target: input
                onSubmitRequested: root.submit()
            }
            AbstractButton {
                id: sendBtn
                implicitWidth: 36
                implicitHeight: 36
                enabled: Chat.streaming || root.canSend
                hoverEnabled: true
                onClicked: Chat.streaming ? Chat.stop() : root.submit()
                background: Rectangle {
                    radius: 18
                    color: !sendBtn.enabled ? Theme.alpha(Theme.text, 0.12)
                           : Chat.streaming ? Theme.text
                           : sendBtn.hovered ? Qt.lighter(Theme.accent, 1.06) : Theme.accent
                    Behavior on color { ColorAnimation { duration: Theme.fast } }
                }
                contentItem: Item {
                    Icon { anchors.centerIn: parent; name: Chat.streaming ? "stop" : "send"; size: 16
                           color: Chat.streaming ? Theme.bg : Theme.textOnAccent }
                }
                ToolTip.visible: hovered
                ToolTip.delay: 500
                ToolTip.text: Chat.streaming ? "Interromper resposta" : "Enviar"
            }
        }
    }
}
