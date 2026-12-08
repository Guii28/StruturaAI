import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Resultado da comparação de dois documentos.
Popup {
    id: dlg
    objectName: "compareDialog"
    readonly property var c: Documents.comparison
    readonly property var changed: c.changed || []
    readonly property var onlyA: c.only_a || []
    readonly property var onlyB: c.only_b || []
    readonly property string titleA: c.a ? c.a.title : ""
    readonly property string titleB: c.b ? c.b.title : ""
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: parent ? Math.min(parent.width - 80, 720) : 720
    height: parent ? Math.min(parent.height - 80, 640) : 640
    modal: true
    padding: 24
    Overlay.modal: Rectangle { color: Theme.overlay }
    background: Rectangle { radius: Theme.radiusLg; color: Theme.raised; border.color: Theme.border }
    onClosed: Documents.clearComparison()
    Connections { target: Documents; function onCompareFailed() { dlg.close() } }

    contentItem: ColumnLayout {
        spacing: 12
        Label2 { text: "Comparação"; font.pixelSize: Theme.fontLg; font.weight: Font.DemiBold }
        Label2 { visible: Documents.comparing; text: "Comparando os arquivos…"; secondary: true }
        Label2 {
            visible: !!dlg.c.a
            Layout.fillWidth: true
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            secondary: true
            text: "“" + dlg.titleA + "” e “" + dlg.titleB + "”\n"
                  + (dlg.c.differences === 0 ? "O texto dos dois é igual."
                     : Math.floor((dlg.c.similarity || 0) * 100) + "% de semelhança · "
                       + dlg.c.differences + " diferença(s)")
        }
        Flickable {
            id: flick
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentHeight: list.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { }
            ColumnLayout {
                id: list
                width: flick.width - 12
                spacing: 10
                SectionLabel { visible: dlg.changed.length > 0; text: "Trechos alterados" }
                Repeater {
                    model: dlg.changed
                    ColumnLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 6
                        DocDiffBlock { heading: "Em " + dlg.titleA; piece: modelData.a }
                        DocDiffBlock { heading: "Em " + dlg.titleB; piece: modelData.b }
                        Divider { Layout.fillWidth: true }
                    }
                }
                SectionLabel { visible: dlg.onlyA.length > 0; text: "Só no primeiro" }
                Repeater {
                    model: dlg.onlyA
                    DocDiffBlock { required property var modelData; heading: dlg.titleA; piece: modelData }
                }
                SectionLabel { visible: dlg.onlyB.length > 0; text: "Só no segundo" }
                Repeater {
                    model: dlg.onlyB
                    DocDiffBlock { required property var modelData; heading: dlg.titleB; piece: modelData }
                }
            }
        }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            AppButton { text: "Fechar"; kind: "ghost"; onClicked: dlg.close() }
        }
    }
}
