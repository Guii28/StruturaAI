import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Central de Conteúdo: calendário editorial, kanban de produção, listas e edição. Nada é publicado sozinho.
Item {
    id: screen
    property string mode: "calendar"   // calendar | kanban | list | awaiting | overdue | published | history
    readonly property var clientOptions: [{ id: "", title: "Todos os clientes" }].concat(Content.meta.clients || [])

    function counted(label, n) { return n > 0 ? label + " (" + n + ")" : label }

    Timer { id: searchDelay; interval: 300; onTriggered: Content.search(searchField.text) }

    ContentStages { id: stagesDialog }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 24
        anchors.topMargin: 20
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Label2 { text: "Conteúdo"; font.pixelSize: Theme.fontXl; font.weight: Font.DemiBold }
                Label2 {
                    Layout.fillWidth: true
                    text: (Content.counts.all || 0) + " conteúdo(s) · " + (Content.counts.week || 0) + " para esta semana"
                    secondary: true
                    font.pixelSize: Theme.fontSm
                }
            }
            AppComboBox {
                Layout.preferredWidth: 210
                model: screen.clientOptions
                textRole: "title"
                currentIndex: Math.max(0, screen.clientOptions.findIndex(c => c.id === Content.clientId))
                onActivated: (i) => Content.setClient(screen.clientOptions[i].id)
            }
            AppTextField {
                id: searchField
                Layout.preferredWidth: 200
                placeholderText: "Buscar…"
                onTextEdited: searchDelay.restart()
                Keys.onEscapePressed: { text = ""; Content.search("") }
            }
            IconButton { iconName: "sliders"; tip: "Etapas de produção"; onClicked: stagesDialog.open() }
            AppButton { text: "Novo"; kind: "primary"; iconName: "plus"; onClicked: Content.startNew() }
        }

        Flow {
            Layout.fillWidth: true
            spacing: 10
            Segmented {
                options: [{ v: "calendar", t: "Calendário" }, { v: "kanban", t: "Kanban" }, { v: "list", t: "Lista" },
                          { v: "awaiting", t: screen.counted("Aprovação", Content.counts.awaiting_approval || 0) },
                          { v: "overdue", t: screen.counted("Atrasados", Content.counts.overdue || 0) },
                          { v: "published", t: "Publicados" }, { v: "history", t: "Histórico" }]
                value: screen.mode
                accentValue: (Content.counts.overdue || 0) > 0 ? "overdue" : ""
                onPicked: (v) => screen.mode = v
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12

            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: screen.mode === "calendar" ? 0 : screen.mode === "kanban" ? 1
                              : screen.mode === "history" ? 3 : 2

                ContentCalendar {}
                ContentKanban {}

                ListView {
                    id: list
                    clip: true
                    spacing: 6
                    ScrollBar.vertical: ScrollBar { }
                    model: screen.mode === "awaiting" ? Content.awaiting : screen.mode === "overdue" ? Content.overdue
                           : screen.mode === "published" ? Content.published : Content.items
                    delegate: ContentRow {
                        required property var modelData
                        width: list.width
                        item: modelData
                        approval: screen.mode === "awaiting"
                    }
                    Label2 {
                        anchors.centerIn: parent
                        width: parent.width - 40
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                        visible: list.count === 0
                        muted: true
                        text: screen.mode === "awaiting" ? "Nada aguardando aprovação."
                              : screen.mode === "overdue" ? "Nenhuma entrega atrasada."
                              : screen.mode === "published" ? "Nada marcado como publicado ainda."
                              : "Nenhum conteúdo. Use “Novo” ou peça ao assistente."
                    }
                }

                ListView {
                    id: historyList
                    clip: true
                    spacing: 10
                    ScrollBar.vertical: ScrollBar { }
                    model: Content.history
                    delegate: ColumnLayout {
                        required property var modelData
                        width: historyList.width
                        spacing: 6
                        SectionLabel { text: modelData.title + " · " + modelData.items.length }
                        Repeater {
                            model: modelData.items
                            ContentRow {
                                required property var modelData
                                Layout.fillWidth: true
                                item: modelData
                            }
                        }
                    }
                    Label2 { anchors.centerIn: parent; visible: historyList.count === 0; muted: true
                             text: "Sem publicações registradas." }
                }
            }

            ContentEditor {
                visible: Content.selectedId !== ""
                Layout.preferredWidth: 380
                Layout.fillHeight: true
            }
        }
    }
}
