import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Busca global (Ctrl+K): pessoas, empresas, projetos, tarefas, compromissos, conteúdos, documentos,
// conversas e o que a memória sabe, num só lugar. Enter abre o item na tela dele.
Popup {
    id: pop
    objectName: "globalSearch"
    signal openResult(var item)
    readonly property var icons: ({ person: "user", organization: "building", project: "projects", space: "sectors",
                                    task: "tasks", event: "calendar", content: "content", document: "documents",
                                    conversation: "assistant", memory: "memory", place: "pin", topic: "hash" })
    property int current: 0

    parent: Overlay.overlay
    x: (parent.width - width) / 2
    y: Math.max(40, parent.height * 0.12)
    width: Math.min(680, parent.width - 80)
    height: Math.min(520, parent.height - y - 40)
    modal: true
    focus: true
    padding: 0
    onOpened: { field.text = ""; Home.search(""); current = 0; field.forceActiveFocus() }
    Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.35) }
    background: Rectangle { radius: Theme.radiusLg; color: Theme.surface; border.color: Theme.border }

    function choose(i) {
        const it = Home.results[i]
        if (!it) return
        pop.close()
        pop.openResult(it)
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 56
            Layout.leftMargin: 18
            Layout.rightMargin: 12
            spacing: 10
            Icon { name: "search"; size: 18; color: Theme.textMuted }
            TextField {
                id: field
                objectName: "globalSearchField"
                Layout.fillWidth: true
                placeholderText: "Buscar em tudo: pessoas, projetos, tarefas, documentos, conversas…"
                font.family: Theme.font
                font.pixelSize: Theme.fontLg
                color: Theme.text
                placeholderTextColor: Theme.textMuted
                background: null
                onTextEdited: { pop.current = 0; Home.search(text) }
                Keys.onDownPressed: pop.current = Math.min(pop.current + 1, Home.results.length - 1)
                Keys.onUpPressed: pop.current = Math.max(pop.current - 1, 0)
                onAccepted: pop.choose(pop.current)
            }
            Label2 { text: "Esc"; muted: true; font.pixelSize: Theme.fontXs }
        }
        Divider { Layout.fillWidth: true }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: Home.results
            currentIndex: pop.current
            ScrollBar.vertical: ScrollBar { }
            delegate: NodeRow {
                required property var modelData
                required property int index
                width: list.width
                iconName: pop.icons[modelData.type] || "note"
                title: modelData.title
                subtitle: [modelData.type_label,
                           modelData.subject_title ? "sobre " + modelData.subject_title : "",
                           modelData.space_title, modelData.snippet.replace(/[\[\]]/g, "")]
                          .filter(x => x).join(" · ")
                selected: index === pop.current
                onClicked: pop.choose(index)
            }
            Label2 {
                anchors.centerIn: parent
                width: parent.width - 60
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                visible: list.count === 0
                muted: true
                text: field.text.trim() === "" ? "Digite para buscar. Use ↑ ↓ e Enter para abrir."
                      : Home.searching ? "Buscando…" : "Nada encontrado para “" + field.text + "”."
            }
        }
    }
}
