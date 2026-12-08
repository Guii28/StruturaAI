import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Microfone reutilizável: grava, mostra o indicador e escreve a transcrição no campo `target`.
// Quem usa em outra janela deve definir um `owner` próprio e tratar `submitRequested`.
RowLayout {
    id: root
    objectName: "voiceButton"
    property var target: null           // TextArea ou TextField que recebe o texto
    property string owner: "chat"
    property var chat: Chat             // conversa que recebe o texto nesta janela
    property bool popupHelp: true       // janelas pequenas desligam e tratam `helpRequested`
    signal helpRequested()
    signal submitRequested()            // opção "enviar direto" ligada

    readonly property string phase: Voice.owner === owner ? Voice.state : "idle"
    property string conversationAtStart: ""
    spacing: 8

    function toggle() {
        if (!Voice.installed) { Voice.refresh(); popupHelp ? help.open() : helpRequested(); return }
        conversationAtStart = chat.currentId
        Voice.start(owner)
    }
    function deliver(text) {
        if (!target) return
        const wasEmpty = target.text.trim() === ""
        const space = wasEmpty || /\s$/.test(target.text) ? "" : " "
        target.insert(target.length, space + text)
        target.cursorPosition = target.length
        target.forceActiveFocus()
        // com texto já digitado, ou em outra conversa, o usuário revisa antes de enviar
        if (wasEmpty && App.settings["voice.auto_send"] === true && conversationAtStart === chat.currentId)
            root.submitRequested()
    }

    // sem o indicador na tela, o microfone não continua gravando
    // (esconder a janela não muda o `visible` do item, por isso os dois são observados)
    readonly property bool onScreen: visible && (Window.window === null || Window.window.visible)
    onOnScreenChanged: if (!onScreen && phase === "recording") Voice.cancel()

    Connections {
        target: Voice
        function onTranscribed(who, text) { if (who === root.owner) root.deliver(text) }
    }
    Shortcut {
        sequence: "Escape"
        enabled: root.visible && root.phase !== "idle"
        onActivated: Voice.cancel()
    }

    // ------------------------------------------------------------------ indicador
    RowLayout {
        visible: root.phase !== "idle"
        spacing: 7
        Rectangle {
            implicitWidth: 9
            implicitHeight: 9
            radius: 5
            color: Theme.accent
            SequentialAnimation on opacity {
                running: root.phase !== "idle"
                loops: Animation.Infinite
                NumberAnimation { to: 0.25; duration: 600 }
                NumberAnimation { to: 1; duration: 600 }
            }
        }
        Label2 {
            text: root.phase === "recording"
                  ? "Gravando " + Math.floor(Voice.elapsed / 60) + ":" + String(Voice.elapsed % 60).padStart(2, "0")
                  : "Transcrevendo…"
            font.pixelSize: Theme.fontSm
        }
        Rectangle {
            visible: root.phase === "recording"
            implicitWidth: 40
            implicitHeight: 4
            radius: 2
            color: Theme.alpha(Theme.text, 0.12)
            Rectangle {
                height: parent.height
                radius: 2
                width: parent.width * Voice.level
                color: Theme.accent
                Behavior on width { NumberAnimation { duration: Theme.fast } }
            }
        }
        IconButton {
            iconName: "close"
            tip: "Cancelar (Esc)"
            onClicked: Voice.cancel()
        }
    }

    IconButton {
        id: mic
        implicitWidth: 36
        implicitHeight: 36
        visible: root.phase !== "transcribing"
        enabled: root.phase === "recording" || Voice.state === "idle"
        iconName: root.phase === "recording" ? "check" : "mic"
        iconColor: root.phase === "recording" ? Theme.accent : Theme.textSecondary
        tip: root.phase === "recording" ? "Concluir e transcrever" : "Falar em vez de digitar"
        onClicked: root.phase === "recording" ? Voice.stop() : root.toggle()
    }

    // ------------------------------------------------------------------ sem modelo instalado
    Popup {
        id: help
        parent: mic
        x: mic.width - width
        y: -height - 10
        width: 380
        padding: 16
        background: Rectangle { radius: Theme.radius; color: Theme.raised; border.color: Theme.borderStrong }
        contentItem: ColumnLayout {
            spacing: 10
            Label2 {
                Layout.fillWidth: true
                text: Voice.installed ? "Modelo instalado" : "Falta o modelo de voz"
                font.weight: Font.DemiBold
            }
            Label2 {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                secondary: true
                font.pixelSize: Theme.fontSm
                text: Voice.installed ? "Pronto. Feche este aviso e clique no microfone."
                      : "A transcrição acontece no seu computador. Para ativar, baixe uma única vez o modelo “"
                        + (Voice.info.model || "") + "” (cerca de " + (Voice.info.download_mb || "") + " MB, de "
                        + (Voice.info.source || "") + "). No terminal, na pasta do StruturaAI, execute:"
            }
            TextEdit {
                visible: !Voice.installed
                Layout.fillWidth: true
                readOnly: true
                selectByMouse: true
                wrapMode: TextEdit.WrapAnywhere
                text: Voice.info.install_command || ""
                font.family: "Consolas"
                font.pixelSize: Theme.fontSm
                color: Theme.text
            }
            RowLayout {
                visible: !Voice.installed
                spacing: 8
                AppButton { text: "Copiar comando"; iconName: "copy"; onClicked: Voice.copyInstallCommand() }
                AppButton { text: "Verificar de novo"; kind: "ghost"; onClicked: Voice.refresh() }
            }
        }
    }
}
