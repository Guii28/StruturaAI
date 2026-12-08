import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Projetos: lista, kanban (arrastar muda o status), calendário (início e prazo) e detalhes.
Item {
    id: screen
    property string view: "list"   // list | kanban | calendar
    signal openChat()
    signal openContact(string id)
    signal openSpace(string id)
    readonly property var f: Org.projectFilter

    function br(iso) { return iso ? iso.split("-").reverse().join("/") : "" }

    Timer { id: searchDelay; interval: 300; onTriggered: Org.setProjectFilter("query", search.text) }

    RowLayout {
        anchors.fill: parent
        anchors.margins: 24
        anchors.topMargin: 20
        spacing: 16

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12

            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                ColumnLayout {
                    spacing: 2
                    Label2 { text: "Projetos"; font.pixelSize: Theme.fontXl; font.weight: Font.DemiBold }
                    Label2 { text: ((Org.meta.stats || {}).projects_active || 0) + " em aberto"; secondary: true
                             font.pixelSize: Theme.fontSm }
                }
                Item { Layout.fillWidth: true }
                AppTextField {
                    id: search
                    Layout.preferredWidth: 260
                    placeholderText: "Buscar projeto ou cliente…"
                    leftPadding: 34
                    onTextEdited: searchDelay.restart()
                    Icon { name: "search"; size: 16; color: Theme.textMuted
                           anchors.left: parent.left; anchors.leftMargin: 11; anchors.verticalCenter: parent.verticalCenter }
                }
                AppButton { text: "Status"; iconName: "sliders"; onClicked: stagesDialog.open() }
                AppButton { text: "Novo projeto"; kind: "primary"; iconName: "plus"; onClicked: newDialog.open() }
            }

            // filtros
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Segmented {
                    options: [{ v: "list", t: "Lista" }, { v: "kanban", t: "Kanban" }, { v: "calendar", t: "Calendário" }]
                    value: screen.view
                    onPicked: (v) => screen.view = v
                }
                Rectangle { width: 1; height: 20; color: Theme.border }
                AppComboBox {
                    Layout.preferredWidth: 150
                    model: ["Toda prioridade"].concat((Org.meta.priorities || []).map(p => p.label))
                    currentIndex: (Org.meta.priorities || []).findIndex(p => p.code === screen.f.priority) + 1
                    onActivated: (i) => Org.setProjectFilter("priority", i === 0 ? "" : Org.meta.priorities[i - 1].code)
                }
                AppComboBox {
                    Layout.preferredWidth: 170
                    model: ["Todos os espaços"].concat(Org.allSpaces.map(s => s.title))
                    currentIndex: Org.allSpaces.findIndex(s => s.id === screen.f.space_id) + 1
                    onActivated: (i) => Org.setProjectFilter("space_id", i === 0 ? "" : Org.allSpaces[i - 1].id)
                }
                PickField {
                    id: clientPick
                    Layout.preferredWidth: 180
                    types: ["organization", "person"]
                    placeholderText: screen.f.client_id ? "Cliente filtrado" : "Filtrar por cliente…"
                    onPicked: (id, title) => { Org.setProjectFilter("client_id", id); clientTag.text = title }
                }
                Tag { id: clientTag; visible: !!screen.f.client_id; text: ""; removable: true
                      onRemove: { Org.setProjectFilter("client_id", ""); text = "" } }
                Item { Layout.fillWidth: true }
                AppSwitch { text: "Concluídos"; checked: !!screen.f.include_done
                            onToggled: Org.setProjectFilter("include_done", checked) }
                AppComboBox {
                    visible: screen.view === "list"
                    Layout.preferredWidth: 150
                    readonly property var opts: [{ c: "due", t: "Por prazo" }, { c: "priority", t: "Por prioridade" },
                                                 { c: "status", t: "Por status" }, { c: "name", t: "Por nome" },
                                                 { c: "updated", t: "Mais recentes" }, { c: "start", t: "Por início" }]
                    model: opts.map(o => o.t)
                    currentIndex: Math.max(0, opts.findIndex(o => o.c === screen.f.sort))
                    onActivated: (i) => Org.setProjectFilter("sort", opts[i].c)
                }
            }
            // status
            Flow {
                Layout.fillWidth: true
                spacing: 6
                visible: screen.view !== "kanban"
                Repeater {
                    model: Org.stages
                    ChipButton {
                        required property var modelData
                        readonly property var sel: screen.f.stage_ids || []
                        text: modelData.label
                        dot: modelData.color
                        on: sel.indexOf(modelData.id) >= 0
                        onClicked: {
                            const s = sel.slice()
                            const i = s.indexOf(modelData.id)
                            if (i >= 0) s.splice(i, 1); else s.push(modelData.id)
                            Org.setProjectFilter("stage_ids", s)
                        }
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: Theme.radius
                color: "transparent"
                border.color: screen.view === "kanban" ? "transparent" : Theme.border
                clip: true

                Label2 {
                    anchors.centerIn: parent
                    width: parent.width - 80
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    visible: Org.projects.length === 0 && screen.view === "list"
                    secondary: true
                    text: "Nenhum projeto. Crie um aqui ou peça ao assistente: “cria o projeto Site novo para a Clínica Sorriso, prazo dia 20”."
                }

                StackLayout {
                    anchors.fill: parent
                    anchors.margins: 1
                    currentIndex: screen.view === "list" ? 0 : screen.view === "kanban" ? 1 : 2

                    // ---------------------------------------------------- lista
                    ListView {
                        id: list
                        clip: true
                        model: Org.projects
                        ScrollBar.vertical: ScrollBar { }
                        delegate: AbstractButton {
                            id: prow
                            required property var modelData
                            width: list.width
                            implicitHeight: 58
                            hoverEnabled: true
                            onClicked: Org.openProject(modelData.id)
                            background: Rectangle {
                                color: Org.projectId === prow.modelData.id ? Theme.selected : prow.hovered ? Theme.hover : "transparent"
                                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
                            }
                            contentItem: RowLayout {
                                spacing: 12
                                Item { implicitWidth: 4 }
                                Rectangle { implicitWidth: 10; implicitHeight: 10; radius: 5; color: prow.modelData.stage_color }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 1
                                    Label2 { Layout.fillWidth: true; text: prow.modelData.title; font.weight: Font.Medium
                                             elide: Text.ElideRight; font.strikeout: prow.modelData.is_done }
                                    Label2 {
                                        Layout.fillWidth: true
                                        muted: true
                                        font.pixelSize: Theme.fontXs
                                        elide: Text.ElideRight
                                        text: [prow.modelData.stage_label, prow.modelData.client_title,
                                               prow.modelData.responsibles.map(r => r.title).join(", "),
                                               prow.modelData.space_title].filter(x => x).join(" · ")
                                    }
                                }
                                Tag { text: prow.modelData.priority === "urgent" || prow.modelData.priority === "high"
                                            ? prow.modelData.priority_label : ""; accent: prow.modelData.priority === "urgent" }
                                Label2 {
                                    Layout.preferredWidth: 110
                                    horizontalAlignment: Text.AlignRight
                                    text: prow.modelData.due_date ? "prazo " + screen.br(prow.modelData.due_date) : ""
                                    color: prow.modelData.overdue ? Theme.attention : Theme.textSecondary
                                    font.pixelSize: Theme.fontSm
                                }
                                Item { implicitWidth: 8 }
                            }
                        }
                    }

                    // ---------------------------------------------------- kanban
                    ListView {
                        id: board
                        orientation: ListView.Horizontal
                        spacing: 10
                        clip: true
                        model: Org.kanban
                        ScrollBar.horizontal: ScrollBar { }
                        delegate: Rectangle {
                            id: column
                            required property var modelData
                            width: 250
                            height: board.height - 12
                            radius: Theme.radius
                            color: drop.containsDrag ? Theme.selected : Theme.hover
                            border.color: drop.containsDrag ? Theme.accent : "transparent"
                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: 10
                                spacing: 8
                                RowLayout {
                                    spacing: 8
                                    Rectangle { implicitWidth: 10; implicitHeight: 10; radius: 5; color: column.modelData.color }
                                    Label2 { text: column.modelData.label; font.weight: Font.DemiBold; Layout.fillWidth: true }
                                    Label2 { text: column.modelData.items.length; muted: true; font.pixelSize: Theme.fontSm }
                                }
                                ListView {
                                    id: cards
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    clip: true
                                    spacing: 8
                                    model: column.modelData.items
                                    delegate: Rectangle {
                                        id: card
                                        required property var modelData
                                        required property int index
                                        width: cards.width
                                        implicitHeight: cardCol.implicitHeight + 20
                                        radius: Theme.radiusSm
                                        color: Org.projectId === modelData.id ? Theme.selected : Theme.surface
                                        border.color: Org.projectId === modelData.id ? Theme.accent : Theme.border
                                        Drag.active: dragArea.drag.active
                                        Drag.keys: ["project"]
                                        Drag.hotSpot.x: width / 2
                                        Drag.hotSpot.y: 10
                                        property string pid: modelData.id
                                        ColumnLayout {
                                            id: cardCol
                                            anchors.fill: parent
                                            anchors.margins: 10
                                            spacing: 4
                                            Label2 { text: card.modelData.title; font.weight: Font.Medium; wrapMode: Text.WordWrap
                                                     Layout.fillWidth: true }
                                            Label2 { text: card.modelData.client_title; muted: true; font.pixelSize: Theme.fontXs
                                                     visible: text !== "" }
                                            RowLayout {
                                                spacing: 6
                                                Tag { text: card.modelData.priority === "urgent" || card.modelData.priority === "high"
                                                            ? card.modelData.priority_label : ""; accent: card.modelData.priority === "urgent" }
                                                Label2 { text: card.modelData.due_date ? screen.br(card.modelData.due_date) : ""
                                                         font.pixelSize: Theme.fontXs
                                                         color: card.modelData.overdue ? Theme.attention : Theme.textMuted }
                                            }
                                        }
                                        MouseArea {
                                            id: dragArea
                                            anchors.fill: parent
                                            drag.target: card
                                            drag.axis: Drag.XAndYAxis
                                            onClicked: Org.openProject(card.modelData.id)
                                            onReleased: {
                                                const target = card.Drag.target
                                                card.Drag.drop()
                                                card.x = 0
                                                card.y = card.index * 0   // a lista reposiciona
                                                if (!target) cards.forceLayout()
                                            }
                                        }
                                        states: State {
                                            when: dragArea.drag.active
                                            ParentChange { target: card; parent: screen }
                                            PropertyChanges { card.z: 100; card.opacity: 0.9 }
                                        }
                                    }
                                }
                            }
                            DropArea {
                                id: drop
                                anchors.fill: parent
                                keys: ["project"]
                                onDropped: (ev) => {
                                    const local = cards.mapFromItem(drop, ev.x, ev.y)
                                    let pos = cards.indexAt(10, local.y + cards.contentY)
                                    if (pos < 0) pos = column.modelData.items.length
                                    Org.moveProject(ev.source.pid, column.modelData.id, pos)
                                }
                            }
                        }
                    }

                    // ---------------------------------------------------- calendário
                    ColumnLayout {
                        spacing: 8
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.margins: 12
                            spacing: 8
                            IconButton { iconName: "chevron-down"; rotation: 90; tip: "Mês anterior"; onClicked: Org.shiftMonth(-1) }
                            Label2 { text: Org.calendarTitle; font.pixelSize: Theme.fontLg; font.weight: Font.DemiBold }
                            IconButton { iconName: "chevron-down"; rotation: -90; tip: "Próximo mês"; onClicked: Org.shiftMonth(1) }
                            AppButton { text: "Hoje"; kind: "ghost"; implicitHeight: 28; onClicked: Org.thisMonth() }
                            Item { Layout.fillWidth: true }
                            Rectangle { implicitWidth: 10; implicitHeight: 10; radius: 2; color: Theme.textMuted }
                            Label2 { text: "início"; muted: true; font.pixelSize: Theme.fontXs }
                            Rectangle { implicitWidth: 10; implicitHeight: 10; radius: 5; color: Theme.accent }
                            Label2 { text: "prazo"; muted: true; font.pixelSize: Theme.fontXs }
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            Layout.leftMargin: 12
                            Layout.rightMargin: 12
                            columns: 7
                            columnSpacing: 4
                            Repeater {
                                model: ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
                                Label2 { required property var modelData; text: modelData; muted: true; font.pixelSize: Theme.fontXs
                                         Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter }
                            }
                        }
                        GridLayout {
                            id: monthGrid
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.margins: 12
                            Layout.topMargin: 0
                            columns: 7
                            rowSpacing: 4
                            columnSpacing: 4
                            Repeater {
                                model: Org.calendarDays
                                Rectangle {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    Layout.preferredWidth: 10
                                    Layout.preferredHeight: 10
                                    radius: Theme.radiusSm
                                    color: modelData.today ? Theme.accentSoft : "transparent"
                                    border.color: Theme.border
                                    opacity: modelData.inMonth ? 1 : 0.45
                                    clip: true
                                    ColumnLayout {
                                        anchors.fill: parent
                                        anchors.margins: 6
                                        spacing: 3
                                        Label2 { text: modelData.day; font.pixelSize: Theme.fontXs
                                                 font.weight: modelData.today ? Font.DemiBold : Font.Normal }
                                        Repeater {
                                            model: modelData.items
                                            AbstractButton {
                                                required property var modelData
                                                Layout.fillWidth: true
                                                implicitHeight: 20
                                                onClicked: Org.openProject(modelData.id)
                                                background: Rectangle { radius: 4; color: Theme.hover }
                                                contentItem: RowLayout {
                                                    spacing: 4
                                                    Rectangle { implicitWidth: 7; implicitHeight: 7
                                                                radius: modelData.kind === "due" ? 4 : 1
                                                                color: modelData.kind === "due" ? Theme.accent : Theme.textMuted }
                                                    Label2 { text: modelData.title; font.pixelSize: Theme.fontXs; elide: Text.ElideRight
                                                             Layout.fillWidth: true; font.strikeout: modelData.done }
                                                }
                                            }
                                        }
                                        Item { Layout.fillHeight: true }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        Rectangle {
            visible: Org.projectId !== "" && Org.project.project !== undefined
            Layout.preferredWidth: 420
            Layout.fillHeight: true
            radius: Theme.radius
            color: "transparent"
            border.color: Theme.border
            ProjectDetail {
                anchors.fill: parent
                anchors.margins: 1
                onOpenChat: screen.openChat()
                onOpenContact: (id) => screen.openContact(id)
                onOpenSpace: (id) => screen.openSpace(id)
            }
        }
    }

    FormDialog {
        id: newDialog
        title: "Novo projeto"
        acceptText: "Criar"
        canAccept: npName.text.trim() !== ""
        property string clientId: ""
        property string clientTitle: ""
        onOpened: { npName.text = ""; npDesc.text = ""; clientId = ""; clientTitle = ""; npStart.iso = ""; npDue.iso = ""
                    npPrio.currentIndex = 1; npStage.currentIndex = 0
                    npSpace.currentIndex = Org.allSpaces.findIndex(s => s.id === screen.f.space_id) + 1
                    npName.forceActiveFocus() }
        onAccepted: Org.createProject({ title: npName.text, description: npDesc.text, client_id: clientId,
                                        priority: Org.meta.priorities[npPrio.currentIndex].code,
                                        stage_id: Org.stages[npStage.currentIndex].id,
                                        start_date: npStart.iso, due_date: npDue.iso,
                                        space_id: npSpace.currentIndex > 0 ? Org.allSpaces[npSpace.currentIndex - 1].id : "" })
        AppTextField { id: npName; Layout.fillWidth: true; placeholderText: "Nome do projeto" }
        AppTextField { id: npDesc; Layout.fillWidth: true; placeholderText: "Descrição (opcional)" }
        RowLayout {
            Layout.fillWidth: true
            PickField { Layout.fillWidth: true; types: ["organization", "person"]
                        placeholderText: newDialog.clientTitle ? "Cliente: " + newDialog.clientTitle : "Cliente (opcional)"
                        onPicked: (id, title) => { newDialog.clientId = id; newDialog.clientTitle = title } }
        }
        RowLayout {
            Layout.fillWidth: true
            AppComboBox { id: npStage; Layout.fillWidth: true; model: Org.stages; textRole: "label" }
            AppComboBox { id: npPrio; Layout.fillWidth: true; model: Org.meta.priorities || []; textRole: "label" }
        }
        RowLayout {
            Layout.fillWidth: true
            Label2 { text: "Início"; secondary: true; font.pixelSize: Theme.fontSm }
            DateField { id: npStart; Layout.fillWidth: true; onDateEdited: (v) => iso = v }
            Label2 { text: "Prazo"; secondary: true; font.pixelSize: Theme.fontSm }
            DateField { id: npDue; Layout.fillWidth: true; onDateEdited: (v) => iso = v }
        }
        AppComboBox { id: npSpace; Layout.fillWidth: true; model: ["Sem espaço"].concat(Org.allSpaces.map(s => s.title)) }
    }

    FormDialog {
        id: stagesDialog
        title: "Status dos projetos"
        acceptText: "Fechar"
        width: 520
        Label2 { text: "Renomeie, mude a cor ou a ordem. Ao remover um status, os projetos nele vão para outro."
                 secondary: true; font.pixelSize: Theme.fontSm; wrapMode: Text.WordWrap; Layout.fillWidth: true }
        Repeater {
            model: Org.stages
            RowLayout {
                required property var modelData
                required property int index
                Layout.fillWidth: true
                spacing: 6
                Rectangle { implicitWidth: 14; implicitHeight: 14; radius: 7; color: modelData.color }
                AppTextField { Layout.fillWidth: true; text: modelData.label
                               onEditingFinished: if (text.trim() !== "" && text !== modelData.label)
                                                      Org.updateStage(modelData.id, { label: text }) }
                AppSwitch { text: "Final"; checked: modelData.is_terminal
                            onToggled: Org.updateStage(modelData.id, { is_terminal: checked }) }
                IconButton { iconName: "chevron-down"; rotation: 180; iconSize: 14; tip: "Subir"; enabled: index > 0
                             onClicked: { const ids = Org.stages.map(s => s.id); ids.splice(index - 1, 0, ids.splice(index, 1)[0])
                                          Org.reorderStages(ids) } }
                IconButton { iconName: "trash"; iconSize: 14; tip: "Remover"; enabled: Org.stages.length > 1
                             onClicked: { removeStage.stage = modelData; removeStage.open() } }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            AppTextField { id: newStage; Layout.fillWidth: true; placeholderText: "Novo status"
                           onAccepted: { if (text.trim()) Org.createStage(text, ""); text = "" } }
            AppButton { text: "Adicionar"; onClicked: newStage.accepted() }
        }
    }

    FormDialog {
        id: removeStage
        property var stage: ({})
        title: "Remover o status “" + (stage.label || "") + "”"
        acceptText: "Remover"
        Label2 { text: "Para onde vão os projetos que estão nele?"; secondary: true }
        AppComboBox { id: moveTo; Layout.fillWidth: true
                      model: Org.stages.filter(s => s.id !== removeStage.stage.id).map(s => s.label) }
        onAccepted: Org.archiveStage(stage.id, Org.stages.filter(s => s.id !== stage.id)[moveTo.currentIndex].id)
    }
}
