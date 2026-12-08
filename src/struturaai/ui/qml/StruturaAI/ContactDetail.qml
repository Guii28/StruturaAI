import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Ficha de uma pessoa ou empresa.
Item {
    id: panel
    signal openChat()
    signal openProject(string id)
    signal openSpace(string id)
    readonly property var d: Org.contact
    readonly property var e: Org.contact.entity || ({})
    readonly property bool isOrg: e.type === "organization"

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
                Rectangle {
                    implicitWidth: 34; implicitHeight: 34; radius: 17; color: Theme.accentSoft
                    Icon { anchors.centerIn: parent; name: panel.isOrg ? "building" : "user"; size: 17; color: Theme.accent }
                }
                AppTextField {
                    Layout.fillWidth: true
                    text: panel.e.title || ""
                    font.pixelSize: Theme.fontLg
                    font.weight: Font.DemiBold
                    onEditingFinished: if (text.trim() !== "" && text !== panel.e.title) Org.updateContact(panel.e.id, { title: text })
                }
                IconButton { iconName: "graph"; tip: "Ver no grafo da memória"; onClicked: Memory.openNode(panel.e.id) }
                IconButton { iconName: "close"; tip: "Fechar"; onClicked: Org.openContact("") }
            }
            Flow {
                Layout.fillWidth: true
                spacing: 6
                Tag { text: panel.e.type_label || "" }
                Tag { text: panel.e.is_client ? "cliente" : ""; accent: true }
                Tag { text: panel.e.created_by === "ai" && !panel.e.verified ? "cadastrado pela IA" : "" }
                Repeater { model: panel.d.aliases || []; Tag { required property var modelData; text: modelData; icon: "hash" } }
            }

            NotesArea {
                value: panel.e.summary || ""
                placeholder: panel.isOrg ? "O que a empresa faz, como se relaciona com você…" : "Quem é, o que faz…"
                minHeight: 56
                onCommitted: (t) => Org.updateContact(panel.e.id, { summary: t })
            }
            FieldRow {
                label: "Categoria"
                AppTextField {
                    Layout.fillWidth: true
                    text: panel.e.category || ""
                    placeholderText: "Ex.: Cliente, Fornecedor, Amigo"
                    onEditingFinished: if (text !== (panel.e.category || "")) Org.updateContact(panel.e.id, { category: text })
                }
            }
            AppSwitch {
                visible: panel.isOrg
                text: "É cliente"
                checked: !!panel.e.is_client
                onToggled: Org.updateContact(panel.e.id, { is_client: checked })
            }

            // contatos
            RowLayout {
                Layout.fillWidth: true
                SectionLabel { text: "Contatos"; Layout.fillWidth: true }
            }
            Repeater {
                model: panel.e.contacts || []
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 8
                    Label2 { text: modelData.kind_label; secondary: true; font.pixelSize: Theme.fontSm; Layout.preferredWidth: 72 }
                    AppTextField {
                        Layout.fillWidth: true
                        text: modelData.value
                        opacity: modelData.is_primary ? 1 : 0.7
                        onEditingFinished: if (text.trim() !== "" && text !== modelData.value)
                                               Org.updateContactPoint(modelData.id, { value: text })
                    }
                    IconButton {
                        iconName: modelData.is_primary ? "check" : "target"
                        iconColor: modelData.is_primary ? Theme.accent : Theme.textMuted
                        iconSize: 14
                        tip: modelData.is_primary ? "Principal" : "Tornar principal"
                        onClicked: if (!modelData.is_primary) Org.updateContactPoint(modelData.id, { is_primary: true })
                    }
                    IconButton { iconName: "trash"; iconSize: 14; tip: "Remover"; onClicked: Org.removeContactPoint(modelData.id) }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppComboBox {
                    id: cpKind
                    Layout.preferredWidth: 120
                    model: Org.meta.contact_kinds || []
                    textRole: "label"
                    currentIndex: 0
                }
                AppTextField {
                    id: cpValue
                    Layout.fillWidth: true
                    placeholderText: "Adicionar contato"
                    onAccepted: { Org.addContactPoint(panel.e.id, Org.meta.contact_kinds[cpKind.currentIndex].code, text, ""); text = "" }
                }
                IconButton { iconName: "plus"; iconSize: 15; tip: "Adicionar"; onClicked: cpValue.accepted() }
            }
            Label2 { text: "Um contato novo vira o principal; os anteriores continuam guardados."; muted: true
                     font.pixelSize: Theme.fontXs }

            CustomFields { nodeId: panel.e.id || ""; appliesTo: panel.e.type || "person"; fields: panel.e.fields || [] }

            SectionLabel { text: "Projetos (" + (panel.d.projects || []).length + ")" }
            Repeater {
                model: panel.d.projects || []
                NodeRow {
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: 44
                    iconName: "projects"
                    title: modelData.title
                    subtitle: modelData.stage_label + (modelData.due_date ? " · prazo " + modelData.due_date.split("-").reverse().join("/") : "")
                    badge: modelData.overdue ? "atrasado" : ""
                    onClicked: panel.openProject(modelData.id)
                }
            }

            SectionLabel { text: "Espaços"; visible: (panel.d.spaces || []).length > 0 }
            Flow {
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: panel.d.spaces || []
                    ChipButton { required property var modelData; text: modelData.title; iconName: "sectors"
                                 onClicked: panel.openSpace(modelData.id) }
                }
            }

            SectionLabel { text: "Relações"; visible: (panel.d.relations || []).length > 0 }
            Repeater {
                model: panel.d.relations || []
                Label2 {
                    required property var modelData
                    Layout.fillWidth: true
                    text: modelData.label + " <b>" + modelData.other_title + "</b> <font color='" + Theme.textMuted + "'>("
                          + modelData.other_type_label + ")</font>"
                    textFormat: Text.StyledText
                    font.pixelSize: Theme.fontSm
                }
            }

            SectionLabel { text: "Pendências e compromissos"; visible: (panel.d.pending || []).length > 0 }
            Repeater { model: panel.d.pending || []; FactRow { required property var modelData; Layout.fillWidth: true; fact: modelData } }

            SectionLabel { text: "O que a memória sabe (" + (panel.d.facts || []).length + ")" }
            Repeater { model: (panel.d.facts || []).slice(0, 30)
                       FactRow { required property var modelData; Layout.fillWidth: true; fact: modelData } }

            SectionLabel { text: "Observações" }
            NotesArea {
                value: panel.e.notes || ""
                placeholder: "Anotações livres"
                onCommitted: (t) => Org.updateContact(panel.e.id, { notes: t })
            }

            SectionLabel { text: "Histórico de interações" }
            Repeater {
                model: (panel.d.conversations || []).slice(0, 10)
                NodeRow {
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: 40
                    iconName: "assistant"
                    title: modelData.other_title
                    subtitle: "Citado nesta conversa"
                    onClicked: { Chat.open(modelData.other_id); panel.openChat() }
                }
            }
            Repeater {
                model: (panel.d.history || []).slice(0, 12)
                Label2 {
                    required property var modelData
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    font.pixelSize: Theme.fontXs
                    muted: true
                    text: panel.when(modelData.at) + " · " + (modelData.actor === "ai" ? "IA" : "Você") + " · "
                          + (modelData.op === "insert" ? "criou" : modelData.op === "delete" ? "removeu" : "alterou")
                          + (modelData.after ? " " + Object.keys(modelData.after).join(", ") : "")
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 8
                Item { Layout.fillWidth: true }
                AppButton { text: "Excluir cadastro"; kind: "ghost"; iconName: "trash"; onClicked: confirmDel.open() }
            }
        }
    }

    ConfirmDialog {
        id: confirmDel
        title: "Excluir “" + (panel.e.title || "") + "”?"
        message: "O cadastro sai da memória e das listas. Você pode desfazer no histórico de ações."
        confirmText: "Excluir"
        onConfirmed: Org.deleteNode(panel.e.id)
    }
}
