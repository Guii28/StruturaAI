import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import QtQuick.Dialogs

Item {
    id: root
    property int page: 0
    onPageChanged: flick.contentY = 0
    readonly property var pages: [
        { title: "Geral", icon: "sliders" },
        { title: "Aparência", icon: "palette" },
        { title: "Modelos Ollama", icon: "cpu" },
        { title: "Inteligência artificial", icon: "sparkle" },
        { title: "Memória", icon: "memory" },
        { title: "Permissões", icon: "shield" },
        { title: "Histórico de ações", icon: "history" },
        { title: "Backup", icon: "database" },
        { title: "Sobre", icon: "info" },
        { title: "Voz", icon: "mic" },
        { title: "Assistente de desktop", icon: "assistant" },
        { title: "Calendário e tarefas", icon: "calendar" },
        { title: "Documentos", icon: "documents" }
    ]

    RowLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: 228
            color: Theme.sidebar
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 12
                anchors.topMargin: 20
                spacing: 2
                Label2 { text: "Configurações"; font.pixelSize: Theme.fontLg; font.weight: Font.DemiBold
                         Layout.leftMargin: 10; Layout.bottomMargin: 12 }
                Repeater {
                    model: root.pages
                    NavItem {
                        Layout.fillWidth: true
                        text: modelData.title
                        iconName: modelData.icon
                        selected: root.page === index
                        onClicked: root.page = index
                    }
                }
                Item { Layout.fillHeight: true }
            }
        }
        Divider { vertical: true; Layout.fillHeight: true }

        Flickable {
            id: flick
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentHeight: pageLoader.implicitHeight + 96
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            Loader {
                id: pageLoader
                width: Math.min(flick.width - 96, 720)
                x: 48
                y: 40
                onLoaded: flick.contentY = 0
                sourceComponent: [general, appearance, ollama, aiPage, memoryPage, permissionsPage, activityPage, backup, about, voicePage, assistantPage, calendarPage, documentsPage][root.page]
            }
        }
    }

    Component { id: voicePage; SettingsVoicePage {} }

    // ------------------------------------------------------------------ Geral
    Component {
        id: general
        ColumnLayout {
            spacing: 22
            PageTitle { title: "Geral"; subtitle: "Informações básicas e onde seus dados ficam guardados." }
            SettingRow {
                title: "Como devo chamar você?"
                description: "Usado na saudação da Visão geral."
                AppTextField {
                    width: 260
                    text: App.settings["general.user_name"] || ""
                    placeholderText: "Seu nome"
                    onEditingFinished: if (text !== (App.settings["general.user_name"] || ""))
                                           App.setSetting("general.user_name", text)
                }
            }
            Divider { Layout.fillWidth: true }
            SettingRow {
                title: "Instruções do assistente"
                description: "Orientação enviada ao modelo no início de cada conversa."
            }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 120
                radius: Theme.radius
                color: Theme.surface
                border.color: prompt.activeFocus ? Theme.accent : Theme.border
                ScrollView {
                    anchors.fill: parent
                    anchors.margins: 4
                    TextArea {
                        id: prompt
                        text: App.settings["chat.system_prompt"] || ""
                        wrapMode: TextArea.Wrap
                        font.family: Theme.font
                        font.pixelSize: Theme.fontMd
                        color: Theme.text
                        background: null
                        onActiveFocusChanged: if (!activeFocus && text !== App.settings["chat.system_prompt"])
                                                  App.setSetting("chat.system_prompt", text)
                    }
                }
            }
            Divider { Layout.fillWidth: true }
            SettingRow {
                title: "Pasta de dados"
                description: (App.info.data_dir || "") + "\nMemórias, conversas, backups e logs ficam aqui, separados do programa. Atualizações nunca apagam esta pasta."
                RowLayout {
                    spacing: 8
                    AppButton { text: "Abrir pasta"; iconName: "folder"; onClicked: App.openDataFolder() }
                    AppButton { text: "Logs"; kind: "ghost"; onClicked: App.openLogsFolder() }
                }
            }
        }
    }

    // ------------------------------------------------------------------ Aparência
    Component {
        id: appearance
        ColumnLayout {
            spacing: 22
            PageTitle { title: "Aparência"; subtitle: "Tema e organização da janela." }
            SettingRow {
                title: "Tema"
                description: "Automático segue o tema do Windows."
                Row {
                    spacing: 8
                    Repeater {
                        model: [{ v: "system", t: "Automático" }, { v: "light", t: "Claro" }, { v: "dark", t: "Escuro" }]
                        AppButton {
                            text: modelData.t
                            kind: App.settings["ui.theme"] === modelData.v ? "primary" : "secondary"
                            onClicked: App.setSetting("ui.theme", modelData.v)
                        }
                    }
                }
            }
            Divider { Layout.fillWidth: true }
            SettingRow {
                title: "Menu lateral recolhido"
                description: "Mostra apenas os ícones para ganhar espaço."
                AppSwitch {
                    checked: App.settings["ui.sidebar_collapsed"] === true
                    onToggled: App.setSetting("ui.sidebar_collapsed", checked)
                }
            }
        }
    }

    // ------------------------------------------------------------------ Ollama
    Component {
        id: ollama
        ColumnLayout {
            spacing: 22
            PageTitle {
                title: "Modelos Ollama"
                subtitle: "O StruturaAI usa os modelos instalados no seu Ollama. Para instalar um modelo novo, use o Ollama; ele aparece aqui automaticamente. Nada é baixado sem a sua autorização."
            }

            SettingRow {
                title: "Endereço do servidor"
                description: Ollama.state === "connected" ? "Conectado · Ollama " + Ollama.version
                             : Ollama.state === "checking" ? "Verificando…" : (Ollama.error || "Desconectado")
                RowLayout {
                    spacing: 8
                    AppTextField {
                        id: url
                        Layout.preferredWidth: 230
                        text: App.settings["ollama.base_url"] || ""
                    }
                    AppButton { text: "Testar"; onClicked: { testMsg.text = "Testando…"; Ollama.test(url.text) } }
                    AppButton {
                        text: "Salvar"
                        kind: "primary"
                        enabled: url.text !== App.settings["ollama.base_url"]
                        onClicked: App.setSetting("ollama.base_url", url.text)
                    }
                }
            }
            Label2 { id: testMsg; visible: text !== ""; secondary: true; font.pixelSize: Theme.fontSm
                     Layout.fillWidth: true; wrapMode: Text.WordWrap }
            Connections { target: Ollama; function onTestResult(ok, msg) { testMsg.text = (ok ? "✓ " : "✕ ") + msg } }

            Divider { Layout.fillWidth: true }

            RowLayout {
                Layout.fillWidth: true
                Label2 { text: "Modelos instalados (" + Ollama.models.length + ")"; font.weight: Font.DemiBold
                         font.pixelSize: Theme.fontLg; Layout.fillWidth: true }
                AppButton { text: Ollama.refreshing ? "Atualizando…" : "Atualizar lista"; iconName: "refresh"
                            kind: "ghost"; enabled: !Ollama.refreshing; onClicked: Ollama.refresh() }
            }
            Label2 {
                visible: Ollama.models.length === 0
                text: Ollama.state === "connected" ? "Nenhum modelo instalado. Exemplo no terminal: ollama pull llama3.2:3b"
                                                   : "Conecte o Ollama para ver os modelos."
                muted: true
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }
            Repeater {
                model: Ollama.models
                delegate: Rectangle {
                    id: modelRow
                    readonly property bool isDefault: App.settings["ollama.default_model"] === modelData.name
                    readonly property var loaded: {
                        for (let r of Ollama.running) if (r.name === modelData.name) return r
                        return null
                    }
                    Layout.fillWidth: true
                    implicitHeight: 60
                    radius: Theme.radius
                    color: rowHover.hovered ? Theme.hover : "transparent"
                    border.color: isDefault ? Theme.accent : Theme.border
                    HoverHandler { id: rowHover }
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 16
                        anchors.rightMargin: 10
                        spacing: 12
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.preferredWidth: 10
                            spacing: 2
                            RowLayout {
                                spacing: 8
                                Label2 { text: modelData.name; font.weight: Font.Medium }
                                Rectangle {
                                    visible: modelRow.isDefault
                                    implicitWidth: dl.implicitWidth + 14; implicitHeight: 20; radius: 10
                                    color: Theme.accentSoft
                                    Label2 { id: dl; anchors.centerIn: parent; text: "Padrão"; font.pixelSize: Theme.fontXs; font.weight: Font.Medium }
                                }
                                Rectangle {
                                    visible: modelRow.loaded !== null
                                    implicitWidth: ld.implicitWidth + 14; implicitHeight: 20; radius: 10
                                    color: Theme.selected
                                    Label2 { id: ld; anchors.centerIn: parent; text: "Carregado"; font.pixelSize: Theme.fontXs }
                                }
                            }
                            Label2 {
                                readonly property var capNames: ({ "completion": "conversa", "embedding": "embeddings",
                                    "vision": "visão", "tools": "ferramentas", "thinking": "raciocínio", "audio": "áudio" })
                                text: [modelData.family, modelData.parameter_size, modelData.quantization,
                                       (modelData.size / 1e9).toFixed(1) + " GB",
                                       modelData.context_length ? "contexto " + Math.round(modelData.context_length / 1024) + "k" : "",
                                       (modelData.capabilities || []).map(c => capNames[c] || c).join(", ")
                                      ].filter(x => x).join(" · ")
                                muted: true
                                font.pixelSize: Theme.fontSm
                            }
                        }
                        AppButton {
                            visible: modelRow.loaded !== null
                            text: "Liberar memória"
                            kind: "ghost"
                            onClicked: Ollama.unload(modelData.name)
                        }
                        AppButton {
                            visible: !modelRow.isDefault && Ollama.modelNames.indexOf(modelData.name) >= 0
                            text: "Usar como padrão"
                            onClicked: App.setSetting("ollama.default_model", modelData.name)
                        }
                    }
                }
            }

            Divider { Layout.fillWidth: true }
            Label2 { text: "Parâmetros de geração"; font.weight: Font.DemiBold; font.pixelSize: Theme.fontLg }

            SettingRow {
                title: "Temperatura: " + Number(App.settings["ollama.temperature"] || 0).toFixed(2)
                description: "Mais baixa = respostas mais previsíveis. Mais alta = mais criativas."
                AppSlider {
                    width: 240
                    from: 0; to: 2; stepSize: 0.05
                    value: App.settings["ollama.temperature"] || 0
                    onMoved: App.setSetting("ollama.temperature", Math.round(value * 100) / 100)
                }
            }
            SettingRow {
                title: "Contexto máximo (tokens)"
                description: "Quanto da conversa o modelo enxerga. Valores altos usam mais memória de vídeo; as mensagens mais antigas são cortadas quando o limite é atingido."
                AppComboBox {
                    width: 160
                    readonly property var values: [2048, 4096, 8192, 16384, 32768, 65536, 131072]
                    model: values.map(v => v.toLocaleString(Qt.locale("pt_BR"), "f", 0))
                    currentIndex: values.indexOf(App.settings["ollama.num_ctx"])
                    onActivated: (i) => App.setSetting("ollama.num_ctx", values[i])
                }
            }
            SettingRow {
                title: "Top-p: " + Number(App.settings["ollama.top_p"] || 0).toFixed(2)
                description: "Limita as escolhas de palavras às mais prováveis."
                AppSlider {
                    width: 240
                    from: 0.05; to: 1; stepSize: 0.05
                    value: App.settings["ollama.top_p"] || 0
                    onMoved: App.setSetting("ollama.top_p", Math.round(value * 100) / 100)
                }
            }
            SettingRow {
                title: "Manter modelo carregado"
                description: "Tempo que o modelo fica na memória após a última resposta. Zero libera a GPU imediatamente."
                AppComboBox {
                    width: 160
                    readonly property var values: [0, 1, 5, 15, 30, 60]
                    model: values.map(v => v === 0 ? "Liberar logo" : v + " min")
                    currentIndex: values.indexOf(App.settings["ollama.keep_alive_minutes"])
                    onActivated: (i) => App.setSetting("ollama.keep_alive_minutes", values[i])
                }
            }
        }
    }

    Component { id: aiPage; SettingsAiPage {} }
    Component { id: memoryPage; SettingsMemoryPage {} }
    Component { id: permissionsPage; SettingsPermissionsPage {} }
    Component { id: activityPage; SettingsActivityPage {} }
    Component { id: assistantPage; SettingsAssistantPage {} }
    Component { id: calendarPage; SettingsCalendarPage {} }
    Component { id: documentsPage; SettingsDocumentsPage {} }

    // ------------------------------------------------------------------ Backup
    Component {
        id: backup
        ColumnLayout {
            spacing: 22
            PageTitle { title: "Backup"; subtitle: "Cópias de segurança verificadas do banco de dados. Também é feito um backup antes de toda atualização do banco." }
            SettingRow {
                title: "Backup automático diário"
                description: "Guarda as cópias mais recentes e apaga as antigas."
                AppSwitch {
                    checked: App.settings["backup.auto_enabled"] === true
                    onToggled: App.setSetting("backup.auto_enabled", checked)
                }
            }
            SettingRow {
                title: "Quantidade de backups automáticos"
                AppComboBox {
                    width: 120
                    readonly property var values: [3, 7, 14, 30]
                    model: values.map(v => v + " cópias")
                    currentIndex: values.indexOf(App.settings["backup.auto_keep"])
                    onActivated: (i) => App.setSetting("backup.auto_keep", values[i])
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Label2 { text: "Backups"; font.weight: Font.DemiBold; font.pixelSize: Theme.fontLg; Layout.fillWidth: true }
                AppButton { text: Backups.busy ? "Criando…" : "Fazer backup agora"; kind: "primary"
                            enabled: !Backups.busy; onClicked: Backups.create() }
            }
            Label2 { visible: Backups.items.length === 0; text: "Nenhum backup ainda."; muted: true }
            Repeater {
                model: Backups.items
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12
                    Icon { name: "database"; size: 16; color: Theme.textMuted }
                    Label2 {
                        Layout.fillWidth: true
                        text: new Date(modelData.created_at).toLocaleString(Qt.locale("pt_BR"), "dd/MM/yyyy HH:mm")
                              + "  ·  " + ({ "manual": "Manual", "auto": "Automático", "pre-migracao": "Antes de migração", "pre-atualizacao": "Antes de atualização",
                                             "pre-restauracao": "Antes de restauração" }[modelData.reason] || modelData.reason)
                    }
                    Label2 { text: (modelData.size / 1024).toFixed(0) + " KB"; muted: true; font.pixelSize: Theme.fontSm }
                }
            }
            Label2 {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                muted: true
                font.pixelSize: Theme.fontSm
                text: "A restauração pela interface, a exportação e a importação completas chegam na Fase 10, junto com o instalador."
            }
        }
    }

    // ------------------------------------------------------------------ Sobre
    Component {
        id: about
        ColumnLayout {
            spacing: 18
            Image {
                source: Theme.logoHorizontal
                sourceSize.height: 120
                Layout.preferredHeight: 52
                Layout.preferredWidth: 190
                fillMode: Image.PreserveAspectFit
                mipmap: true
            }
            Label2 { text: "Versão " + App.version; secondary: true }
            Label2 {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                secondary: true
                text: "Assistente pessoal local. Seus dados ficam no seu computador; nada é enviado para serviços externos sem autorização."
            }
            Label2 { text: "Banco de dados: versão " + (App.info.schema_version || "-"); muted: true; font.pixelSize: Theme.fontSm }
            Label2 { text: "Fonte Inter (SIL Open Font License)."; muted: true; font.pixelSize: Theme.fontSm }
            Divider { Layout.fillWidth: true }
            UpdatesBlock { Layout.fillWidth: true }
        }
    }

    // Bloco "Atualizações" da página Sobre. O objeto Updates só existe quando o controlador é registrado.
    component UpdatesBlock: ColumnLayout {
        id: up
        readonly property bool has: typeof Updates !== "undefined"
        readonly property string st: has ? Updates.state : "idle"
        readonly property bool busy: st === "checking" || st === "downloading" || st === "installing"
        property string pickedInstaller: ""
        spacing: 14

        FileDialog {
            id: exePicker
            title: "Escolha o instalador da atualização"
            nameFilters: ["Instalador (*.exe)"]
            onAccepted: { up.pickedInstaller = selectedFile.toString(); manifestPicker.open() }
        }
        FileDialog {
            id: manifestPicker
            title: "Escolha o manifest.json que acompanha o instalador"
            nameFilters: ["Manifesto (*.json)"]
            onAccepted: if (up.has) Updates.installFromFile(up.pickedInstaller, selectedFile.toString())
        }

        PageTitle { title: "Atualizações"; subtitle: "Novas versões só são instaladas se tiverem assinatura válida. Um backup do banco é feito antes, e seus dados não são alterados." }
        Label2 {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: "Versão instalada: " + (up.has && Updates.currentVersion ? Updates.currentVersion : App.version)
        }
        Label2 {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            secondary: true
            text: !up.has ? "Atualizações indisponíveis nesta execução." : (Updates.message || "")
        }
        Label2 {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            visible: up.has && Updates.error !== ""
            color: Theme.attention
            text: up.has ? Updates.error : ""
        }
        Label2 {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            muted: true
            font.pixelSize: Theme.fontSm
            visible: up.has && Updates.notes !== "" && (up.st === "available" || up.st === "ready")
            text: up.has ? Updates.notes : ""
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 6
            radius: 3
            color: Theme.border
            visible: up.st === "downloading" || up.st === "ready"
            Rectangle {
                height: parent.height
                radius: 3
                color: Theme.accent
                width: parent.width * (up.st === "ready" ? 1 : (up.has ? Updates.progress : 0))
            }
        }
        RowLayout {
            spacing: 10
            AppButton { text: "Verificar"; enabled: up.has && !up.busy && up.st !== "disabled"; onClicked: Updates.check() }
            AppButton {
                text: "Baixar"
                visible: up.st === "available" || (up.st === "error" && up.has && Updates.version !== "")
                enabled: !up.busy
                onClicked: Updates.download()
            }
            AppButton {
                text: "Instalar e reiniciar"
                kind: "primary"
                visible: up.st === "ready" || up.st === "installing"
                enabled: up.st === "ready"
                onClicked: Updates.install()
            }
        }
        SettingRow {
            title: "Endereço das atualizações"
            description: "Endereço https do manifesto assinado. Vazio desativa a verificação."
            AppTextField {
                width: 300
                text: App.settings["update.manifest_url"] || ""
                placeholderText: "https://…/manifest.json"
                onEditingFinished: if (text !== (App.settings["update.manifest_url"] || ""))
                                       App.setSetting("update.manifest_url", text)
            }
        }
        SettingRow {
            title: "Verificar ao abrir"
            description: "Procura uma versão nova quando o aplicativo inicia. Nada é baixado sem a sua autorização."
            AppSwitch {
                checked: App.settings["update.check_on_start"] !== false
                onToggled: App.setSetting("update.check_on_start", checked)
            }
        }
        SettingRow {
            title: "Atualizar a partir de um arquivo"
            description: "Para quem está sem internet: escolha o instalador e o manifest.json assinado que o acompanha."
            AppButton { text: "Escolher arquivos…"; enabled: up.has && !up.busy; onClicked: exePicker.open() }
        }
    }
}
