import QtQuick

Text {
    property bool muted: false
    property bool secondary: false
    font.family: Theme.font
    font.pixelSize: Theme.fontMd
    color: muted ? Theme.textMuted : secondary ? Theme.textSecondary : Theme.text
    wrapMode: Text.NoWrap
    elide: Text.ElideRight
    renderType: Text.NativeRendering
    Behavior on color { ColorAnimation { duration: Theme.normal } }
}
