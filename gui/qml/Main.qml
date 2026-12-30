import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import org.kde.kirigami as Kirigami

Controls.ApplicationWindow {
    id: root
    visible: true
    title: loc("appTitle")
    width: 960
    height: 700
    minimumWidth: 820
    minimumHeight: 600
    color: root.bgColor

    onClosing: function(close) {
        if (backend.mutating) {
            close.accepted = false
        }
    }

    Shortcut {
        sequences: [StandardKey.Refresh, "F5"]
        onActivated: {
            if (backend.canSelect)
                backend.loadGames()
        }
    }

    property string lang: "pt"
    property bool advancedExpanded: false
    property bool darkThemeOverride: false
    property string gameFilter: ""
    property string pacingMode: "2"
    property string previewProfile: "hybrid7"

    // Clean adaptive palette (follows KDE Breeze automatically; dark override only in test mode).
    readonly property color bgColor: darkThemeOverride ? "#1d2024" : Kirigami.Theme.backgroundColor
    readonly property color cardColor: darkThemeOverride ? "#25292e" : Kirigami.Theme.alternateBackgroundColor
    readonly property color cardBorder: darkThemeOverride ? "#3a4048" : Qt.rgba(Kirigami.Theme.textColor.r, Kirigami.Theme.textColor.g, Kirigami.Theme.textColor.b, 0.14)
    readonly property color fgColor: darkThemeOverride ? "#eff1f5" : Kirigami.Theme.textColor
    readonly property color mutedColor: darkThemeOverride ? "#a2abb5" : Kirigami.Theme.disabledTextColor
    readonly property color accentColor: darkThemeOverride ? "#3daee9" : Kirigami.Theme.highlightColor
    readonly property color positiveColor: darkThemeOverride ? "#4ade80" : Kirigami.Theme.positiveTextColor
    readonly property color warningColor: darkThemeOverride ? "#fbbf24" : Kirigami.Theme.neutralTextColor
    readonly property color negativeColor: darkThemeOverride ? "#f87171" : Kirigami.Theme.negativeTextColor

    property var translations: ({
        pt: {
            appTitle: "XeFG para OptiScaler",
            editionBadge: "RX 6950 XT Personal Edition · 1.0 (ferramentas 1.0.0)",
            langToggle: "EN",
            sectionGame: "Meus jogos",
            sectionGameHint: "Selecione o jogo ou escolha a pasta do executável (.exe) para configurar o XeFG.",
            searchPlaceholder: "Filtrar jogos…",
            selectGamePlaceholder: "Selecione um jogo…",
            noGamesTitle: "Nenhum jogo encontrado automaticamente",
            noGamesHint: "Use \"Escolher pasta…\" para indicar a pasta do jogo ou onde o OptiScaler foi extraído.",
            refreshGames: "Buscar jogos",
            chooseFolder: "Escolher pasta…",
            statusReady: "OptiScaler encontrado",
            statusInstalled: "Instalado e verificado",
            statusInstalledUnverified: "XeFG instalado",
            statusUpdate: "Atualização disponível",
            statusMissing: "OptiScaler não encontrado",
            statusAmbiguous: "Mais de uma pasta encontrada",
            statusUnmanaged: "Instalação manual detectada",
            statusDegraded: "Instalação precisa de verificação",
            statusIncomplete: "Instalação anterior incompleta",
            statusBlocked: "Ação necessária antes de instalar",
            statusNoneSelected: "Escolha um jogo para começar",
            labelGame: "Jogo",
            labelLayout: "Estrutura",
            labelTarget: "Pasta de destino",
            labelXess: "XeSS FG",
            labelXefg: "XeFG",
            labelKit: "Kit local",
            copyBtn: "Copiar",
            layoutSplit: "Separada (ex.: FFXVI — INI na raiz, arquivos em OptiScaler/)",
            layoutSubdir: "Subpasta OptiScaler",
            layoutFlat: "Pasta raiz",
            layoutAmbiguous: "Ambígua (escolha abaixo)",
            layoutMissing: "Não encontrada",
            layoutInvalid: "Inválida",
            xessOk: "Compatível",
            xessMissing: "Não encontrado",
            xessIncompatible: "Incompatível",
            xefgNotInstalled: "Não instalado",
            xefgManual: "Manual (não gerenciado)",
            xefgDegraded: "Degradado",
            kitReady: "Pronto",
            kitMissing: "Indisponível",
            chooseCandidateTitle: "Escolha qual pasta do OptiScaler deseja usar:",
            btnInstall: "Instalar XeFG",
            btnUpdate: "Atualizar XeFG",
            btnVerify: "Verificar instalação",
            btnRollback: "Restaurar versão anterior",
            btnUninstall: "Desinstalar",
            sectionManage: "Gerenciar",
            sectionAdvanced: "Avançado",
            advDiagTitle: "Diagnóstico do sistema",
            advRefreshDiag: "Atualizar diagnóstico",
            advExportBtn: "Exportar JSON",
            advProfilesTitle: "Perfis e pacing (somente leitura)",
            advProfilesHint: "Stock e Hybrid7 são preservados intactos; esta janela nunca edita OptiScaler.ini nem perfis de jogos.",
            advManualTitle: "Instalação manual (opcional)",
            advManualHint: "Use apenas se quiser sobrescrever o kit pessoal detectado automaticamente.",
            advPayloadDir: "Payload (pasta)",
            advPayloadZip: "Payload (ZIP)",
            advDepsDir: "Dependências",
            advMfg: "MFG-Unlocker",
            advOffline: "Offline",
            advAdopt: "Adotar arquivos idênticos",
            advSimBtn: "Simular",
            advRunInstallBtn: "Instalar (manual)",
            advLogTitle: "Log técnico",
            browse: "Escolher…",
            confirmTitle: "Confirmar operação",
            confirmInstall: "Confirmar instalação",
            confirmUpdate: "Confirmar atualização",
            confirmRollback: "Confirmar restauração",
            confirmUninstall: "Confirmar desinstalação",
            cancel: "Cancelar",
            repairNote: "Reparo transacional: restaura apenas arquivos ausentes do XeFG preservando snapshots anteriores, OptiScaler.ini e arquivos do jogo.",
            safeNote: "OptiScaler.ini, seus perfis e seus saves não serão modificados.",
            actionInstall: "Instalar XeFG",
            actionUpdate: "Atualizar XeFG",
            actionRollback: "Restaurar versão anterior",
            actionUninstall: "Desinstalar XeFG"
        },
        en: {
            appTitle: "XeFG for OptiScaler",
            editionBadge: "RX 6950 XT Personal Edition · 1.0 (tools 1.0.0)",
            langToggle: "PT",
            sectionGame: "My games",
            sectionGameHint: "Select a game or choose the folder containing its .exe to set up XeFG.",
            searchPlaceholder: "Filter games…",
            selectGamePlaceholder: "Select a game…",
            noGamesTitle: "No games detected automatically",
            noGamesHint: "Use \"Choose folder…\" to point to the game folder or where OptiScaler was extracted.",
            refreshGames: "Scan games",
            chooseFolder: "Choose folder…",
            statusReady: "OptiScaler found",
            statusInstalled: "Installed and verified",
            statusInstalledUnverified: "XeFG installed",
            statusUpdate: "Update available",
            statusMissing: "OptiScaler not found",
            statusAmbiguous: "Multiple folders found",
            statusUnmanaged: "Manual installation detected",
            statusDegraded: "Installation needs verification",
            statusIncomplete: "Incomplete previous install",
            statusBlocked: "Action needed before installing",
            statusNoneSelected: "Pick a game to get started",
            labelGame: "Game",
            labelLayout: "Layout",
            labelTarget: "Target folder",
            labelXess: "XeSS FG",
            labelXefg: "XeFG",
            labelKit: "Local kit",
            copyBtn: "Copy",
            layoutSplit: "Split (e.g. FFXVI — INI at root, files in OptiScaler/)",
            layoutSubdir: "OptiScaler subfolder",
            layoutFlat: "Root folder",
            layoutAmbiguous: "Ambiguous (choose below)",
            layoutMissing: "Not found",
            layoutInvalid: "Invalid",
            xessOk: "Compatible",
            xessMissing: "Missing",
            xessIncompatible: "Incompatible",
            xefgNotInstalled: "Not installed",
            xefgManual: "Manual (unmanaged)",
            xefgDegraded: "Degraded",
            kitReady: "Ready",
            kitMissing: "Unavailable",
            chooseCandidateTitle: "Choose which OptiScaler folder to use:",
            btnInstall: "Install XeFG",
            btnUpdate: "Update XeFG",
            btnVerify: "Verify installation",
            btnRollback: "Restore previous version",
            btnUninstall: "Uninstall",
            sectionManage: "Manage",
            sectionAdvanced: "Advanced",
            advDiagTitle: "System diagnostics",
            advRefreshDiag: "Refresh diagnostics",
            advExportBtn: "Export JSON",
            advProfilesTitle: "Profiles and pacing (read-only)",
            advProfilesHint: "Stock and Hybrid7 remain untouched; this window never edits OptiScaler.ini or game profiles.",
            advManualTitle: "Manual install (optional)",
            advManualHint: "Only needed if you want to override the auto-detected personal kit.",
            advPayloadDir: "Payload (folder)",
            advPayloadZip: "Payload (ZIP)",
            advDepsDir: "Dependencies",
            advMfg: "MFG-Unlocker",
            advOffline: "Offline",
            advAdopt: "Adopt identical files",
            advSimBtn: "Simulate",
            advRunInstallBtn: "Install (manual)",
            advLogTitle: "Technical log",
            browse: "Browse…",
            confirmTitle: "Confirm operation",
            confirmInstall: "Confirm install",
            confirmUpdate: "Confirm update",
            confirmRollback: "Confirm rollback",
            confirmUninstall: "Confirm uninstall",
            cancel: "Cancel",
            repairNote: "Transactional repair: restores only missing XeFG files while preserving earlier rollback snapshots, OptiScaler.ini, and game files.",
            safeNote: "OptiScaler.ini, your profiles, and your saves will not be modified.",
            actionInstall: "Install XeFG",
            actionUpdate: "Update XeFG",
            actionRollback: "Restore previous version",
            actionUninstall: "Uninstall XeFG"
        }
    })

    function loc(key) {
        var table = translations[lang] || translations.pt
        return table[key] || key
    }

    function localPath(url) {
        var text = url.toString()
        if (text.startsWith("file://"))
            text = decodeURIComponent(text.substring(7))
        return text
    }

    function filteredGames() {
        var all = backend.games || []
        var q = root.gameFilter.trim().toLowerCase()
        var out = []
        for (var i = 0; i < all.length; ++i) {
            var g = all[i]
            var label = g.name + " (" + (g.launcher === "steam" ? "Steam" : (g.launcher === "faugus" ? "Faugus" : g.launcher)) + ")"
            if (q.length === 0 || label.toLowerCase().indexOf(q) >= 0) {
                out.push({ realIndex: i, label: label, data: g })
            }
        }
        return out
    }

    function comboIndexForSelected() {
        var list = filteredGames()
        for (var i = 0; i < list.length; ++i) {
            if (list[i].realIndex === backend.selectedGameIndex)
                return i
        }
        return -1
    }

    function insp() {
        return backend.targetInspection || {}
    }

    function hasInspection() {
        var i = insp()
        return i.layout !== undefined && i.layout !== ""
    }

    function statusKind() {
        var i = insp()
        if (!hasInspection())
            return "none"
        if (i.layout === "ambiguous")
            return "ambiguous"
        if (i.layout === "missing")
            return "missing"
        if (i.xefg_state === "installed") {
            if (i.update_available)
                return "update"
            return "installed"
        }
        if (i.xefg_state === "degraded")
            return i.can_repair ? "incomplete" : "degraded"
        if (i.xefg_state === "unmanaged_manual")
            return "unmanaged"
        if (i.can_install)
            return "ready"
        return "blocked"
    }

    function statusTitle() {
        switch (statusKind()) {
        case "ready": return loc("statusReady")
        case "installed": return backend.lastVerifyPassed ? loc("statusInstalled") : loc("statusInstalledUnverified")
        case "update": return loc("statusUpdate")
        case "missing": return loc("statusMissing")
        case "ambiguous": return loc("statusAmbiguous")
        case "unmanaged": return loc("statusUnmanaged")
        case "incomplete": return loc("statusIncomplete")
        case "degraded": return loc("statusDegraded")
        case "blocked": return loc("statusBlocked")
        default: return loc("statusNoneSelected")
        }
    }

    function statusAccent() {
        switch (statusKind()) {
        case "ready":
        case "installed":
            return root.positiveColor
        case "update":
        case "ambiguous":
        case "unmanaged":
        case "incomplete":
            return root.warningColor
        case "missing":
        case "degraded":
        case "blocked":
            return root.negativeColor
        default:
            return root.mutedColor
        }
    }

    function transitionNotice() {
        var i = insp()
        var tr = i.transition || ""
        if (statusKind() !== "installed")
            return ""
        if (tr === "downgrade" || tr === "same_version_different_build"
                || tr === "divergent_content" || tr === "unknown_version"
                || tr === "incompatible_edition" || tr === "identical") {
            return lang === "pt" ? (i.transition_reason_pt || "") : (i.transition_reason_en || "")
        }
        return ""
    }

    function transitionIsWarning() {
        var tr = insp().transition || ""
        return tr === "downgrade" || tr === "same_version_different_build"
            || tr === "divergent_content" || tr === "unknown_version"
            || tr === "incompatible_edition"
    }

    function layoutLabel() {
        var l = insp().layout || ""
        if (l === "split_subdir") return loc("layoutSplit")
        if (l === "subdir") return loc("layoutSubdir")
        if (l === "flat") return loc("layoutFlat")
        if (l === "ambiguous") return loc("layoutAmbiguous")
        if (l === "missing") return loc("layoutMissing")
        if (l === "invalid") return loc("layoutInvalid")
        return "—"
    }

    function xessLabel() {
        var s = insp().libxess_status || ""
        var v = insp().libxess_version || ""
        if (s === "ok") return loc("xessOk") + (v ? " (" + v + ")" : "")
        if (s === "missing") return loc("xessMissing")
        if (s === "incompatible") return loc("xessIncompatible") + (v ? " (" + v + ")" : "")
        return s || "—"
    }

    function xefgLabel() {
        var i = insp()
        var s = i.xefg_state || ""
        if (s === "installed") {
            return (i.installed_version || "?") + " · " + (i.installed_build_id || "?") + " · " + (i.file_count || 0) + (lang === "pt" ? " arquivos" : " files")
        }
        if (s === "not_installed") return loc("xefgNotInstalled")
        if (s === "unmanaged_manual") return loc("xefgManual")
        if (s === "degraded") return loc("xefgDegraded")
        return "—"
    }

    function kitLabel() {
        var k = backend.kitInfo || {}
        if (k.available) {
            return loc("kitReady") + " (" + k.version + " · " + k.deps_count + (lang === "pt" ? " deps)" : " deps)")
        }
        return loc("kitMissing") + (k.reason ? " — " + k.reason : "")
    }

    function confirmTitleForAction(act) {
        if (act === "install") return loc("actionInstall")
        if (act === "update") return loc("actionUpdate")
        if (act === "rollback") return loc("actionRollback")
        if (act === "uninstall") return loc("actionUninstall")
        return loc("confirmTitle")
    }

    function confirmBtnForAction(act) {
        if (act === "install") return loc("confirmInstall")
        if (act === "update") return loc("confirmUpdate")
        if (act === "rollback") return loc("confirmRollback")
        if (act === "uninstall") return loc("confirmUninstall")
        return loc("confirmTitle")
    }

    function ensureConfirmOpen() {
        if (backend.pendingConfirm && backend.pendingConfirm.active && !confirmDialog.opened)
            confirmDialog.open()
    }

    function doctorSummary() {
        var d = backend.doctor || {}
        var env = d.environment || {}
        var lines = []
        if (env.platform)
            lines.push((env.platform.distro || "Linux") + " · " + (env.platform.kernel || ""))
        if (env.gpu && env.gpu.cards && env.gpu.cards.length > 0) {
            var c = env.gpu.cards[0]
            lines.push("GPU: " + c.vendor + ":" + c.device + " (" + c.driver + ")" + (c.reference ? " — RX 6950 XT" : ""))
        }
        if (env.vulkan && env.vulkan.devices && env.vulkan.devices.length > 0) {
            var v = env.vulkan.devices[0]
            lines.push("Vulkan: " + (v.deviceName || "?") + " — " + (v.driverName || "?"))
        }
        if (env.session)
            lines.push((lang === "pt" ? "Sessão: " : "Session: ") + (env.session.type || "?") + (env.session.kde ? " / KDE Plasma" : ""))
        var rec = d.personal_recommendation
        if (rec) {
            lines.push((lang === "pt" ? "Recomendação: " : "Recommendation: ") + rec.recommended_display)
            lines.push((lang === "pt" ? "Perfil: " : "Profile: ") + rec.recommended_profile + " | Fallback: " + rec.fallback_profile)
        }
        return lines.length > 0 ? lines.join("\n") : "—"
    }

    function syncComboSelection() {
        gamesCombo.currentIndex = root.comboIndexForSelected()
    }

    Connections {
        target: backend
        function onConfirmReady() {
            confirmDialog.open()
        }
        function onSelectionChanged() {
            root.syncComboSelection()
        }
        function onGamesChanged() {
            root.syncComboSelection()
        }
    }

    onGameFilterChanged: root.syncComboSelection()

    Component.onCompleted: {
        backend.bootstrap()
    }

    Controls.ScrollView {
        id: mainScroll
        anchors.fill: parent
        clip: true
        Controls.ScrollBar.vertical.policy: Controls.ScrollBar.AsNeeded

        ColumnLayout {
            width: Math.max(400, mainScroll.availableWidth)
            spacing: 14

            // Top bar
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 16
                Layout.leftMargin: 20
                Layout.rightMargin: 20
                spacing: 10

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Kirigami.Heading {
                        text: loc("appTitle")
                        level: 2
                        color: root.fgColor
                        Layout.fillWidth: true
                    }
                    Controls.Label {
                        text: loc("editionBadge")
                        color: root.mutedColor
                        font.pointSize: 9
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                }

                Controls.BusyIndicator {
                    visible: backend.busy
                    running: backend.busy
                    implicitWidth: 24
                    implicitHeight: 24
                }

                Controls.Button {
                    text: loc("langToggle")
                    activeFocusOnTab: true
                    Accessible.role: Accessible.Button
                    Accessible.name: lang === "pt" ? "Alternar idioma para inglês" : "Switch language to Portuguese"
                    onClicked: root.lang = root.lang === "pt" ? "en" : "pt"
                }
            }

            // Card 1: Game selector
            Controls.Frame {
                Layout.fillWidth: true
                Layout.leftMargin: 20
                Layout.rightMargin: 20
                padding: 16
                background: Rectangle {
                    color: root.cardColor
                    border.color: root.cardBorder
                    border.width: 1
                    radius: 10
                }

                ColumnLayout {
                    width: parent.width
                    spacing: 10

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Controls.Label {
                            text: loc("sectionGame")
                            font.bold: true
                            font.pointSize: 11
                            color: root.fgColor
                            Layout.fillWidth: true
                        }
                        Controls.Button {
                            text: loc("refreshGames")
                            enabled: backend.canSelect
                            activeFocusOnTab: true
                            Accessible.role: Accessible.Button
                            Accessible.name: loc("refreshGames")
                            onClicked: backend.loadGames()
                        }
                        Controls.Button {
                            text: loc("chooseFolder")
                            enabled: backend.canSelect
                            activeFocusOnTab: true
                            Accessible.role: Accessible.Button
                            Accessible.name: loc("chooseFolder")
                            onClicked: gameFolderDialog.open()
                        }
                    }

                    Controls.Label {
                        text: loc("sectionGameHint")
                        color: root.mutedColor
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }

                    Controls.TextField {
                        visible: backend.games.length > 6
                        Layout.fillWidth: true
                        placeholderText: loc("searchPlaceholder")
                        text: root.gameFilter
                        onTextChanged: root.gameFilter = text
                    }

                    Controls.ComboBox {
                        id: gamesCombo
                        visible: backend.games.length > 0
                        Layout.fillWidth: true
                        enabled: backend.canSelect
                        model: root.filteredGames()
                        textRole: "label"
                        displayText: currentIndex >= 0 && model[currentIndex] ? model[currentIndex].label : loc("selectGamePlaceholder")
                        Accessible.name: loc("sectionGame")
                        onActivated: function(idx) {
                            var entry = gamesCombo.model[idx]
                            if (entry)
                                backend.selectGameByIndex(entry.realIndex)
                        }
                    }

                    Controls.Label {
                        visible: backend.games.length === 0 && !hasInspection()
                        text: loc("noGamesTitle") + " — " + loc("noGamesHint")
                        color: root.mutedColor
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }
                }
            }

            // Card 2: Status hero & primary CTA
            Controls.Frame {
                Layout.fillWidth: true
                Layout.leftMargin: 20
                Layout.rightMargin: 20
                padding: 18
                background: Rectangle {
                    color: root.cardColor
                    border.color: statusKind() === "none" ? root.cardBorder : Qt.rgba(statusAccent().r, statusAccent().g, statusAccent().b, 0.45)
                    border.width: 1
                    radius: 10
                }

                ColumnLayout {
                    width: parent.width
                    spacing: 12

                    // Status pill + title
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10

                        Rectangle {
                            width: 12
                            height: 12
                            radius: 6
                            color: root.statusAccent()
                            Layout.alignment: Qt.AlignVCenter
                        }

                        Controls.Label {
                            text: root.statusTitle()
                            font.bold: true
                            font.pointSize: 13
                            color: root.fgColor
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                            Accessible.role: Accessible.StaticText
                            Accessible.name: root.statusTitle()
                        }
                    }

                    // Transition notice for installed targets (from backend classifier only)
                    Controls.Label {
                        visible: hasInspection() && root.transitionNotice().length > 0
                        text: root.transitionNotice()
                        color: root.transitionIsWarning() ? root.warningColor : root.mutedColor
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }

                    // Blocker reason & actionable hint
                    Controls.Label {
                        visible: hasInspection() && (insp().blocking_reason || "").length > 0 && statusKind() !== "installed"
                        text: insp().blocking_reason || ""
                        color: (statusKind() === "ambiguous" || statusKind() === "unmanaged" || statusKind() === "incomplete") ? root.warningColor : root.negativeColor
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }

                    Controls.Label {
                        visible: hasInspection() && (insp().action_hint || "").length > 0 && statusKind() !== "installed" && !insp().can_install
                        text: insp().action_hint || ""
                        color: root.mutedColor
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }

                    // Ambiguous candidate picker
                    ColumnLayout {
                        visible: statusKind() === "ambiguous" && (insp().candidates || []).length > 0
                        Layout.fillWidth: true
                        spacing: 6

                        Controls.Label {
                            text: loc("chooseCandidateTitle")
                            font.bold: true
                            color: root.fgColor
                            Layout.fillWidth: true
                        }
                        Repeater {
                            model: insp().candidates || []
                            delegate: Controls.Button {
                                Layout.fillWidth: true
                                text: modelData
                                enabled: backend.canSelect
                                onClicked: backend.selectAmbiguousTarget(modelData)
                            }
                        }
                    }

                    // Clean details grid
                    GridLayout {
                        visible: hasInspection()
                        Layout.fillWidth: true
                        columns: 2
                        columnSpacing: 16
                        rowSpacing: 8

                        Controls.Label { text: loc("labelGame"); color: root.mutedColor; Layout.alignment: Qt.AlignTop }
                        Controls.Label {
                            text: backend.selectedGameName || "—"
                            color: root.fgColor
                            font.bold: true
                            wrapMode: Text.WrapAnywhere
                            Layout.fillWidth: true
                        }

                        Controls.Label { text: loc("labelLayout"); color: root.mutedColor; Layout.alignment: Qt.AlignTop }
                        Controls.Label {
                            text: root.layoutLabel()
                            color: root.fgColor
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }

                        Controls.Label {
                            visible: (backend.effectiveTarget || "").length > 0
                            text: loc("labelTarget")
                            color: root.mutedColor
                            Layout.alignment: Qt.AlignVCenter
                        }
                        RowLayout {
                            visible: (backend.effectiveTarget || "").length > 0
                            Layout.fillWidth: true
                            spacing: 8
                            Controls.Label {
                                text: backend.effectiveTarget
                                color: root.fgColor
                                font.family: "monospace"
                                font.pointSize: 9
                                wrapMode: Text.WrapAnywhere
                                Layout.fillWidth: true
                                Layout.alignment: Qt.AlignVCenter
                            }
                            Controls.Button {
                                text: loc("copyBtn")
                                activeFocusOnTab: true
                                Accessible.name: loc("copyBtn")
                                Layout.alignment: Qt.AlignVCenter
                                onClicked: backend.copyToClipboard(backend.effectiveTarget)
                            }
                        }

                        Controls.Label {
                            visible: (backend.effectiveTarget || "").length > 0
                            text: loc("labelXess")
                            color: root.mutedColor
                            Layout.alignment: Qt.AlignTop
                        }
                        Controls.Label {
                            visible: (backend.effectiveTarget || "").length > 0
                            text: root.xessLabel()
                            color: insp().libxess_status === "ok" ? root.positiveColor : root.negativeColor
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }

                        Controls.Label {
                            visible: (backend.effectiveTarget || "").length > 0
                            text: loc("labelXefg")
                            color: root.mutedColor
                            Layout.alignment: Qt.AlignTop
                        }
                        Controls.Label {
                            visible: (backend.effectiveTarget || "").length > 0
                            text: root.xefgLabel()
                            color: root.fgColor
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }

                        Controls.Label { text: loc("labelKit"); color: root.mutedColor; Layout.alignment: Qt.AlignTop }
                        Controls.Label {
                            text: root.kitLabel()
                            color: (backend.kitInfo && backend.kitInfo.available) ? root.positiveColor : root.warningColor
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                    }

                    Controls.Button {
                        visible: root.hasInspection() && (root.statusKind() === "missing" ||
                            (Boolean(insp().has_optiscaler) && Boolean(insp().writable) &&
                             ["flat", "subdir", "split_subdir"].includes(insp().layout) &&
                             (insp().libxess_status === "missing" ||
                             (insp().libxess_status === "ok" && !backend.kitInfo.available))))
                        enabled: !backend.busy
                        highlighted: true
                        text: root.lang === "pt" ? "Baixar e configurar dependências" : "Download and configure dependencies"
                        onClicked: onlineDialog.open()
                    }

                    // Primary CTA row
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.topMargin: 4
                        spacing: 12

                        Controls.Button {
                            id: primaryBtn
                            visible: statusKind() !== "none" && statusKind() !== "ambiguous"
                            highlighted: Boolean(insp().can_install || insp().can_repair || insp().can_update || statusKind() === "installed")
                            enabled: !backend.busy && Boolean(insp().can_install || insp().can_repair || insp().can_update || insp().can_verify)
                            implicitHeight: 40
                            leftPadding: 22
                            rightPadding: 22
                            font.bold: true
                            text: insp().can_update ? loc("btnUpdate")
                                  : ((insp().can_install || insp().can_repair) ? loc("btnInstall")
                                     : (insp().can_verify ? loc("btnVerify") : loc("btnInstall")))
                            Accessible.role: Accessible.Button
                            Accessible.name: text
                            onClicked: {
                                if (insp().can_update)
                                    backend.prepareUpdate()
                                else if (insp().can_repair)
                                    backend.prepareRepair()
                                else if (insp().can_install)
                                    backend.prepareInstall()
                                else if (insp().can_verify)
                                    backend.verifyInstall()
                            }
                        }

                        Controls.Label {
                            visible: backend.busy
                            text: backend.busyStage
                            color: root.mutedColor
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                    }

                    // Feedback banner
                    Controls.Label {
                        visible: !backend.busy && (backend.lastError.length > 0 || backend.lastMessage.length > 0)
                        text: backend.lastError.length > 0 ? backend.lastError : backend.lastMessage
                        color: backend.lastError.length > 0 ? root.negativeColor : root.positiveColor
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }
                }
            }

            // Card 3: Manage installed XeFG
            Controls.Frame {
                visible: hasInspection() && (insp().can_rollback || insp().can_uninstall || (insp().can_verify && Boolean(insp().can_repair || insp().can_update)))
                Layout.fillWidth: true
                Layout.leftMargin: 20
                Layout.rightMargin: 20
                padding: 14
                background: Rectangle {
                    color: root.cardColor
                    border.color: root.cardBorder
                    border.width: 1
                    radius: 10
                }

                ColumnLayout {
                    width: parent.width
                    spacing: 8

                    Controls.Label {
                        text: loc("sectionManage")
                        font.bold: true
                        color: root.fgColor
                    }

                    Flow {
                        Layout.fillWidth: true
                        spacing: 8
                        Controls.Button {
                            visible: Boolean(insp().can_verify && (insp().can_repair || insp().can_update))
                            text: loc("btnVerify")
                            enabled: !backend.busy && Boolean(insp().can_verify)
                            onClicked: backend.verifyInstall()
                        }
                        Controls.Button {
                            text: loc("btnRollback")
                            enabled: !backend.busy && Boolean(insp().can_rollback)
                            onClicked: backend.prepareRollback()
                        }
                        Controls.Button {
                            text: loc("btnUninstall")
                            enabled: !backend.busy && Boolean(insp().can_uninstall)
                            onClicked: backend.prepareUninstall()
                        }
                    }
                }
            }

            // Collapsible Advanced section
            Controls.Frame {
                Layout.fillWidth: true
                Layout.leftMargin: 20
                Layout.rightMargin: 20
                Layout.bottomMargin: 20
                padding: 14
                background: Rectangle {
                    color: root.cardColor
                    border.color: root.cardBorder
                    border.width: 1
                    radius: 10
                }

                ColumnLayout {
                    width: parent.width
                    spacing: 10

                    Controls.ToolButton {
                        Layout.fillWidth: true
                        text: (root.advancedExpanded ? "▾  " : "▸  ") + loc("sectionAdvanced")
                        font.bold: true
                        activeFocusOnTab: true
                        contentItem: Controls.Label {
                            text: parent.text
                            font: parent.font
                            color: root.fgColor
                            verticalAlignment: Text.AlignVCenter
                        }
                        onClicked: {
                            root.advancedExpanded = !root.advancedExpanded
                            if (root.advancedExpanded)
                                backend.ensureAdvancedLoaded()
                        }
                    }

                    ColumnLayout {
                        visible: root.advancedExpanded
                        Layout.fillWidth: true
                        spacing: 12

                        // Diagnostics
                        Controls.Label { text: loc("advDiagTitle"); font.bold: true; color: root.fgColor }
                        Controls.Label {
                            text: root.doctorSummary()
                            color: root.mutedColor
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Controls.Button {
                                text: loc("advRefreshDiag")
                                enabled: !backend.busy
                                onClicked: backend.refresh()
                            }
                            Controls.TextField {
                                id: reportField
                                Layout.fillWidth: true
                                text: "~/xefg-rdna2-report.json"
                            }
                            Controls.Button {
                                text: loc("advExportBtn")
                                enabled: !backend.busy
                                onClicked: backend.exportReport(reportField.text)
                            }
                        }

                        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: root.cardBorder }

                        // Profiles & pacing (read-only)
                        Controls.Label { text: loc("advProfilesTitle"); font.bold: true; color: root.fgColor }
                        Controls.Label {
                            text: loc("advProfilesHint")
                            color: root.mutedColor
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Controls.Label {
                            text: "Stock (fallback) · Hybrid7 (0x1C238 fase 1 / 0x238 fase 2) · 3× (OverrideInterpolationCount=2, FramerateLimit=179, Overlap=auto)"
                            color: root.fgColor
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }

                        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: root.cardBorder }

                        // Manual override paths
                        Controls.Label { text: loc("advManualTitle"); font.bold: true; color: root.fgColor }
                        Controls.Label {
                            text: loc("advManualHint")
                            color: root.mutedColor
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: 3
                            columnSpacing: 8
                            rowSpacing: 6

                            Controls.Label { text: loc("advPayloadDir"); color: root.mutedColor }
                            Controls.TextField { id: payloadDirField; Layout.fillWidth: true; placeholderText: "/caminho/payload" }
                            Controls.Button { text: loc("browse"); onClicked: { advFolderDialog.targetField = payloadDirField; advFolderDialog.open() } }

                            Controls.Label { text: loc("advPayloadZip"); color: root.mutedColor }
                            Controls.TextField { id: payloadArchiveField; Layout.fillWidth: true; placeholderText: "/caminho/payload.zip" }
                            Controls.Button { text: loc("browse"); onClicked: { advFileDialog.targetField = payloadArchiveField; advFileDialog.open() } }

                            Controls.Label { text: loc("advDepsDir"); color: root.mutedColor }
                            Controls.TextField { id: depsDirField; Layout.fillWidth: true; placeholderText: "/caminho/deps" }
                            Controls.Button { text: loc("browse"); onClicked: { advFolderDialog.targetField = depsDirField; advFolderDialog.open() } }

                            Controls.Label { text: loc("advMfg"); color: root.mutedColor }
                            Controls.TextField { id: mfgField; Layout.fillWidth: true; placeholderText: "MFGUnlocker-v1.7.3.zip" }
                            Controls.Button { text: loc("browse"); onClicked: { advFileDialog.targetField = mfgField; advFileDialog.open() } }
                        }
                        RowLayout {
                            spacing: 12
                            Controls.CheckBox { id: offlineCheck; text: loc("advOffline"); checked: true }
                            Controls.CheckBox { id: adoptCheck; text: loc("advAdopt") }
                            Controls.Button {
                                text: loc("advSimBtn")
                                enabled: !backend.busy && backend.selectedRoot.length > 0
                                onClicked: backend.runAction("install", payloadDirField.text, payloadArchiveField.text, depsDirField.text, mfgField.text, true, adoptCheck.checked, offlineCheck.checked)
                            }
                            Controls.Button {
                                text: loc("advRunInstallBtn")
                                enabled: !backend.busy && backend.selectedRoot.length > 0
                                onClicked: backend.prepareManualInstall(payloadDirField.text, payloadArchiveField.text, depsDirField.text, mfgField.text, adoptCheck.checked, offlineCheck.checked)
                            }
                        }

                        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: root.cardBorder }

                        // Log
                        Controls.Label { text: loc("advLogTitle"); font.bold: true; color: root.fgColor }
                        Controls.ScrollView {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 140
                            clip: true
                            Controls.TextArea {
                                readOnly: true
                                selectByMouse: true
                                wrapMode: TextEdit.Wrap
                                font.family: "monospace"
                                font.pointSize: 8
                                text: backend.log
                                onTextChanged: cursorPosition = length
                            }
                        }
                    }
                }
            }
        }
    }

    Controls.Dialog {
        id: onlineDialog
        anchors.centerIn: parent
        modal: true
        width: Math.min(root.width - 60, 580)
        title: root.lang === "pt" ? "Preparar o XeFG" : "Set up XeFG"
        standardButtons: Controls.Dialog.Ok | Controls.Dialog.Cancel
        contentItem: Controls.Label {
            wrapMode: Text.Wrap
            text: (root.lang === "pt"
                ? "Feche o jogo. O instalador baixa o runtime XeFG e o MFG-Unlocker se faltar o kit local, e o XeSS FG da Intel se necessário. Os arquivos são verificados por SHA-256."
                : "Close the game. Setup downloads the XeFG runtime and MFG-Unlocker if the kit is missing, and Intel XeSS FG if needed. Downloads are verified with SHA-256.")
                + "\n\n" + (root.insp().game_dir || "")
                + (root.statusKind() === "missing" ? (root.lang === "pt"
                    ? "\n\nTambém instalar o OptiScaler 10.0.1 prévia (dxgi.dll, OptiScaler.ini e pasta OptiScaler). Use apenas em jogos sem anticheat. No Steam, adicione às opções de inicialização:"
                    : "\n\nAlso install OptiScaler 10.0.1 preview (dxgi.dll, OptiScaler.ini and OptiScaler folder). Only use with games without anti-cheat. Add to Steam launch options:")
                    + "\nWINEDLLOVERRIDES=dxgi=n,b %command%" : "")
        }
        onAccepted: backend.prepareOnline(root.statusKind() === "missing")
    }

    FolderDialog {
        id: gameFolderDialog
        title: loc("chooseFolder")
        onAccepted: backend.selectManualFolder(root.localPath(selectedFolder))
    }

    FolderDialog {
        id: advFolderDialog
        title: loc("browse")
        property var targetField: null
        onAccepted: {
            if (targetField)
                targetField.text = root.localPath(selectedFolder)
        }
    }

    FileDialog {
        id: advFileDialog
        title: loc("browse")
        property var targetField: null
        onAccepted: {
            if (targetField)
                targetField.text = root.localPath(selectedFile)
        }
    }

    Controls.Dialog {
        id: confirmDialog
        modal: true
        closePolicy: Controls.Popup.CloseOnEscape
        anchors.centerIn: parent
        width: Math.min(root.width - 64, 620)
        title: root.confirmTitleForAction(backend.pendingConfirm.action || "")
        standardButtons: Controls.DialogButtonBox.NoButton
        onRejected: backend.cancelConfirmation()

        contentItem: Controls.Label {
            width: Math.max(200, confirmDialog.availableWidth)
            wrapMode: Text.Wrap
            color: root.fgColor
            text: {
                var p = backend.pendingConfirm || {}
                if (!p.active)
                    return ""
                var lines = []
                lines.push((lang === "pt" ? "Jogo: " : "Game: ") + (p.gameName || "—"))
                lines.push((lang === "pt" ? "Destino efetivo: " : "Effective target: ") + (p.target || "—"))
                if (p.action === "update" && p.previousVersion) {
                    lines.push((lang === "pt" ? "De: " : "From: ") + p.previousVersion + " (" + (p.previousBuildId || "?") + ")  →  "
                               + (lang === "pt" ? "Para: " : "To: ") + (p.version || "?") + " (" + (p.buildId || "?") + ")")
                } else if (p.action === "install" || p.action === "update") {
                    lines.push((lang === "pt" ? "Versão: " : "Version: ") + (p.version || "?") + " · build " + (p.buildId || "?") + " · " + (p.depsCount || 0) + " deps")
                } else if (p.action === "rollback" && p.rollbackDescription) {
                    lines.push((lang === "pt" ? "Ação de rollback: " : "Rollback action: ") + p.rollbackDescription)
                    if (p.fileCount > 0)
                        lines.push((lang === "pt" ? "Arquivos gerenciados atuais: " : "Current managed files: ") + p.fileCount)
                } else if (p.fileCount > 0) {
                    lines.push((lang === "pt" ? "Arquivos gerenciados: " : "Managed files: ") + p.fileCount)
                }
                if (p.repair) {
                    lines.push("")
                    lines.push(loc("repairNote"))
                }
                lines.push("")
                lines.push(loc("safeNote"))
                return lines.join("\n")
            }
        }

        footer: Controls.DialogButtonBox {
            Controls.Button {
                text: loc("cancel")
                onClicked: {
                    confirmDialog.close()
                    backend.cancelConfirmation()
                }
            }
            Controls.Button {
                highlighted: true
                text: root.confirmBtnForAction(backend.pendingConfirm.action || "")
                onClicked: {
                    confirmDialog.close()
                    backend.confirmAndExecute()
                }
            }
        }
    }
}
