import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Configurar o fluxo de produção: renomear, reordenar, adicionar e remover etapas.
Popup {
    id: dlg
    property string removing: ""
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: 480
    height: Math.min(620, parent ? parent.height - 80 : 620)
    modal: true
    padding: 20
    onOpened: removing = ""
    Overlay.modal: Rectangle { color: Theme.overlay }
    background: Rectangle { radius: Theme.radiusLg; color: Theme.raised; border.color: Theme.border }

    contentItem: ColumnLayout {
        spacing: 10
        Label2 { text: "Etapas de produção"; font.pixelSize: Theme.fontLg; font.weight: Font.DemiBold }
        Label2 { Layout.fillWidth: true; wrapMode: Text.WordWrap; secondary: true; font.pixelSize: Theme.fontSm
                 text: "Edite o nome e tecle Enter. Aguardando aprovação, Aprovado e Publicado podem ser renomeadas, mas não removidas." }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 6
            model: Content.stages
            ScrollBar.vertical: ScrollBar { }
            delegate: ColumnLayout {
                id: st
                required property var modelData
                required property int index
                width: list.width - 8
                spacing: 4
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Rectangle { width: 8; height: 8; radius: 4; color: st.modelData.color }
                    AppTextField { Layout.fillWidth: true; text: st.modelData.label
                                   onAccepted: Content.renameStage(st.modelData.id, text) }
                    AppButton { text: "↑"; kind: "ghost"; enabled: st.index > 0
                                onClicked: Content.shiftStage(st.modelData.id, -1) }
                    AppButton { text: "↓"; kind: "ghost"; enabled: st.index < list.count - 1
                                onClicked: Content.shiftStage(st.modelData.id, 1) }
                    IconButton { iconName: "trash"; tip: "Remover"; enabled: !st.modelData.system
                                 onClicked: dlg.removing = st.modelData.id }
                }
                RowLayout {
                    visible: dlg.removing === st.modelData.id
                    Layout.fillWidth: true
                    spacing: 6
                    Label2 { text: "Mover conteúdos para"; font.pixelSize: Theme.fontSm; secondary: true }
                    AppComboBox {
                        id: dest
                        Layout.fillWidth: true
                        model: Content.stages.filter(s => s.id !== st.modelData.id)
                        textRole: "label"
                        currentIndex: 0
                    }
                    AppButton { text: "Remover"; kind: "primary"
                                onClicked: { Content.removeStage(st.modelData.id, dest.model[dest.currentIndex].id); dlg.removing = "" } }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            AppTextField { id: newStage; Layout.fillWidth: true; placeholderText: "Nova etapa"
                           onAccepted: { Content.addStage(text); text = "" } }
            AppButton { text: "Adicionar"; enabled: newStage.text.trim() !== ""
                        onClicked: { Content.addStage(newStage.text); newStage.text = "" } }
            AppButton { text: "Fechar"; kind: "ghost"; onClicked: dlg.close() }
        }
    }
}
