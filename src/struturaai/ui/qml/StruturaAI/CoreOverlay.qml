import QtQuick
import QtQuick.Layouts

// Tela exibida enquanto o Core inicia, reinicia ou falhou.
Rectangle {
    color: Theme.bg
    visible: Core.state !== "ready"
    MouseArea { anchors.fill: parent; hoverEnabled: true }
    ColumnLayout {
        anchors.centerIn: parent
        spacing: 18
        Image {
            Layout.alignment: Qt.AlignHCenter
            source: Theme.logoHorizontal
            sourceSize.height: 120
            Layout.preferredHeight: 56
            Layout.preferredWidth: 200
            fillMode: Image.PreserveAspectFit
            mipmap: true
        }
        Label2 {
            Layout.alignment: Qt.AlignHCenter
            text: Core.state === "failed" ? Core.error
                  : Core.state === "restarting" ? "Reconectando aos serviços internos…" : "Iniciando…"
            secondary: true
            horizontalAlignment: Text.AlignHCenter
        }
        AppButton {
            Layout.alignment: Qt.AlignHCenter
            visible: Core.state === "failed"
            text: "Tentar novamente"
            kind: "primary"
            onClicked: Core.retry()
        }
    }
}
