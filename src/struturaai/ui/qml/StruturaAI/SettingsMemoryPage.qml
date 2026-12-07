import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Configurações da memória: aprendizado automático, uso nas respostas e busca por significado.
ColumnLayout {
    spacing: 22
    readonly property var idx: Memory.stats.index || ({})
    readonly property var counts: Memory.stats.counts || ({})

    PageTitle {
        title: "Memória"
        subtitle: "O que o StruturaAI aprende com as conversas e como ele usa isso para responder. Tudo fica no seu computador; você pode ver, corrigir e excluir qualquer item na tela Memória."
    }

    SettingRow {
        title: "Aprender com as conversas"
        description: "Depois de cada resposta, a IA lê a sua mensagem e registra pessoas, empresas, projetos, preferências e decisões. Também respeita a permissão “Salvar memórias”: em Confirmar, tudo vira sugestão para você revisar."
        AppSwitch {
            checked: App.settings["memory.auto_extract"] === true
            onToggled: App.setSetting("memory.auto_extract", checked)
        }
    }
    SettingRow {
        title: "Usar a memória nas respostas"
        description: "Antes de responder, o assistente consulta a memória e mostra quais itens usou."
        AppSwitch {
            checked: App.settings["memory.use_in_chat"] === true
            onToggled: App.setSetting("memory.use_in_chat", checked)
        }
    }
    SettingRow {
        title: "Certeza mínima para salvar"
        description: "Informações que a IA considerou menos certas que isso não são salvas. Valor atual: "
                     + Math.round((App.settings["memory.min_confidence"] || 0) * 100) + "%"
        AppSlider {
            width: 210
            from: 0.3; to: 0.95; stepSize: 0.05
            value: App.settings["memory.min_confidence"] || 0.6
            onMoved: App.setSetting("memory.min_confidence", Math.round(value * 100) / 100)
        }
    }
    SettingRow {
        title: "Itens da memória por resposta"
        description: "Quantas informações, no máximo, entram no contexto de cada resposta. Atual: "
                     + (App.settings["memory.context_items"] || 6)
        AppSlider {
            width: 210
            from: 2; to: 12; stepSize: 1
            value: App.settings["memory.context_items"] || 6
            onMoved: App.setSetting("memory.context_items", Math.round(value))
        }
    }

    Divider { Layout.fillWidth: true }
    Label2 { text: "Busca por significado"; font.weight: Font.DemiBold; font.pixelSize: Theme.fontLg }

    SettingRow {
        title: "Modelo de embeddings"
        description: idx.model ? "Encontra informações pelo sentido, mesmo com outras palavras. Trocar o modelo gera os vetores de novo em segundo plano, sem apagar nada."
                               : "Nenhum modelo de embeddings instalado no Ollama. A busca continua funcionando por palavras e nomes. Para ativar, instale um (por exemplo, nomic-embed-text) pelo Ollama."
        AppComboBox {
            width: 240
            readonly property var names: [""].concat(idx.available || [])
            model: ["Automático"].concat(idx.available || [])
            currentIndex: Math.max(0, names.indexOf(App.settings["memory.embedding_model"] || ""))
            onActivated: (i) => App.setSetting("memory.embedding_model", names[i])
        }
    }
    SettingRow {
        title: "Sensibilidade da busca por significado"
        description: "Quanto maior, mais parecido o texto precisa ser para aparecer. Atual: "
                     + Math.round((App.settings["memory.semantic_threshold"] || 0) * 100) + "%"
        AppSlider {
            width: 210
            from: 0.3; to: 0.8; stepSize: 0.02
            value: App.settings["memory.semantic_threshold"] || 0.5
            onMoved: App.setSetting("memory.semantic_threshold", Math.round(value * 100) / 100)
        }
    }
    SettingRow {
        title: "Índice"
        description: idx.model ? (idx.indexed + " de " + idx.total + " itens com vetor (" + idx.engine + ")")
                               : "Sem modelo de embeddings"
        AppButton { text: "Reconstruir"; iconName: "refresh"; onClicked: Memory.reindex() }
    }
}
