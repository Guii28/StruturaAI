import QtQuick

// Data em DD/MM/AAAA na tela e AAAA-MM-DD no banco. Vazio apaga a data.
AppTextField {
    id: field
    property string iso: ""
    signal dateEdited(string iso)
    placeholderText: "dd/mm/aaaa"
    text: iso ? iso.substring(8, 10) + "/" + iso.substring(5, 7) + "/" + iso.substring(0, 4) : ""
    function parse(t) {
        t = t.trim()
        if (t === "") return ""
        const m = t.match(/^(\d{1,2})[\/.-](\d{1,2})(?:[\/.-](\d{2,4}))?$/)
        if (!m) return null
        let y = m[3] ? parseInt(m[3]) : new Date().getFullYear()
        if (y < 100) y += 2000
        const d = new Date(y, parseInt(m[2]) - 1, parseInt(m[1]))
        if (d.getMonth() !== parseInt(m[2]) - 1) return null
        return y + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0")
    }
    onEditingFinished: {
        const v = parse(text)
        if (v === null) { text = Qt.binding(() => iso ? iso.substring(8, 10) + "/" + iso.substring(5, 7) + "/" + iso.substring(0, 4) : ""); App.toast("error", "Data inválida. Use dd/mm/aaaa."); return }
        if (v !== iso) dateEdited(v)
    }
}
