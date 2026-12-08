import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Item {
    id: root
    signal openSettings()

    CalEventDialog { id: editor }
    Connections {
        target: Cal
        function onEventLoaded(data) { editor.load(data) }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 28
        spacing: 14

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Label2 { text: "Calendário"; font.pixelSize: Theme.fontXl; font.weight: Font.DemiBold
                     Layout.rightMargin: 12 }
            AppButton { text: "Hoje"; onClicked: Cal.today() }
            AppButton { text: "‹"; kind: "ghost"; onClicked: Cal.previous() }
            AppButton { text: "›"; kind: "ghost"; onClicked: Cal.next() }
            Label2 { text: Cal.title; secondary: true; Layout.fillWidth: true }
            Segmented {
                options: [{ v: "day", t: "Dia" }, { v: "week", t: "Semana" }, { v: "month", t: "Mês" },
                          { v: "agenda", t: "Agenda" }]
                value: Cal.view
                onPicked: (v) => Cal.setView(v)
            }
            AppButton { text: "Novo"; iconName: "plus"; kind: "primary"; onClicked: Cal.newEvent("", "") }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 14
            Flow {
                Layout.fillWidth: true
                spacing: 14
                Repeater {
                    model: Cal.calendars
                    AbstractButton {
                        id: calToggle
                        required property var modelData
                        onClicked: Cal.setCalendarVisible(modelData.id, !modelData.visible)
                        contentItem: Row {
                            spacing: 6
                            Rectangle { width: 10; height: 10; radius: 3; anchors.verticalCenter: parent.verticalCenter
                                color: calToggle.modelData.visible ? calToggle.modelData.color : "transparent"
                                border.color: calToggle.modelData.color }
                            Label2 { text: calToggle.modelData.name; font.pixelSize: Theme.fontSm
                                     muted: !calToggle.modelData.visible }
                        }
                    }
                }
            }
            AppButton {
                visible: (Cal.google.conflicts || []).length > 0
                text: (Cal.google.conflicts || []).length + " conflito(s) com o Google"
                kind: "primary"
                onClicked: root.openSettings()
            }
            AppButton {
                visible: Cal.google.connected === true
                text: Cal.google.syncing ? "Sincronizando…" : "Sincronizar"
                iconName: "refresh"
                kind: "ghost"
                enabled: !Cal.google.syncing
                onClicked: Cal.syncNow()
            }
        }

        Loader {
            Layout.fillWidth: true
            Layout.fillHeight: true
            sourceComponent: Cal.view === "month" ? month : Cal.view === "agenda" ? agenda : time
        }
    }

    Component { id: month; CalMonthView {} }
    Component { id: time; CalTimeView {} }
    Component { id: agenda; CalAgendaView {} }
}
