import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

ApplicationWindow {
    id: window
    width: 1280
    height: 820
    minimumWidth: 980
    minimumHeight: 640
    visible: !StartHidden            // iniciado com o Windows: fica só na bandeja
    title: "StruturaAI"
    color: Theme.bg
    font.family: Theme.font
    property int section: 1

    function go(index) { section = index }

    Shortcut { sequence: "Ctrl+N"; onActivated: { window.go(1); Chat.newConversation() } }
    Shortcut { sequence: "Ctrl+,"; onActivated: window.go(10) }
    Shortcut { sequence: "Ctrl+K"; onActivated: search.open() }

    // abre um resultado da busca global (ou da Visão geral) na tela dele
    function openItem(it) {
        switch (it.target || it.type) {
        case "contact": Org.openContact(it.id); go(4); break
        case "project": Org.openProject(it.id); go(5); break
        case "space": Org.openSpace(it.id); go(3); break
        case "task": Tasks.select(it.id); go(6); break
        case "content": Content.select(it.id); go(7); break
        case "event": if (it.day) Cal.openDay(it.day); go(8); break
        case "document": Documents.select(it.id); go(9); break
        case "conversation": Chat.open(it.id); go(1); break
        default: Memory.openNode(it.subject_id || it.id)
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        Sidebar {
            Layout.fillHeight: true
            current: window.section
            onNavigate: (i) => window.go(i)
        }

        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: window.section

            OverviewScreen { onOpenAssistant: window.go(1); onOpenSettings: window.go(10)
                             onOpenItem: (it) => window.openItem(it); onOpenSection: (i) => window.go(i)
                             onOpenSearch: search.open() }
            AssistantScreen { onOpenSettings: window.go(10) }
            MemoryScreen {}
            SectorsScreen {
                onOpenChat: window.go(1)
                onOpenContact: (id) => { Org.openContact(id); window.go(4) }
                onOpenProject: (id) => { Org.openProject(id); window.go(5) }
            }
            PeopleScreen {
                onOpenChat: window.go(1)
                onOpenProject: (id) => { Org.openProject(id); window.go(5) }
                onOpenSpace: (id) => { Org.openSpace(id); window.go(3) }
            }
            ProjectsScreen {
                objectName: "projectsScreen"
                onOpenChat: window.go(1)
                onOpenContact: (id) => { Org.openContact(id); window.go(4) }
                onOpenSpace: (id) => { Org.openSpace(id); window.go(3) }
            }
            TasksScreen {}
            ContentScreen {}
            CalendarScreen { onOpenSettings: { settings.page = 11; window.go(10) } }
            DocumentsScreen {}
            SettingsScreen { id: settings }
        }
    }

    GlobalSearch { id: search; onOpenResult: (it) => window.openItem(it) }
    CalReminders {}
    CoreOverlay { anchors.fill: parent }

    Toast { id: toast }
    Connections {
        target: App
        function onToast(kind, text) { toast.show(kind, text) }
    }
    Connections {
        target: Documents
        function onOpenRequested() { window.go(9) }
    }
    Connections {
        target: Memory
        function onOpenRequested() { window.go(2) }
        function onOpenConversationRequested(cid) { Chat.open(cid); window.go(1) }
    }
}
