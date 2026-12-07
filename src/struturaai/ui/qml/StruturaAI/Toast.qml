import QtQuick

Rectangle {
    id: toast
    property string kind: "info"
    width: Math.min(label.implicitWidth + 48, parent.width - 64)
    height: label.implicitHeight + 22
    radius: Theme.radius
    color: Theme.dark ? Theme.nevoa : Theme.marinho
    opacity: 0
    visible: opacity > 0
    anchors.horizontalCenter: parent.horizontalCenter
    y: parent.height - height - 28

    function show(kind, text) {
        toast.kind = kind
        label.text = text
        anim.restart()
    }
    Rectangle {
        visible: toast.kind === "error"
        width: 4; radius: 2; color: Theme.accent
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom; margins: 8 }
    }
    Text {
        id: label
        anchors.centerIn: parent
        width: Math.min(implicitWidth, toast.parent.width - 112)
        wrapMode: Text.Wrap
        font.family: Theme.font
        font.pixelSize: Theme.fontMd
        color: Theme.dark ? Theme.grafite : Theme.nevoa
    }
    SequentialAnimation {
        id: anim
        NumberAnimation { target: toast; property: "opacity"; to: 1; duration: Theme.normal }
        PauseAnimation { duration: toast.kind === "error" ? 6000 : 2600 }
        NumberAnimation { target: toast; property: "opacity"; to: 0; duration: 400 }
    }
    MouseArea { anchors.fill: parent; onClicked: { anim.stop(); toast.opacity = 0 } }
}
