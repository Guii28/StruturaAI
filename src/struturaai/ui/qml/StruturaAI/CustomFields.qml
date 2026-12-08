import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

// Campos personalizados de um cadastro (pessoa, empresa, projeto ou espaço), com criação de campos novos.
ColumnLayout {
    id: cf
    property string nodeId
    property string appliesTo
    property var fields: []
    Layout.fillWidth: true
    spacing: 8
    RowLayout {
        Layout.fillWidth: true
        SectionLabel { text: "Campos personalizados"; Layout.fillWidth: true }
        IconButton { iconName: "plus"; iconSize: 15; tip: "Novo campo"; onClicked: newField.open() }
    }
    Label2 { visible: cf.fields.length === 0; text: "Nenhum campo. Crie campos como CNPJ, aniversário ou plano contratado."
             muted: true; font.pixelSize: Theme.fontSm; wrapMode: Text.WordWrap; Layout.fillWidth: true }
    Repeater {
        model: cf.fields
        FieldRow {
            required property var modelData
            label: modelData.label
            AppComboBox {
                visible: modelData.data_type === "choice" || modelData.data_type === "bool"
                Layout.fillWidth: true
                model: modelData.data_type === "bool" ? ["", "Sim", "Não"] : [""].concat(modelData.options)
                currentIndex: modelData.data_type === "bool"
                              ? (modelData.value === true ? 1 : modelData.value === false ? 2 : 0)
                              : Math.max(0, model.indexOf(modelData.value || ""))
                onActivated: (i) => Org.setField(cf.nodeId, modelData.id, modelData.data_type === "bool"
                                                 ? (i === 0 ? "" : i === 1) : (i === 0 ? "" : model[i]))
            }
            DateField {
                visible: modelData.data_type === "date"
                Layout.fillWidth: true
                iso: modelData.data_type === "date" ? (modelData.value || "") : ""
                onDateEdited: (v) => Org.setField(cf.nodeId, modelData.id, v)
            }
            AppTextField {
                visible: ["text", "number", "url"].indexOf(modelData.data_type) >= 0
                Layout.fillWidth: true
                text: modelData.value === null || modelData.value === undefined ? "" : String(modelData.value)
                onEditingFinished: if (text !== (modelData.value === null || modelData.value === undefined ? "" : String(modelData.value)))
                                       Org.setField(cf.nodeId, modelData.id, text)
            }
            IconButton { iconName: "trash"; iconSize: 14; tip: "Remover o campo de todos os cadastros"
                         onClicked: Org.deleteField(modelData.id) }
        }
    }
    FormDialog {
        id: newField
        title: "Novo campo personalizado"
        acceptText: "Criar"
        canAccept: fLabel.text.trim() !== "" && (fType.currentIndex !== 3 || fOpts.text.trim() !== "")
        onOpened: { fLabel.text = ""; fOpts.text = ""; fType.currentIndex = 0; fLabel.forceActiveFocus() }
        onAccepted: Org.createField(cf.appliesTo, fLabel.text, ["text", "number", "date", "choice", "bool", "url"][fType.currentIndex], fOpts.text)
        AppTextField { id: fLabel; Layout.fillWidth: true; placeholderText: "Nome do campo (ex.: CNPJ)" }
        AppComboBox { id: fType; Layout.fillWidth: true
                      model: ["Texto", "Número", "Data", "Escolha", "Sim/Não", "Link"] }
        AppTextField { id: fOpts; visible: fType.currentIndex === 3; Layout.fillWidth: true
                       placeholderText: "Opções separadas por vírgula" }
        Label2 { text: "O campo aparece em todos os cadastros deste tipo."; muted: true; font.pixelSize: Theme.fontSm }
    }
}
