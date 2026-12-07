import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Histórico de ações (auditoria) com desfazer.
ColumnLayout {
    spacing: 14
    readonly property var statusText: ({
        "done": "Concluída", "failed": "Falhou", "denied": "Não autorizada", "blocked": "Bloqueada",
        "pending": "Aguardando sua confirmação", "running": "Em execução", "expired": "Expirou"
    })

    PageTitle {
        title: "Histórico de ações"
        subtitle: "Tudo o que foi feito pela IA ou por você que altera dados. Quando possível, a ação pode ser desfeita."
    }
    RowLayout {
        Layout.fillWidth: true
        Label2 { text: Actions.items.length + " registro(s)"; muted: true; Layout.fillWidth: true }
        AppButton { text: "Atualizar"; iconName: "refresh"; kind: "ghost"; onClicked: Actions.reload() }
    }
    Label2 { visible: Actions.items.length === 0; text: "Nenhuma ação registrada ainda."; muted: true }

    Repeater {
        model: Actions.items
        Rectangle {
            id: item
            required property var modelData
            Layout.fillWidth: true
            implicitHeight: row.implicitHeight + 20
            radius: Theme.radius
            color: hov.hovered ? Theme.hover : "transparent"
            HoverHandler { id: hov }
            RowLayout {
                id: row
                anchors.fill: parent
                anchors.margins: 10
                anchors.leftMargin: 14
                spacing: 12
                Icon {
                    name: item.modelData.status === "done" ? (item.modelData.undone_at ? "undo" : "check")
                          : item.modelData.status === "blocked" ? "block" : item.modelData.status === "denied" ? "close" : "alert"
                    size: 16
                    color: item.modelData.status === "done" ? Theme.textSecondary : Theme.accent
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 10
                    spacing: 2
                    Label2 { text: item.modelData.label; Layout.fillWidth: true; elide: Text.ElideRight
                             font.strikeout: !!item.modelData.undone_at }
                    Label2 {
                        Layout.fillWidth: true
                        text: [new Date(item.modelData.created_at).toLocaleString(Qt.locale("pt_BR"), "dd/MM/yyyy HH:mm"),
                               item.modelData.requested_by === "ai" ? "pela IA" : "por você",
                               item.modelData.undone_at ? "desfeita" : (statusText[item.modelData.status] || item.modelData.status),
                               item.modelData.error || ""].filter(x => x).join(" · ")
                        muted: true
                        font.pixelSize: Theme.fontSm
                        elide: Text.ElideRight
                    }
                }
                AppButton {
                    visible: item.modelData.can_undo
                    text: "Desfazer"
                    iconName: "undo"
                    kind: "ghost"
                    onClicked: Actions.undo(item.modelData.id)
                }
            }
        }
    }
}
