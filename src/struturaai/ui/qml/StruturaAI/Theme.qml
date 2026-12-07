pragma Singleton
import QtQuick

// Tokens visuais. Cores de marca = guia oficial (05-guia-de-cores).
// Tons intermediários são derivados por transparência das cores oficiais (nenhuma cor nova de marca).
QtObject {
    readonly property bool dark: App.dark

    // Paleta oficial
    readonly property color marinho: "#142B4A"
    readonly property color nevoa: "#F5F7FA"
    readonly property color laranja: "#F26A38"
    readonly property color branco: "#FFFFFF"
    readonly property color marinhoProfundo: "#0B1A2E"

    // Tema escuro, cores escolhidas pelo Gui (07/12/2026). As cores de marca acima continuam
    // nos logotipos, no tema claro e no acento.
    readonly property color grafite: "#202734"
    readonly property color ardosia: "#36415A"

    function alpha(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }

    // Superfícies
    readonly property color sidebar: dark ? grafite : nevoa
    readonly property color bg: dark ? Qt.tint(grafite, alpha(ardosia, 0.35)) : branco
    readonly property color surface: dark ? ardosia : branco
    readonly property color raised: dark ? Qt.tint(ardosia, alpha(nevoa, 0.04)) : branco
    readonly property color hover: alpha(dark ? nevoa : marinho, dark ? 0.06 : 0.045)
    readonly property color pressed: alpha(dark ? nevoa : marinho, dark ? 0.10 : 0.08)
    readonly property color selected: alpha(dark ? nevoa : marinho, dark ? 0.09 : 0.07)
    readonly property color userBubble: alpha(dark ? nevoa : marinho, dark ? 0.08 : 0.055)
    readonly property color overlay: alpha(dark ? grafite : marinhoProfundo, dark ? 0.6 : 0.35)

    // Texto
    readonly property color text: dark ? nevoa : marinho
    readonly property color textSecondary: alpha(text, 0.70)
    readonly property color textMuted: alpha(text, 0.48)
    readonly property color textOnAccent: branco

    // Linhas e acento
    readonly property color border: alpha(text, dark ? 0.12 : 0.10)
    readonly property color borderStrong: alpha(text, dark ? 0.22 : 0.18)
    readonly property color accent: laranja            // status ativo, foco, ação principal
    readonly property color accentSoft: alpha(laranja, dark ? 0.18 : 0.12)
    readonly property color attention: laranja         // alertas usam o acento oficial

    // Tipografia
    readonly property string font: "Inter"
    readonly property int fontXs: 11
    readonly property int fontSm: 12
    readonly property int fontMd: 14
    readonly property int fontLg: 16
    readonly property int fontXl: 20
    readonly property int fontXxl: 26

    // Espaçamento e forma
    readonly property int s1: 4
    readonly property int s2: 8
    readonly property int s3: 12
    readonly property int s4: 16
    readonly property int s5: 24
    readonly property int s6: 32
    readonly property int s7: 48
    readonly property int radiusSm: 6
    readonly property int radius: 10
    readonly property int radiusLg: 16

    // Movimento
    readonly property int fast: 120
    readonly property int normal: 200

    // Logotipos oficiais (pasta capacete), escolhidos pelo tema
    readonly property string brand: AssetsUrl + "/brand/"
    readonly property string logoHorizontal: brand + (dark ? "03-com-nome/strutura-ai_capacete_nome_escuro.svg"
                                                          : "03-com-nome/strutura-ai_capacete_nome_claro.svg")
    readonly property string logoAvatar: brand + (dark ? "01-sem-fundo/strutura-ai_capacete_sem-fundo_claro.svg"
                                                      : "01-sem-fundo/strutura-ai_capacete_sem-fundo_marinho.svg")
    function stateAvatar(state) {   // repouso, trabalhando, esperando, concluido, bloqueado
        return brand + "04-estados/strutura-ai_capacete_estado-" + state + (dark ? "_circulo" : "") + ".svg"
    }
    readonly property string monoLogo: brand + (dark ? "01-sem-fundo/strutura-ai_capacete_sem-fundo_mono-branco.svg"
                                                    : "01-sem-fundo/strutura-ai_capacete_sem-fundo_mono-marinho.svg")
}
