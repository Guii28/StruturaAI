import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Gerenciador de Inteligência: modelo, reserva, parâmetros e instruções de cada função.
ColumnLayout {
    id: page
    spacing: 22
    property var testMessages: ({})

    Connections {
        target: Ai
        function onTestFinished(fn, ok, detail) {
            const m = Object.assign({}, page.testMessages)
            m[fn] = (ok ? "✓ " : "✕ ") + detail
            page.testMessages = m
        }
    }

    PageTitle {
        title: "Inteligência artificial"
        subtitle: "Gerenciador de Inteligência: escolha o modelo e o comportamento de cada função. O mesmo modelo pode atender várias funções, e trocar de modelo não apaga nada: memórias e conversas não pertencem a nenhum modelo."
    }

    SettingRow {
        title: "Escolha automática da função"
        description: "O StruturaAI identifica a intenção de cada mensagem e chama a função certa (usa o modelo da função Organização). Você também pode escolher a função na conversa."
        AppSwitch {
            checked: App.settings["ai.auto_routing"] === true
            onToggled: App.setSetting("ai.auto_routing", checked)
        }
    }
    SettingRow {
        title: "Modelo de reserva"
        description: "Usado quando o modelo de uma função não está instalado ou falha ao carregar (por exemplo, falta de memória de vídeo)."
        AppComboBox {
            width: 220
            readonly property var names: [""].concat(Ollama.modelNames)
            model: ["Nenhum"].concat(Ollama.modelNames)
            currentIndex: Math.max(0, names.indexOf(App.settings["ai.fallback_model"] || ""))
            onActivated: (i) => App.setSetting("ai.fallback_model", names[i])
        }
    }
    SettingRow {
        title: "Ferramentas internas"
        description: "Permite que a IA consulte e altere dados do StruturaAI, sempre respeitando a central de permissões. Funciona com modelos que suportam ferramentas."
        AppSwitch {
            checked: App.settings["ai.tools_enabled"] === true
            onToggled: App.setSetting("ai.tools_enabled", checked)
        }
    }

    Divider { Layout.fillWidth: true }
    Label2 { text: "Funções"; font.weight: Font.DemiBold; font.pixelSize: Theme.fontLg }

    Repeater {
        model: Ai.functions
        delegate: Rectangle {
            id: card
            required property var modelData
            readonly property var prof: modelData.profile
            readonly property var defs: modelData.defaults
            readonly property var st: modelData.status
            readonly property bool testing: Ai.testing.indexOf(modelData.function) >= 0
            property bool expanded: false
            Layout.fillWidth: true
            implicitHeight: body.implicitHeight + 28
            radius: Theme.radius
            color: "transparent"
            border.color: Theme.border

            ColumnLayout {
                id: body
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: 14
                anchors.leftMargin: 16
                spacing: 12

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12
                    Icon {
                        name: card.st.state === "ok" ? "check" : "alert"
                        size: 16
                        color: card.st.state === "ok" ? Theme.textSecondary : Theme.accent
                        Layout.alignment: Qt.AlignVCenter
                        HoverHandler { id: stHover }
                        ToolTip.visible: stHover.hovered
                        ToolTip.text: card.st.message
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 10
                        spacing: 2
                        Label2 { text: card.modelData.label; font.weight: Font.Medium }
                        Label2 {
                            Layout.fillWidth: true
                            text: card.modelData.description + (card.st.state === "ok" ? "" : " · " + card.st.message)
                            secondary: card.st.state === "ok"
                            color: card.st.state === "ok" ? Theme.textSecondary : Theme.accent
                            font.pixelSize: Theme.fontSm
                            elide: Text.ElideRight
                        }
                    }
                    AppComboBox {
                        Layout.preferredWidth: 210
                        readonly property var names: [""].concat(Ollama.modelNames.filter(n => n !== ""))
                        model: ["Padrão" + (card.defs.model ? " (" + card.defs.model + ")" : "")].concat(Ollama.modelNames)
                        currentIndex: Math.max(0, names.indexOf(card.prof.model || ""))
                        onActivated: (i) => Ai.updateProfile(card.modelData.function, { model: names[i] })
                    }
                    AppButton {
                        text: card.testing ? "Testando…" : "Testar"
                        enabled: !card.testing && Ollama.state === "connected"
                        onClicked: Ai.test(card.modelData.function)
                    }
                    IconButton {
                        iconName: "chevron-down"
                        rotation: card.expanded ? 180 : 0
                        tip: card.expanded ? "Recolher" : "Parâmetros e instruções"
                        onClicked: card.expanded = !card.expanded
                    }
                }

                Label2 {
                    readonly property string msg: page.testMessages[card.modelData.function]
                                                  || (card.prof.last_test_at ? (card.prof.last_test_ok ? "✓ " : "✕ ")
                                                      + card.prof.last_test_detail : "")
                    visible: msg !== ""
                    text: msg
                    secondary: true
                    font.pixelSize: Theme.fontSm
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                }

                ColumnLayout {
                    visible: card.expanded
                    Layout.fillWidth: true
                    spacing: 16
                    Divider { Layout.fillWidth: true }
                    SettingRow {
                        title: "Reserva desta função"
                        description: "Se o modelo acima falhar, tenta este antes da reserva geral."
                        AppComboBox {
                            width: 210
                            readonly property var names: [""].concat(Ollama.modelNames)
                            model: ["Usar a reserva geral"].concat(Ollama.modelNames)
                            currentIndex: Math.max(0, names.indexOf(card.prof.fallback_model || ""))
                            onActivated: (i) => Ai.updateProfile(card.modelData.function, { fallback_model: names[i] })
                        }
                    }
                    SettingRow {
                        readonly property real value: card.prof.temperature !== null && card.prof.temperature !== undefined
                                                      ? card.prof.temperature : card.defs.temperature
                        title: "Temperatura: " + Number(value).toFixed(2)
                               + (card.prof.temperature === null || card.prof.temperature === undefined ? " (padrão)" : "")
                        description: "Mais baixa = mais previsível. Mais alta = mais criativa."
                        AppSlider {
                            width: 210
                            from: 0; to: 2; stepSize: 0.05
                            value: parent.parent.value
                            onMoved: Ai.updateProfile(card.modelData.function, { temperature: Math.round(value * 100) / 100 })
                        }
                    }
                    SettingRow {
                        title: "Contexto máximo"
                        description: "Quanto da conversa esta função enxerga."
                        AppComboBox {
                            width: 210
                            readonly property var values: [0, 2048, 4096, 8192, 16384, 32768, 65536]
                            model: values.map(v => v === 0 ? "Padrão (" + card.defs.num_ctx + ")"
                                                           : v.toLocaleString(Qt.locale("pt_BR"), "f", 0))
                            currentIndex: Math.max(0, values.indexOf(card.prof.num_ctx || 0))
                            onActivated: (i) => Ai.updateProfile(card.modelData.function, { num_ctx: values[i] || null })
                        }
                    }
                    Label2 { text: "Instruções específicas"; font.weight: Font.Medium }
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 96
                        radius: Theme.radius
                        color: Theme.surface
                        border.color: instr.activeFocus ? Theme.accent : Theme.border
                        ScrollView {
                            anchors.fill: parent
                            anchors.margins: 4
                            TextArea {
                                id: instr
                                text: card.prof.instructions !== null && card.prof.instructions !== undefined
                                      ? card.prof.instructions : card.defs.instructions
                                placeholderText: "Sem instruções extras"
                                wrapMode: TextArea.Wrap
                                font.family: Theme.font
                                font.pixelSize: Theme.fontSm
                                color: Theme.text
                                placeholderTextColor: Theme.textMuted
                                background: null
                                onActiveFocusChanged: if (!activeFocus && text !== (card.prof.instructions ?? card.defs.instructions))
                                                          Ai.updateProfile(card.modelData.function, { instructions: text })
                            }
                        }
                    }
                    RowLayout {
                        Item { Layout.fillWidth: true }
                        AppButton { text: "Restaurar padrão"; kind: "ghost"; iconName: "undo"
                                    onClicked: Ai.resetProfile(card.modelData.function) }
                    }
                }
            }
        }
    }
}
