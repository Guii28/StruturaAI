import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Painel de detalhes de um item da memória: edição, apelidos, informações, relações, origem e histórico.
Rectangle {
    id: panel
    readonly property var d: Memory.detail
    readonly property var node: d.node || ({})
    readonly property bool isFact: node.type === "memory"
    readonly property var mem: d.memory || ({})
    color: Theme.surface
    radius: Theme.radius
    border.color: Theme.border

    function actorText(a) { return a === "user" ? "você" : "IA" }
    function when(iso) {
        if (!iso) return ""
        const dt = new Date(iso)
        return dt.toLocaleDateString(Qt.locale("pt_BR"), "dd/MM/yyyy") + " " + dt.toLocaleTimeString(Qt.locale("pt_BR"), "HH:mm")
    }
    function historyText(h) {
        const what = h.table === "alias" ? "apelido" : h.table === "edge" ? "relação" : h.table === "memory_item" ? "informação" : "cadastro"
        const verb = h.op === "insert" ? "criou" : h.op === "delete" ? "removeu" : "alterou"
        let extra = ""
        if (h.after && h.after.merged) extra = ": mesclou “" + h.after.merged + "”"
        else if (h.after && h.after.title) extra = ": “" + h.after.title + "”"
        else if (h.after && h.after.alias) extra = ": “" + h.after.alias + "”"
        else if (h.before && h.before.alias) extra = ": “" + h.before.alias + "”"
        else if (h.after && h.after.text) extra = ": “" + h.after.text + "”"
        else if (h.after && h.after.status) extra = " (" + ({ active: "aceita", rejected: "recusada", superseded: "substituída" }[h.after.status] || h.after.status) + ")"
        return (h.actor === "user" ? "Você " : "A IA ") + verb + " " + what + extra
    }

    ConfirmDialog {
        id: confirmDelete
        title: panel.isFact ? "Excluir esta informação?" : "Excluir “" + (panel.node.title || "") + "”?"
        message: panel.isFact ? "Ela deixa de ser usada pela IA. Você pode desfazer no histórico de ações."
                              : "As informações e relações deste cadastro também saem da memória. Você pode desfazer no histórico de ações."
        confirmText: "Excluir"
        onConfirmed: Memory.deleteNode(panel.node.id)
    }

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.margins: 1
        contentHeight: col.implicitHeight + 32
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        ColumnLayout {
            id: col
            x: 18
            y: 16
            width: flick.width - 36
            spacing: 14

            // Cabeçalho
            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Rectangle {
                    implicitWidth: 34; implicitHeight: 34; radius: 17
                    color: Theme.accentSoft
                    Icon { anchors.centerIn: parent; name: panel.node.icon || "hash"; size: 18; color: Theme.accent }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    Label2 {
                        text: panel.isFact ? (panel.mem.kind_label || "Informação") : (panel.node.type_label || "")
                        muted: true; font.pixelSize: Theme.fontXs
                    }
                    Label2 {
                        visible: panel.isFact
                        text: panel.mem.subject_title ? "Sobre " + panel.mem.subject_title : "Sobre você"
                        font.weight: Font.DemiBold
                    }
                }
                IconButton { iconName: "graph"; tip: "Ver no grafo"; visible: !panel.isFact
                             onClicked: Memory.focus(panel.node.id) }
                IconButton { iconName: "trash"; tip: "Excluir"; onClicked: confirmDelete.open() }
                IconButton { iconName: "close"; tip: "Fechar"; onClicked: Memory.select("") }
            }

            // Nome (cadastros)
            AppTextField {
                id: titleField
                visible: !panel.isFact
                Layout.fillWidth: true
                text: panel.node.title || ""
                font.pixelSize: Theme.fontLg
                font.weight: Font.DemiBold
                onEditingFinished: if (text.trim() !== "" && text !== panel.node.title)
                                       Memory.updateNode(panel.node.id, { title: text })
            }

            // Texto (informação)
            Rectangle {
                visible: panel.isFact
                Layout.fillWidth: true
                implicitHeight: factText.implicitHeight + 16
                radius: Theme.radius
                color: "transparent"
                border.color: factText.activeFocus ? Theme.accent : Theme.border
                TextArea {
                    id: factText
                    anchors.fill: parent
                    anchors.margins: 2
                    text: panel.mem.text || ""
                    wrapMode: TextArea.Wrap
                    font.family: Theme.font
                    font.pixelSize: Theme.fontMd
                    color: Theme.text
                    background: null
                    onActiveFocusChanged: if (!activeFocus && text.trim() !== "" && text !== panel.mem.text)
                                              Memory.updateFact(panel.node.id, text)
                }
            }

            // Estado da informação
            Flow {
                Layout.fillWidth: true
                spacing: 6
                visible: panel.isFact
                Tag { text: ({ active: "Em uso", suggested: "Sugerida pela IA", superseded: "Versão antiga",
                               rejected: "Recusada" })[panel.mem.status] || ""
                      accent: panel.mem.status === "suggested" }
                Tag { visible: (panel.mem.locked_fields || []).length > 0; text: "Corrigida por você"; icon: "lock" }
                Tag { visible: panel.mem.verified === true && (panel.mem.locked_fields || []).length === 0
                      text: "Confirmada"; icon: "check" }
                Tag { visible: (panel.mem.reinforced || 0) > 0; text: "Repetida " + panel.mem.reinforced + "×" }
                Tag { visible: !!panel.mem.event_date; text: "Data: " + (panel.mem.event_date || "") }
            }
            RowLayout {
                visible: panel.isFact && panel.mem.status === "suggested"
                spacing: 8
                AppButton { text: "Aceitar"; kind: "primary"; onClicked: Memory.reviewFact(panel.node.id, true) }
                AppButton { text: "Recusar"; onClicked: Memory.reviewFact(panel.node.id, false) }
            }
            AppButton {
                visible: panel.isFact && !!panel.mem.subject_id
                text: "Abrir " + (panel.mem.subject_title || "")
                kind: "ghost"
                iconName: "link"
                onClicked: Memory.select(panel.mem.subject_id)
            }

            // Descrição
            ColumnLayout {
                visible: !panel.isFact
                Layout.fillWidth: true
                spacing: 6
                SectionLabel { text: "Descrição" }
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: Math.max(64, summary.implicitHeight + 12)
                    radius: Theme.radius
                    color: "transparent"
                    border.color: summary.activeFocus ? Theme.accent : Theme.border
                    TextArea {
                        id: summary
                        anchors.fill: parent
                        anchors.margins: 2
                        text: panel.node.summary || ""
                        placeholderText: "Quem é, o que faz, como se relaciona com você…"
                        placeholderTextColor: Theme.textMuted
                        wrapMode: TextArea.Wrap
                        font.family: Theme.font
                        font.pixelSize: Theme.fontMd
                        color: Theme.text
                        background: null
                        onActiveFocusChanged: if (!activeFocus && text !== (panel.node.summary || ""))
                                                  Memory.updateNode(panel.node.id, { summary: text })
                    }
                }
                Label2 {
                    visible: (panel.node.locked_fields || []).length > 0
                    text: "Os campos que você corrigiu não são mais alterados pela IA."
                    muted: true; font.pixelSize: Theme.fontXs; wrapMode: Text.WordWrap; Layout.fillWidth: true
                }
            }

            // Apelidos
            ColumnLayout {
                visible: !panel.isFact
                Layout.fillWidth: true
                spacing: 6
                SectionLabel { text: "Também chamado de" }
                Flow {
                    Layout.fillWidth: true
                    spacing: 6
                    Repeater {
                        model: panel.d.aliases || []
                        Tag {
                            required property var modelData
                            text: modelData
                            removable: true
                            onRemove: Memory.removeAlias(panel.node.id, modelData)
                        }
                    }
                    AppTextField {
                        id: aliasField
                        width: 150
                        implicitHeight: 28
                        font.pixelSize: Theme.fontSm
                        placeholderText: "+ apelido"
                        onAccepted: { Memory.addAlias(panel.node.id, text); text = "" }
                    }
                }
            }

            // Informações sobre o cadastro
            ColumnLayout {
                visible: !panel.isFact
                Layout.fillWidth: true
                spacing: 6
                SectionLabel { text: "Informações" }
                Repeater {
                    model: (panel.d.facts || []).filter(f => f.status !== "rejected")
                    FactRow {
                        required property var modelData
                        Layout.fillWidth: true
                        fact: modelData
                    }
                }
                Label2 {
                    visible: (panel.d.facts || []).length === 0
                    text: "Nenhuma informação ainda."
                    muted: true; font.pixelSize: Theme.fontSm
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    AppComboBox {
                        id: kindBox
                        Layout.preferredWidth: 130
                        model: Memory.kinds
                        textRole: "label"
                        currentIndex: 0
                    }
                    AppTextField {
                        id: newFact
                        Layout.fillWidth: true
                        placeholderText: "Adicionar informação…"
                        onAccepted: {
                            Memory.createFact(panel.node.id, Memory.kinds[kindBox.currentIndex].code, text)
                            text = ""
                        }
                    }
                }
            }

            // Relações
            ColumnLayout {
                visible: !panel.isFact
                Layout.fillWidth: true
                spacing: 6
                SectionLabel { text: "Relações" }
                Repeater {
                    model: panel.d.relations || []
                    RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 6
                        Label2 { text: modelData.label; secondary: true; font.pixelSize: Theme.fontSm
                                 Layout.alignment: Qt.AlignVCenter }
                        Label2 {
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignVCenter
                            text: modelData.other_title
                            font.weight: Font.Medium
                            color: relHover.hovered ? Theme.accent : Theme.text
                            HoverHandler { id: relHover; cursorShape: Qt.PointingHandCursor }
                            TapHandler { onTapped: Memory.select(modelData.other_id) }
                        }
                        Label2 { text: modelData.created_by === "ai" ? "IA" : ""; muted: true; font.pixelSize: Theme.fontXs }
                        IconButton { iconName: "close"; iconSize: 13; implicitWidth: 24; implicitHeight: 24
                                     tip: "Remover relação"; onClicked: Memory.removeRelation(modelData.id) }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    AppComboBox {
                        id: relBox
                        onModelChanged: currentIndex = -1
                        Component.onCompleted: currentIndex = -1
                        Layout.preferredWidth: 150
                        model: Memory.relationTypes
                        textRole: "label"
                        placeholder: "Relação"
                        currentIndex: -1
                    }
                    AppComboBox {
                        id: targetBox
                        onModelChanged: currentIndex = -1
                        Component.onCompleted: currentIndex = -1
                        Layout.fillWidth: true
                        model: Memory.items.filter(n => n.id !== panel.node.id)
                        textRole: "title"
                        placeholder: "Com…"
                        currentIndex: -1
                    }
                    IconButton {
                        iconName: "plus"
                        tip: "Adicionar relação"
                        enabled: relBox.currentIndex >= 0 && targetBox.currentIndex >= 0
                        onClicked: {
                            Memory.addRelation(panel.node.id, Memory.relationTypes[relBox.currentIndex].code,
                                               targetBox.model[targetBox.currentIndex].id)
                            relBox.currentIndex = -1; targetBox.currentIndex = -1
                        }
                    }
                }
            }

            // Origem
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                visible: (panel.d.provenance || []).length > 0
                SectionLabel { text: "De onde veio" }
                Repeater {
                    model: panel.d.provenance || []
                    AbstractButton {
                        required property var modelData
                        Layout.fillWidth: true
                        implicitHeight: srcCol.implicitHeight + 14
                        hoverEnabled: true
                        enabled: !modelData.conversation_deleted
                        onClicked: Memory.openConversation(modelData.conversation_id)
                        background: Rectangle { radius: Theme.radiusSm; color: parent.hovered ? Theme.hover : Theme.selected }
                        contentItem: ColumnLayout {
                            id: srcCol
                            spacing: 2
                            Label2 { Layout.fillWidth: true; leftPadding: 10; rightPadding: 10
                                     text: modelData.conversation_title + (modelData.conversation_deleted ? " (conversa excluída)" : "")
                                     font.pixelSize: Theme.fontXs; font.weight: Font.Medium; secondary: true }
                            Label2 { Layout.fillWidth: true; leftPadding: 10; rightPadding: 10
                                     text: "“" + modelData.text + "”"; wrapMode: Text.WordWrap; maximumLineCount: 3
                                     font.pixelSize: Theme.fontSm }
                        }
                    }
                }
            }

            // Histórico
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                SectionLabel { text: "Histórico" }
                Repeater {
                    model: (panel.d.history || []).slice(0, 15)
                    RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 8
                        Label2 { text: panel.when(modelData.at); muted: true; font.pixelSize: Theme.fontXs
                                 Layout.preferredWidth: 92 }
                        Label2 { Layout.fillWidth: true; text: panel.historyText(modelData); font.pixelSize: Theme.fontXs
                                 secondary: true; wrapMode: Text.WordWrap; maximumLineCount: 2 }
                    }
                }
            }
        }
    }
}
