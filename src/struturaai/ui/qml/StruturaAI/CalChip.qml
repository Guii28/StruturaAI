import QtQuick
import QtQuick.Controls.Basic

// Compromisso ou tarefa numa linha compacta (mês, dia inteiro, agenda).
AbstractButton {
    id: chip
    property var item: ({})
    property bool showTime: true
    readonly property bool isTask: item.kind === "task"
    readonly property color tone: isTask ? Theme.textSecondary : (item.color || Theme.accent)
    implicitHeight: 20
    hoverEnabled: true
    onClicked: if (!isTask) Cal.editEvent(item.id, item.occurrence)
               else Cal.setTaskDone(item.id, !item.done)
    background: Rectangle {
        radius: 5
        color: Theme.alpha(chip.tone, chip.hovered ? 0.30 : 0.18)
        Rectangle { width: 3; height: parent.height - 6; y: 3; x: 3; radius: 2; color: chip.tone }
    }
    contentItem: Label2 {
        leftPadding: 10
        rightPadding: 4
        verticalAlignment: Text.AlignVCenter
        font.pixelSize: Theme.fontXs
        font.strikeout: chip.isTask && chip.item.done === true
        text: (chip.isTask ? (chip.item.done ? "✓ " : "○ ") : "")
              + (chip.showTime && chip.item.start_time ? chip.item.start_time + " " : "") + (chip.item.title || "")
    }
    ToolTip.visible: hovered
    ToolTip.delay: 600
    ToolTip.text: (chip.item.title || "") + (chip.isTask ? " (tarefa: clique para concluir)"
                  : chip.item.location ? " · " + chip.item.location : "")
}
