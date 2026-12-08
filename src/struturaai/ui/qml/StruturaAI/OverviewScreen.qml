import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Flickable {
    id: root
    signal openAssistant()
    signal openSettings()
    signal openItem(var item)
    signal openSection(int index)
    signal openSearch()
    readonly property var ov: Home.overview
    readonly property var counts: ov.counts || ({})

    function br(iso) { return iso ? iso.substring(0, 10).split("-").reverse().join("/") : "" }
    function dayLabel(iso) {
        if (!iso) return ""
        const t = root.ov.today || ""
        if (iso === t) return "hoje"
        const d = new Date(iso + "T12:00:00"), n = new Date(t + "T12:00:00")
        const diff = Math.round((d - n) / 86400000)
        if (diff === 1) return "amanhã"
        if (diff > 1 && diff < 7) return d.toLocaleDateString(Qt.locale("pt_BR"), "dddd")
        return root.br(iso)
    }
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

        // Números do dia
        RowLayout {
            Layout.fillWidth: true
            spacing: 16
            StatusTile {
                Layout.fillWidth: true
                title: "Tarefas de hoje"
                value: String(root.counts.tasks_today || 0)
                detail: (root.counts.tasks_overdue || 0) > 0 ? root.counts.tasks_overdue + " atrasada(s)" : "Nada atrasado"
                active: (root.counts.tasks_overdue || 0) === 0
                onClicked: root.openSection(6)
            }
            StatusTile {
                Layout.fillWidth: true
                title: "Compromissos hoje"
                value: String(root.counts.events_today || 0)
                detail: (root.ov.events || []).length + " nos próximos 7 dias"
                active: true
                onClicked: root.openSection(8)
            }
            StatusTile {
                Layout.fillWidth: true
                title: "Aguardando aprovação"
                value: String(root.counts.content_approval || 0)
                detail: "Conteúdos"
                active: (root.counts.content_approval || 0) === 0
                onClicked: root.openSection(7)
            }
        }

        AppButton {
            objectName: "overviewSearch"
            Layout.fillWidth: true
            text: "Buscar em tudo (Ctrl+K)"
            iconName: "search"
            kind: "ghost"
            onClicked: root.openSearch()
        }

        GridLayout {
            Layout.fillWidth: true
            columns: root.width > 1100 ? 2 : 1
            columnSpacing: 28
            rowSpacing: 24

            // ---------------- hoje
            ColumnLayout {
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
                spacing: 6
                Label2 { text: "Hoje"; font.pixelSize: Theme.fontLg; font.weight: Font.DemiBold }
                Label2 {
                    visible: (root.ov.tasks_overdue || []).length + (root.ov.tasks_today || []).length
                             + (root.ov.events || []).length === 0
                    text: "Nenhuma tarefa nem compromisso para hoje. Peça ao assistente, por exemplo: “me lembre de ligar para o Deivis amanhã às 10h”."
                    muted: true; wrapMode: Text.WordWrap; Layout.fillWidth: true; font.pixelSize: Theme.fontSm
                }
                Repeater {
                    model: root.ov.tasks_overdue || []
                    NodeRow { required property var modelData; Layout.fillWidth: true; implicitHeight: 48
                              iconName: "tasks"; title: modelData.title; badge: "atrasada"
                              subtitle: ["venceu " + root.br(modelData.due_day), modelData.project_title || ""].filter(x => x).join(" · ")
                              onClicked: root.openItem({ target: "task", id: modelData.id }) }
                }
                Repeater {
                    model: root.ov.tasks_today || []
                    NodeRow { required property var modelData; Layout.fillWidth: true; implicitHeight: 48
                              iconName: "tasks"; title: modelData.title
                              badge: modelData.priority === "urgent" || modelData.priority === "high" ? modelData.priority_label : ""
                              subtitle: [modelData.due_time ? "às " + modelData.due_time : "hoje", modelData.project_title || ""].filter(x => x).join(" · ")
                              onClicked: root.openItem({ target: "task", id: modelData.id }) }
                }
                Repeater {
                    model: (root.ov.events || []).slice(0, 8)
                    NodeRow { required property var modelData; Layout.fillWidth: true; implicitHeight: 48
                              iconName: "calendar"; title: modelData.title
                              subtitle: root.dayLabel(modelData.start_day) + (modelData.start_time ? " às " + modelData.start_time : " · dia inteiro")
                              onClicked: root.openItem({ target: "event", id: modelData.id, day: modelData.start_day }) }
                }
            }

            // ---------------- acompanhamento
            ColumnLayout {
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
                spacing: 6
                Label2 { text: "Prazos e entregas"; font.pixelSize: Theme.fontLg; font.weight: Font.DemiBold }
                Label2 {
                    visible: (root.ov.projects || []).length + (root.ov.content_approval || []).length
                             + (root.ov.content_week || []).length === 0
                    text: "Projetos com prazo nas próximas duas semanas e conteúdos da semana aparecem aqui."
                    muted: true; wrapMode: Text.WordWrap; Layout.fillWidth: true; font.pixelSize: Theme.fontSm
                }
                Repeater {
                    model: root.ov.projects || []
                    NodeRow { required property var modelData; Layout.fillWidth: true; implicitHeight: 48
                              iconName: "projects"; title: modelData.title; badge: modelData.overdue ? "atrasado" : ""
                              subtitle: ["prazo " + root.dayLabel(modelData.due_date), modelData.stage_label, modelData.client_title || ""].filter(x => x).join(" · ")
                              onClicked: root.openItem({ target: "project", id: modelData.id }) }
                }
                Repeater {
                    model: root.ov.content_approval || []
                    NodeRow { required property var modelData; Layout.fillWidth: true; implicitHeight: 48
                              iconName: "content"; title: modelData.title; badge: "aprovar"
                              subtitle: modelData.stage_label || ""
                              onClicked: root.openItem({ target: "content", id: modelData.id }) }
                }
                Repeater {
                    model: (root.ov.content_week || []).filter(c => !(root.ov.content_approval || []).some(a => a.id === c.id))
                    NodeRow { required property var modelData; Layout.fillWidth: true; implicitHeight: 48
                              iconName: "content"; title: modelData.title
                              subtitle: ["esta semana", modelData.stage_label || ""].filter(x => x).join(" · ")
                              onClicked: root.openItem({ target: "content", id: modelData.id }) }
                }
                Label2 {
                    Layout.topMargin: 10
                    visible: (root.ov.learned || []).length > 0
                    text: "Aprendido recentemente"; font.pixelSize: Theme.fontLg; font.weight: Font.DemiBold
                }
                Repeater {
                    model: root.ov.learned || []
                    NodeRow { required property var modelData; Layout.fillWidth: true; implicitHeight: 44
                              iconName: "memory"; title: modelData.text
                              onClicked: root.openItem({ target: "memory", id: modelData.id }) }
                }
                Banner {
                    Layout.fillWidth: true
                    Layout.topMargin: 6
                    readonly property var sg: root.ov.suggestions || ({})
                    visible: (sg.merge || 0) + (sg.space || 0) > 0
                    text: [(sg.merge || 0) > 0 ? sg.merge + " possível(is) cadastro(s) duplicado(s) para revisar" : "",
                           (sg.space || 0) > 0 ? sg.space + " sugestão(ões) de espaço novo" : ""].filter(x => x).join(" · ")
                    action: (sg.space || 0) > 0 ? "Ver espaços" : "Ver memória"
                    onTriggered: root.openSection((sg.space || 0) > 0 ? 3 : 2)
                }
            }
        }
    }
}
