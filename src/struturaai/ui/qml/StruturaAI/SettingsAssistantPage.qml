import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Configurações do assistente de desktop: atalho global, bandeja, posição e início com o Windows.
ColumnLayout {
    spacing: 22

    PageTitle {
        title: "Assistente de desktop"
        subtitle: "Uma janela pequena que abre por cima de qualquer programa, sem abrir o painel principal."
    }

    SettingRow {
        title: "Atalho global"
        description: "Abre e fecha o assistente de qualquer lugar do Windows."
        AppSwitch {
            checked: App.settings["assistant.hotkey_enabled"] === true
            onToggled: App.setSetting("assistant.hotkey_enabled", checked)
        }
    }
    SettingRow {
        title: "Combinação de teclas"
        description: Assistant.capturing ? "Aperte a nova combinação (Esc cancela)."
                     : "Clique no botão e aperte a combinação desejada. Use Ctrl, Alt ou Win junto com uma tecla."
        AppButton {
            id: capture
            objectName: "hotkeyCapture"
            text: Assistant.capturing ? "Aguardando teclas…" : Assistant.hotkeyLabel
            onClicked: { Assistant.beginCapture(); forceActiveFocus() }
            onActiveFocusChanged: if (!activeFocus) Assistant.endCapture()
            Keys.onPressed: (event) => {
                if (!Assistant.capturing) return
                event.accepted = true
                if (event.key === Qt.Key_Escape) Assistant.endCapture()
                else Assistant.captureKey(event.key, event.modifiers, event.nativeVirtualKey)
            }
            Keys.onShortcutOverride: (event) => event.accepted = Assistant.capturing
            Component.onDestruction: Assistant.endCapture()
        }
    }
    Label2 {
        visible: Assistant.hotkeyError !== ""
        text: Assistant.hotkeyError
        color: Theme.accent
        font.pixelSize: Theme.fontSm
        wrapMode: Text.WordWrap
        Layout.fillWidth: true
    }
    SettingRow {
        title: "Testar"
        description: "Abre o assistente agora."
        AppButton { text: "Abrir assistente"; iconName: "assistant"; onClicked: Assistant.show() }
    }

    Divider { Layout.fillWidth: true }

    SettingRow {
        title: "Continuar na bandeja ao fechar"
        description: "Fechar o painel principal mantém o atalho e o ícone perto do relógio. Para sair de vez, use Encerrar no menu do ícone."
        AppSwitch {
            checked: App.settings["assistant.close_to_tray"] === true
            onToggled: App.setSetting("assistant.close_to_tray", checked)
        }
    }
    SettingRow {
        title: "Iniciar com o Windows"
        description: "Abre direto na bandeja quando você entra no Windows."
        AppSwitch {
            checked: Assistant.startupEnabled
            onToggled: Assistant.setStartup(checked)
        }
    }

    Divider { Layout.fillWidth: true }

    SettingRow {
        title: "Lembrar a posição da janela"
        description: "Desligado, o assistente sempre abre no centro, perto do topo da tela."
        AppSwitch {
            checked: App.settings["assistant.remember_position"] === true
            onToggled: App.setSetting("assistant.remember_position", checked)
        }
    }
    SettingRow {
        title: "Posição"
        description: (App.settings["assistant.window_position"] || "") === "" ? "No topo, centralizada."
                     : "Onde você deixou da última vez."
        AppButton { text: "Voltar ao topo"; kind: "ghost"; onClicked: Assistant.resetPosition() }
    }
}
