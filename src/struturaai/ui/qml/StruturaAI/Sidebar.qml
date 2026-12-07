import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Rectangle {
    id: root
    property int current: 0
    property bool collapsed: App.settings["ui.sidebar_collapsed"] === true
    signal navigate(int index)
    readonly property var sections: [
        { title: "Visão geral", icon: "overview" },
        { title: "Assistente", icon: "assistant" },
        { title: "Memória", icon: "memory" },
        { title: "Setores", icon: "sectors" },
        { title: "Pessoas e empresas", icon: "people" },
        { title: "Projetos", icon: "projects" },
        { title: "Tarefas", icon: "tasks" },
        { title: "Conteúdo", icon: "content" },
        { title: "Calendário", icon: "calendar" },
        { title: "Documentos", icon: "documents" },
        { title: "Configurações", icon: "settings" }
    ]
    implicitWidth: collapsed ? 68 : 236
    color: Theme.sidebar
    Behavior on implicitWidth { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
    Behavior on color { ColorAnimation { duration: Theme.normal } }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        anchors.topMargin: 16
        spacing: 2

        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: 44
            Layout.bottomMargin: 14
            Image {
                visible: !root.collapsed
                source: Theme.logoHorizontal
                fillMode: Image.PreserveAspectFit
                sourceSize.height: 80
                height: 34
                width: 150
                anchors.left: parent.left; anchors.leftMargin: 6
                anchors.verticalCenter: parent.verticalCenter
                horizontalAlignment: Image.AlignLeft
                smooth: true
                mipmap: true
            }
            Image {
                visible: root.collapsed
                source: Theme.logoAvatar
                sourceSize: Qt.size(72, 72)
                width: 34; height: 34
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.verticalCenter: parent.verticalCenter
                mipmap: true
            }
        }

        Repeater {
            model: root.sections.length - 1
            NavItem {
                Layout.fillWidth: true
                text: root.sections[index].title
                iconName: root.sections[index].icon
                selected: root.current === index
                collapsed: root.collapsed
                onClicked: root.navigate(index)
            }
        }

        Item { Layout.fillHeight: true }

        NavItem {
            Layout.fillWidth: true
            text: root.sections[10].title
            iconName: root.sections[10].icon
            selected: root.current === 10
            collapsed: root.collapsed
            onClicked: root.navigate(10)
        }

        Divider { Layout.fillWidth: true; Layout.topMargin: 8; Layout.bottomMargin: 8 }

        // Estado do Ollama
        AbstractButton {
            id: status
            Layout.fillWidth: true
            implicitHeight: root.collapsed ? 36 : 44
            hoverEnabled: true
            onClicked: root.navigate(10)
            background: Rectangle { radius: Theme.radius; color: status.hovered ? Theme.hover : "transparent" }
            contentItem: Item {
                Rectangle {
                    id: dot
                    width: 8; height: 8; radius: 4
                    x: root.collapsed ? (parent.width - width) / 2 : 14
                    anchors.verticalCenter: parent.verticalCenter
                    color: Ollama.state === "connected" ? Theme.accent : Theme.textMuted
                    SequentialAnimation on opacity {
                        running: Ollama.state === "checking"
                        loops: Animation.Infinite
                        NumberAnimation { to: 0.3; duration: 600 }
                        NumberAnimation { to: 1; duration: 600 }
                    }
                }
                Column {
                    visible: !root.collapsed
                    anchors.left: dot.right; anchors.leftMargin: 10
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    Label2 {
                        width: parent.width
                        text: Ollama.state === "connected" ? "Ollama conectado"
                              : Ollama.state === "checking" ? "Procurando o Ollama…" : "Ollama desconectado"
                        font.pixelSize: Theme.fontSm
                        font.weight: Font.Medium
                    }
                    Label2 {
                        width: parent.width
                        text: Chat.model !== "" ? Chat.model : "Nenhum modelo escolhido"
                        font.pixelSize: Theme.fontXs
                        muted: true
                    }
                }
            }
            ToolTip.visible: root.collapsed && hovered
            ToolTip.text: Ollama.state === "connected" ? "Ollama conectado · " + Chat.model : "Ollama desconectado"
        }

        IconButton {
            Layout.alignment: root.collapsed ? Qt.AlignHCenter : Qt.AlignLeft
            iconName: "sidebar"
            tip: root.collapsed ? "Expandir menu" : "Recolher menu"
            onClicked: App.setSetting("ui.sidebar_collapsed", !root.collapsed)
        }
    }

    Divider { vertical: true; anchors.right: parent.right; height: parent.height }
}
