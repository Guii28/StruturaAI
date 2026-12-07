import QtQuick
import QtQuick.Layouts

ColumnLayout {
    property string title
    property string subtitle
    spacing: 4
    Layout.bottomMargin: 12
    Layout.fillWidth: true
    Label2 { text: parent.title; font.pixelSize: Theme.fontXl; font.weight: Font.DemiBold }
    Label2 { text: parent.subtitle; secondary: true; wrapMode: Text.WordWrap; Layout.fillWidth: true
             visible: text !== "" }
}
