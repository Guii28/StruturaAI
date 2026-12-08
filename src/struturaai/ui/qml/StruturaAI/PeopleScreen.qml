import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Pessoas e empresas: cadastro integrado à memória (é o mesmo item do grafo), com contatos,
// campos personalizados, projetos, espaços, pendências e histórico de interações.
Item {
    id: screen
    signal openChat()
    signal openProject(string id)
    signal openSpace(string id)
    readonly property var f: Org.contactFilter
    readonly property string kindFilter: f.clients_only ? "clients" : (f.types || []).length === 1 ? f.types[0] : "all"

    Timer { id: searchDelay; interval: 300; onTriggered: Org.setContactFilter("query", search.text) }

    RowLayout {
        anchors.fill: parent
        anchors.margins: 24
        anchors.topMargin: 20
        spacing: 16

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12

            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                ColumnLayout {
                    spacing: 2
                    Label2 { text: "Pessoas e empresas"; font.pixelSize: Theme.fontXl; font.weight: Font.DemiBold }
                    Label2 {
                        readonly property var st: Org.meta.stats || {}
                        text: (st.people || 0) + " pessoas · " + (st.organizations || 0) + " empresas · " + (st.clients || 0) + " clientes"
                        secondary: true; font.pixelSize: Theme.fontSm
                    }
                }
                Item { Layout.fillWidth: true }
                AppTextField {
                    id: search
                    Layout.preferredWidth: 300
                    placeholderText: "Buscar por nome ou apelido…"
                    leftPadding: 34
                    onTextEdited: searchDelay.restart()
                    Icon { name: "search"; size: 16; color: Theme.textMuted
                           anchors.left: parent.left; anchors.leftMargin: 11; anchors.verticalCenter: parent.verticalCenter }
                }
                AppButton { text: "Novo cadastro"; kind: "primary"; iconName: "plus"; onClicked: newDialog.open() }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Segmented {
                    options: [{ v: "all", t: "Todos" }, { v: "person", t: "Pessoas" }, { v: "organization", t: "Empresas" },
                              { v: "clients", t: "Clientes" }]
                    value: screen.kindFilter
                    onPicked: (v) => {
                        Org.setContactFilter("clients_only", v === "clients")
                        Org.setContactFilter("types", v === "all" ? [] : v === "clients" ? ["organization"] : [v])
                    }
                }
                AppComboBox {
                    Layout.preferredWidth: 200
                    visible: (Org.meta.categories || []).length > 0
                    model: ["Todas as categorias"].concat(Org.meta.categories || [])
                    currentIndex: Math.max(0, (Org.meta.categories || []).indexOf(screen.f.category) + 1)
                    onActivated: (i) => Org.setContactFilter("category", i === 0 ? "" : Org.meta.categories[i - 1])
                }
                Item { Layout.fillWidth: true }
                Label2 { text: Org.contacts.length + " resultado(s)"; muted: true; font.pixelSize: Theme.fontSm }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: Theme.radius
                color: "transparent"
                border.color: Theme.border
                clip: true
                Label2 {
                    anchors.centerIn: parent
                    width: parent.width - 80
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    visible: Org.contacts.length === 0
                    secondary: true
                    text: screen.f.query ? "Ninguém encontrado com esse nome."
                                         : "Ninguém cadastrado ainda. Cadastre aqui ou conte ao assistente, por exemplo: "
                                           + "“o Deivis é dono da Clínica Sorriso, o telefone dele é …”."
                }
                ListView {
                    id: list
                    anchors.fill: parent
                    anchors.margins: 1
                    clip: true
                    model: Org.contacts
                    ScrollBar.vertical: ScrollBar { }
                    delegate: NodeRow {
                        required property var modelData
                        width: list.width
                        iconName: modelData.type === "person" ? "user" : "building"
                        title: modelData.title
                        subtitle: [modelData.category || modelData.type_label, modelData.phone, modelData.email]
                                  .filter(x => x).join(" · ")
                        badge: modelData.is_client ? "cliente" : ""
                        selected: Org.contactId === modelData.id
                        onClicked: Org.openContact(modelData.id)
                    }
                }
            }
        }

        Rectangle {
            visible: Org.contactId !== "" && Org.contact.entity !== undefined
            Layout.preferredWidth: 420
            Layout.fillHeight: true
            radius: Theme.radius
            color: "transparent"
            border.color: Theme.border
            ContactDetail {
                anchors.fill: parent
                anchors.margins: 1
                onOpenChat: screen.openChat()
                onOpenProject: (id) => screen.openProject(id)
                onOpenSpace: (id) => screen.openSpace(id)
            }
        }
    }

    FormDialog {
        id: newDialog
        title: "Novo cadastro"
        acceptText: "Cadastrar"
        canAccept: nName.text.trim() !== ""
        onOpened: { nName.text = ""; nPhone.text = ""; nEmail.text = ""; nCat.text = ""; nClient.checked = false
                    nType.currentIndex = 0; nName.forceActiveFocus() }
        onAccepted: {
            const contacts = []
            if (nPhone.text.trim()) contacts.push({ kind: "phone", value: nPhone.text })
            if (nEmail.text.trim()) contacts.push({ kind: "email", value: nEmail.text })
            Org.createContact(nType.currentIndex === 0 ? "person" : "organization", nName.text,
                              { category: nCat.text, is_client: nType.currentIndex === 1 && nClient.checked, contacts: contacts })
        }
        Segmented {
            id: nTypeSeg
            options: [{ v: "0", t: "Pessoa" }, { v: "1", t: "Empresa" }]
            value: String(nType.currentIndex)
            onPicked: (v) => nType.currentIndex = parseInt(v)
        }
        Item { id: nType; property int currentIndex: 0; visible: false }
        AppTextField { id: nName; Layout.fillWidth: true; placeholderText: nType.currentIndex === 0 ? "Nome" : "Nome da empresa" }
        AppTextField { id: nPhone; Layout.fillWidth: true; placeholderText: "Telefone (opcional)" }
        AppTextField { id: nEmail; Layout.fillWidth: true; placeholderText: "E-mail (opcional)" }
        AppTextField { id: nCat; Layout.fillWidth: true; placeholderText: "Categoria (ex.: Cliente, Fornecedor, Amigo)" }
        AppSwitch { id: nClient; visible: nType.currentIndex === 1; text: "É cliente" }
    }
}
