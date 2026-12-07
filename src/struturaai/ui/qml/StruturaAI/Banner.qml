import QtQuick
import QtQuick.Layouts

Rectangle {
    id: banner
    property string text
    property string action: ""
    signal triggered()
    implicitHeight: visible ? row.implicitHeight + 20 : 0
    color: Theme.accentSoft
    RowLayout {
        id: row
        anchors.fill: parent
        anchors.leftMargin: 28
        anchors.rightMargin: 20
        spacing: 12
        Icon { name: "alert"; size: 16; color: Theme.accent }
        Label2 { text: banner.text; wrapMode: Text.WordWrap; Layout.fillWidth: true; font.pixelSize: Theme.fontSm }
        AppButton { visible: banner.action !== ""; text: banner.action; kind: "ghost"; onClicked: banner.triggered() }
    }
}
