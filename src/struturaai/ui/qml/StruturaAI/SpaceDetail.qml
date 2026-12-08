import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Painel de um espaço: informações gerais, pessoas e empresas, projetos, conversas, memórias,
// observações e histórico. "Conversar neste espaço" abre o assistente com o contexto isolado.
Item {
    id: panel
    signal openChat()
    signal openContact(string id)
    signal openProject(string id)
    readonly property var sp: Org.space.space || ({})
    readonly property var d: Org.space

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
                AppTextField {
                    Layout.fillWidth: true
                    text: panel.sp.title || ""
                    font.pixelSize: Theme.fontLg
                    font.weight: Font.DemiBold
                    onEditingFinished: if (text.trim() !== "" && text !== panel.sp.title) Org.updateSpace(panel.sp.id, { title: text })
                }
                IconButton { iconName: "close"; tip: "Fechar"; onClicked: Org.openSpace("") }
            }
            AppButton {
                Layout.fillWidth: true
                kind: "primary"
                iconName: "assistant"
                text: "Conversar neste espaço"
                onClicked: { Chat.newConversationIn(panel.sp.id, panel.sp.title); panel.openChat() }
            }
            Label2 {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: "Nas conversas deste espaço a IA usa primeiro o que é dele e não mistura com outros clientes. "
                      + "Para consultar tudo, peça “em todos os meus espaços”."
                muted: true
                font.pixelSize: Theme.fontXs
            }

            SectionLabel { text: "Informações gerais" }
            FieldRow {
                label: "Tipo"
                AppComboBox {
                    Layout.fillWidth: true
                    model: Org.meta.space_kinds || []
                    textRole: "label"
                    currentIndex: (Org.meta.space_kinds || []).findIndex(k => k.code === panel.sp.kind)
                    onActivated: (i) => Org.updateSpace(panel.sp.id, { kind: Org.meta.space_kinds[i].code })
                }
            }
            FieldRow {
                label: "Setor"
                AppComboBox {
                    Layout.fillWidth: true
                    model: ["Sem setor"].concat(Org.sectors.map(s => s.name))
                    currentIndex: Org.sectors.findIndex(s => s.id === panel.sp.sector_id) + 1
                    onActivated: (i) => Org.updateSpace(panel.sp.id, { sector_id: i > 0 ? Org.sectors[i - 1].id : "" })
                }
            }
            FieldRow {
                label: "Cadastro"
                Label2 { text: panel.sp.entity_title || "Nenhum"; Layout.fillWidth: true; elide: Text.ElideRight
                         muted: !panel.sp.entity_title }
                AppButton {
                    visible: !!panel.sp.entity_id && (panel.sp.entity_type === "person" || panel.sp.entity_type === "organization"
                                                      || panel.sp.entity_type === "project")
                    text: "Abrir"; kind: "ghost"; implicitHeight: 28
                    onClicked: panel.sp.entity_type === "project" ? panel.openProject(panel.sp.entity_id)
                                                                  : panel.openContact(panel.sp.entity_id)
                }
            }
            PickField {
                visible: !panel.sp.entity_id
                Layout.fillWidth: true
                types: ["organization", "project", "person"]
                placeholderText: "Ligar a uma empresa, cliente ou projeto…"
                onPicked: (id) => Org.updateSpace(panel.sp.id, { entity_id: id })
            }
            NotesArea {
                value: panel.sp.description || ""
                placeholder: "Descrição do espaço"
                minHeight: 56
                onCommitted: (t) => Org.updateSpace(panel.sp.id, { description: t })
            }

            // pessoas e empresas
            RowLayout {
                Layout.fillWidth: true
                SectionLabel { text: "Pessoas e empresas (" + (panel.d.members || []).length + ")"; Layout.fillWidth: true }
            }
            Repeater {
                model: panel.d.members || []
                NodeRow {
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: 44
                    iconName: modelData.type === "person" ? "user" : modelData.type === "organization" ? "building" : "projects"
                    title: modelData.title
                    subtitle: modelData.type_label + (modelData.created_by === "ai" ? " · incluído pela IA" : "")
                    onClicked: modelData.type === "project" ? panel.openProject(modelData.id) : panel.openContact(modelData.id)
                    IconButton { anchors.right: parent.right; anchors.rightMargin: 6; anchors.verticalCenter: parent.verticalCenter
                                 iconName: "close"; iconSize: 13; tip: "Tirar do espaço"
                                 onClicked: Org.removeMember(panel.sp.id, modelData.id) }
                }
            }
            PickField {
                Layout.fillWidth: true
                types: ["person", "organization", "project"]
                placeholderText: "Adicionar pessoa, empresa ou projeto…"
                onPicked: (id) => Org.addMember(panel.sp.id, id)
            }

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

            SectionLabel { text: "Conversas (" + (panel.d.conversations || []).length + ")" }
            Repeater {
                model: (panel.d.conversations || []).slice(0, 12)
                NodeRow {
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: 44
                    iconName: "assistant"
                    title: modelData.title
                    subtitle: modelData.message_count + " mensagens · " + panel.when(modelData.last_message_at || modelData.created_at)
                    onClicked: { Chat.open(modelData.id); panel.openChat() }
                }
            }

            SectionLabel { text: "Memórias do espaço (" + (panel.d.memories || []).length + ")" }
            Repeater {
                model: (panel.d.memories || []).slice(0, 30)
                FactRow {
                    required property var modelData
                    Layout.fillWidth: true
                    fact: modelData
                }
            }

            SectionLabel { text: "Observações" }
            NotesArea {
                value: panel.sp.notes || ""
                placeholder: "Anotações livres sobre este espaço"
                onCommitted: (t) => Org.updateSpace(panel.sp.id, { notes: t })
            }

            SectionLabel { text: "Histórico" }
            Repeater {
                model: (panel.d.history || []).slice(0, 15)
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
                AppSwitch {
                    text: "Arquivado"
                    checked: !!panel.sp.archived
                    onToggled: Org.updateSpace(panel.sp.id, { archived: checked })
                }
                Item { Layout.fillWidth: true }
                AppButton { text: "Excluir espaço"; kind: "ghost"; iconName: "trash"; onClicked: confirmDel.open() }
            }
        }
    }

    ConfirmDialog {
        id: confirmDel
        title: "Excluir o espaço “" + (panel.sp.title || "") + "”?"
        message: "As conversas, pessoas, projetos e memórias não são apagados; eles só deixam de estar neste espaço. "
                 + "Você pode desfazer no histórico de ações."
        confirmText: "Excluir"
        onConfirmed: Org.deleteNode(panel.sp.id)
    }
}
