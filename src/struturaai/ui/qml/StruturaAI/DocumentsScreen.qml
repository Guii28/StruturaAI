import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import QtQuick.Dialogs

// Documentos: pastas autorizadas, lista, busca dentro dos arquivos e detalhe.
Item {
    id: screen
    readonly property bool searchingMode: Documents.query !== ""
    readonly property bool hasRoots: Documents.roots.length > 0
    readonly property bool detailOpen: Documents.selectedId !== "" && Documents.detail.id !== undefined
    property var pendingRemoval: ({})

    FolderDialog {
        id: folderDialog
        title: "Escolha a pasta para autorizar"
        onAccepted: Documents.addRoot(selectedFolder)
    }
    ConfirmDialog {
        id: confirmRemove
        title: "Remover a pasta “" + (screen.pendingRemoval.name || "") + "”?"
        message: "O texto extraído desta pasta é apagado do StruturaAI e ela deixa de ser consultada. "
                 + "Os arquivos no seu computador não são alterados nem excluídos."
        confirmText: "Remover"
        onConfirmed: Documents.removeRoot(screen.pendingRemoval.id)
    }
    DocCompareDialog { id: compareDialog }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 24
        anchors.topMargin: 20
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            ColumnLayout {
                spacing: 2
                Label2 { text: "Documentos"; font.pixelSize: Theme.fontXl; font.weight: Font.DemiBold }
                Label2 { text: Documents.summary; secondary: true; font.pixelSize: Theme.fontSm }
            }
            Item { Layout.fillWidth: true }
            AppTextField {
                id: searchField
                Layout.preferredWidth: 340
                visible: screen.hasRoots
                placeholderText: "Buscar dentro dos arquivos…"
                leftPadding: 34
                onTextEdited: Documents.search(text)
                Keys.onEscapePressed: { clear(); Documents.search("") }
                Icon { name: "search"; size: 16; color: Theme.textMuted
                       anchors.left: parent.left; anchors.leftMargin: 11; anchors.verticalCenter: parent.verticalCenter }
            }
            AppButton {
                text: "Adicionar pasta"
                kind: "primary"
                iconName: "plus"
                onClicked: folderDialog.open()
            }
        }

        // Estado vazio
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !screen.hasRoots
            ColumnLayout {
                anchors.centerIn: parent
                width: Math.min(parent.width - 48, 460)
                spacing: 12
                Icon { name: "documents"; size: 40; color: Theme.textMuted; Layout.alignment: Qt.AlignHCenter }
                Label2 { text: "Nenhuma pasta autorizada"; font.pixelSize: Theme.fontLg; font.weight: Font.DemiBold
                         Layout.alignment: Qt.AlignHCenter }
                Label2 {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    secondary: true
                    text: "Autorize uma pasta para buscar dentro dos seus arquivos e usá-los nas conversas. "
                          + "O StruturaAI só lê as pastas que você escolher. Os arquivos não são copiados, alterados "
                          + "nem enviados para fora: apenas o texto extraído é guardado, e remover a pasta o apaga."
                }
                AppButton { text: "Escolher pasta"; iconName: "folder"; Layout.alignment: Qt.AlignHCenter
                            onClicked: folderDialog.open() }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: screen.hasRoots
            spacing: 12

            // Pastas autorizadas (somem para dar lugar ao detalhe em janelas estreitas)
            ColumnLayout {
                visible: !(screen.detailOpen && screen.width < 960)
                Layout.preferredWidth: 240
                Layout.maximumWidth: 240
                Layout.fillHeight: true
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    SectionLabel { text: "Pastas autorizadas"; Layout.fillWidth: true }
                    IconButton { iconName: "refresh"; iconSize: 14; implicitWidth: 26; implicitHeight: 26
                                 tip: "Atualizar todas"; onClicked: Documents.rescan() }
                }
                Flickable {
                    id: folders
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    contentHeight: folderColumn.implicitHeight
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { }
                    ColumnLayout {
                        id: folderColumn
                        width: folders.width
                        spacing: 8
                        Repeater {
                            model: Documents.roots
                            DocFolderCard {
                                required property var modelData
                                folder: modelData
                                Layout.fillWidth: true
                                onRemoveRequested: { screen.pendingRemoval = modelData; confirmRemove.open() }
                            }
                        }
                    }
                }
            }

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
                    currentIndex: screen.searchingMode ? 1 : 0

                    ListView {
                        id: list
                        clip: true
                        model: Documents.documents
                        ScrollBar.vertical: ScrollBar { }
                        delegate: DocRow {
                            width: list.width
                            title: model.title
                            subtitle: model.type_label + " · " + model.folder
                            badge: model.status_label
                            attention: ["error", "needs_ocr", "too_large"].indexOf(model.status) >= 0
                            selected: Documents.selectedId === model.id
                            onClicked: Documents.select(model.id)
                        }
                        footer: Label2 {
                            width: list.width
                            padding: 12
                            visible: Documents.truncated
                            height: visible ? implicitHeight : 0
                            text: "Mostrando os arquivos mais recentes. Use a busca para achar os demais."
                            muted: true
                            font.pixelSize: Theme.fontXs
                        }
                        Label2 {
                            anchors.centerIn: parent
                            visible: list.count === 0
                            text: "Nenhum documento encontrado ainda."
                            muted: true
                        }
                    }

                    ListView {
                        id: results
                        clip: true
                        model: Documents.results
                        ScrollBar.vertical: ScrollBar { }
                        header: Label2 {
                            width: results.width
                            padding: 12
                            textFormat: Text.PlainText
                            text: Documents.searching ? "Buscando…"
                                  : Documents.results.length === 0 ? "Nada encontrado para “" + Documents.query + "”."
                                  : Documents.results.length + " trecho(s) para “" + Documents.query + "”"
                            muted: true
                            font.pixelSize: Theme.fontSm
                        }
                        delegate: DocRow {
                            required property var modelData
                            width: results.width
                            title: modelData.citation
                            subtitle: modelData.folder
                            snippet: modelData.snippet
                            badge: modelData.why.indexOf("significado") >= 0 && modelData.why.indexOf("texto") < 0
                                   && modelData.why.indexOf("nome") < 0 ? "pelo significado" : ""
                            selected: Documents.selectedId === modelData.document_id
                            onClicked: Documents.select(modelData.document_id)
                        }
                    }
                }
            }

            DocDetail {
                visible: screen.detailOpen
                Layout.preferredWidth: 360
                Layout.maximumWidth: 360
                Layout.fillHeight: true
                onCompareRequested: (a, b) => { Documents.compare(a, b); compareDialog.open() }
            }
        }
    }
}
