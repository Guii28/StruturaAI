import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Configurações de voz: modelo local, microfone e envio da transcrição.
ColumnLayout {
    spacing: 22
    Component.onCompleted: Voice.refresh()

    PageTitle {
        title: "Voz"
        subtitle: "Fale em vez de digitar. A transcrição em português acontece no seu computador e a gravação é apagada logo depois."
    }

    SettingRow {
        title: "Modelo de transcrição"
        description: "“small” é o recomendado para português. “base” é mais leve e erra mais; “medium” é mais preciso e mais lento."
        AppComboBox {
            width: 240
            readonly property var codes: ["base", "small", "medium"]
            model: ["base (≈145 MB)", "small (≈485 MB)", "medium (≈1,5 GB)"]
            currentIndex: Math.max(0, codes.indexOf(App.settings["voice.model"] || "small"))
            onActivated: (i) => App.setSetting("voice.model", codes[i])
        }
    }
    SettingRow {
        title: Voice.installed ? "Modelo instalado" : "Modelo não instalado"
        description: Voice.installed ? (Voice.info.model_dir || "")
                     : "Nada é baixado sozinho. Para instalar (de " + (Voice.info.source || "")
                       + "), execute na pasta do StruturaAI:\n" + (Voice.info.install_command || "")
        RowLayout {
            spacing: 8
            AppButton { visible: !Voice.installed; text: "Copiar comando"; iconName: "copy"
                        onClicked: Voice.copyInstallCommand() }
            AppButton { text: "Verificar"; iconName: "refresh"; kind: "ghost"; onClicked: Voice.refresh() }
        }
    }

    Divider { Layout.fillWidth: true }

    SettingRow {
        title: "Microfone"
        description: Voice.devices.length ? "Usado pelo botão de microfone." : "Nenhum microfone encontrado."
        AppComboBox {
            width: 240
            readonly property var names: [""].concat(Voice.devices)
            model: ["Padrão do Windows"].concat(Voice.devices)
            currentIndex: Math.max(0, names.indexOf(App.settings["voice.input_device"] || ""))
            onActivated: (i) => App.setSetting("voice.input_device", names[i])
        }
    }
    SettingRow {
        title: "Enviar direto, sem revisar"
        description: "Desligado, o texto transcrito aparece no campo para você corrigir antes de enviar. Ligado, ele é enviado assim que a transcrição termina; as permissões e confirmações de ações continuam valendo."
        AppSwitch {
            checked: App.settings["voice.auto_send"] === true
            onToggled: App.setSetting("voice.auto_send", checked)
        }
    }
    SettingRow {
        title: "Processamento"
        description: "Automático usa a placa de vídeo quando as bibliotecas CUDA 12 estão instaladas e passa para o processador quando não estão ou se ela falhar."
        AppComboBox {
            width: 240
            readonly property var codes: ["auto", "cpu", "cuda"]
            model: ["Automático", "Processador", "Placa de vídeo"]
            currentIndex: Math.max(0, codes.indexOf(App.settings["voice.device"] || "auto"))
            onActivated: (i) => App.setSetting("voice.device", codes[i])
        }
    }
    SettingRow {
        title: "Liberar memória após ficar parado"
        description: "O processo de voz é encerrado depois desse tempo, devolvendo a memória para o Ollama. Atual: "
                     + (App.settings["voice.idle_unload_s"] || 120) + " segundos"
        AppSlider {
            width: 210
            from: 30; to: 600; stepSize: 30
            value: App.settings["voice.idle_unload_s"] || 120
            onMoved: App.setSetting("voice.idle_unload_s", Math.round(value))
        }
    }
}
