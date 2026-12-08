import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Painel de detalhe da tarefa: tudo é salvo ao sair do campo ou escolher uma opção.
Rectangle {
    id: panel
    readonly property var t: Tasks.detail
    color: Theme.sidebar

    function indexOf(list, key, value) {
        for (let i = 0; i < list.length; i++)
            if (list[i][key] === value) return i
        return -1
    }

    Divider { vertical: true; anchors.left: parent.left; height: parent.height }

    Flickable {
        anchors.fill: parent
        anchors.margins: 20
        contentHeight: col.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}

        ColumnLayout {
            id: col
            width: parent.width
            spacing: 12

            RowLayout {
                Layout.fillWidth: true
                Label2 { text: "Tarefa"; muted: true; Layout.fillWidth: true }
                IconButton { iconName: "trash"; tip: "Excluir"; onClicked: Tasks.remove(panel.t.id) }
                IconButton { iconName: "close"; tip: "Fechar"; onClicked: Tasks.select("") }
            }
            AppTextField {
                Layout.fillWidth: true
                text: panel.t.title || ""
                onEditingFinished: if (text.trim() !== "" && text !== panel.t.title)
                                       Tasks.update(panel.t.id, { "title": text })
            }

            SectionLabel { text: "Status" }
            AppComboBox {
                Layout.fillWidth: true
                textRole: "t"
                readonly property var values: [{ v: "pending", t: "A fazer" }, { v: "in_progress", t: "Em andamento" },
                    { v: "waiting", t: "Aguardando" }, { v: "done", t: "Concluída" }, { v: "cancelled", t: "Cancelada" }]
                model: values
                currentIndex: panel.indexOf(values, "v", panel.t.status)
                onActivated: (i) => Tasks.update(panel.t.id, { "status": values[i].v })
            }
            SectionLabel { text: "Prioridade" }
            Segmented {
                options: [{ v: "low", t: "Baixa" }, { v: "normal", t: "Normal" }, { v: "high", t: "Alta" },
                          { v: "urgent", t: "Urgente" }]
                value: panel.t.priority || "normal"
                accentValue: "urgent"
                onPicked: (v) => Tasks.update(panel.t.id, { "priority": v })
            }

            SectionLabel { text: "Prazo" }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppTextField {
                    id: dueDay
                    Layout.fillWidth: true
                    placeholderText: "dd/mm/aaaa"
                    text: panel.t.due_br || ""
                    onEditingFinished: if (text !== (panel.t.due_br || ""))
                                           Tasks.setDue(panel.t.id, text, dueTime.text)
                }
                AppTextField {
                    id: dueTime
                    Layout.preferredWidth: 90
                    placeholderText: "hh:mm"
                    text: panel.t.due_time || ""
                    onEditingFinished: if (text !== (panel.t.due_time || ""))
                                           Tasks.setDue(panel.t.id, dueDay.text, text)
                }
            }
            SectionLabel { text: "Repetição" }
            AppComboBox {
                Layout.fillWidth: true
                textRole: "t"
                readonly property var base: [{ v: "", t: "Não repete" }, { v: "FREQ=DAILY", t: "Todo dia" },
                    { v: "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", t: "Dias úteis" }, { v: "FREQ=WEEKLY", t: "Toda semana" },
                    { v: "FREQ=MONTHLY", t: "Todo mês" }, { v: "FREQ=YEARLY", t: "Todo ano" }]
                readonly property var values: panel.t.rrule && panel.indexOf(base, "v", panel.t.rrule) < 0
                    ? base.concat([{ v: panel.t.rrule, t: panel.t.rrule_label }]) : base
                model: values
                currentIndex: panel.indexOf(values, "v", panel.t.rrule || "")
                onActivated: (i) => Tasks.update(panel.t.id, { "rrule": values[i].v })
            }
            SectionLabel { text: "Lembrete" }
            AppComboBox {
                Layout.fillWidth: true
                textRole: "t"
                readonly property var values: [{ v: -1, t: "Sem lembrete" }, { v: 0, t: "Na hora (ou às 9h)" },
                    { v: 15, t: "15 minutos antes" }, { v: 60, t: "1 hora antes" }, { v: 1440, t: "1 dia antes" }]
                model: values
                currentIndex: panel.indexOf(values, "v", panel.t.reminder_minutes === undefined
                                            || panel.t.reminder_minutes === null ? -1 : panel.t.reminder_minutes)
                onActivated: (i) => Tasks.update(panel.t.id, { "reminder_minutes": values[i].v })
            }

            SectionLabel { text: "Projeto" }
            AppComboBox {
                Layout.fillWidth: true
                textRole: "title"
                model: Tasks.projects
                currentIndex: panel.indexOf(Tasks.projects, "id", panel.t.project_id || "")
                onActivated: (i) => Tasks.update(panel.t.id, { "project_id": Tasks.projects[i].id })
            }

            SectionLabel { text: "Pessoas e empresas" }
            Flow {
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: panel.t.people || []
                    Tag { text: modelData.title; removable: true
                          onRemove: Tasks.removePerson(panel.t.id, modelData.id) }
                }
            }
            AppComboBox {
                Layout.fillWidth: true
                visible: Tasks.people.length > 0
                textRole: "title"
                model: Tasks.people
                placeholder: "Vincular pessoa ou empresa"
                currentIndex: -1
                onActivated: (i) => { Tasks.addPerson(panel.t.id, Tasks.people[i].id); currentIndex = -1 }
            }

            SectionLabel { text: "Descrição" }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 90
                radius: Theme.radius
                color: Theme.surface
                border.color: desc.activeFocus ? Theme.accent : Theme.border
                ScrollView {
                    anchors.fill: parent
                    anchors.margins: 4
                    TextArea {
                        id: desc
                        text: panel.t.description || ""
                        wrapMode: TextArea.Wrap
                        font.family: Theme.font
                        font.pixelSize: Theme.fontMd
                        color: Theme.text
                        background: null
                        onActiveFocusChanged: if (!activeFocus && panel.t.id && text !== panel.t.description)
                                                  Tasks.update(panel.t.id, { "description": text })
                    }
                }
            }

            SectionLabel { text: "Subtarefas" }
            Repeater {
                model: panel.t.subtask_items || []
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    AppSwitch { checked: modelData.done; onToggled: Tasks.setDone(modelData.id, checked) }
                    Label2 { Layout.fillWidth: true; text: modelData.title; font.strikeout: modelData.done }
                    IconButton { iconName: "edit"; tip: "Abrir"; onClicked: Tasks.select(modelData.id) }
                }
            }
            AppTextField {
                Layout.fillWidth: true
                placeholderText: "Nova subtarefa (Enter)"
                onAccepted: { Tasks.addSubtask(panel.t.id, text); text = "" }
            }
        }
    }
}
