import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Popup {
    id: dlg
    property string title
    property string message
    property string confirmText: "Confirmar"
    signal confirmed()
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: 420
    modal: true
    padding: 24
    Overlay.modal: Rectangle { color: Theme.overlay }
    background: Rectangle { radius: Theme.radiusLg; color: Theme.raised; border.color: Theme.border }
    contentItem: ColumnLayout {
        spacing: 12
        Label2 { text: dlg.title; font.pixelSize: Theme.fontLg; font.weight: Font.DemiBold }
        Label2 { text: dlg.message; secondary: true; wrapMode: Text.WordWrap; Layout.fillWidth: true }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            Layout.topMargin: 8
            spacing: 8
            AppButton { text: "Cancelar"; kind: "ghost"; onClicked: dlg.close() }
            AppButton { text: dlg.confirmText; kind: "primary"; onClicked: { dlg.close(); dlg.confirmed() } }
        }
    }
}
