import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Model.js" as Model

// Wrapper panel that embeds the Workspace Map KeyboardPanel
// This allows BarWidget to inject anchorItem/bar before the panel opens
Panel {
    id: root
    moduleName: "kiat.workspace-map"
    // IPC handled by BarWidget only
    manageIpc: false

    property var anchorItem: null
    property var hostWidget: null
    readonly property var barIdentity: hostWidget || root
    readonly property var appLibrary: root.bar && root.bar.shell ? root.bar.shell.appLibrary : null
    property var pendingLaunchEntry: null
    property bool canGoBack: false
    property bool canGoForward: false

    function syncHistory() {
        var snap = Model.historySnapshot()
        canGoBack = snap.canBack
        canGoForward = snap.canForward
    }

    function goBack() {
        if (hostWidget && typeof hostWidget.goBack === "function") {
            hostWidget.goBack()
        } else {
            var target = Model.stepBack()
            syncHistory()
            if (target !== null) Hyprland.dispatch("hl.dsp.focus({ workspace = " + JSON.stringify(String(target)) + " })")
        }
        panel.refreshData()
    }

    function goForward() {
        if (hostWidget && typeof hostWidget.goForward === "function") {
            hostWidget.goForward()
        } else {
            var target = Model.stepForward()
            syncHistory()
            if (target !== null) Hyprland.dispatch("hl.dsp.focus({ workspace = " + JSON.stringify(String(target)) + " })")
        }
        panel.refreshData()
    }

    function refresh() {
        syncHistory()
        panel.refreshData()
    }

    function open() {
        Model.ensureInitialWorkspace(Hyprland)
        syncHistory()
        panel.appQuery = ""
        panel.appResults = []
        panel.appSelectedIndex = 0
        panel.refreshData()
        if (!bindingResolver.running) bindingResolver.running = true
        root.controller.show()
        Qt.callLater(function() {
            if (root.opened) setCenterHoverRevealSuppressed(true)
        })
    }

    function close() {
        setCenterHoverRevealSuppressed(false)
        root.controller.hide()
    }

    function switchPanel(direction) {
        if (root.bar && typeof root.bar.switchPanelFrom === "function")
            return root.bar.switchPanelFrom(root.barIdentity, direction)
        return false
    }

    function setCenterHoverRevealSuppressed(value) {
        if (root.bar && typeof root.bar.setCenterHoverRevealSuppressed === "function")
            root.bar.setCenterHoverRevealSuppressed(value)
        else if (root.bar && "centerHoverRevealSuppressed" in root.bar)
            root.bar.centerHoverRevealSuppressed = value
    }

    Connections {
        target: Hyprland
        function onRawEvent(event) {
            if (!root.opened || !event) return
            var name = String(event.name || "")
            if (name === "workspacev2" || name === "moveworkspacev2" ||
                name === "openwindow" || name === "closewindow" ||
                name === "movewindowv2" || name === "windowtitlev2" ||
                name === "focusedmonv2" || name === "monitoradded" ||
                name === "monitorremoved" || name === "changeworkspaceid") {
                panel.refreshData()
            }
        }
    }

    Process {
        id: procResolver
        stdout: StdioCollector {
            waitForEnd: true
            onStreamFinished: {
                try {
                    var parsed = JSON.parse(String(text || "{}"))
                    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
                        panel.terminalProcs = parsed
                        panel.workspaceData = Model.buildWorkspaceData(Hyprland, panel.terminalProcs, panel.specialShortcuts)
                    }
                } catch (e) {
                }
            }
        }
        onExited: {
            if (panel.pendingProcRefresh) {
                panel.pendingProcRefresh = false
                panel.refreshTerminalProcs()
            }
        }
    }

    Process {
        id: bindingResolver
        command: ["hyprctl", "binds", "-j"]
        stdout: StdioCollector {
            waitForEnd: true
            onStreamFinished: {
                try {
                    var bindings = JSON.parse(String(text))
                    if (!Array.isArray(bindings)) throw new Error("expected a list of bindings")
                    panel.specialShortcuts = Model.specialWorkspaceShortcuts(bindings)
                    panel.workspaceData = Model.buildWorkspaceData(Hyprland, panel.terminalProcs, panel.specialShortcuts)
                } catch (e) {
                    console.warn("Workspace Map: could not read workspace shortcuts:", e)
                }
            }
        }
        onExited: function(exitCode) {
            if (exitCode !== 0) console.warn("Workspace Map: hyprctl binds failed:", exitCode)
        }
    }

    KeyboardPanel {
        id: panel
        anchorItem: root.anchorItem
        owner: root.barIdentity
        bar: root.bar
        open: root.opened
        centerOnBar: false
        focusTarget: panel.loadedContent ? panel.loadedContent.searchInput : null
        padding: Commons.Style.space(12)
        contentWidth: panel.fittedContentWidth(Commons.Style.space(panel.hasSpecialWorkspaces ? 1100 : 860))
        contentHeight: panel.fittedContentHeight(panel.loadedContentHeight, Commons.Style.space(700))

        readonly property int maxWindowsPerWorkspace: 8
        property var workspaceData: []
        property var terminalProcs: ({})
        property var specialShortcuts: ({})
        readonly property bool hasSpecialWorkspaces: workspaceData.length > 0 && workspaceData[workspaceData.length - 1].isSpecial === true
        property string appQuery: ""
        property var appResults: []
        property int appSelectedIndex: 0
        property bool pendingProcRefresh: false
        readonly property string procScriptPath: decodeURIComponent(Qt.resolvedUrl("terminal_procs.py").toString().replace(/^file:\/\//, ""))

        onLoadedContentChanged: {
            if (open && loadedContent) Qt.callLater(function() {
                if (panel.open && panel.focusTarget) panel.focusTarget.forceActiveFocus()
            })
        }

        signal workspaceSelected(var workspace)

        onWorkspaceSelected: function(workspace) {
            root.close()
            if (workspace.isSpecial) {
                Hyprland.dispatch("hl.dsp.workspace.toggle_special(" + JSON.stringify(workspace.name.substring(8)) + ")")
            } else {
                var id = Number(workspace.id)
                var target = id > 0 ? String(Math.round(id)) : "name:" + workspace.name
                Hyprland.dispatch("hl.dsp.focus({ workspace = " + JSON.stringify(target) + " })")
            }
        }

        function refreshData() {
            panel.workspaceData = Model.buildWorkspaceData(Hyprland, panel.terminalProcs, panel.specialShortcuts)
            refreshAppResults()
            refreshTerminalProcs()
        }

        function refreshAppResults() {
            if (!root.appLibrary || !panel.appQuery.trim()) {
                panel.appResults = []
                panel.appSelectedIndex = 0
                return
            }
            root.appLibrary.refreshIcons()
            panel.appResults = root.appLibrary.sortedEntries(panel.appQuery)
            panel.appSelectedIndex = Math.max(0, Math.min(panel.appSelectedIndex, panel.appResults.length - 1))
        }

        function launchApp(index) {
            var row = panel.appResults[index]
            var entry = row ? row.entry : null
            if (!entry || !root.appLibrary) return

            var monitorName = hostWidget && hostWidget.screenName ? String(hostWidget.screenName) : ""
            var focusedMonitor = Hyprland.focusedMonitor ? String(Hyprland.focusedMonitor.name || "") : ""
            root.close()
            if (monitorName && monitorName !== focusedMonitor) {
                Hyprland.dispatch('hl.dsp.focus({ monitor = "' + monitorName.replace(/\\/g, "\\\\").replace(/"/g, '\\"') + '" })')
                launchTimer.restart()
                root.pendingLaunchEntry = entry
            } else {
                root.appLibrary.launch(entry.id, root.appLibrary.entryName(entry))
            }
        }

        function refreshTerminalProcs() {
            var pids = Model.getTerminalPids(Hyprland)
            if (pids.length === 0) return
            if (procResolver.running) {
                pendingProcRefresh = true
                return
            }
            procResolver.command = ["python3", panel.procScriptPath].concat(pids)
            procResolver.running = true
        }

        function resolveAppName(winData) {
            var cls = winData && winData.class ? String(winData.class) : ""
            if (cls) {
                var entry = DesktopEntries.heuristicLookup(cls)
                if (entry && entry.name) return String(entry.name)
            }
            return winData && winData.primary ? String(winData.primary) : ""
        }

        function resolveAppDetail(winData, appName) {
            var title = winData && winData.title ? String(winData.title).trim() : ""
            if (!title) return ""
            var lowerApp = String(appName || "").toLowerCase()
            var lowerTitle = title.toLowerCase()
            if (lowerTitle === lowerApp) return ""
            if (/^[\w.-]+\.[a-z]{2,}(\/.*)?$/i.test(title)) return ""
            if (lowerApp === "discord") {
                title = title.replace(/^\(\d+\)\s*/, "").replace(/^Discord\s*\|\s*/i, "").trim()
            } else if (lowerApp) {
                var escaped = appName.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
                title = title.replace(new RegExp("\\s*(?:/|\\||-|—)\\s*" + escaped + "$", "i"), "")
                    .replace(new RegExp("^" + escaped + "\\s+(?:\\||-|—)\\s+", "i"), "").trim()
            }
            return title.toLowerCase() === lowerApp ? "" : title
        }

        function resolveAppIcon(appData) {
            var cls = appData && appData.class ? String(appData.class) : ""
            var iconName = appData && appData.iconName ? String(appData.iconName) : ""
            if (cls) {
                var entry = DesktopEntries.heuristicLookup(cls)
                if (entry && entry.icon) {
                    var entryPath = Quickshell.iconPath(entry.icon, true)
                    if (entryPath) return entryPath
                }
                var classPath = Quickshell.iconPath(cls.toLowerCase(), true)
                if (classPath) return classPath
            }
            var mapped = iconName === "browser" ? "web-browser"
                : (iconName === "terminal" ? "utilities-terminal"
                : (iconName === "code" ? "visual-studio-code" : iconName))
            if (mapped) {
                var mappedPath = Quickshell.iconPath(mapped, true)
                if (mappedPath) return mappedPath
            }
            return ""
        }

        function fallbackGlyph(iconName) {
            if (iconName === "browser") return "󰖟"
            if (iconName === "terminal") return "󰆍"
            if (iconName === "code") return "󰨞"
            if (iconName === "discord") return "󰙯"
            return "󰟢"
        }

        Component.onCompleted: {
            panel.refreshData()
        }

        content: PanelKeyCatcher {
            id: keyCatcher
            property alias searchInput: appSearchInput
            implicitHeight: contentColumn.implicitHeight
            anchors.fill: parent
            blocked: appSearchInput.activeFocus
            onCloseRequested: root.close()
            onTabRequested: function(direction) { root.switchPanel(direction) }
            onTextKey: function(t) {
                if (t === "[") root.goBack()
                else if (t === "]") root.goForward()
            }

            ColumnLayout {
                id: contentColumn
                anchors.fill: parent
                spacing: Commons.Style.space(8)

                readonly property color fg: Commons.Color.popups.text || Commons.Color.foreground
                readonly property color accent: Commons.Color.accent
                readonly property string fontFamily: panel.bar ? panel.bar.fontFamily : Commons.Style.font.family

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Commons.Style.space(8)

                    Text {
                        textFormat: Text.PlainText
                        text: "Workspace Map"
                        font.family: contentColumn.fontFamily
                        font.pixelSize: Commons.Style.font.subtitle
                        font.weight: Font.DemiBold
                        color: contentColumn.fg
                    }

                    Row {
                        spacing: Commons.Style.space(4)

                        PanelActionButton {
                            iconText: "󰅁"
                            fontFamily: contentColumn.fontFamily
                            fontSize: Commons.Style.font.iconLarge
                            size: Commons.Style.space(23)
                            bordered: true
                            foreground: contentColumn.fg
                            hoverColor: contentColumn.accent
                            enabled: root.canGoBack
                            opacity: enabled ? 1 : 0.35
                            tooltipText: "Back (Super + [)"
                            onClicked: root.goBack()
                        }

                        PanelActionButton {
                            iconText: "󰅂"
                            fontFamily: contentColumn.fontFamily
                            fontSize: Commons.Style.font.iconLarge
                            size: Commons.Style.space(23)
                            bordered: true
                            foreground: contentColumn.fg
                            hoverColor: contentColumn.accent
                            enabled: root.canGoForward
                            opacity: enabled ? 1 : 0.35
                            tooltipText: "Forward (Super + ])"
                            onClicked: root.goForward()
                        }
                    }

                    Item {
                        Layout.preferredWidth: Commons.Style.space(220)
                        Layout.preferredHeight: Commons.Style.space(30)

                        TextInput {
                            id: appSearchInput
                            anchors.fill: parent
                            verticalAlignment: TextInput.AlignVCenter
                            clip: true
                            color: contentColumn.fg
                            selectionColor: contentColumn.accent
                            selectedTextColor: contentColumn.fg
                            font.family: contentColumn.fontFamily
                            font.pixelSize: Commons.Style.font.body
                            onTextChanged: {
                                if (panel.appQuery !== text) {
                                    panel.appQuery = text
                                    panel.appSelectedIndex = 0
                                    panel.refreshAppResults()
                                }
                            }
                            Keys.onPressed: function(event) {
                                if (panel.appQuery !== "" && panel.appResults.length > 0) {
                                    if (event.key === Qt.Key_Down) {
                                        panel.appSelectedIndex = Math.min(panel.appSelectedIndex + 1, panel.appResults.length - 1)
                                        appSearchResults.positionViewAtIndex(panel.appSelectedIndex, ListView.Contain)
                                        event.accepted = true
                                        return
                                    } else if (event.key === Qt.Key_Up) {
                                        panel.appSelectedIndex = Math.max(panel.appSelectedIndex - 1, 0)
                                        appSearchResults.positionViewAtIndex(panel.appSelectedIndex, ListView.Contain)
                                        event.accepted = true
                                        return
                                    } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                        panel.launchApp(panel.appSelectedIndex)
                                        event.accepted = true
                                        return
                                    }
                                }
                                if (event.key === Qt.Key_Escape) {
                                    if (text) text = ""
                                    else root.close()
                                    event.accepted = true
                                } else if (event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab) {
                                    root.switchPanel((event.modifiers & Qt.ShiftModifier) || event.key === Qt.Key_Backtab ? -1 : 1)
                                    event.accepted = true
                                }
                            }
                        }

                        Connections {
                            target: panel
                            function onAppQueryChanged() {
                                if (appSearchInput.text !== panel.appQuery) {
                                    appSearchInput.text = panel.appQuery
                                }
                            }
                        }

                        Text {
                            anchors.fill: appSearchInput
                            visible: !appSearchInput.text && !appSearchInput.preeditText
                            textFormat: Text.PlainText
                            text: "Go..."
                            verticalAlignment: Text.AlignVCenter
                            color: contentColumn.fg
                            opacity: 0.58
                            font.family: contentColumn.fontFamily
                            font.pixelSize: Commons.Style.font.body
                            leftPadding: appSearchInput.leftPadding + (appSearchInput.activeFocus ? Commons.Style.space(5) : 0)
                            rightPadding: appSearchInput.rightPadding
                            elide: Text.ElideRight
                        }
                    }

                    Item { Layout.fillWidth: true }
                }

                Flickable {
                    id: scrollArea
                    visible: appSearchInput.text === ""
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    implicitHeight: workspaceGrid.implicitHeight
                    contentWidth: width
                    contentHeight: workspaceGrid.implicitHeight
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    interactive: contentHeight > height

                    RowLayout {
                        id: workspaceGrid
                        width: scrollArea.width
                        spacing: Commons.Style.space(10)

                        Repeater {
                            model: panel.workspaceData

                            Column {
                                id: monitorCol
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                Layout.minimumWidth: 0
                                Layout.alignment: Qt.AlignTop
                                spacing: Commons.Style.space(4)

                                readonly property var monitorData: modelData
                                readonly property string monitorName: monitorData.name || ""
                                readonly property string monitorDescription: monitorData.description || ""

                                Rectangle {
                                    width: parent.width
                                    height: Commons.Style.space(26)
                                    radius: Commons.Style.cornerRadius
                                    color: Util.alpha(contentColumn.fg, 0.08)
                                    border.color: Util.alpha(contentColumn.fg, 0.14)
                                    border.width: Commons.Style.spacing.hairline

                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: Commons.Style.space(8)
                                        anchors.rightMargin: Commons.Style.space(8)
                                        spacing: Commons.Style.space(6)

                                        Text {
                                            textFormat: Text.PlainText
                                            text: "󰍹"
                                            font.family: contentColumn.fontFamily
                                            font.pixelSize: Commons.Style.font.iconSmall
                                            color: contentColumn.fg
                                            opacity: 0.8
                                        }

                                        Text {
                                            Layout.fillWidth: true
                                            textFormat: Text.PlainText
                                            text: monitorCol.monitorDescription || monitorCol.monitorName
                                            font.family: contentColumn.fontFamily
                                            font.pixelSize: Commons.Style.font.bodySmall
                                            font.weight: Font.Medium
                                            color: contentColumn.fg
                                            elide: Text.ElideRight
                                        }

                                        Text {
                                            textFormat: Text.PlainText
                                            text: monitorCol.monitorName
                                            font.family: contentColumn.fontFamily
                                            font.pixelSize: Commons.Style.font.caption
                                            color: contentColumn.fg
                                            opacity: 0.45
                                        }
                                    }
                                }

                                Column {
                                    width: parent.width
                                    spacing: Commons.Style.space(3)

                                    Repeater {
                                        model: monitorCol.monitorData.workspaces

                                        MouseArea {
                                            id: wsMouseArea
                                            required property var modelData
                                            readonly property var workspaceData: modelData
                                            readonly property bool isActive: workspaceData.isActive === true
                                            readonly property bool hasWindows: workspaceData.hasWindows === true
                                            readonly property var winList: workspaceData.windows || []
                                            width: parent.width
                                            height: Math.max(Commons.Style.space(34), wsRow.implicitHeight + Commons.Style.space(10))
                                            cursorShape: Qt.PointingHandCursor
                                            hoverEnabled: true

                                            onClicked: {
                                                panel.workspaceSelected(workspaceData)
                                            }

                                            Rectangle {
                                                anchors.fill: parent
                                                radius: Commons.Style.cornerRadius
                                                color: wsMouseArea.containsMouse
                                                    ? Util.alpha(contentColumn.fg, 0.08)
                                                    : (wsMouseArea.isActive ? Util.alpha(contentColumn.accent, 0.13) : Util.alpha(contentColumn.fg, 0.025))
                                                border.color: wsMouseArea.isActive
                                                    ? contentColumn.accent
                                                    : (wsMouseArea.containsMouse ? Util.alpha(contentColumn.fg, 0.2) : Util.alpha(contentColumn.fg, 0.09))
                                                border.width: wsMouseArea.isActive ? 1.5 : Commons.Style.spacing.hairline

                                                RowLayout {
                                                    id: wsRow
                                                    anchors.left: parent.left
                                                    anchors.right: parent.right
                                                    anchors.verticalCenter: parent.verticalCenter
                                                    anchors.leftMargin: Commons.Style.space(8)
                                                    anchors.rightMargin: Commons.Style.space(8)
                                                    spacing: Commons.Style.space(8)

                                                    Column {
                                                        Layout.minimumWidth: Commons.Style.space(88)
                                                        Layout.maximumWidth: Commons.Style.space(88)
                                                        Layout.preferredWidth: Commons.Style.space(88)
                                                        Layout.alignment: Qt.AlignVCenter
                                                        spacing: Commons.Style.space(1)

                                                        Text {
                                                            width: parent.width
                                                            textFormat: Text.PlainText
                                                            text: wsMouseArea.workspaceData.isSpecial
                                                                ? wsMouseArea.workspaceData.name.substring(8)
                                                                : wsMouseArea.workspaceData.name
                                                            font.family: contentColumn.fontFamily
                                                            font.pixelSize: Commons.Style.font.body
                                                            font.weight: wsMouseArea.isActive ? Font.DemiBold : Font.Medium
                                                            color: wsMouseArea.isActive ? contentColumn.accent : contentColumn.fg
                                                            opacity: wsMouseArea.isActive ? 1 : 0.85
                                                            horizontalAlignment: Text.AlignHCenter
                                                            wrapMode: Text.Wrap
                                                            maximumLineCount: 2
                                                            elide: Text.ElideRight
                                                        }

                                                        Text {
                                                            visible: wsMouseArea.workspaceData.shortcut !== ""
                                                            width: parent.width
                                                            textFormat: Text.PlainText
                                                            text: wsMouseArea.workspaceData.shortcut
                                                            font.family: contentColumn.fontFamily
                                                            font.pixelSize: Math.max(9, Commons.Style.font.caption - 1)
                                                            color: contentColumn.fg
                                                            opacity: 0.42
                                                            horizontalAlignment: Text.AlignHCenter
                                                            elide: Text.ElideRight
                                                        }
                                                    }

                                                    Rectangle {
                                                        Layout.preferredWidth: 1
                                                        Layout.fillHeight: true
                                                        Layout.topMargin: Commons.Style.space(2)
                                                        Layout.bottomMargin: Commons.Style.space(2)
                                                        color: wsMouseArea.isActive
                                                            ? Util.alpha(contentColumn.accent, 0.35)
                                                            : Util.alpha(contentColumn.fg, 0.1)
                                                    }

                                                    ColumnLayout {
                                                        Layout.fillWidth: true
                                                        spacing: Commons.Style.space(2)

                                                        Repeater {
                                                            model: wsMouseArea.winList.slice(0, panel.maxWindowsPerWorkspace)

                                                            RowLayout {
                                                                id: winLine
                                                                required property var modelData
                                                                readonly property var winData: modelData
                                                                readonly property string kind: winData.kind || "app"
                                                                readonly property string resolvedIcon: kind === "app" ? panel.resolveAppIcon(winData) : ""
                                                                readonly property string primaryText: kind === "app"
                                                                    ? panel.resolveAppName(winData)
                                                                    : String(winData.primary || "")
                                                                readonly property string detailText: kind === "app"
                                                                    ? panel.resolveAppDetail(winData, primaryText)
                                                                    : String(winData.detail || "")

                                                                Layout.fillWidth: true
                                                                Layout.preferredHeight: Commons.Style.space(20)
                                                                spacing: Commons.Style.space(6)

                                                                Item {
                                                                    Layout.preferredWidth: Commons.Style.space(16)
                                                                    Layout.preferredHeight: Commons.Style.space(16)
                                                                    Layout.alignment: Qt.AlignVCenter

                                                                    Image {
                                                                        id: appIcon
                                                                        anchors.centerIn: parent
                                                                        width: Commons.Style.space(15)
                                                                        height: Commons.Style.space(15)
                                                                        fillMode: Image.PreserveAspectFit
                                                                        source: winLine.resolvedIcon
                                                                        asynchronous: true
                                                                        visible: winLine.kind === "app" && winLine.resolvedIcon !== "" && status === Image.Ready
                                                                    }

                                                                    Text {
                                                                        anchors.centerIn: parent
                                                                        visible: !appIcon.visible
                                                                        textFormat: Text.PlainText
                                                                        text: winLine.winData.glyph || panel.fallbackGlyph(winLine.winData.iconName)
                                                                        font.family: contentColumn.fontFamily
                                                                        font.pixelSize: Commons.Style.font.iconSmall
                                                                        color: winLine.kind === "browser" ? contentColumn.accent : contentColumn.fg
                                                                        opacity: winLine.kind === "browser" ? 0.9 : 0.72
                                                                    }
                                                                }

                                                                Text {
                                                                    textFormat: Text.PlainText
                                                                    text: winLine.primaryText
                                                                    font.family: contentColumn.fontFamily
                                                                    font.pixelSize: Commons.Style.font.bodySmall
                                                                    font.weight: winLine.kind === "browser" ? Font.Normal : Font.Medium
                                                                    color: contentColumn.fg
                                                                    elide: Text.ElideRight
                                                                    Layout.fillWidth: winLine.detailText === ""
                                                                    Layout.maximumWidth: winLine.detailText === "" ? -1 : Commons.Style.space(130)
                                                                }

                                                                Text {
                                                                    visible: winLine.detailText !== ""
                                                                    Layout.fillWidth: true
                                                                    textFormat: Text.PlainText
                                                                    text: "· " + winLine.detailText
                                                                    font.family: contentColumn.fontFamily
                                                                    font.pixelSize: Commons.Style.font.bodySmall
                                                                    color: contentColumn.fg
                                                                    opacity: 0.62
                                                                    elide: Text.ElideRight
                                                                }
                                                            }
                                                        }

                                                        Text {
                                                            visible: wsMouseArea.winList.length > panel.maxWindowsPerWorkspace
                                                            textFormat: Text.PlainText
                                                            text: "+" + (wsMouseArea.winList.length - panel.maxWindowsPerWorkspace) + " more"
                                                            font.family: contentColumn.fontFamily
                                                            font.pixelSize: Commons.Style.font.caption
                                                            color: contentColumn.fg
                                                            opacity: 0.45
                                                        }

                                                        Text {
                                                            visible: !wsMouseArea.hasWindows
                                                            textFormat: Text.PlainText
                                                            text: "empty"
                                                            font.family: contentColumn.fontFamily
                                                            font.pixelSize: Commons.Style.font.caption
                                                            color: contentColumn.fg
                                                            opacity: 0.3
                                                            font.italic: true
                                                        }
                                                    }

                                                }
                                            }

                                        }
                                    }

                                    Item {
                                        visible: monitorCol.monitorData.workspaces.length === 0
                                        width: parent.width
                                        height: Commons.Style.space(60)

                                        Text {
                                            anchors.centerIn: parent
                                            textFormat: Text.PlainText
                                            text: "No workspaces"
                                            font.family: contentColumn.fontFamily
                                            font.pixelSize: Commons.Style.font.caption
                                            color: contentColumn.fg
                                            opacity: 0.4
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Item {
                        anchors.fill: parent
                        visible: panel.workspaceData.length === 0

                        Column {
                            anchors.centerIn: parent
                            spacing: Commons.Style.space(8)

                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                textFormat: Text.PlainText
                                text: "󰹑"
                                font.family: contentColumn.fontFamily
                                font.pixelSize: Commons.Style.font.displayLarge
                                color: contentColumn.fg
                                opacity: 0.4
                            }

                            Text {
                                anchors.horizontalCenter: parent.horizontalCenter
                                textFormat: Text.PlainText
                                text: "No monitors found"
                                font.family: contentColumn.fontFamily
                                font.pixelSize: Commons.Style.font.body
                                color: contentColumn.fg
                                opacity: 0.6
                            }
                        }
                    }

                }

                    ListView {
                        id: appSearchResults
                        visible: appSearchInput.text !== ""
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.preferredHeight: Math.max(Commons.Style.space(38),
                            Math.min(panel.appResults.length, 8) * Commons.Style.space(41))
                        clip: true
                        spacing: Commons.Style.space(3)
                        model: panel.appResults
                        currentIndex: panel.appSelectedIndex
                        boundsBehavior: Flickable.StopAtBounds

                        delegate: MouseArea {
                            id: appResultRow
                            required property var modelData
                            required property int index
                            width: appSearchResults.width
                            height: Commons.Style.space(38)
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onEntered: panel.appSelectedIndex = index
                            onClicked: panel.launchApp(index)

                            Rectangle {
                                anchors.fill: parent
                                radius: Commons.Style.cornerRadius
                                color: index === panel.appSelectedIndex
                                    ? Util.alpha(contentColumn.accent, 0.15)
                                    : (appResultRow.containsMouse ? Util.alpha(contentColumn.fg, 0.08) : "transparent")
                                border.color: index === panel.appSelectedIndex
                                    ? Util.alpha(contentColumn.accent, 0.55)
                                    : "transparent"
                                border.width: Commons.Style.spacing.hairline

                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: Commons.Style.space(10)
                                    anchors.rightMargin: Commons.Style.space(10)
                                    spacing: Commons.Style.space(8)

                                    Image {
                                        Layout.preferredWidth: Commons.Style.space(20)
                                        Layout.preferredHeight: Commons.Style.space(20)
                                        source: root.appLibrary ? root.appLibrary.iconSource(modelData.entry.icon) : ""
                                        sourceSize: Qt.size(Commons.Style.space(40), Commons.Style.space(40))
                                        fillMode: Image.PreserveAspectFit
                                        asynchronous: true
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        textFormat: Text.PlainText
                                        text: root.appLibrary ? root.appLibrary.entryName(modelData.entry) : ""
                                        color: contentColumn.fg
                                        font.family: contentColumn.fontFamily
                                        font.pixelSize: Commons.Style.font.body
                                        font.weight: Font.Medium
                                        elide: Text.ElideRight
                                    }
                                }
                            }
                        }

                        Text {
                            anchors.centerIn: parent
                            visible: panel.appResults.length === 0
                            textFormat: Text.PlainText
                            text: "No apps found"
                            color: contentColumn.fg
                            opacity: 0.5
                            font.family: contentColumn.fontFamily
                            font.pixelSize: Commons.Style.font.body
                        }
                    }

                }
            }
        }

        Timer {
            id: launchTimer
            interval: 60
            onTriggered: {
                if (root.pendingLaunchEntry && root.appLibrary) {
                    var entry = root.pendingLaunchEntry
                    root.pendingLaunchEntry = null
                    root.appLibrary.launch(entry.id, root.appLibrary.entryName(entry))
                }
            }
        }

        Connections {
            target: root.appLibrary
            function onAppsChanged() {
                if (root.opened) panel.refreshAppResults()
            }
        }
}