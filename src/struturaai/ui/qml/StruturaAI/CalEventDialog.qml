import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Editor de compromisso (novo ou existente).
Popup {
    id: dlg
    property var form: ({})
    property var people: []
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: 520
    height: Math.min(parent ? parent.height - 40 : 640, content.implicitHeight + 48)
    modal: true
    padding: 24
    Overlay.modal: Rectangle { color: Theme.overlay }
    background: Rectangle { radius: Theme.radiusLg; color: Theme.raised; border.color: Theme.border }

    function indexOf(list, key, value) {
        for (let i = 0; i < list.length; i++)
            if (list[i][key] === value) return i
        return -1
    }

    function load(data) {
        form = data
        people = (data.people || []).slice()
        titleField.text = data.title
        startDay.text = data.start_br
        startTime.text = data.start_time
        endDay.text = data.end_br
        endTime.text = data.end_time
        place.text = data.location
        notes.text = data.description
        calendarBox.currentIndex = indexOf(Cal.writableCalendars, "id", data.calendar_id)
        projectBox.currentIndex = indexOf(Tasks.projects, "id", data.project_id)
        repeatBox.currentIndex = indexOf(repeatBox.values, "v", data.rrule)
        reminderBox.currentIndex = indexOf(reminderBox.values, "v", data.reminder_minutes)
        scopeSeg.value = "one"
        open()
        titleField.forceActiveFocus()
    }

    function save() {
        const data = {
            "id": form.id, "occurrence": form.occurrence, "recurring": form.recurring,
            "series_start_day": form.start_day,
            "title": titleField.text, "start_br": startDay.text, "start_time": startTime.text,
            "end_br": endDay.text, "end_time": endTime.text, "location": place.text, "description": notes.text,
            "people": people.map(p => p.id)
        }
        if (calendarBox.currentIndex >= 0) data["calendar_id"] = Cal.writableCalendars[calendarBox.currentIndex].id
        if (projectBox.currentIndex >= 0) data["project_id"] = Tasks.projects[projectBox.currentIndex].id
        if (repeatBox.currentIndex >= 0) data["rrule"] = repeatBox.values[repeatBox.currentIndex].v
        if (reminderBox.currentIndex >= 0) data["reminder_minutes"] = reminderBox.values[reminderBox.currentIndex].v
        if (Cal.saveEvent(data, form.recurring === true && scopeSeg.value === "one")) close()
    }

    contentItem: Flickable {
        clip: true
        contentHeight: content.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        ColumnLayout {
            id: content
            width: parent.width
            spacing: 10
            Label2 { text: dlg.form.id ? "Compromisso" : "Novo compromisso"; font.pixelSize: Theme.fontLg
                     font.weight: Font.DemiBold }
            Label2 { visible: dlg.form.read_only === true; muted: true; text: "Calendário somente leitura." }
            Rectangle {
                visible: !!dlg.form.conflict_id
                Layout.fillWidth: true
                implicitHeight: conflictText.implicitHeight + 16
                radius: Theme.radius
                color: Theme.accentSoft
                Label2 { id: conflictText; anchors.fill: parent; anchors.margins: 8; wrapMode: Text.WordWrap
                         text: "Este compromisso mudou aqui e no Google. Escolha qual versão fica em Configurações, Calendário." }
            }
            AppTextField { id: titleField; Layout.fillWidth: true; placeholderText: "Título" }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Label2 { text: "Início"; muted: true; Layout.preferredWidth: 44 }
                AppTextField { id: startDay; Layout.fillWidth: true; placeholderText: "dd/mm/aaaa" }
                AppTextField { id: startTime; Layout.preferredWidth: 100; placeholderText: "hh:mm" }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Label2 { text: "Fim"; muted: true; Layout.preferredWidth: 44 }
                AppTextField { id: endDay; Layout.fillWidth: true; placeholderText: "dd/mm/aaaa" }
                AppTextField { id: endTime; Layout.preferredWidth: 100; placeholderText: "hh:mm" }
            }
            Label2 { text: "Sem horário, o compromisso vale o dia inteiro."; muted: true; font.pixelSize: Theme.fontXs }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppComboBox {
                    id: repeatBox
                    Layout.fillWidth: true
                    textRole: "t"
                    placeholder: "Repetição personalizada"
                    readonly property var values: [{ v: "", t: "Não repete" }, { v: "FREQ=DAILY", t: "Todo dia" },
                        { v: "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", t: "Dias úteis" },
                        { v: "FREQ=WEEKLY", t: "Toda semana" }, { v: "FREQ=WEEKLY;INTERVAL=2", t: "A cada 2 semanas" },
                        { v: "FREQ=MONTHLY", t: "Todo mês" }, { v: "FREQ=YEARLY", t: "Todo ano" }]
                    model: values
                }
                AppComboBox {
                    id: reminderBox
                    Layout.fillWidth: true
                    textRole: "t"
                    placeholder: "Lembrete personalizado"
                    readonly property var values: [{ v: -1, t: "Sem lembrete" }, { v: 0, t: "Na hora" },
                        { v: 5, t: "5 min antes" }, { v: 15, t: "15 min antes" }, { v: 30, t: "30 min antes" },
                        { v: 60, t: "1 hora antes" }, { v: 1440, t: "1 dia antes" }]
                    model: values
                }
            }
            AppTextField { id: place; Layout.fillWidth: true; placeholderText: "Local" }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppComboBox { id: calendarBox; Layout.fillWidth: true; textRole: "name"; model: Cal.writableCalendars
                              placeholder: "Calendário" }
                AppComboBox { id: projectBox; Layout.fillWidth: true; textRole: "title"; model: Tasks.projects
                              placeholder: "Projeto" }
            }
            Flow {
                Layout.fillWidth: true
                spacing: 6
                visible: dlg.people.length > 0
                Repeater {
                    model: dlg.people
                    Tag { text: modelData.title; removable: true
                          onRemove: dlg.people = dlg.people.filter(p => p.id !== modelData.id) }
                }
            }
            AppComboBox {
                Layout.fillWidth: true
                visible: Tasks.people.length > 0
                textRole: "title"
                model: Tasks.people
                placeholder: "Adicionar pessoa ou empresa"
                currentIndex: -1
                onActivated: (i) => {
                    const p = Tasks.people[i]
                    if (!dlg.people.some(x => x.id === p.id)) dlg.people = dlg.people.concat([p])
                    currentIndex = -1
                }
            }
            AppTextField { id: notes; Layout.fillWidth: true; placeholderText: "Anotações" }
            RowLayout {
                visible: dlg.form.recurring === true
                spacing: 8
                Label2 { text: "Alterar"; muted: true }
                Segmented {
                    id: scopeSeg
                    options: [{ v: "one", t: "Só esta data" }, { v: "all", t: "Toda a série" }]
                    value: "one"
                    onPicked: (v) => value = v
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 8
                spacing: 8
                AppButton {
                    visible: !!dlg.form.id && dlg.form.read_only !== true
                    text: "Excluir"
                    iconName: "trash"
                    kind: "ghost"
                    onClicked: {
                        Cal.deleteEvent(dlg.form.id, scopeSeg.value === "one" ? dlg.form.occurrence : "")
                        dlg.close()
                    }
                }
                Item { Layout.fillWidth: true }
                AppButton { text: "Cancelar"; kind: "ghost"; onClicked: dlg.close() }
                AppButton { text: "Salvar"; kind: "primary"; enabled: dlg.form.read_only !== true
                            onClicked: dlg.save() }
            }
        }
    }
}
