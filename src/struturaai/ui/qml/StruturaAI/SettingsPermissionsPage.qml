import QtQuick
import QtQuick.Layouts

// Central de permissões: o que a IA pode fazer sem perguntar, com confirmação ou nunca.
ColumnLayout {
    spacing: 18
    readonly property var modes: [{ v: "allow", t: "Permitido" }, { v: "confirm", t: "Confirmar" }, { v: "block", t: "Bloqueado" }]

    PageTitle {
        title: "Permissões"
        subtitle: "Defina o que a IA pode fazer sozinha, o que precisa da sua confirmação e o que nunca pode fazer. A verificação acontece fora do modelo: a IA não consegue contorná-la. As categorias \"disponível em breve\" ainda não têm ferramentas, mas a regra escolhida já vale quando elas chegarem."
    }

    Repeater {
        model: [{ g: "internal", t: "Ações dentro do StruturaAI" }, { g: "external", t: "Ações no computador e na internet" }]
        ColumnLayout {
            id: group
            required property var modelData
            Layout.fillWidth: true
            spacing: 10
            Label2 { text: group.modelData.t; font.weight: Font.DemiBold; font.pixelSize: Theme.fontLg; Layout.topMargin: 8 }
            Repeater {
                model: Permissions.items.filter(c => c.group === group.modelData.g)
                SettingRow {
                    id: permRow
                    required property var modelData
                    title: modelData.label
                    description: modelData.description + (modelData.available ? "" : " · Disponível em breve")
                    Segmented {
                        options: modes
                        value: permRow.modelData.mode
                        accentValue: "block"
                        onPicked: (v) => Permissions.setMode(permRow.modelData.code, v)
                    }
                }
            }
        }
    }

    RowLayout {
        Item { Layout.fillWidth: true }
        AppButton { text: "Restaurar padrões"; kind: "ghost"; iconName: "undo"; onClicked: Permissions.reset() }
    }
}
