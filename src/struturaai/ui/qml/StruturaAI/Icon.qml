import QtQuick
import QtQuick.Controls.impl

Item {
    id: root
    property string name
    property int size: 18
    property color color: Theme.text
    implicitWidth: size
    implicitHeight: size
    width: size
    height: size
    IconImage {
        anchors.fill: parent
        source: root.name ? AssetsUrl + "/icons/" + root.name + ".svg" : ""
        sourceSize: Qt.size(root.size * 2, root.size * 2)
        color: root.color
    }
}
