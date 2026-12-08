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

            OverviewScreen { onOpenAssistant: window.go(1); onOpenSettings: window.go(10) }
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
            PlaceholderScreen { title: "Tarefas"; phase: "Fase 5"
                description: "Tarefas e subtarefas com prazos, prioridades e visões de hoje, semana e atrasadas, criadas também por comandos naturais." }
            PlaceholderScreen { title: "Conteúdo"; phase: "Fase 6"
                description: "Calendário editorial e kanban de produção para vídeos, campanhas e publicações de cada cliente." }
            PlaceholderScreen { title: "Calendário"; phase: "Fase 5"
                description: "Agenda própria com lembretes, repetições e sincronização opcional com o Google Agenda." }
            PlaceholderScreen { title: "Documentos"; phase: "Fase 7"
                description: "Pastas autorizadas, leitura e indexação de PDFs, planilhas e textos, com busca semântica e citação da origem." }
            SettingsScreen {}
        }
    }

    CoreOverlay { anchors.fill: parent }

    Toast { id: toast }
    Connections {
        target: App
        function onToast(kind, text) { toast.show(kind, text) }
    }
    Connections {
        target: Memory
        function onOpenRequested() { window.go(2) }
        function onOpenConversationRequested(cid) { Chat.open(cid); window.go(1) }
    }
}
