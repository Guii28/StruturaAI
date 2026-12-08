import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Janela de formulário com título, conteúdo livre e botões Cancelar / ação principal.
Popup {
    id: dlg
    property string title
    property string acceptText: "Salvar"
    property bool canAccept: true
    default property alias body: content.data
    signal accepted()
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: 480
    modal: true
    padding: 24
    Overlay.modal: Rectangle { color: Theme.overlay }
    background: Rectangle { radius: Theme.radiusLg; color: Theme.raised; border.color: Theme.border }
    function accept() { if (canAccept) { accepted(); close() } }
    contentItem: ColumnLayout {
        spacing: 12
        Label2 { text: dlg.title; font.pixelSize: Theme.fontLg; font.weight: Font.DemiBold }
        ColumnLayout { id: content; Layout.fillWidth: true; spacing: 10 }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            Layout.topMargin: 4
            spacing: 8
            AppButton { text: "Cancelar"; kind: "ghost"; onClicked: dlg.close() }
            AppButton { text: dlg.acceptText; kind: "primary"; enabled: dlg.canAccept; onClicked: dlg.accept() }
        }
    }
}
