import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Detalhes de um projeto: status, prioridade, datas, cliente, responsáveis, espaço, campos,
// histórico de decisões, conversas e alterações.
Item {
    id: panel
    signal openChat()
    signal openContact(string id)
    signal openSpace(string id)
    readonly property var d: Org.project
    readonly property var p: Org.project.project || ({})

    function when(iso) { return iso ? new Date(iso).toLocaleDateString(Qt.locale("pt_BR"), "dd/MM/yyyy") : "" }

    Flickable {
        id: flick
        anchors.fill: parent
        contentHeight: col.implicitHeight + 32
        clip: true
        ScrollBar.vertical: ScrollBar { }

        ColumnLayout {
            id: col
            x: 18
            y: 16
            width: flick.width - 36
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                Rectangle { implicitWidth: 12; implicitHeight: 12; radius: 6; color: panel.p.stage_color || Theme.textMuted }
                AppTextField {
                    Layout.fillWidth: true
                    text: panel.p.title || ""
                    font.pixelSize: Theme.fontLg
                    font.weight: Font.DemiBold
                    onEditingFinished: if (text.trim() !== "" && text !== panel.p.title) Org.updateProject(panel.p.id, { title: text })
                }
                IconButton { iconName: "graph"; tip: "Ver no grafo da memória"; onClicked: Memory.openNode(panel.p.id) }
                IconButton { iconName: "close"; tip: "Fechar"; onClicked: Org.openProject("") }
            }
            Flow {
                Layout.fillWidth: true
                spacing: 6
                Tag { text: panel.p.overdue ? "atrasado" : ""; accent: true }
                Tag { text: panel.p.created_by === "ai" ? "criado pela IA" : "" }
            }

            NotesArea {
                value: panel.p.description || ""
                placeholder: "Descrição, objetivo, entregas…"
                onCommitted: (t) => Org.updateProject(panel.p.id, { description: t })
            }
            FieldRow {
                label: "Status"
                AppComboBox {
                    Layout.fillWidth: true
                    model: Org.stages
                    textRole: "label"
                    currentIndex: Org.stages.findIndex(s => s.id === panel.p.stage_id)
                    onActivated: (i) => Org.updateProject(panel.p.id, { stage_id: Org.stages[i].id })
                }
            }
            FieldRow {
                label: "Prioridade"
                AppComboBox {
                    Layout.fillWidth: true
                    model: Org.meta.priorities || []
                    textRole: "label"
                    currentIndex: (Org.meta.priorities || []).findIndex(x => x.code === panel.p.priority)
                    onActivated: (i) => Org.updateProject(panel.p.id, { priority: Org.meta.priorities[i].code })
                }
            }
            FieldRow {
                label: "Início"
                DateField { Layout.fillWidth: true; iso: panel.p.start_date || ""
                            onDateEdited: (v) => Org.updateProject(panel.p.id, { start_date: v }) }
            }
            FieldRow {
                label: "Prazo"
                DateField { Layout.fillWidth: true; iso: panel.p.due_date || ""
                            onDateEdited: (v) => Org.updateProject(panel.p.id, { due_date: v }) }
            }
            FieldRow {
                label: "Cliente"
                Label2 { visible: !!panel.p.client_id; text: panel.p.client_title || ""; Layout.fillWidth: true
                         elide: Text.ElideRight; font.weight: Font.Medium }
                AppButton { visible: !!panel.p.client_id; text: "Abrir"; kind: "ghost"; implicitHeight: 28
                            onClicked: panel.openContact(panel.p.client_id) }
                IconButton { visible: !!panel.p.client_id; iconName: "close"; iconSize: 13; tip: "Tirar o cliente"
                             onClicked: Org.updateProject(panel.p.id, { client_id: "" }) }
                PickField { visible: !panel.p.client_id; Layout.fillWidth: true; types: ["organization", "person"]
                            placeholderText: "Escolher cliente…"
                            onPicked: (id) => Org.updateProject(panel.p.id, { client_id: id }) }
            }
            FieldRow {
                label: "Espaço"
                AppComboBox {
                    Layout.fillWidth: true
                    model: ["Sem espaço"].concat(Org.allSpaces.map(s => s.title))
                    currentIndex: Org.allSpaces.findIndex(s => s.id === panel.p.space_id) + 1
                    onActivated: (i) => Org.updateProject(panel.p.id, { space_id: i > 0 ? Org.allSpaces[i - 1].id : "" })
                }
            }

            SectionLabel { text: "Responsáveis" }
            Flow {
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: panel.p.responsibles || []
                    Tag {
                        required property var modelData
                        text: modelData.title
                        icon: "user"
                        removable: true
                        onRemove: Org.updateProject(panel.p.id, { responsible_ids: panel.p.responsibles
                                                                  .filter(r => r.id !== modelData.id).map(r => r.id) })
                    }
                }
            }
            PickField {
                Layout.fillWidth: true
                types: ["person"]
                placeholderText: "Adicionar responsável…"
                onPicked: (id) => Org.updateProject(panel.p.id, { responsible_ids: (panel.p.responsibles || []).map(r => r.id).concat([id]) })
            }

            CustomFields { nodeId: panel.p.id || ""; appliesTo: "project"; fields: panel.d.fields || [] }

            SectionLabel { text: "Decisões (" + (panel.d.decisions || []).length + ")" }
            Label2 { visible: (panel.d.decisions || []).length === 0; muted: true; font.pixelSize: Theme.fontSm
                     wrapMode: Text.WordWrap; Layout.fillWidth: true
                     text: "As decisões que você contar ao assistente sobre este projeto aparecem aqui." }
            Repeater { model: panel.d.decisions || []
                       FactRow { required property var modelData; Layout.fillWidth: true; fact: modelData } }
            RowLayout {
                Layout.fillWidth: true
                AppTextField { id: decision; Layout.fillWidth: true; placeholderText: "Registrar uma decisão…"
                               onAccepted: { if (text.trim()) Memory.createFact(panel.p.id, "decision", text); text = "" } }
            }

            SectionLabel { text: "O que a memória sabe"; visible: (panel.d.facts || []).length > 0 }
            Repeater { model: (panel.d.facts || []).slice(0, 20)
                       FactRow { required property var modelData; Layout.fillWidth: true; fact: modelData } }

            SectionLabel { text: "Relações"; visible: (panel.d.relations || []).length > 0 }
            Repeater {
                model: panel.d.relations || []
                Label2 {
                    required property var modelData
                    Layout.fillWidth: true
                    text: modelData.label + " <b>" + modelData.other_title + "</b>"
                    textFormat: Text.StyledText
                    font.pixelSize: Theme.fontSm
                }
            }

            SectionLabel { text: "Conversas"; visible: (panel.d.conversations || []).length > 0 }
            Repeater {
                model: (panel.d.conversations || []).slice(0, 10)
                NodeRow {
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: 40
                    iconName: "assistant"
                    title: modelData.other_title
                    onClicked: { Chat.open(modelData.other_id); panel.openChat() }
                }
            }

            SectionLabel { text: "Histórico" }
            Repeater {
                model: (panel.d.history || []).slice(0, 20)
                Label2 {
                    required property var modelData
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    font.pixelSize: Theme.fontXs
                    muted: true
                    text: panel.when(modelData.at) + " · " + (modelData.actor === "ai" ? "IA" : "Você") + " · "
                          + (modelData.after && modelData.after.status ? "status: " + (modelData.before || {}).status
                                                                         + " → " + modelData.after.status
                             : (modelData.op === "insert" ? "criou" : modelData.op === "delete" ? "removeu" : "alterou")
                               + (modelData.after ? " " + Object.keys(modelData.after).join(", ") : ""))
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 8
                Item { Layout.fillWidth: true }
                AppButton { text: "Excluir projeto"; kind: "ghost"; iconName: "trash"; onClicked: confirmDel.open() }
            }
        }
    }

    ConfirmDialog {
        id: confirmDel
        title: "Excluir o projeto “" + (panel.p.title || "") + "”?"
        message: "Você pode desfazer no histórico de ações."
        confirmText: "Excluir"
        onConfirmed: Org.deleteNode(panel.p.id)
    }
}
