import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Setores e espaços: cada cliente, empresa ou projeto pode ter um espaço próprio com conversas,
// memórias, pessoas e projetos. Conversar dentro do espaço faz a IA priorizar aquele contexto.
Item {
    id: screen
    signal openChat()
    signal openContact(string id)
    signal openProject(string id)

    RowLayout {
        anchors.fill: parent
        anchors.margins: 24
        anchors.topMargin: 20
        spacing: 16

        // ---------------------------------------------------------------- setores
        ColumnLayout {
            Layout.preferredWidth: 230
            Layout.fillHeight: true
            spacing: 8
            Label2 { text: "Setores"; font.pixelSize: Theme.fontXl; font.weight: Font.DemiBold }
            Label2 { text: (Org.meta.stats || {}).spaces + " espaços"; secondary: true; font.pixelSize: Theme.fontSm
                     visible: Org.meta.stats !== undefined }
            Item { implicitHeight: 4 }
            NodeRow {
                Layout.fillWidth: true
                implicitHeight: 40
                iconName: "sectors"
                title: "Todos os espaços"
                selected: Org.sectorFilter === "*"
                onClicked: Org.setSectorFilter("*")
            }
            ListView {
                id: sectorList
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: Org.sectors
                delegate: NodeRow {
                    id: srow
                    required property var modelData
                    width: sectorList.width
                    implicitHeight: 44
                    iconName: modelData.icon || "folder"
                    title: modelData.name
                    subtitle: modelData.spaces + (modelData.spaces === 1 ? " espaço" : " espaços")
                    selected: Org.sectorFilter === modelData.id
                    onClicked: Org.setSectorFilter(modelData.id)
                    TapHandler { acceptedButtons: Qt.RightButton; onTapped: { sectorMenu.sector = srow.modelData; sectorMenu.popup() } }
                }
                footer: NodeRow {
                    width: sectorList.width
                    implicitHeight: 40
                    iconName: "more"
                    title: "Sem setor"
                    selected: Org.sectorFilter === ""
                    onClicked: Org.setSectorFilter("")
                }
            }
            // sugestões da especificação, só enquanto não há setores
            ColumnLayout {
                visible: Org.sectors.length === 0 && (Org.meta.suggested_sectors || []).length > 0
                Layout.fillWidth: true
                spacing: 6
                Label2 { text: "Comece com setores sugeridos:"; secondary: true; font.pixelSize: Theme.fontSm
                         wrapMode: Text.WordWrap; Layout.fillWidth: true }
                Flow {
                    Layout.fillWidth: true
                    spacing: 6
                    Repeater {
                        model: Org.meta.suggested_sectors || []
                        Tag { required property var modelData; text: modelData }
                    }
                }
                AppButton { text: "Criar estes setores"; onClicked: Org.createSectors(Org.meta.suggested_sectors) }
            }
            AppButton { Layout.fillWidth: true; text: "Novo setor"; iconName: "plus"; onClicked: sectorDialog.openFor(null) }
        }

        Rectangle { Layout.fillHeight: true; implicitWidth: 1; color: Theme.border }

        // ---------------------------------------------------------------- espaços
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12
            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Label2 {
                    Layout.fillWidth: true
                    text: Org.sectorFilter === "*" ? "Todos os espaços" : Org.sectorFilter === "" ? "Espaços sem setor"
                          : ((Org.sectors.find(s => s.id === Org.sectorFilter) || {}).name || "")
                    font.pixelSize: Theme.fontLg
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
                AppButton { text: "Novo espaço"; kind: "primary"; iconName: "plus"; onClicked: spaceDialog.open() }
            }

            // sugestões de espaço vindas das conversas
            Rectangle {
                Layout.fillWidth: true
                visible: Org.spaceSuggestions.length > 0
                implicitHeight: sugCol.implicitHeight + 24
                radius: Theme.radius
                color: Theme.accentSoft
                ColumnLayout {
                    id: sugCol
                    anchors.fill: parent
                    anchors.margins: 12
                    spacing: 8
                    RowLayout {
                        spacing: 8
                        Icon { name: "sparkle"; size: 16; color: Theme.accent }
                        Label2 { text: "A IA percebeu clientes ou projetos novos nas conversas. Criar um espaço para eles?"
                                 font.weight: Font.Medium; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                    }
                    Repeater {
                        model: Org.spaceSuggestions
                        RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            spacing: 8
                            Label2 { text: modelData.title; font.weight: Font.Medium }
                            Tag { text: modelData.kind_label }
                            Label2 { text: modelData.reason; muted: true; font.pixelSize: Theme.fontSm; Layout.fillWidth: true
                                     elide: Text.ElideRight }
                            AppButton { text: "Criar espaço"; implicitHeight: 28
                                        onClicked: Org.acceptSuggestion(modelData.id, Org.sectorFilter === "*" ? "" : Org.sectorFilter) }
                            AppButton { text: "Agora não"; kind: "ghost"; implicitHeight: 28; onClicked: Org.dismissSuggestion(modelData.id) }
                        }
                    }
                }
            }

            Label2 {
                visible: Org.spaces.length === 0
                Layout.fillWidth: true
                Layout.topMargin: 24
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                text: "Nenhum espaço aqui ainda. Crie um espaço para cada cliente, empresa ou projeto: as conversas, "
                      + "memórias, pessoas e projetos dele ficam juntos, e a IA não mistura com outros clientes."
                secondary: true
            }

            GridView {
                id: grid
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                cellWidth: Math.max(220, Math.floor(width / Math.max(1, Math.floor(width / 260))))
                cellHeight: 118
                model: Org.spaces
                ScrollBar.vertical: ScrollBar { }
                delegate: Item {
                    required property var modelData
                    width: grid.cellWidth
                    height: grid.cellHeight
                    AbstractButton {
                        id: card
                        anchors.fill: parent
                        anchors.margins: 6
                        hoverEnabled: true
                        onClicked: Org.openSpace(modelData.id)
                        background: Rectangle {
                            radius: Theme.radius
                            color: Org.spaceId === modelData.id ? Theme.selected : card.hovered ? Theme.hover : Theme.surface
                            border.color: Org.spaceId === modelData.id ? Theme.accent : Theme.border
                        }
                        contentItem: ColumnLayout {
                            spacing: 4
                            RowLayout {
                                spacing: 8
                                Icon { name: modelData.kind === "client" || modelData.kind === "company" ? "building"
                                             : modelData.kind === "project" ? "projects" : "sectors"
                                       size: 16; color: Theme.accent }
                                Label2 { text: modelData.title; font.weight: Font.DemiBold; elide: Text.ElideRight
                                         Layout.fillWidth: true }
                            }
                            Label2 { text: modelData.kind_label + (modelData.sector_name ? " · " + modelData.sector_name : "")
                                     muted: true; font.pixelSize: Theme.fontXs }
                            Label2 { text: modelData.description; secondary: true; font.pixelSize: Theme.fontSm
                                     elide: Text.ElideRight; Layout.fillWidth: true; visible: text !== "" }
                            Item { Layout.fillHeight: true }
                            Label2 {
                                text: modelData.people + " pessoas · " + modelData.projects + " projetos · "
                                      + modelData.conversations + " conversas"
                                muted: true; font.pixelSize: Theme.fontXs
                            }
                        }
                        leftPadding: 14; rightPadding: 14; topPadding: 12; bottomPadding: 10
                    }
                }
            }
        }

        // ---------------------------------------------------------------- detalhes do espaço
        Rectangle {
            visible: Org.spaceId !== "" && Org.space.space !== undefined
            Layout.preferredWidth: 400
            Layout.fillHeight: true
            radius: Theme.radius
            color: "transparent"
            border.color: Theme.border
            SpaceDetail {
                anchors.fill: parent
                anchors.margins: 1
                onOpenChat: screen.openChat()
                onOpenContact: (id) => screen.openContact(id)
                onOpenProject: (id) => screen.openProject(id)
            }
        }
    }

    Menu {
        id: sectorMenu
        property var sector: ({})
        MenuItem { text: "Renomear"; onTriggered: sectorDialog.openFor(sectorMenu.sector) }
        MenuItem { text: "Excluir setor"; onTriggered: confirmSector.open() }
    }
    ConfirmDialog {
        id: confirmSector
        title: "Excluir o setor “" + (sectorMenu.sector.name || "") + "”?"
        message: "Os espaços dele continuam existindo, só ficam sem setor."
        confirmText: "Excluir"
        onConfirmed: Org.deleteSector(sectorMenu.sector.id)
    }

    FormDialog {
        id: sectorDialog
        property var editing: null
        function openFor(s) { editing = s; open() }
        title: editing ? "Renomear setor" : "Novo setor"
        acceptText: editing ? "Salvar" : "Criar"
        canAccept: secName.text.trim() !== ""
        onOpened: { secName.text = editing ? editing.name : ""; secDesc.text = editing ? editing.description : ""
                    secName.forceActiveFocus() }
        onAccepted: editing ? Org.updateSector(editing.id, { name: secName.text, description: secDesc.text })
                            : Org.createSector(secName.text, secDesc.text)
        AppTextField { id: secName; Layout.fillWidth: true; placeholderText: "Nome (ex.: Empresas que atendo)"
                       onAccepted: sectorDialog.accept() }
        AppTextField { id: secDesc; Layout.fillWidth: true; placeholderText: "Descrição (opcional)" }
    }

    FormDialog {
        id: spaceDialog
        title: "Novo espaço"
        acceptText: "Criar"
        canAccept: spName.text.trim() !== ""
        property string entityId: ""
        onOpened: { spName.text = ""; spDesc.text = ""; spKind.currentIndex = 0; entityId = ""
                    spSector.currentIndex = Math.max(0, Org.sectors.findIndex(s => s.id === Org.sectorFilter) + 1)
                    spName.forceActiveFocus() }
        onAccepted: Org.createSpace({ title: spName.text, description: spDesc.text,
                                      kind: (Org.meta.space_kinds || [])[spKind.currentIndex].code,
                                      sector_id: spSector.currentIndex > 0 ? Org.sectors[spSector.currentIndex - 1].id : "",
                                      entity_id: entityId })
        AppTextField { id: spName; Layout.fillWidth: true; placeholderText: "Nome (ex.: California Garden)" }
        AppComboBox { id: spKind; Layout.fillWidth: true; model: Org.meta.space_kinds || []; textRole: "label" }
        AppComboBox { id: spSector; Layout.fillWidth: true; model: ["Sem setor"].concat(Org.sectors.map(s => s.name)) }
        AppTextField { id: spDesc; Layout.fillWidth: true; placeholderText: "Descrição (opcional)" }
        RowLayout {
            Layout.fillWidth: true
            visible: ["client", "company", "project"].indexOf(((Org.meta.space_kinds || [])[spKind.currentIndex] || {}).code) >= 0
            Label2 { text: spaceDialog.entityId ? "Ligado ao cadastro existente" : "Ligar a um cadastro (opcional):"
                     secondary: true; font.pixelSize: Theme.fontSm }
            PickField {
                Layout.fillWidth: true
                types: ["organization", "project", "person"]
                onPicked: (id, title) => { spaceDialog.entityId = id; if (spName.text.trim() === "") spName.text = title }
            }
        }
        Label2 { text: "Se já existir um espaço com esse nome, ele não será duplicado."; muted: true; font.pixelSize: Theme.fontSm }
    }
}
