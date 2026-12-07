import QtQuick
import QtQuick.Layouts

// Seção cuja implementação real chega numa fase posterior. Nada aqui é simulado.
Item {
    property string title
    property string phase
    property string description
    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(parent.width - 96, 460)
        spacing: 14
        Image {
            Layout.alignment: Qt.AlignHCenter
            source: Theme.monoLogo
            sourceSize: Qt.size(128, 128)
            Layout.preferredWidth: 64; Layout.preferredHeight: 64
            opacity: 0.35
            mipmap: true
        }
        Label2 { Layout.alignment: Qt.AlignHCenter; text: title; font.pixelSize: Theme.fontXl; font.weight: Font.DemiBold }
        Label2 {
            Layout.fillWidth: true
            text: description
            secondary: true
            wrapMode: Text.WordWrap
            horizontalAlignment: Text.AlignHCenter
            lineHeight: 1.3
        }
        Rectangle {
            Layout.alignment: Qt.AlignHCenter
            implicitWidth: tag.implicitWidth + 20; implicitHeight: 26; radius: 13
            color: Theme.accentSoft
            Label2 { id: tag; anchors.centerIn: parent; text: "Chega na " + phase
                     font.pixelSize: Theme.fontSm; font.weight: Font.Medium }
        }
    }
}
