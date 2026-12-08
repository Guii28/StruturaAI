import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Item {
    id: root

    function indexOf(list, key, value) {
        for (let i = 0; i < list.length; i++)
            if (list[i][key] === value) return i
        return -1
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumWidth: 0
            Layout.margins: 28
            spacing: 14

            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                Label2 { text: "Tarefas"; font.pixelSize: Theme.fontXl; font.weight: Font.DemiBold
                         Layout.fillWidth: true }
                AppTextField {
                    Layout.preferredWidth: 200
                    placeholderText: "Buscar"
                    onTextEdited: Tasks.search(text)
                }
            }

            Flow {
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: [{ v: "today", t: "Hoje" }, { v: "tomorrow", t: "Amanhã" }, { v: "week", t: "Semana" },
                            { v: "overdue", t: "Atrasadas" }, { v: "no_date", t: "Sem prazo" },
                            { v: "open", t: "Todas" }, { v: "done", t: "Concluídas" }]
                    AppButton {
                        readonly property int count: Tasks.counts[modelData.v] || 0
                        text: modelData.t + (modelData.v !== "done" && count ? "  " + count : "")
                        kind: Tasks.view === modelData.v ? "primary" : "secondary"
                        onClicked: Tasks.setView(modelData.v)
                    }
                }
            }

            Flow {
                Layout.fillWidth: true
                spacing: 8
                Row {
                    spacing: 8
                    Label2 { text: "Agrupar por"; muted: true; font.pixelSize: Theme.fontSm
                             anchors.verticalCenter: parent.verticalCenter }
                    Segmented {
                        options: [{ v: "date", t: "Data" }, { v: "project", t: "Projeto" },
                                  { v: "client", t: "Cliente" }, { v: "priority", t: "Prioridade" }]
                        value: Tasks.groupBy
                        onPicked: (v) => Tasks.setGroup(v)
                    }
                }
                AppComboBox {
                    width: 170
                    textRole: "title"
                    readonly property var values: [{ id: "", title: "Todos os projetos" }].concat(Tasks.projects.slice(1))
                    model: values
                    currentIndex: root.indexOf(values, "id", Tasks.projectFilter)
                    onActivated: (i) => Tasks.setProject(values[i].id)
                }
                AppComboBox {
                    width: 170
                    textRole: "title"
                    model: Tasks.clients
                    currentIndex: root.indexOf(Tasks.clients, "id", Tasks.clientFilter)
                    onActivated: (i) => Tasks.setClient(Tasks.clients[i].id)
                }
                AppComboBox {
                    width: 150
                    textRole: "t"
                    readonly property var values: [{ v: "", t: "Prioridades" }, { v: "urgent", t: "Urgente" },
                        { v: "high", t: "Alta" }, { v: "normal", t: "Normal" }, { v: "low", t: "Baixa" }]
                    model: values
                    currentIndex: root.indexOf(values, "v", Tasks.priorityFilter)
                    onActivated: (i) => Tasks.setPriority(values[i].v)
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                AppTextField {
                    id: quick
                    Layout.fillWidth: true
                    placeholderText: "Nova tarefa. Ex.: ligar para o João amanhã às 14h"
                    onTextEdited: Tasks.previewInput(text)
                    onAccepted: if (Tasks.quickAdd(text)) text = ""
                }
                Label2 { visible: Tasks.preview !== "" && quick.text !== ""; text: "Prazo: " + Tasks.preview
                         font.pixelSize: Theme.fontSm; color: Theme.accent; Layout.leftMargin: 4 }
            }

            ListView {
                id: list
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 14
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                model: Tasks.groups
                delegate: Column {
                    id: groupBlock
                    required property var modelData
                    width: list.width
                    spacing: 2
                    SectionLabel { text: groupBlock.modelData.title }
                    Repeater {
                        model: groupBlock.modelData.items
                        TaskRow {
                            required property var modelData
                            width: groupBlock.width
                            task: modelData
                            selected: Tasks.selectedId === modelData.id
                            onOpened: Tasks.select(modelData.id)
                            onToggled: (done) => Tasks.setDone(modelData.id, done)
                        }
                    }
                }
                Label2 {
                    anchors.centerIn: parent
                    visible: Tasks.total === 0
                    muted: true
                    text: Tasks.view === "overdue" ? "Nada atrasado." : Tasks.view === "done"
                          ? "Nenhuma tarefa concluída." : "Nenhuma tarefa aqui. Escreva acima para criar."
                }
            }
        }

        TaskDetail {
            visible: Tasks.selectedId !== "" && Tasks.detail.id !== undefined
            Layout.preferredWidth: 340
            Layout.fillHeight: true
        }
    }
}
