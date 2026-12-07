import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Flickable {
    id: root
    signal openAssistant()
    signal openSettings()
    contentHeight: col.implicitHeight + 96
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {}

    function greeting() {
        const h = new Date().getHours()
        const base = h < 5 ? "Boa noite" : h < 12 ? "Bom dia" : h < 18 ? "Boa tarde" : "Boa noite"
        const name = App.settings["general.user_name"] || ""
        return name ? base + ", " + name : base
    }

    ColumnLayout {
        id: col
        width: Math.min(root.width - 96, 880)
        x: (root.width - width) / 2
        y: 56
        spacing: 28

        ColumnLayout {
            spacing: 6
            Label2 { text: root.greeting(); font.pixelSize: Theme.fontXxl; font.weight: Font.DemiBold }
            Label2 {
                text: new Date().toLocaleDateString(Qt.locale("pt_BR"), "dddd, d 'de' MMMM")
                secondary: true
                font.pixelSize: Theme.fontLg
            }
        }

        // Pergunta rápida
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 56
            radius: Theme.radiusLg
            color: Theme.surface
            border.color: quick.activeFocus ? Theme.accent : Theme.border
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 18
                anchors.rightMargin: 10
                spacing: 10
                Icon { name: "assistant"; size: 18; color: Theme.textMuted }
                TextField {
                    id: quick
                    Layout.fillWidth: true
                    placeholderText: Ollama.state === "connected" ? "Pergunte algo ao StruturaAI…"
                                                                  : "Conecte o Ollama para conversar"
                    enabled: Ollama.state === "connected"
                    font.family: Theme.font
                    font.pixelSize: Theme.fontLg
                    color: Theme.text
                    placeholderTextColor: Theme.textMuted
                    background: null
                    onAccepted: {
                        if (text.trim() === "") return
                        Chat.newConversation()
                        if (Chat.send(text)) { text = ""; root.openAssistant() }
                    }
                }
                IconButton {
                    iconName: "send"
                    enabled: quick.text.trim() !== ""
                    onClicked: quick.accepted()
                }
            }
        }

        // Estado da inteligência local
        RowLayout {
            Layout.fillWidth: true
            spacing: 16
            StatusTile {
                Layout.fillWidth: true
                title: "Ollama"
                value: Ollama.state === "connected" ? "Conectado" : Ollama.state === "checking" ? "Verificando…" : "Desconectado"
                detail: Ollama.state === "connected" ? "Versão " + Ollama.version + " · " + Ollama.baseUrl : Ollama.baseUrl
                active: Ollama.state === "connected"
                onClicked: root.openSettings()
            }
            StatusTile {
                Layout.fillWidth: true
                title: "Modelo padrão"
                value: Chat.model !== "" ? Chat.model : "Nenhum"
                detail: Ollama.modelNames.length + " modelo(s) instalado(s)"
                active: Chat.modelAvailable
                onClicked: root.openSettings()
            }
            StatusTile {
                Layout.fillWidth: true
                title: "Em memória (GPU/RAM)"
                value: Ollama.running.length > 0 ? Ollama.running[0].name : "Nenhum modelo carregado"
                detail: Ollama.running.length > 0
                        ? (Ollama.running[0].size_vram / 1e9).toFixed(1) + " GB na GPU" : "Carregado sob demanda"
                active: Ollama.running.length > 0
                onClicked: root.openSettings()
            }
        }

        // Conversas recentes
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 8
            RowLayout {
                Layout.fillWidth: true
                Label2 { text: "Conversas recentes"; font.pixelSize: Theme.fontLg; font.weight: Font.DemiBold; Layout.fillWidth: true }
                AppButton { text: "Nova conversa"; iconName: "plus"; kind: "ghost"
                            onClicked: { Chat.newConversation(); root.openAssistant() } }
            }
            Label2 {
                visible: Chat.conversationModel.count === 0
                text: "Nenhuma conversa ainda."
                muted: true
                Layout.topMargin: 8
            }
            Repeater {
                model: Chat.conversationModel
                delegate: AbstractButton {
                    id: row
                    visible: index < 6
                    Layout.fillWidth: true
                    implicitHeight: visible ? 44 : 0
                    hoverEnabled: true
                    onClicked: { Chat.open(model.id); root.openAssistant() }
                    background: Rectangle { radius: Theme.radius; color: row.hovered ? Theme.hover : "transparent" }
                    contentItem: RowLayout {
                        spacing: 12
                        Icon { name: "assistant"; size: 16; color: Theme.textMuted; Layout.leftMargin: 10 }
                        Label2 { text: model.title; Layout.fillWidth: true }
                        Label2 {
                            text: model.message_count + " mensage" + (model.message_count === 1 ? "m" : "ns")
                            muted: true; font.pixelSize: Theme.fontSm; Layout.rightMargin: 10
                        }
                    }
                }
            }
        }

        Label2 {
            Layout.fillWidth: true
            text: "Compromissos, tarefas prioritárias, entregas e conteúdos aguardando aprovação aparecerão aqui à medida que esses módulos forem concluídos."
            muted: true
            wrapMode: Text.WordWrap
            font.pixelSize: Theme.fontSm
        }
    }
}
