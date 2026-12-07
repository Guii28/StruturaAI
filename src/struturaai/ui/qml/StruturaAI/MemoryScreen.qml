import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Memória: grafo de conhecimento, lista, busca híbrida, revisão de sugestões da IA e edição.
Item {
    id: screen
    property string mode: "graph"   // graph | list | review
    readonly property bool searchingMode: Memory.query !== ""

    Timer { id: searchDelay; interval: 350; onTriggered: Memory.search(searchField.text) }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 24
        anchors.topMargin: 20
        spacing: 12

        // Cabeçalho
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            ColumnLayout {
                spacing: 2
                Label2 { text: "Memória"; font.pixelSize: Theme.fontXl; font.weight: Font.DemiBold }
                Label2 { text: Memory.summary; secondary: true; font.pixelSize: Theme.fontSm }
            }
            Item { Layout.fillWidth: true }
            AppTextField {
                id: searchField
                Layout.preferredWidth: 340
                placeholderText: "Buscar por nome, assunto ou significado…"
                leftPadding: 34
                onTextEdited: searchDelay.restart()
                Keys.onEscapePressed: { text = ""; Memory.search("") }
                Icon { name: "search"; size: 16; color: Theme.textMuted
                       anchors.left: parent.left; anchors.leftMargin: 11; anchors.verticalCenter: parent.verticalCenter }
            }
            AppButton {
                text: "Novo"
                kind: "primary"
                iconName: "plus"
                onClicked: newDialog.open()
            }
        }

        // Barra de visualização
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Segmented {
                options: [{ v: "graph", t: "Grafo" }, { v: "list", t: "Lista" },
                          { v: "review", t: Memory.reviewCount > 0 ? "Revisar (" + Memory.reviewCount + ")" : "Revisar" }]
                value: screen.mode
                accentValue: Memory.reviewCount > 0 ? "review" : ""
                onPicked: (v) => screen.mode = v
            }
            Rectangle { width: 1; height: 20; color: Theme.border; visible: screen.mode !== "review" }
            Repeater {
                model: screen.mode !== "review" ? Memory.types : []
                AbstractButton {
                    id: chip
                    required property var modelData
                    readonly property bool on: Memory.typeFilter.indexOf(modelData.code) >= 0
                    implicitHeight: 28
                    implicitWidth: chipRow.implicitWidth + 18
                    hoverEnabled: true
                    onClicked: Memory.toggleType(modelData.code)
                    background: Rectangle { radius: 14; color: chip.on ? Theme.accentSoft : chip.hovered ? Theme.hover : "transparent"
                                            border.color: chip.on ? "transparent" : Theme.border }
                    contentItem: Item {
                        Row {
                            id: chipRow
                            anchors.centerIn: parent
                            spacing: 6
                            Icon { name: chip.modelData.icon; size: 13; anchors.verticalCenter: parent.verticalCenter
                                   color: chip.on ? Theme.accent : Theme.textSecondary }
                            Label2 { text: chip.modelData.label; font.pixelSize: Theme.fontSm; anchors.verticalCenter: parent.verticalCenter
                                     color: chip.on ? Theme.accent : Theme.textSecondary }
                        }
                    }
                }
            }
            Item { Layout.fillWidth: true }
            RowLayout {
                visible: screen.mode === "graph" && Memory.center !== ""
                spacing: 8
                Label2 { text: "Vizinhança"; secondary: true; font.pixelSize: Theme.fontSm }
                Segmented {
                    options: [{ v: "1", t: "1 nível" }, { v: "2", t: "2 níveis" }]
                    value: String(Memory.depth)
                    onPicked: (v) => Memory.setDepth(parseInt(v))
                }
                AppButton { text: "Visão geral"; kind: "ghost"; implicitHeight: 30; onClicked: Memory.overview() }
            }
            Label2 {
                readonly property var idx: (Memory.stats.index || {})
                text: idx.model ? "Busca por significado: " + idx.model.split(":")[0]
                                  + (idx.total > idx.indexed ? " · indexando " + idx.indexed + "/" + idx.total : "")
                                : "Busca por significado desligada: nenhum modelo de embeddings no Ollama"
                muted: true
                font.pixelSize: Theme.fontXs
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: Theme.radius
                color: "transparent"
                border.color: Theme.border
                clip: true

                StackLayout {
                    anchors.fill: parent
                    anchors.margins: 1
                    currentIndex: screen.searchingMode ? 3 : screen.mode === "graph" ? 0 : screen.mode === "list" ? 1 : 2

                    GraphView { }

                    // Lista
                    ListView {
                        id: list
                        clip: true
                        model: Memory.items
                        spacing: 0
                        ScrollBar.vertical: ScrollBar { }
                        delegate: NodeRow {
                            required property var modelData
                            width: list.width
                            iconName: modelData.icon
                            title: modelData.title
                            subtitle: modelData.type_label + (modelData.summary ? " · " + modelData.summary : "")
                            badge: modelData.created_by === "ai" && !modelData.verified ? "aprendido na conversa" : ""
                            selected: Memory.selectedId === modelData.id
                            onClicked: Memory.select(modelData.id)
                        }
                        Label2 {
                            anchors.centerIn: parent
                            visible: list.count === 0
                            text: "Nenhum cadastro ainda."
                            muted: true
                        }
                    }

                    // Revisão
                    Flickable {
                        id: reviewFlick
                        clip: true
                        contentHeight: reviewCol.implicitHeight + 32
                        ScrollBar.vertical: ScrollBar { }
                        ColumnLayout {
                            id: reviewCol
                            x: 20; y: 16
                            width: reviewFlick.width - 40
                            spacing: 10
                            Label2 {
                                visible: Memory.reviewCount === 0
                                Layout.fillWidth: true
                                wrapMode: Text.WordWrap
                                text: "Nada para revisar. Aqui aparecem cadastros que podem ser a mesma pessoa ou empresa e informações que a IA sugeriu (por exemplo, quando contradizem algo que você corrigiu ou quando a permissão “Salvar memórias” está em Confirmar)."
                                secondary: true
                            }
                            SectionLabel { visible: Memory.suggestions.length > 0; text: "Podem ser a mesma coisa" }
                            Repeater {
                                model: Memory.suggestions
                                Rectangle {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    implicitHeight: 64
                                    radius: Theme.radius
                                    color: "transparent"
                                    border.color: Theme.border
                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.margins: 12
                                        spacing: 10
                                        Icon { name: "merge"; size: 18; color: Theme.textSecondary }
                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            spacing: 2
                                            Label2 { text: "“" + modelData.title_a + "” e “" + modelData.title_b + "”"; font.weight: Font.Medium
                                                     Layout.fillWidth: true }
                                            Label2 { text: modelData.reason; muted: true; font.pixelSize: Theme.fontXs; Layout.fillWidth: true }
                                        }
                                        AppButton { text: "Manter “" + modelData.title_a + "”"; implicitHeight: 30
                                                    onClicked: Memory.merge(modelData.node_a, modelData.node_b) }
                                        AppButton { text: "Manter “" + modelData.title_b + "”"; implicitHeight: 30
                                                    onClicked: Memory.merge(modelData.node_b, modelData.node_a) }
                                        AppButton { text: "São diferentes"; kind: "ghost"; implicitHeight: 30
                                                    onClicked: Memory.dismissSuggestion(modelData.id) }
                                    }
                                }
                            }
                            SectionLabel { visible: Memory.review.length > 0; text: "Informações sugeridas pela IA" }
                            Repeater {
                                model: Memory.review
                                ColumnLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Label2 { text: modelData.subject_title ? "Sobre " + modelData.subject_title : "Sobre você"
                                             font.pixelSize: Theme.fontXs; muted: true }
                                    FactRow { Layout.fillWidth: true; fact: modelData }
                                }
                            }
                        }
                    }

                    // Resultados da busca
                    ListView {
                        id: results
                        clip: true
                        model: Memory.results
                        ScrollBar.vertical: ScrollBar { }
                        header: Label2 {
                            width: results.width
                            padding: 12
                            text: Memory.searching ? "Buscando…"
                                  : Memory.results.length === 0 ? "Nada encontrado para “" + Memory.query + "”."
                                  : Memory.results.length + " resultado(s) para “" + Memory.query + "”"
                            muted: true
                            font.pixelSize: Theme.fontSm
                        }
                        delegate: NodeRow {
                            required property var modelData
                            width: results.width
                            iconName: modelData.icon
                            title: modelData.type === "memory" ? modelData.text : modelData.title
                            subtitle: modelData.type === "memory"
                                      ? modelData.title + (modelData.subject_title ? " · sobre " + modelData.subject_title : " · sobre você")
                                      : modelData.type_label + (modelData.text ? " · " + modelData.text : "")
                            badge: modelData.why.indexOf("significado") >= 0 && modelData.why.indexOf("texto") < 0
                                   && modelData.why.indexOf("nome") < 0 ? "pelo significado" : ""
                            selected: Memory.selectedId === modelData.id
                            onClicked: Memory.select(modelData.id)
                        }
                    }
                }
            }

            MemoryDetail {
                visible: Memory.selectedId !== "" && Memory.detail.node !== undefined
                Layout.preferredWidth: 380
                Layout.fillHeight: true
            }
        }
    }

    // Novo cadastro ou informação
    Popup {
        id: newDialog
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: 460
        modal: true
        padding: 24
        Overlay.modal: Rectangle { color: Theme.overlay }
        background: Rectangle { radius: Theme.radiusLg; color: Theme.raised; border.color: Theme.border }
        onOpened: { newTitle.text = ""; newSummary.text = ""; newTitle.forceActiveFocus() }
        readonly property var options: Memory.types.concat([{ code: "fact", label: "Informação sobre você", icon: "note" }])
        contentItem: ColumnLayout {
            spacing: 12
            Label2 { text: "Adicionar à memória"; font.pixelSize: Theme.fontLg; font.weight: Font.DemiBold }
            AppComboBox {
                id: newType
                Layout.fillWidth: true
                model: newDialog.options
                textRole: "label"
                currentIndex: 0
            }
            AppTextField {
                id: newTitle
                Layout.fillWidth: true
                placeholderText: newDialog.options[newType.currentIndex]?.code === "fact"
                                 ? "Ex.: Prefiro reuniões depois das 10h." : "Nome"
                onAccepted: create.clicked()
            }
            AppTextField {
                id: newSummary
                visible: newDialog.options[newType.currentIndex]?.code !== "fact"
                Layout.fillWidth: true
                placeholderText: "Descrição (opcional)"
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                spacing: 8
                AppButton { text: "Cancelar"; kind: "ghost"; onClicked: newDialog.close() }
                AppButton {
                    id: create
                    text: "Adicionar"
                    kind: "primary"
                    enabled: newTitle.text.trim() !== ""
                    onClicked: {
                        const code = newDialog.options[newType.currentIndex].code
                        if (code === "fact") Memory.createFact("", "preference", newTitle.text)
                        else Memory.createEntity(code, newTitle.text, newSummary.text)
                        newDialog.close()
                    }
                }
            }
        }
    }
}
