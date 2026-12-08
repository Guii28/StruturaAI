import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Configurações dos documentos (uso nas respostas, limites, OCR) e da pesquisa na internet.
ColumnLayout {
    id: page
    spacing: 22
    readonly property var stats: Documents.stats
    readonly property var providers: Documents.researchProviders

    PageTitle {
        title: "Documentos"
        subtitle: "Como o StruturaAI lê e usa os arquivos das pastas que você autorizou. As pastas são escolhidas na tela Documentos."
    }

    SettingRow {
        title: "Usar os documentos nas respostas"
        description: "Quando o pedido for sobre arquivos, o assistente consulta os documentos e mostra quais trechos usou. Também respeita a permissão de pesquisar documentos."
        AppSwitch {
            checked: App.settings["documents.use_in_chat"] === true
            onToggled: App.setSetting("documents.use_in_chat", checked)
        }
    }
    SettingRow {
        title: "Trechos por resposta"
        description: "Quantos trechos de arquivos, no máximo, entram no contexto de cada resposta. Atual: "
                     + (App.settings["documents.context_chunks"] || 5)
        AppSlider {
            width: 210
            from: 1; to: 12; stepSize: 1
            value: App.settings["documents.context_chunks"] || 5
            onMoved: App.setSetting("documents.context_chunks", Math.round(value))
        }
    }
    SettingRow {
        title: "Tamanho máximo por arquivo"
        description: "Arquivos maiores aparecem na lista como “Grande demais” e o conteúdo não é lido."
        AppComboBox {
            width: 160
            readonly property var values: [10, 25, 50, 100, 200, 500]
            model: values.map(v => v + " MB")
            currentIndex: values.indexOf(App.settings["documents.max_file_mb"])
            placeholder: (App.settings["documents.max_file_mb"] || 50) + " MB"
            onActivated: (i) => App.setSetting("documents.max_file_mb", values[i])
        }
    }
    SettingRow {
        title: "Procurar mudanças"
        description: "De quanto em quanto tempo as pastas são conferidas enquanto o app está aberto. Também há uma conferência ao abrir o app."
        AppComboBox {
            width: 160
            readonly property var values: [0, 5, 15, 30, 60, 180, 720, 1440]
            model: ["Só manual", "5 min", "15 min", "30 min", "1 hora", "3 horas", "12 horas", "24 horas"]
            currentIndex: values.indexOf(App.settings["documents.rescan_minutes"])
            placeholder: (App.settings["documents.rescan_minutes"] || 0) + " min"
            onActivated: (i) => App.setSetting("documents.rescan_minutes", values[i])
        }
    }
    SettingRow {
        title: "Leitura de imagens (OCR)"
        description: page.stats.ocr ? "Motor em uso: " + page.stats.ocr + ". Roda no seu computador."
                     : "O OCR do Windows não está disponível neste computador; imagens e PDFs digitalizados são achados só pelo nome"
    }

    Divider { Layout.fillWidth: true }
    Label2 { text: "Pesquisa na internet"; font.weight: Font.DemiBold; font.pixelSize: Theme.fontLg }

    SettingRow {
        title: "Permitir pesquisa na internet"
        description: page.providers.length === 0
                     ? "Nenhum provedor de pesquisa disponível. Nada é enviado para a internet."
                     : "O assistente pode pesquisar na internet, respeitando a central de permissões. Só o texto da consulta é enviado."
        AppSwitch {
            objectName: "researchSwitch"
            enabled: page.providers.length > 0
            opacity: enabled ? 1 : 0.45
            checked: enabled && App.settings["research.enabled"] === true
            onToggled: App.setSetting("research.enabled", checked)
        }
    }
    SettingRow {
        visible: page.providers.length > 0
        title: "Provedor de pesquisa"
        description: "Recebe o texto de cada consulta. O DuckDuckGo é gratuito e não pede chave nem conta."
        AppComboBox {
            width: 220
            model: page.providers
            textRole: "label"
            placeholder: "Escolher…"
            currentIndex: page.providers.findIndex(p => p.code === App.settings["research.provider"])
            onActivated: (i) => App.setSetting("research.provider", page.providers[i].code)
        }
    }
}
