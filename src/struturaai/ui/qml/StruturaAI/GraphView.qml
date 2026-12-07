import QtQuick
import QtQuick.Controls.Basic

// Grafo da memória: arrastar o fundo move, a roda do mouse aproxima, clique seleciona,
// clique duplo mostra a vizinhança do item, arrastar um item reposiciona.
Item {
    id: view
    clip: true
    property var nodes: Memory.graphNodes
    property var edges: Memory.graphEdges
    readonly property string selected: Memory.selectedId
    property real zoom: 1
    property real panX: width / 2
    property real panY: height / 2
    property var pos: []
    property string fittedFor: "-"

    onNodesChanged: {
        pos = nodes.map(n => ({ x: n.x, y: n.y }))
        const key = Memory.center + "|" + nodes.length
        if (fittedFor.split("|")[0] !== Memory.center || fittedFor === "-" || fittedFor.endsWith("|0"))
            fitLater.restart()
        fittedFor = key
        edgeCanvas.requestPaint()
    }
    onZoomChanged: edgeCanvas.requestPaint()
    onPanXChanged: edgeCanvas.requestPaint()
    onPanYChanged: edgeCanvas.requestPaint()
    onSelectedChanged: edgeCanvas.requestPaint()
    onWidthChanged: if (fittedFor !== "-") fitLater.restart()
    onHeightChanged: if (fittedFor !== "-") fitLater.restart()

    Timer { id: fitLater; interval: 30; onTriggered: view.fit() }

    function setPos(i, x, y) {
        pos[i] = { x: x, y: y }
        edgeCanvas.requestPaint()
    }

    function fit() {
        if (pos.length === 0 || width <= 0 || height <= 0) return
        let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
        for (const p of pos) { x0 = Math.min(x0, p.x); y0 = Math.min(y0, p.y); x1 = Math.max(x1, p.x); y1 = Math.max(y1, p.y) }
        const bw = Math.max(x1 - x0, 1), bh = Math.max(y1 - y0, 1)
        zoom = Math.max(0.2, Math.min((width - 160) / bw, (height - 140) / bh, 1.3))
        panX = width / 2 - (x0 + bw / 2) * zoom
        panY = height / 2 - (y0 + bh / 2) * zoom
    }

    function zoomAt(factor, cx, cy) {
        const nz = Math.max(0.15, Math.min(zoom * factor, 3))
        panX = cx - (cx - panX) * nz / zoom
        panY = cy - (cy - panY) * nz / zoom
        zoom = nz
    }

    // Fundo: mover e desmarcar
    Item {
        anchors.fill: parent
        DragHandler {
            id: panDrag
            target: null
            property real sx
            property real sy
            onActiveChanged: if (active) { sx = view.panX; sy = view.panY }
            onTranslationChanged: if (active) { view.panX = sx + translation.x; view.panY = sy + translation.y }
        }
        TapHandler { onTapped: Memory.select("") }
        WheelHandler {
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onWheel: (ev) => view.zoomAt(ev.angleDelta.y > 0 ? 1.12 : 1 / 1.12, ev.x, ev.y)
        }
    }

    Canvas {
        id: edgeCanvas
        anchors.fill: parent
        renderStrategy: Canvas.Cooperative
        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            const z = view.zoom, px = view.panX, py = view.panY
            ctx.lineWidth = 1.2
            for (const e of view.edges) {
                const a = view.pos[e.s], b = view.pos[e.t]
                if (!a || !b) continue
                const hot = view.selected !== "" && (e.source === view.selected || e.target === view.selected)
                ctx.strokeStyle = hot ? Theme.accent : Theme.borderStrong
                ctx.lineWidth = hot ? 2 : 1.2
                ctx.beginPath()
                ctx.moveTo(px + a.x * z, py + a.y * z)
                ctx.lineTo(px + b.x * z, py + b.y * z)
                ctx.stroke()
                if (z > 0.6 || hot) {
                    ctx.font = "11px Inter"
                    ctx.fillStyle = hot ? Theme.text : Theme.textMuted
                    ctx.textAlign = "center"
                    ctx.fillText(e.label, px + (a.x + b.x) / 2 * z, py + (a.y + b.y) / 2 * z - 4)
                }
            }
        }
    }

    Repeater {
        model: view.nodes
        delegate: Item {
            id: nd
            required property var modelData
            required property int index
            property real px: modelData.x
            property real py: modelData.y
            readonly property bool isSel: modelData.id === view.selected
            readonly property bool isCenter: modelData.id === Memory.center
            readonly property real r: modelData.radius * Math.max(0.65, Math.min(view.zoom, 1.3))
            x: view.panX + px * view.zoom - r
            y: view.panY + py * view.zoom - r
            width: r * 2
            height: r * 2
            z: isSel ? 3 : 2

            Rectangle {
                anchors.fill: parent
                radius: width / 2
                color: nd.isSel ? Theme.accentSoft : Theme.raised
                border.width: nd.isSel || nd.isCenter ? 2 : 1
                border.color: nd.isSel || nd.isCenter ? Theme.accent : Theme.borderStrong
            }
            Icon {
                anchors.centerIn: parent
                name: nd.modelData.icon
                size: Math.max(12, nd.r * 0.95)
                color: nd.isSel || nd.isCenter ? Theme.accent : Theme.textSecondary
            }
            Label2 {
                anchors.top: parent.bottom
                anchors.topMargin: 4
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.min(implicitWidth, 160)
                horizontalAlignment: Text.AlignHCenter
                text: nd.modelData.label
                font.pixelSize: Theme.fontXs + (nd.isSel ? 1 : 0)
                font.weight: nd.isSel || nd.isCenter ? Font.DemiBold : Font.Normal
                visible: view.zoom > 0.42 || view.nodes.length <= 60 || nd.isSel || nd.isCenter || nd.modelData.degree >= 4
                style: Text.Outline
                styleColor: Theme.bg
            }
            HoverHandler { id: hov; cursorShape: Qt.PointingHandCursor }
            ToolTip.visible: hov.hovered && !drag.active
            ToolTip.delay: 400
            ToolTip.text: nd.modelData.type_label + " · " + nd.modelData.label
                          + (nd.modelData.degree ? " · " + nd.modelData.degree + " ligações" : "")
            TapHandler {
                onTapped: Memory.select(nd.modelData.id)
                onDoubleTapped: Memory.focus(nd.modelData.id)
            }
            DragHandler {
                id: drag
                target: null
                property real sx
                property real sy
                onActiveChanged: {
                    if (active) { sx = nd.px; sy = nd.py }
                    else Memory.moveNode(nd.index, nd.px, nd.py)
                }
                onTranslationChanged: if (active) {
                    nd.px = sx + translation.x / view.zoom
                    nd.py = sy + translation.y / view.zoom
                    view.setPos(nd.index, nd.px, nd.py)
                }
            }
        }
    }

    // Controles de zoom
    Column {
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 12
        spacing: 4
        IconButton { iconName: "plus"; tip: "Aproximar"; onClicked: view.zoomAt(1.25, view.width / 2, view.height / 2) }
        IconButton { iconName: "target"; tip: "Enquadrar tudo"; onClicked: view.fit() }
    }

    Column {
        visible: view.nodes.length === 0
        anchors.centerIn: parent
        width: Math.min(parent.width - 80, 420)
        spacing: 10
        Icon { name: "graph"; size: 40; color: Theme.textMuted; anchors.horizontalCenter: parent.horizontalCenter }
        Label2 {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            secondary: true
            text: Memory.typeFilter.length > 0 ? "Nada deste tipo na memória ainda."
                  : "A memória ainda está vazia. Converse com o assistente sobre pessoas, clientes e projetos, ou crie um cadastro em Novo."
        }
    }
}
