import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Detalhe de um documento: estado, projetos ligados, ações, comparação e trechos lidos.
Rectangle {
    id: panel
    readonly property var d: Documents.detail
    readonly property var links: d.links || []
    readonly property var chunks: d.chunks || []
    readonly property var others: Documents.allDocuments.filter(x => x.id !== d.id)
    readonly property var freeProjects: Documents.projects.filter(p => !links.some(l => l.id === p.id))
    signal compareRequested(string a, string b)
    color: Theme.surface
    radius: Theme.radius
    border.color: Theme.border

    function when(value) {
        if (!value) return ""
        return new Date(value).toLocaleString(Qt.locale("pt_BR"), "dd/MM/yyyy HH:mm")
    }
    function sizeText(bytes) {
        if (bytes === undefined) return ""
        return bytes >= 1048576 ? (bytes / 1048576).toFixed(1).replace(".", ",") + " MB"
                                : Math.max(1, Math.round(bytes / 1024)) + " KB"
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
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Label2 { Layout.fillWidth: true; text: panel.d.title || ""; textFormat: Text.PlainText
                         font.pixelSize: Theme.fontLg; font.weight: Font.DemiBold; wrapMode: Text.Wrap }
                IconButton { iconName: "close"; tip: "Fechar"; Layout.alignment: Qt.AlignTop
                             onClicked: Documents.select("") }
            }
            Flow {
                Layout.fillWidth: true
                spacing: 6
                Tag { text: panel.d.status_label || ""
                      accent: ["error", "needs_ocr", "too_large"].indexOf(panel.d.status) >= 0 }
                Tag { text: panel.d.type_label || "" }
                Tag { text: panel.d.page_count ? panel.d.page_count + (panel.d.page_count === 1 ? " página" : " páginas") : "" }
                Tag { text: panel.sizeText(panel.d.size) }
            }
            Label2 {
                visible: !!panel.d.error
                Layout.fillWidth: true
                text: panel.d.error || ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.attention
                font.pixelSize: Theme.fontSm
            }
            TextEdit {
                Layout.fillWidth: true
                text: panel.d.path || ""
                textFormat: TextEdit.PlainText
                readOnly: true
                selectByMouse: true
                wrapMode: TextEdit.WrapAnywhere
                font.family: Theme.font
                font.pixelSize: Theme.fontSm
                color: Theme.textSecondary
                selectionColor: Theme.accentSoft
                selectedTextColor: Theme.text
            }
            Label2 {
                Layout.fillWidth: true
                text: [panel.d.modified ? "Alterado em " + panel.when(panel.d.modified * 1000) : "",
                       panel.d.indexed_at ? "lido em " + panel.when(panel.d.indexed_at) : ""].filter(x => x).join(" · ")
                muted: true
                font.pixelSize: Theme.fontXs
                wrapMode: Text.WordWrap
            }
            Flow {
                Layout.fillWidth: true
                spacing: 8
                AppButton { text: "Abrir arquivo"; kind: "primary"; iconName: "documents"
                            onClicked: Documents.openFile(panel.d.id) }
                AppButton { text: "Abrir pasta"; iconName: "folder"; onClicked: Documents.openFolder(panel.d.id) }
                AppButton { text: "Reindexar"; kind: "ghost"; iconName: "refresh"
                            onClicked: Documents.reindex(panel.d.id) }
            }

            SectionLabel { text: "Projetos e cadastros ligados" }
            Label2 { visible: panel.links.length === 0; text: "Nenhum."; muted: true; font.pixelSize: Theme.fontSm }
            Flow {
                Layout.fillWidth: true
                spacing: 6
                visible: panel.links.length > 0
                Repeater {
                    model: panel.links
                    Tag {
                        required property var modelData
                        text: modelData.title
                        icon: modelData.type === "project" ? "projects" : "link"
                        removable: true
                        onRemove: Documents.unlink(panel.d.id, modelData.id)
                    }
                }
            }
            AppComboBox {
                Layout.fillWidth: true
                visible: panel.freeProjects.length > 0
                model: panel.freeProjects
                textRole: "title"
                placeholder: "Ligar a um projeto…"
                currentIndex: -1
                onModelChanged: currentIndex = -1
                onActivated: (i) => { Documents.link(panel.d.id, panel.freeProjects[i].id); currentIndex = -1 }
            }
            Label2 {
                visible: Documents.projects.length === 0
                Layout.fillWidth: true
                text: "Cadastre um projeto na tela Memória para ligar documentos a ele."
                muted: true
                font.pixelSize: Theme.fontXs
                wrapMode: Text.WordWrap
            }

            SectionLabel { text: "Comparar"; visible: panel.others.length > 0 }
            RowLayout {
                Layout.fillWidth: true
                visible: panel.others.length > 0
                spacing: 8
                AppComboBox {
                    id: other
                    Layout.fillWidth: true
                    model: panel.others
                    textRole: "title"
                    placeholder: "Comparar com…"
                    currentIndex: -1
                    onModelChanged: currentIndex = -1
                }
                AppButton {
                    text: "Comparar"
                    iconName: "merge"
                    enabled: other.currentIndex >= 0 && other.currentIndex < panel.others.length
                    onClicked: panel.compareRequested(panel.d.id, panel.others[other.currentIndex].id)
                }
            }

            SectionLabel { text: "Trechos lidos" }
            Label2 {
                visible: panel.chunks.length === 0
                Layout.fillWidth: true
                text: panel.d.status === "pending" ? "O arquivo ainda está na fila de leitura."
                                                   : "Nenhum texto foi extraído deste arquivo."
                muted: true
                font.pixelSize: Theme.fontSm
                wrapMode: Text.WordWrap
            }
            Repeater {
                model: panel.chunks
                ColumnLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 2
                    Label2 { visible: text !== ""; text: modelData.where; textFormat: Text.PlainText
                             muted: true; font.pixelSize: Theme.fontXs; font.weight: Font.DemiBold
                             Layout.fillWidth: true }
                    TextEdit {
                        Layout.fillWidth: true
                        text: modelData.text
                        textFormat: TextEdit.PlainText
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.Wrap
                        font.family: Theme.font
                        font.pixelSize: Theme.fontSm
                        color: Theme.textSecondary
                        selectionColor: Theme.accentSoft
                        selectedTextColor: Theme.text
                    }
                    Divider { Layout.fillWidth: true; Layout.topMargin: 4 }
                }
            }
        }
    }
}
