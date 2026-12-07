import QtQuick
import QtQuick.Controls.Basic

// Etiqueta pequena (estado, apelido). removable mostra um "x".
Rectangle {
    id: tag
    property string text
    property string icon: ""
    property bool accent: false
    property bool removable: false
    signal remove()
    visible: text !== ""
    implicitHeight: 24
    implicitWidth: row.implicitWidth + 16
    radius: 12
    color: accent ? Theme.accentSoft : Theme.selected
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 5
        Icon { visible: tag.icon !== ""; name: tag.icon; size: 12; color: tag.accent ? Theme.accent : Theme.textSecondary
               anchors.verticalCenter: parent.verticalCenter }
        Label2 { text: tag.text; font.pixelSize: Theme.fontXs; anchors.verticalCenter: parent.verticalCenter
                 color: tag.accent ? Theme.accent : Theme.textSecondary }
        AbstractButton {
            visible: tag.removable
            width: 14; height: 14
            anchors.verticalCenter: parent.verticalCenter
            onClicked: tag.remove()
            contentItem: Icon { name: "close"; size: 11; color: Theme.textMuted }
            background: null
        }
    }
}
