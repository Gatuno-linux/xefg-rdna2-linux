import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import org.kde.kirigami as Kirigami

Controls.ApplicationWindow {
    id: root
    width: 1200
    height: 820
    minimumWidth: 920
    minimumHeight: 620
    color: Kirigami.Theme.backgroundColor

    property string lang: "pt"
    property var translations: ({
        pt: {
            appTitle: "XeFG RDNA 2 — ferramentas Linux",
            language: "EN",
            refresh: "Atualizar diagnóstico",
            tabDiag: "Diagnóstico",
            tabInstall: "Instalação",
            tabProfiles: "Perfis e pacing",
            environment: "Ambiente detectado",
            distro: "Sistema",
            kernel: "Kernel",
            session: "Sessão",
            presentation: "Backend de apresentação",
            presentationNone: "—",
            gpu: "GPU",
            gpuNone: "nenhuma GPU AMD/PCI detectada nos caminhos conhecidos",
            vulkan: "Vulkan",
            vulkanNone: "informação indisponível (vulkaninfo ausente ou sem dispositivo)",
            steam: "Steam / Proton",
            launchers: "Launchers",
            packages: "Pacotes do host",
            overrides: "Variáveis gráficas conhecidas",
            tools: "Ferramentas",
            opti: "OptiScaler e instalação",
            optiHint: "Selecione uma raiz ou informe o caminho que contém OptiScaler.ini.",
            gamesTitle: "Jogos detectados (Steam/Faugus)",
            gamesNone: "Nenhum jogo instalado detectado nos caminhos conhecidos.",
            gamesHint: "Selecione um jogo com OptiScaler para usar sua raiz; a detecção é somente leitura.",
            rootPath: "Raiz do OptiScaler",
            statusBtn: "Consultar status",
            verifyBtn: "Verificar arquivos",
            statusLabel: "Estado",
            statusNone: "sem instalação gerenciada selecionada",
            problems: "Problemas",
            exportTitle: "Exportar relatório",
            exportPath: "Arquivo novo",
            exportBtn: "Exportar JSON sanitizado",
            exportDone: "Use um caminho novo; o relatório não é sobrescrito.",
            noDoctor: "Execute o diagnóstico para ler o ambiente.",
            installHint: "Esta janela usa o mesmo tools/install.py do CLI. Nada é alterado sem confirmação e sem OptiScaler selecionado.",
            payloadDir: "Payload (diretório)",
            payloadArchive: "Payload (ZIP)",
            depsDir: "Diretório de dependências",
            mfg: "MFGUnlocker-v1.7.3.zip ou DLL",
            offline: "Offline",
            adopt: "Adotar arquivos idênticos existentes",
            dryRun: "Simulação (dry-run)",
            browse: "Escolher…",
            simulateInstall: "Simular instalação",
            install: "Instalar",
            update: "Atualizar",
            rollback: "Rollback",
            uninstall: "Desinstalar",
            confirmTitle: "Confirmar operação",
            confirmText: "A operação será executada somente na raiz OptiScaler selecionada, com backup/journal do instalador. Continuar?",
            confirm: "Executar",
            cancel: "Cancelar",
            profilesTitle: "Perfis preservados",
            profilesHint: "Stock e Hybrid7 são selecionados pelo runtime/INI; a GUI não edita OptiScaler.ini nem perfis de jogos.",
            profileStock: "Stock original, sempre disponível como fallback.",
            profileHybrid: "Hybrid7 oficial: máscara 0x1C238, sete camadas Wave32/DP4a e dez Stock.",
            profileExperimental: "Hybrid7 experimental para RX 6000 listadas sob Wine/Proton, com fallback Stock.",
            profilePick: "Perfil para opções de inicialização (prévia; a GUI não altera perfis)",
            profileEnv: "Steam/ambiente:",
            profileLaunch: "Launcher:",
            pacingTitle: "Recomendações de frame pacing",
            mode: "Modo",
            mode2: "2× (automático)",
            mode3: "3× (experimental)",
            pacing2: "2×: o candidato experimental é Overlap=aftercapture em cópia isolada do INI (Stock: +7,4% base e desvio KMS 1,831→0,306 ms; Hybrid7: +5,5% base e desvio 1,732→1,128 ms, com alternância residual). Não edite o perfil original nem use aftercapture em 3×; limite de taxa não melhorou o pacing.",
            pacing3: "3×: em 180 Hz, o melhor candidato local sem overlap foi 179 FPS (OverrideInterpolationCount=2 e FramerateLimit=179; desvio KMS ~0,12 ms, P99 ~6,1 ms). 177 é o valor histórico; não é limite universal e aftercapture não deve ser combinado com 3×.",
            labCommand: "Comando de laboratório (não executado por esta janela)",
            labBase: "Copie o OptiScaler.ini para uma pasta descartável e use o comando; nunca edite o perfil original.",
            biasNote: "XEFG_VK_GENERATED_BIAS_US (0–4000 µs) é experimental, desligado por padrão e ficou inerte no caminho D3D12/vkd3d; testar somente em host Vulkan nativo. O modo de apresentação forçado (0/1/3) não removeu a alternância do Hybrid7 nos testes FFXVI.",
            limits: "Limites: KMS mede vblank; não mede pixels, latência física nem descarte individual. Valide em cópias isoladas.",
            logTitle: "Log das operações",
            busy: "Executando…",
            statusOk: "íntegra",
            statusNotInstalled: "não instalada",
            statusDegraded: "degradada",
            statusUnknown: "desconhecido",
            gpuRef: "RX 6950 XT de referência",
            none: "nenhum",
            yes: "sim",
            no: "não"
        },
        en: {
            appTitle: "XeFG RDNA 2 — Linux tools",
            language: "PT",
            refresh: "Refresh diagnostics",
            tabDiag: "Diagnostics",
            tabInstall: "Installation",
            tabProfiles: "Profiles & pacing",
            environment: "Detected environment",
            distro: "System",
            kernel: "Kernel",
            session: "Session",
            presentation: "Presentation backend",
            presentationNone: "—",
            gpu: "GPU",
            gpuNone: "no AMD/PCI GPU found in known paths",
            vulkan: "Vulkan",
            vulkanNone: "information unavailable (vulkaninfo missing or no device)",
            steam: "Steam / Proton",
            launchers: "Launchers",
            packages: "Host packages",
            overrides: "Known graphics variables",
            tools: "Tools",
            opti: "OptiScaler and installation",
            optiHint: "Select a root or enter the folder containing OptiScaler.ini.",
            gamesTitle: "Detected games (Steam/Faugus)",
            gamesNone: "No installed game found in known paths.",
            gamesHint: "Select a game with OptiScaler to use its root; discovery is read-only.",
            rootPath: "OptiScaler root",
            statusBtn: "Query status",
            verifyBtn: "Verify files",
            statusLabel: "State",
            statusNone: "no managed installation selected",
            problems: "Problems",
            exportTitle: "Export report",
            exportPath: "New file",
            exportBtn: "Export sanitized JSON",
            exportDone: "Use a new path; reports are never overwritten.",
            noDoctor: "Run diagnostics to read the environment.",
            installHint: "This window calls the same tools/install.py backend. Nothing changes without confirmation and a selected OptiScaler root.",
            payloadDir: "Payload (directory)",
            payloadArchive: "Payload (ZIP)",
            depsDir: "Dependencies directory",
            mfg: "MFGUnlocker-v1.7.3.zip or DLL",
            offline: "Offline",
            adopt: "Adopt identical existing files",
            dryRun: "Simulation (dry-run)",
            browse: "Browse…",
            simulateInstall: "Simulate install",
            install: "Install",
            update: "Update",
            rollback: "Rollback",
            uninstall: "Uninstall",
            confirmTitle: "Confirm operation",
            confirmText: "The operation runs only on the selected OptiScaler root with installer backup/journal. Continue?",
            confirm: "Run",
            cancel: "Cancel",
            profilesTitle: "Preserved profiles",
            profilesHint: "Stock and Hybrid7 are selected by the runtime/INI; the GUI never edits OptiScaler.ini or game profiles.",
            profileStock: "Original Stock path, always available as fallback.",
            profileHybrid: "Official Hybrid7: mask 0x1C238, seven Wave32/DP4a layers and ten Stock layers.",
            profileExperimental: "Experimental Hybrid7 for listed RX 6000 cards under Wine/Proton, with Stock fallback.",
            profilePick: "Profile for launch option preview (read-only; the GUI never edits profiles)",
            profileEnv: "Steam/environment:",
            profileLaunch: "Launcher:",
            pacingTitle: "Frame pacing recommendations",
            mode: "Mode",
            mode2: "2× (automatic)",
            mode3: "3× (experimental)",
            pacing2: "2×: the experimental candidate is Overlap=aftercapture in an isolated INI copy (Stock: +7.4% base and KMS std 1.831→0.306 ms; Hybrid7: +5.5% base and KMS std 1.732→1.128 ms, with residual alternation). Do not edit the original profile or use aftercapture at 3×; a framerate limit did not improve pacing.",
            pacing3: "3×: at 180 Hz, the best local candidate without overlap was 179 FPS (OverrideInterpolationCount=2 and FramerateLimit=179; KMS std ~0.12 ms, P99 ~6.1 ms). 177 is the historical value; it is not a universal limit and aftercapture must not be combined with 3×.",
            labCommand: "Lab command (not executed by this window)",
            labBase: "Copy OptiScaler.ini to a disposable folder and use the command; never edit the original profile.",
            biasNote: "XEFG_VK_GENERATED_BIAS_US (0–4000 µs) is experimental, off by default, and was inert on the D3D12/vkd3d path; test only with a native Vulkan host. Forced present modes (0/1/3) did not remove Hybrid7 alternation in the FFXVI tests.",
            limits: "Limits: KMS measures vblank; it does not measure pixels, physical latency or individual drops. Validate on isolated copies.",
            logTitle: "Operation log",
            busy: "Running…",
            statusOk: "intact",
            statusNotInstalled: "not installed",
            statusDegraded: "degraded",
            statusUnknown: "unknown",
            gpuRef: "reference RX 6950 XT",
            none: "none",
            yes: "yes",
            no: "no"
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

    function selectedStatus() {
        if (!backend.status || !backend.status.installations)
            return null
        var items = backend.status.installations
        for (let i = 0; i < items.length; ++i) {
            if (items[i].path === backend.selectedRoot)
                return items[i]
        }
        return items.length > 0 ? items[0] : null
    }

    function statusText() {
        var item = selectedStatus()
        if (!item)
            return loc("statusNone")
        var state = item.status === "ok" ? loc("statusOk")
                  : item.status === "degraded" ? loc("statusDegraded")
                  : item.status === "not_installed" ? loc("statusNotInstalled")
                  : loc("statusUnknown")
        var text = state
        if (item.version)
            text += " · " + item.version + " · build " + (item.build_id || "?") + " · " + item.file_count + " files"
        if (item.libxess_fg)
            text += " · libxess_fg " + item.libxess_fg
        return text
    }

    function problemText() {
        var item = selectedStatus()
        if (!item || !item.problems || item.problems.length === 0)
            return ""
        return item.problems.join("\n")
    }

    function gpuSummary() {
        var env = (backend.doctor && backend.doctor.environment) ? backend.doctor.environment : null
        var gpu = env && env.gpu ? env.gpu : null
        if (!gpu || !gpu.cards || gpu.cards.length === 0)
            return loc("gpuNone")
        var parts = []
        for (let i = 0; i < gpu.cards.length; ++i) {
            const c = gpu.cards[i]
            parts.push(c.vendor + ":" + c.device + " (" + c.driver + ")" + (c.reference ? " — " + loc("gpuRef") : ""))
        }
        return parts.join("\n") + (gpu.note ? "\n" + gpu.note : "")
    }

    function vulkanSummary() {
        var env = (backend.doctor && backend.doctor.environment) ? backend.doctor.environment : null
        var v = env && env.vulkan ? env.vulkan : null
        if (!v || !v.available || !v.devices || v.devices.length === 0)
            return (v && v.note) ? v.note : loc("vulkanNone")
        var parts = []
        for (let i = 0; i < v.devices.length; ++i) {
            const d = v.devices[i]
            parts.push((d.deviceName || "?") + " — " + (d.driverName || "?") + (d.driverInfo ? " (" + d.driverInfo + ")" : ""))
        }
        return parts.join("\n")
    }

    function sessionSummary() {
        var env = (backend.doctor && backend.doctor.environment) ? backend.doctor.environment : null
        var s = env && env.session ? env.session : null
        if (!s)
            return "—"
        var parts = [s.type || "?"]
        if (s.wayland_display_set) parts.push("WAYLAND_DISPLAY")
        if (s.kde) parts.push("KDE")
        if (s.gamescope_hint) parts.push("Gamescope")
        return parts.join(" · ")
    }

    function presentationSummary() {
        var detail = (backend.doctor && backend.doctor.presentation_backend_detail)
                     ? backend.doctor.presentation_backend_detail
                     : ((backend.doctor && backend.doctor.environment && backend.doctor.environment.session)
                        ? backend.doctor.environment.session.presentation_backend_detail : null)
        if (!detail)
            return loc("presentationNone")
        var det = detail.detected_environment || {}
        var req = detail.requested_backend || {}
        var obs = detail.observed_backend || {}
        var lines = []
        lines.push((lang === "pt" ? "Ambiente detectado: " : "Detected environment: ")
                   + (det.session_type || "unknown") + " / " + (det.compositor || "unknown"))
        lines.push((lang === "pt" ? "Backend solicitado: " : "Requested backend: ")
                   + (req.backend || "unknown")
                   + (req.evidence && req.evidence.length ? " (" + req.evidence.join("; ") + ")" : ""))
        lines.push((lang === "pt" ? "Backend observado: " : "Observed backend: ")
                   + (obs.backend || "unknown")
                   + " [" + (obs.state || "unknown") + "]"
                   + (obs.evidence && obs.evidence.length ? " (" + obs.evidence.join("; ") + ")" : ""))
        return lines.join("\n")
    }

    function mapSummary(map) {
        if (!map)
            return loc("none")
        var keys = Object.keys(map)
        if (keys.length === 0)
            return loc("none")
        var parts = []
        for (let i = 0; i < keys.length; ++i)
            parts.push(keys[i] + "=" + map[keys[i]])
        return parts.join(", ")
    }

    function listSummary(value) {
        if (!value || value.length === 0)
            return loc("none")
        return value.join(", ")
    }

    function profileDescription(name) {
        var p = (backend.profiles && backend.profiles.profiles) ? backend.profiles.profiles[name] : null
        if (p && p.runtime)
            return p.runtime + "\n" + p.activation
        if (name === "stock") return loc("profileStock")
        if (name === "hybrid7") return loc("profileHybrid")
        return loc("profileExperimental")
    }

    function pacingText() {
        return pacingMode === "3" ? loc("pacing3") : loc("pacing2")
    }

    function labCommand() {
        var root = backend.selectedRoot || "OptiScaler.ini"
        if (pacingMode === "3")
            return "python3 -B tools/present/pacing_lab.py \"" + root + "\" --multiplier 3 --limit 179 > lab-3x.ini"
        return "python3 -B tools/present/pacing_lab.py \"" + root + "\" --multiplier 2 --overlap aftercapture > lab-2x.ini"
    }

    function profileOverride(envValue) {
        if (envValue === "auto")
            return loc("profileEnv") + " (automático/INI)\n" + loc("profileLaunch") + " python3 tools/rdna2.py hybrid7 \"$ROOT\" -- wine jogo.exe"
        return loc("profileEnv") + " XEFG_RDNA2_PROFILE=" + envValue + " %command%\n"
               + loc("profileLaunch") + " python3 tools/rdna2.py " + envValue
               + " \"$ROOT\" -- wine jogo.exe"
    }

    function beginAction(action, dryRun) {
        if (!backend.selectedRoot) {
            backend.lastMessage = ""
            return
        }
        if (dryRun) {
            backend.runAction(action, payloadDirField.text, payloadArchiveField.text,
                              depsDirField.text, mfgField.text, true, adoptCheck.checked, offlineCheck.checked)
            return
        }
        confirmDialog.pendingAction = action
        confirmDialog.pendingDryRun = false
        confirmDialog.open()
    }

    property string lastPayloadDir: ""
    property bool profilesRequested: false
    property bool gamesRequested: false
    property int tabIndex: 0
    property string pacingMode: "2"
    property string previewProfile: "hybrid7"

    Connections {
        target: backend
        function onBusyChanged() {
            if (backend.busy)
                return
            if (!root.profilesRequested) {
                root.profilesRequested = true
                backend.loadProfiles()
            } else if (!root.gamesRequested) {
                root.gamesRequested = true
                backend.loadGames()
            }
        }
    }

    Component.onCompleted: {
        backend.refresh()
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 8

            RowLayout {
                Layout.fillWidth: true
                Layout.margins: 8
                Kirigami.Heading {
                    text: loc("appTitle")
                    level: 2
                    Layout.fillWidth: true
                }
                Controls.Label {
                    visible: backend.busy
                    text: loc("busy")
                }
                Controls.BusyIndicator {
                    visible: backend.busy
                    running: backend.busy
                    implicitWidth: 28
                    implicitHeight: 28
                }
                Controls.Button {
                    text: loc("language")
                    activeFocusOnTab: true
                    Accessible.role: Accessible.Button
                    Accessible.name: lang === "pt" ? "Alternar idioma para inglês" : "Switch language to Portuguese"
                    onClicked: root.lang = root.lang === "pt" ? "en" : "pt"
                }
                Controls.Button {
                    text: loc("refresh")
                    enabled: !backend.busy
                    activeFocusOnTab: true
                    Accessible.role: Accessible.Button
                    Accessible.name: loc("refresh")
                    onClicked: backend.refresh()
                }
            }

            Controls.Label {
                Layout.fillWidth: true
                Layout.leftMargin: 8
                Layout.rightMargin: 8
                visible: text.length > 0
                text: backend.lastError.length > 0 ? backend.lastError : backend.lastMessage
                color: backend.lastError.length > 0 ? Kirigami.Theme.negativeTextColor : Kirigami.Theme.textColor
                wrapMode: Text.Wrap
            }

            Controls.TabBar {
                id: tabs
                Layout.fillWidth: true
                currentIndex: root.tabIndex
                onCurrentIndexChanged: root.tabIndex = currentIndex
                Controls.TabButton { text: loc("tabDiag"); Accessible.name: loc("tabDiag") }
                Controls.TabButton { text: loc("tabInstall"); Accessible.name: loc("tabInstall") }
                Controls.TabButton { text: loc("tabProfiles"); Accessible.name: loc("tabProfiles") }
            }

            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: root.tabIndex

                // ---------------- Diagnostics ----------------
                Controls.ScrollView {
                    id: diagScroll
                    clip: true
                    Controls.ScrollBar.vertical.policy: Controls.ScrollBar.AsNeeded
                    ColumnLayout {
                        width: diagScroll.availableWidth
                        spacing: 8
                        Item { Layout.preferredHeight: 4 }

                        Controls.Label {
                            text: loc("environment")
                            font.bold: true
                            font.pixelSize: 16
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("distro") + ": " + ((backend.doctor.environment && backend.doctor.environment.platform)
                                  ? backend.doctor.environment.platform.distro + " (" + backend.doctor.environment.platform.kernel + ")" : "—")
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("session") + ": " + root.sessionSummary()
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("presentation") + ":\n" + root.presentationSummary()
                            Accessible.role: Accessible.StaticText
                            Accessible.name: loc("presentation")
                            Accessible.description: root.presentationSummary()
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("gpu") + ":\n" + root.gpuSummary()
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("vulkan") + ":\n" + root.vulkanSummary()
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("steam") + ": " + ((backend.doctor.environment && backend.doctor.environment.steam)
                                  ? "native=" + (backend.doctor.environment.steam.native ? loc("yes") : loc("no"))
                                    + ", flatpak=" + (backend.doctor.environment.steam.flatpak ? loc("yes") : loc("no"))
                                    + ", runtimes=" + root.listSummary(backend.doctor.environment.steam.runtimes)
                                    + ", prefixes=" + backend.doctor.environment.steam.proton_prefix_count
                                    + ", proton=" + root.listSummary(backend.doctor.environment.steam.proton_versions)
                                  : "—")
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("launchers") + ": " + root.mapSummary(backend.doctor.environment ? backend.doctor.environment.launchers : null)
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("packages") + ": " + root.mapSummary(backend.doctor.environment ? backend.doctor.environment.packages : null)
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("overrides") + ": " + root.mapSummary(backend.doctor.environment ? backend.doctor.environment.overrides : null)
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("tools") + ": " + root.mapSummary(backend.doctor.environment ? backend.doctor.environment.tools : null)
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: "vkd3d handoff: " + ((backend.doctor && backend.doctor.vkd3d_handoff && backend.doctor.vkd3d_handoff.summary)
                                  ? backend.doctor.vkd3d_handoff.summary : "—")
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            color: Kirigami.Theme.disabledTextColor
                            text: backend.doctor && backend.doctor.text ? backend.doctor.text : loc("noDoctor")
                            visible: false
                        }

                        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Kirigami.Theme.disabledTextColor; opacity: 0.4 }

                        Controls.Label {
                            text: loc("opti")
                            font.bold: true
                            font.pixelSize: 16
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("optiHint")
                            color: Kirigami.Theme.disabledTextColor
                        }
                        Controls.ComboBox {
                            id: candidateBox
                            Layout.fillWidth: true
                            model: (backend.doctor.environment && backend.doctor.environment.optiscaler_candidates)
                                   ? backend.doctor.environment.optiscaler_candidates : []
                            textRole: "path"
                            enabled: candidateBox.count > 0 && !backend.busy
                            onActivated: function(index) {
                                if (candidateBox.model && candidateBox.model[index])
                                    backend.selectedRoot = candidateBox.model[index].path
                            }
                        }
                        Controls.TextField {
                            Layout.fillWidth: true
                            placeholderText: loc("rootPath")
                            text: backend.selectedRoot
                            onEditingFinished: backend.selectedRoot = text
                        }
                        Controls.Label {
                            text: loc("gamesTitle")
                            font.bold: true
                        }
                        Controls.ComboBox {
                            id: gamesBox
                            Layout.fillWidth: true
                            model: backend.games
                            textRole: "name"
                            enabled: count > 0 && !backend.busy
                            onActivated: function(index) {
                                if (backend.games && backend.games[index] && backend.games[index].optiscaler_dir)
                                    backend.selectedRoot = backend.games[index].optiscaler_dir
                            }
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            visible: backend.games.length === 0
                            color: Kirigami.Theme.disabledTextColor
                            text: loc("gamesNone")
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            visible: backend.games.length > 0
                            color: Kirigami.Theme.disabledTextColor
                            text: loc("gamesHint")
                        }
                        RowLayout {
                            Controls.Button {
                                text: loc("statusBtn")
                                enabled: !backend.busy && backend.selectedRoot.length > 0
                                onClicked: backend.refreshStatus()
                            }
                            Controls.Button {
                                text: loc("verifyBtn")
                                enabled: !backend.busy && backend.selectedRoot.length > 0
                                onClicked: backend.verifyInstall()
                            }
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("statusLabel") + ": " + root.statusText()
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            visible: root.problemText().length > 0
                            color: Kirigami.Theme.negativeTextColor
                            text: loc("problems") + ":\n" + root.problemText()
                        }
                        Controls.Label {
                            text: loc("exportTitle")
                            font.bold: true
                        }
                        Controls.Label {
                            text: loc("exportDone")
                            color: Kirigami.Theme.disabledTextColor
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Controls.TextField {
                                id: reportField
                                Layout.fillWidth: true
                                text: "~/xefg-rdna2-report.json"
                            }
                            Controls.Button {
                                text: loc("exportBtn")
                                enabled: !backend.busy
                                onClicked: backend.exportReport(reportField.text)
                            }
                        }
                        Item { Layout.preferredHeight: 8 }
                    }
                }

                // ---------------- Installation ----------------
                Controls.ScrollView {
                    id: installScroll
                    clip: true
                    Controls.ScrollBar.vertical.policy: Controls.ScrollBar.AsNeeded
                    ColumnLayout {
                        width: installScroll.availableWidth
                        spacing: 8
                        Item { Layout.preferredHeight: 4 }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("installHint")
                            color: Kirigami.Theme.disabledTextColor
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            font.bold: true
                            text: loc("rootPath") + ": " + (backend.selectedRoot || "—")
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("statusLabel") + ": " + root.statusText()
                        }

                        GridLayout {
                            Layout.fillWidth: true
                            columns: 3
                            columnSpacing: 8
                            rowSpacing: 6

                            Controls.Label { text: loc("payloadDir") }
                            Controls.TextField { id: payloadDirField; Layout.fillWidth: true; placeholderText: "/caminho/payload" }
                            Controls.Button {
                                text: loc("browse")
                                onClicked: { folderDialog.targetField = payloadDirField; folderDialog.open() }
                            }

                            Controls.Label { text: loc("payloadArchive") }
                            Controls.TextField { id: payloadArchiveField; Layout.fillWidth: true; placeholderText: "/caminho/payload.zip" }
                            Controls.Button {
                                text: loc("browse")
                                onClicked: { fileDialog.targetField = payloadArchiveField; fileDialog.open() }
                            }

                            Controls.Label { text: loc("depsDir") }
                            Controls.TextField { id: depsDirField; Layout.fillWidth: true; placeholderText: "/caminho/deps" }
                            Controls.Button {
                                text: loc("browse")
                                onClicked: { folderDialog.targetField = depsDirField; folderDialog.open() }
                            }

                            Controls.Label { text: loc("mfg") }
                            Controls.TextField { id: mfgField; Layout.fillWidth: true; placeholderText: "MFGUnlocker-v1.7.3.zip" }
                            Controls.Button {
                                text: loc("browse")
                                onClicked: { fileDialog.targetField = mfgField; fileDialog.open() }
                            }
                        }

                        RowLayout {
                            Controls.CheckBox { id: offlineCheck; text: loc("offline") }
                            Controls.CheckBox { id: adoptCheck; text: loc("adopt") }
                        }
                        Controls.CheckBox { id: dryRunCheck; text: loc("dryRun") }

                        Flow {
                            Layout.fillWidth: true
                            spacing: 8
                            Controls.Button {
                                text: loc("simulateInstall")
                                enabled: !backend.busy && backend.selectedRoot.length > 0
                                onClicked: root.beginAction("install", true)
                            }
                            Controls.Button {
                                text: loc("install")
                                highlighted: true
                                enabled: !backend.busy && backend.selectedRoot.length > 0
                                onClicked: root.beginAction(dryRunCheck.checked ? "install" : "install", dryRunCheck.checked)
                            }
                            Controls.Button {
                                text: loc("update")
                                enabled: !backend.busy && backend.selectedRoot.length > 0
                                onClicked: root.beginAction("update", dryRunCheck.checked)
                            }
                            Controls.Button {
                                text: loc("rollback")
                                enabled: !backend.busy && backend.selectedRoot.length > 0
                                onClicked: root.beginAction("rollback", dryRunCheck.checked)
                            }
                            Controls.Button {
                                text: loc("uninstall")
                                enabled: !backend.busy && backend.selectedRoot.length > 0
                                onClicked: root.beginAction("uninstall", dryRunCheck.checked)
                            }
                        }
                        Item { Layout.preferredHeight: 8 }
                    }
                }

                // ---------------- Profiles & pacing ----------------
                Controls.ScrollView {
                    id: profilesScroll
                    clip: true
                    Controls.ScrollBar.vertical.policy: Controls.ScrollBar.AsNeeded
                    ColumnLayout {
                        width: profilesScroll.availableWidth
                        spacing: 8
                        Item { Layout.preferredHeight: 4 }
                        Controls.Label {
                            text: loc("profilesTitle")
                            font.bold: true
                            font.pixelSize: 16
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            color: Kirigami.Theme.disabledTextColor
                            text: loc("profilesHint")
                        }
                        Controls.Label { Layout.fillWidth: true; wrapMode: Text.Wrap; text: "Stock — " + root.profileDescription("stock") }
                        Controls.Label { Layout.fillWidth: true; wrapMode: Text.Wrap; text: "Hybrid7 — " + root.profileDescription("hybrid7") }
                        Controls.Label { Layout.fillWidth: true; wrapMode: Text.Wrap; text: "Hybrid7 experimental — " + root.profileDescription("hybrid7-experimental") }

                        Controls.Label { text: loc("profilePick"); font.bold: true }
                        Controls.ComboBox {
                            Layout.fillWidth: true
                            model: ["auto", "stock", "hybrid7", "hybrid7-experimental"]
                            onActivated: function(index) {
                                root.previewProfile = ["auto", "stock", "hybrid7", "hybrid7-experimental"][index]
                            }
                        }
                        Controls.TextArea {
                            Layout.fillWidth: true
                            readOnly: true
                            selectByMouse: true
                            wrapMode: TextEdit.WrapAnywhere
                            font.family: "monospace"
                            text: root.profileOverride(root.previewProfile)
                        }

                        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Kirigami.Theme.disabledTextColor; opacity: 0.4 }

                        Controls.Label {
                            text: loc("pacingTitle")
                            font.bold: true
                            font.pixelSize: 16
                        }
                        RowLayout {
                            Controls.Label { text: loc("mode") }
                            Controls.ComboBox {
                                model: [loc("mode2"), loc("mode3")]
                                currentIndex: root.pacingMode === "3" ? 1 : 0
                                onActivated: function(index) { root.pacingMode = index === 1 ? "3" : "2" }
                            }
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: root.pacingText()
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("labBase")
                            color: Kirigami.Theme.disabledTextColor
                        }
                        Controls.Label {
                            text: loc("labCommand")
                            font.bold: true
                        }
                        Controls.TextArea {
                            Layout.fillWidth: true
                            readOnly: true
                            selectByMouse: true
                            wrapMode: TextEdit.WrapAnywhere
                            font.family: "monospace"
                            text: root.labCommand()
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: loc("biasNote")
                        }
                        Controls.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            color: Kirigami.Theme.disabledTextColor
                            text: loc("limits")
                        }
                        Item { Layout.preferredHeight: 8 }
                    }
                }
            }

            Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Kirigami.Theme.disabledTextColor; opacity: 0.4 }

            Controls.Label {
                Layout.leftMargin: 8
                text: loc("logTitle")
                font.bold: true
            }
            Controls.ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: 150
                Layout.leftMargin: 8
                Layout.rightMargin: 8
                Layout.bottomMargin: 8
                clip: true
                Controls.TextArea {
                    id: logArea
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.Wrap
                    font.family: "monospace"
                    text: backend.log
                    onTextChanged: cursorPosition = length
                }
            }
        }

    FolderDialog {
        id: folderDialog
        title: loc("browse")
        property var targetField: null
        onAccepted: {
            if (targetField)
                targetField.text = root.localPath(selectedFolder)
        }
    }

    FileDialog {
        id: fileDialog
        title: loc("browse")
        property var targetField: null
        onAccepted: {
            if (targetField)
                targetField.text = root.localPath(selectedFile)
        }
    }

    Controls.Dialog {
        id: confirmDialog
        title: loc("confirmTitle")
        modal: true
        anchors.centerIn: parent
        width: Math.min(parent.width - 80, 520)
        property string pendingAction: ""
        property bool pendingDryRun: false
        standardButtons: Controls.DialogButtonBox.NoButton
        Controls.Label {
            width: parent.width
            wrapMode: Text.Wrap
            text: loc("confirmText")
                  + "\n\n" + (lang === "pt" ? "Ação: " : "Action: ") + confirmDialog.pendingAction
                  + "\n" + (lang === "pt" ? "Raiz: " : "Root: ") + backend.selectedRoot
                  + "\n" + (lang === "pt" ? "Modo: " : "Mode: ")
                  + (confirmDialog.pendingDryRun ? "dry-run" : (lang === "pt" ? "aplicar alterações" : "apply changes"))
                  + (offlineCheck.checked ? " · offline" : "")
                  + (adoptCheck.checked ? " · adopt" : "")
                  + "\n" + (lang === "pt" ? "OptiScaler.ini e perfis originais não são editados." : "OptiScaler.ini and original profiles are not edited.")
        }
        footer: Controls.DialogButtonBox {
            Controls.Button {
                text: loc("cancel")
                onClicked: confirmDialog.close()
            }
            Controls.Button {
                text: loc("confirm")
                highlighted: true
                onClicked: {
                    var action = confirmDialog.pendingAction
                    var dry = confirmDialog.pendingDryRun
                    confirmDialog.close()
                    backend.runAction(action, payloadDirField.text, payloadArchiveField.text,
                                      depsDirField.text, mfgField.text, dry,
                                      adoptCheck.checked, offlineCheck.checked)
                }
            }
        }
    }
}
