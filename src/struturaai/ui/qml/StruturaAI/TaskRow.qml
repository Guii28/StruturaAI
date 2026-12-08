import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Linha de tarefa: marcar como concluída, título, prazo e etiquetas.
Rectangle {
    id: row
    property var task: ({})
    property bool selected: false
    signal opened()
    signal toggled(bool done)
    implicitHeight: 52
    radius: Theme.radius
    color: selected ? Theme.selected : hover.hovered ? Theme.hover : "transparent"
    HoverHandler { id: hover }
    TapHandler { onTapped: row.opened() }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 8
        anchors.rightMargin: 12
        spacing: 10
        AbstractButton {
            id: box
            implicitWidth: 28; implicitHeight: 28
            hoverEnabled: true
            onClicked: row.toggled(!row.task.done)
            contentItem: Item {
                Rectangle {
                    anchors.centerIn: parent
                    width: 18; height: 18; radius: 9
                    color: row.task.done ? Theme.accent : "transparent"
                    border.width: 1.5
                    border.color: row.task.done || box.hovered ? Theme.accent
                                  : row.task.priority === "urgent" || row.task.priority === "high" ? Theme.accent
                                  : Theme.borderStrong
                    Icon { anchors.centerIn: parent; visible: row.task.done === true; name: "check"; size: 12
                           color: Theme.textOnAccent }
                }
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.preferredWidth: 10
            spacing: 1
            Label2 {
                Layout.fillWidth: true
                text: row.task.title || ""
                font.strikeout: row.task.done === true
                muted: row.task.done === true
            }
            Label2 {
                Layout.fillWidth: true
                visible: text !== ""
                muted: true
                font.pixelSize: Theme.fontSm
                text: [row.task.parent_title ? "em " + row.task.parent_title : "",
                       row.task.project_title,
                       row.task.subtasks ? row.task.subtasks_done + "/" + row.task.subtasks + " subtarefas" : "",
                       (row.task.people || []).map(p => p.title).join(", "),
                       row.task.rrule_label].filter(x => x).join(" · ")
            }
        }
        Tag { text: row.task.priority !== "normal" ? (row.task.priority_label || "") : ""
              accent: row.task.priority === "urgent" }
        Tag { text: row.task.status === "in_progress" || row.task.status === "waiting" ? row.task.status_label : "" }
        Label2 {
            text: row.task.due_label || ""
            font.pixelSize: Theme.fontSm
            color: row.task.overdue ? Theme.attention : Theme.textSecondary
            font.weight: row.task.overdue ? Font.DemiBold : Font.Normal
        }
    }
}
