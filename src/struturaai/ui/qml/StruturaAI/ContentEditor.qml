import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import QtQuick.Dialogs

// Painel de um conteúdo: dados, etapa/aprovação, arquivos (por caminho) e histórico de etapas.
Rectangle {
    id: panel
    readonly property var d: Content.detail
    readonly property bool isNew: Content.selectedId === "new"
    property var loaded: ({})
    color: Theme.surface
    radius: Theme.radius
    border.color: Theme.border

    function asEntries(list) { return (list || []).map(t => ({ id: t, title: t })) }
    function when(iso) {
        if (!iso) return ""
        const dt = new Date(iso)
        return dt.toLocaleDateString(Qt.locale("pt_BR"), "dd/MM/yyyy") + " " + dt.toLocaleTimeString(Qt.locale("pt_BR"), "HH:mm")
    }
    function load() {
        title.text = d.title || ""
        client.value = d.client_id || ""
        project.value = d.project_id || ""
        owner.value = d.owner_id || ""
        platform.value = d.platform || ""
        format.value = d.format || ""
        kind.value = d.content_type || ""
        planned.text = d.planned_at_text || ""
        publish.text = d.publish_at_text || ""
        description.text = d.description || ""
        script.text = d.script || ""
        caption.text = d.caption || ""
        notes.text = d.notes || ""
        approvalNote.text = ""
        newPath.text = ""
        flick.contentY = 0
        loaded = values()
        if (isNew) title.forceActiveFocus()
    }
    function values() {
        return { title: title.text, client_id: client.value, project_id: project.value, owner_id: owner.value,
                 platform: platform.value, format: format.value, content_type: kind.value,
                 planned_at: planned.text, publish_at: publish.text, description: description.text,
                 script: script.text, caption: caption.text, notes: notes.text }
    }

    // só o que o usuário mudou: não desfaz o que a IA alterou com o painel aberto
    function edits() {
        const now = values()
        if (isNew) return now
        const out = {}
        for (const k in now)
            if (now[k] !== loaded[k]) out[k] = now[k]
        return out
    }

    Connections { target: Content; function onFormReset() { panel.load() } }

    ConfirmDialog {
        id: confirmDelete
        title: "Excluir “" + (panel.d.title || "") + "”?"
        message: "O conteúdo sai do calendário. Os arquivos no computador não são tocados. Você pode desfazer no histórico de ações."
        confirmText: "Excluir"
        onConfirmed: Content.deleteContent(panel.d.id)
    }
    FileDialog {
        id: picker
        title: "Vincular arquivos"
        fileMode: FileDialog.OpenFiles
        onAccepted: { for (const f of selectedFiles) Content.addFile(f.toString()) }
    }

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.margins: 1
        contentHeight: col.implicitHeight + 28
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        ColumnLayout {
            id: col
            x: 16
            y: 14
            width: flick.width - 32
            spacing: 8

            RowLayout {
                Layout.fillWidth: true
                Label2 { text: panel.isNew ? "Novo conteúdo" : "Conteúdo"; font.weight: Font.DemiBold; Layout.fillWidth: true }
                IconButton { iconName: "trash"; tip: "Excluir"; visible: !panel.isNew; onClicked: confirmDelete.open() }
                IconButton { iconName: "close"; tip: "Fechar"; onClicked: Content.close() }
            }
            AppTextField { id: title; Layout.fillWidth: true; placeholderText: "Título" }

            // Etapa e aprovação
            ColumnLayout {
                visible: !panel.isNew
                Layout.fillWidth: true
                spacing: 8
                SectionLabel { text: "Etapa de produção" }
                AppComboBox {
                    Layout.fillWidth: true
                    model: Content.stages
                    textRole: "label"
                    currentIndex: Content.stages.findIndex(s => s.id === panel.d.stage_id)
                    onActivated: (i) => Content.move(panel.d.id, Content.stages[i].id)
                }
                AppTextField { id: approvalNote; Layout.fillWidth: true; visible: panel.d.stage_code === "awaiting_approval"
                               placeholderText: "O que precisa ajustar? (opcional)" }
                RowLayout {
                    visible: panel.d.stage_code === "awaiting_approval"
                    spacing: 8
                    AppButton { text: "Aprovar"; kind: "primary"; onClicked: Content.approve(panel.d.id) }
                    AppButton { text: "Pedir ajustes"; onClicked: Content.requestChanges(panel.d.id, approvalNote.text) }
                }
            }

            SectionLabel { text: "Cliente e projeto" }
            ContentChoice { id: client; none: "Sem cliente"; entries: Content.meta.clients || [] }
            ContentChoice { id: project; none: "Sem projeto"; entries: Content.meta.projects || [] }
            ContentChoice { id: owner; none: "Sem responsável"; entries: Content.meta.people || [] }

            SectionLabel { text: "Plataforma, formato e tipo" }
            ContentChoice { id: platform; none: "Plataforma"; entries: panel.asEntries(Content.meta.platforms) }
            ContentChoice { id: format; none: "Formato"; entries: panel.asEntries(Content.meta.formats) }
            ContentChoice { id: kind; none: "Tipo de conteúdo"; entries: panel.asEntries(Content.meta.content_types) }

            SectionLabel { text: "Datas (DD/MM/AAAA, hora opcional)" }
            AppTextField { id: planned; Layout.fillWidth: true; placeholderText: "Data de planejamento" }
            AppTextField { id: publish; Layout.fillWidth: true; placeholderText: "Data de publicação" }

            SectionLabel { text: "Descrição" }
            ContentTextArea { id: description; rows: 3 }
            SectionLabel { text: "Roteiro" }
            ContentTextArea { id: script; rows: 8 }
            SectionLabel { text: "Legenda" }
            ContentTextArea { id: caption; rows: 4 }
            SectionLabel { text: "Observações" }
            ContentTextArea { id: notes; rows: 3 }

            AppButton {
                text: panel.isNew ? "Criar conteúdo" : "Salvar"
                kind: "primary"
                enabled: title.text.trim() !== ""
                onClicked: Content.save(panel.edits())
            }

            // Arquivos
            ColumnLayout {
                visible: !panel.isNew
                Layout.fillWidth: true
                spacing: 6
                SectionLabel { text: "Arquivos relacionados" }
                Repeater {
                    model: panel.d.files || []
                    RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 4
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 0
                            Label2 { Layout.fillWidth: true; text: modelData.name; font.pixelSize: Theme.fontSm }
                            Label2 { Layout.fillWidth: true; font.pixelSize: Theme.fontXs; muted: modelData.exists
                                     color: modelData.exists ? Theme.textMuted : Theme.accent
                                     text: modelData.exists ? modelData.kind_label : "Não encontrado: " + modelData.path }
                        }
                        IconButton { iconName: "documents"; tip: "Abrir"; enabled: modelData.exists
                                     onClicked: Content.openFile(modelData.path) }
                        IconButton { iconName: "folder"; tip: "Abrir pasta"; onClicked: Content.openFolder(modelData.path) }
                        IconButton { iconName: "close"; tip: "Desvincular (não apaga o arquivo)"
                                     onClicked: Content.removeFile(modelData.id) }
                    }
                }
                AppButton { text: "Escolher arquivos…"; iconName: "plus"; onClicked: picker.open() }
                AppTextField { id: newPath; Layout.fillWidth: true; placeholderText: "ou cole o caminho completo e tecle Enter"
                               onAccepted: { Content.addFile(text); text = "" } }

                SectionLabel { text: "Histórico de etapas" }
                Repeater {
                    model: panel.d.history || []
                    Label2 {
                        required property var modelData
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        font.pixelSize: Theme.fontXs
                        secondary: true
                        textFormat: Text.PlainText
                        text: panel.when(modelData.at) + " · " + (modelData.actor === "ai" ? "IA" : "você") + " · "
                              + (modelData.from_label ? modelData.from_label + " → " : "criado em ") + modelData.to_label
                              + (modelData.note ? " (" + modelData.note + ")" : "")
                    }
                }
            }
        }
    }
}
