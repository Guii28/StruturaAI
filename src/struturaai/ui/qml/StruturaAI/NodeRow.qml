import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Linha de lista da memória (cadastro, informação ou resultado de busca).
AbstractButton {
    id: row
    property string iconName
    property string title
    property string subtitle
    property string badge: ""
    property bool selected: false
    implicitHeight: 56
    hoverEnabled: true
    background: Rectangle {
        color: row.selected ? Theme.selected : row.hovered ? Theme.hover : "transparent"
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
    }
    contentItem: RowLayout {
        spacing: 12
        Item { implicitWidth: 2 }
        Rectangle {
            implicitWidth: 30; implicitHeight: 30; radius: 15
            color: row.selected ? Theme.accentSoft : Theme.selected
            Icon { anchors.centerIn: parent; name: row.iconName; size: 15
                   color: row.selected ? Theme.accent : Theme.textSecondary }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 1
            Label2 { Layout.fillWidth: true; text: row.title; font.weight: Font.Medium }
            Label2 { Layout.fillWidth: true; text: row.subtitle; muted: true; font.pixelSize: Theme.fontXs
                     visible: text !== "" }
        }
        Tag { text: row.badge }
        Item { implicitWidth: 6 }
    }
}
