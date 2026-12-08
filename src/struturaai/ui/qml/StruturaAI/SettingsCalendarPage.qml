import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Configurações de tarefas, calendário, lembretes e conexão com o Google Agenda.
ColumnLayout {
    id: page
    spacing: 22
    readonly property var g: Cal.google
    Component.onCompleted: Cal.refreshGoogle()

    PageTitle {
        title: "Calendário e tarefas"
        subtitle: "A agenda funciona no seu computador, sem internet. O Google Agenda é opcional."
    }
    SettingRow {
        title: "Visão inicial do calendário"
        AppComboBox {
            width: 160
            readonly property var values: ["day", "week", "month", "agenda"]
            model: ["Dia", "Semana", "Mês", "Agenda"]
            currentIndex: values.indexOf(App.settings["calendar.default_view"] || "week")
            onActivated: (i) => App.setSetting("calendar.default_view", values[i])
        }
    }
    SettingRow {
        title: "Lembrete padrão dos compromissos"
        AppComboBox {
            width: 160
            readonly property var values: [-1, 0, 5, 15, 30, 60, 1440]
            model: ["Nenhum", "Na hora", "5 min antes", "15 min antes", "30 min antes", "1 hora antes", "1 dia antes"]
            currentIndex: values.indexOf(App.settings["calendar.default_reminder_minutes"])
            onActivated: (i) => App.setSetting("calendar.default_reminder_minutes", values[i])
        }
    }
    SettingRow {
        title: "Avisar tarefas com horário"
        description: "Uma tarefa com hora marcada ganha um lembrete automaticamente."
        AppSwitch {
            checked: App.settings["tasks.remind_timed"] === true
            onToggled: App.setSetting("tasks.remind_timed", checked)
        }
    }
    SettingRow {
        title: "Notificações do Windows"
        description: "Os lembretes aparecem enquanto o StruturaAI está aberto (a bandeja conta)."
        AppSwitch {
            checked: App.settings["calendar.notifications"] === true
            onToggled: App.setSetting("calendar.notifications", checked)
        }
    }

    Divider { Layout.fillWidth: true }
    Label2 { text: "Google Agenda"; font.weight: Font.DemiBold; font.pixelSize: Theme.fontLg }
    Label2 {
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        secondary: true
        font.pixelSize: Theme.fontSm
        text: "Para conectar, crie um ID de cliente seu: em console.cloud.google.com crie um projeto, ative a Google Calendar API, configure a tela de consentimento (adicione o seu e-mail como usuário de teste) e crie uma credencial do tipo \"ID do cliente OAuth\" para \"App para computador\". Copie o ID e a chave secreta para os campos abaixo. A chave e o token ficam no Gerenciador de Credenciais do Windows."
    }
    SettingRow {
        title: "ID do cliente"
        AppTextField {
            width: 320
            placeholderText: "…apps.googleusercontent.com"
            text: App.settings["calendar.google_client_id"] || ""
            onEditingFinished: if (text !== (App.settings["calendar.google_client_id"] || ""))
                                   App.setSetting("calendar.google_client_id", text.trim())
        }
    }
    SettingRow {
        title: "Chave secreta do cliente"
        description: page.g.has_secret ? "Guardada no Windows. Digite outra para substituir." : ""
        RowLayout {
            spacing: 8
            AppTextField { id: secret; Layout.preferredWidth: 230; echoMode: TextInput.Password
                           placeholderText: page.g.has_secret ? "••••••••" : "" }
            AppButton { text: "Guardar"; enabled: secret.text !== ""
                        onClicked: { Cal.saveSecret(secret.text); secret.text = "" } }
        }
    }
    SettingRow {
        title: page.g.connected ? "Conectado" : page.g.connecting ? "Esperando a autorização no navegador…"
                                                                 : "Não conectado"
        description: page.g.error || ""
        RowLayout {
            spacing: 8
            AppButton { visible: !page.g.connected; text: "Conectar"; kind: "primary"
                        enabled: page.g.has_client_id === true; onClicked: Cal.connectGoogle() }
            AppButton { visible: page.g.connected === true; text: page.g.syncing ? "Sincronizando…" : "Sincronizar agora"
                        enabled: !page.g.syncing; onClicked: Cal.syncNow() }
            AppButton { visible: page.g.connected === true; text: "Desconectar"; kind: "ghost"
                        onClicked: Cal.disconnectGoogle() }
        }
    }
    SettingRow {
        visible: page.g.connected === true
        title: "Sincronizar automaticamente"
        AppComboBox {
            width: 160
            readonly property var values: [0, 5, 10, 30, 60]
            model: ["Só manual", "A cada 5 min", "A cada 10 min", "A cada 30 min", "A cada hora"]
            currentIndex: values.indexOf(App.settings["calendar.sync_minutes"])
            onActivated: (i) => App.setSetting("calendar.sync_minutes", values[i])
        }
    }
    Repeater {
        model: Cal.calendars.filter(c => c.source === "google")
        SettingRow {
            id: calRow
            required property var modelData
            title: modelData.name
            description: modelData.last_error || (modelData.read_only ? "Somente leitura" : "")
            AppSwitch {
                checked: calRow.modelData.sync_enabled
                enabled: page.g.connected === true
                onToggled: Cal.setCalendarSync(calRow.modelData.id, checked)
            }
        }
    }
    Repeater {
        model: page.g.conflicts || []
        Rectangle {
            id: conflict
            required property var modelData
            Layout.fillWidth: true
            implicitHeight: box.implicitHeight + 24
            radius: Theme.radius
            color: "transparent"
            border.color: Theme.accent
            ColumnLayout {
                id: box
                anchors.fill: parent
                anchors.margins: 12
                spacing: 6
                Label2 { text: "Conflito: " + conflict.modelData.title; font.weight: Font.DemiBold }
                Label2 { Layout.fillWidth: true; secondary: true; wrapMode: Text.WordWrap
                         text: "Aqui: " + conflict.modelData.local + "\nGoogle: " + conflict.modelData.remote }
                RowLayout {
                    spacing: 8
                    AppButton { text: "Manter o daqui"; onClicked: Cal.resolveConflict(conflict.modelData.id, "local") }
                    AppButton { text: "Usar o do Google"
                                onClicked: Cal.resolveConflict(conflict.modelData.id, "remote") }
                }
            }
        }
    }
}
