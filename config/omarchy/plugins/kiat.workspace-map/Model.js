.pragma library

// Model for Workspace Map - fetches and processes window data from Hyprland
// Uses Quickshell's Hyprland service directly (imported in Panel.qml)

var _history = [];
var _historyIndex = -1;
var _navigatingTo = null;
var _navigatingUntil = 0;
var _maxHistory = 50;

// A history entry is a workspace number, or "name:..." for a named workspace, which has none.
function workspaceTarget(address, name) {
    if (/^[1-9]\d*$/.test(String(address))) return Number(address);
    var text = String(name || "");
    return text && text.indexOf("special:") !== 0 ? "name:" + text : null;
}

function workspaceTargetByAddress(Hyprland, address) {
    var workspaces = Hyprland && Hyprland.workspaces ? Hyprland.workspaces.values : [];
    for (var i = 0; i < workspaces.length; i++) {
        if (String(workspaces[i].address || "") === address) {
            return workspaceTarget(address, workspaces[i].name);
        }
    }
    return workspaceTarget(address, address);
}

function ensureInitialWorkspace(Hyprland) {
    if (_history.length > 0) return false;
    var mon = Hyprland && Hyprland.focusedMonitor ? Hyprland.focusedMonitor : null;
    var ws = mon && mon.activeWorkspace ? mon.activeWorkspace : null;
    var target = ws ? workspaceTarget(ws.id > 0 ? ws.id : ws.name, ws.name) : null;
    if (target === null) return false;
    _history = [target];
    _historyIndex = 0;
    return true;
}

function recordWorkspace(id) {
    if (!id) return false;

    var now = Date.now();
    if (_navigatingTo !== null) {
        if (now <= _navigatingUntil) {
            if (id === _navigatingTo) {
                _navigatingTo = null;
                _navigatingUntil = 0;
            }
            return false;
        }
        _navigatingTo = null;
        _navigatingUntil = 0;
    }

    if (_historyIndex >= 0 && _history[_historyIndex] === id) {
        return false;
    }

    if (_historyIndex < _history.length - 1) {
        _history = _history.slice(0, _historyIndex + 1);
    }
    _history.push(id);
    if (_history.length > _maxHistory) {
        _history = _history.slice(_history.length - _maxHistory);
    }
    _historyIndex = _history.length - 1;
    return true;
}

function canGoBack() {
    return _historyIndex > 0;
}

function canGoForward() {
    return _historyIndex >= 0 && _historyIndex < _history.length - 1;
}

function stepBack() {
    if (!canGoBack()) return null;
    _historyIndex -= 1;
    var target = _history[_historyIndex];
    _navigatingTo = target;
    _navigatingUntil = Date.now() + 500;
    return target;
}

function stepForward() {
    if (!canGoForward()) return null;
    _historyIndex += 1;
    var target = _history[_historyIndex];
    _navigatingTo = target;
    _navigatingUntil = Date.now() + 500;
    return target;
}

function historySnapshot() {
    return {
        canBack: canGoBack(),
        canForward: canGoForward(),
        index: _historyIndex,
        items: _history.slice()
    };
}

function clientClassOf(client) {
    var ipc = client && client.lastIpcObject ? client.lastIpcObject : null;
    var wayland = client && client.wayland ? client.wayland : null;
    return String(
        (ipc && (ipc.initialClass || ipc.class)) ||
        (wayland && wayland.appId) ||
        (client && (client.initialClass || client.class)) ||
        ""
    );
}

function clientPidOf(client) {
    var ipc = client && client.lastIpcObject ? client.lastIpcObject : null;
    var pid = ipc && ipc.pid ? Number(ipc.pid) : 0;
    return isFinite(pid) && pid > 0 ? String(Math.round(pid)) : "";
}

function getTerminalPids(Hyprland) {
    var clients = Hyprland && Hyprland.toplevels ? Hyprland.toplevels.values : [];
    var pids = [];
    var seen = {};
    for (var i = 0; i < clients.length; i++) {
        var client = clients[i];
        var clientClass = clientClassOf(client);
        if (getAppIconName(client, clientClass) !== "terminal") continue;
        var pid = clientPidOf(client);
        if (pid && !seen[pid]) {
            seen[pid] = true;
            pids.push(pid);
        }
    }
    return pids;
}

function specialWorkspaceShortcuts(bindings) {
    var descriptions = {
        "Toggle scratchpad": "special:scratchpad",
        "Toggle Quake console": "special:qconsole"
    };
    var shortcuts = {};
    for (var i = 0; i < bindings.length; i++) {
        var binding = bindings[i];
        var workspace = descriptions[binding.description];
        if (!workspace || shortcuts[workspace]) continue;
        var modifiers = Number(binding.modmask) || 0;
        var parts = [];
        if (modifiers & 64) parts.push("Super");
        if (modifiers & 4) parts.push("Ctrl");
        if (modifiers & 8) parts.push("Alt");
        if (modifiers & 1) parts.push("Shift");
        var key = String(binding.key || "");
        if (!key || (modifiers & ~(64 | 4 | 8 | 1))) continue;
        parts.push(key.toLowerCase() === "grave" ? "~" : key.toUpperCase());
        shortcuts[workspace] = parts.join("+");
    }
    return shortcuts;
}

function orderedMonitors(monitors) {
    var ordered = [];
    for (var i = 0; i < monitors.length; i++) {
        ordered.push({ monitor: monitors[i], index: i });
    }
    ordered.sort(function(a, b) {
        var ax = a.monitor.x, bx = b.monitor.x;
        var aHasX = typeof ax === "number" && isFinite(ax);
        var bHasX = typeof bx === "number" && isFinite(bx);
        if (aHasX !== bHasX) return aHasX ? -1 : 1;
        if (!aHasX) return a.index - b.index;
        if (aHasX && ax !== bx) return ax - bx;
        var ay = a.monitor.y, by = b.monitor.y;
        var aHasY = typeof ay === "number" && isFinite(ay);
        var bHasY = typeof by === "number" && isFinite(by);
        if (aHasY !== bHasY) return aHasY ? -1 : 1;
        if (aHasY && ay !== by) return ay - by;
        return a.index - b.index;
    });
    return ordered.map(function(entry) { return entry.monitor; });
}

function buildWorkspaceData(Hyprland, terminalProcs, specialShortcuts) {
    var procs = terminalProcs || {};
    var shortcuts = specialShortcuts || {};
    var monitors = orderedMonitors(Hyprland.monitors ? Hyprland.monitors.values : []);
    var workspaces = Hyprland.workspaces ? Hyprland.workspaces.values : [];
    var clients = Hyprland.toplevels ? Hyprland.toplevels.values : [];
    var result = [];
    var sharedWorkspaces = [];

    for (var m = 0; m < monitors.length; m++) {
        var monitor = monitors[m];
        var monitorWorkspaces = getMonitorWorkspaces(workspaces, monitor.name);

        var monitorData = {
            name: monitor.name,
            description: monitor.description || "",
            workspaces: []
        };

        for (var w = 0; w < monitorWorkspaces.length; w++) {
            var ws = monitorWorkspaces[w];
            var wsClients = getClientsForWorkspace(clients, ws);
            var windows = [];

            for (var c = 0; c < wsClients.length; c++) {
                var client = wsClients[c];
                var clientClass = clientClassOf(client);
                var iconName = getAppIconName(client, clientClass);
                var title = String(client.title || "");

                if (iconName === "browser") {
                    windows.push({
                        kind: "browser",
                        class: clientClass,
                        iconName: "browser",
                        primary: getAppDisplayName(client, clientClass, iconName),
                        detail: "",
                        title: title,
                        address: client.address || ""
                    });
                } else if (iconName === "terminal") {
                    var pid = clientPidOf(client);
                    var procName = pid && procs[pid] ? String(procs[pid]) : "";
                    var termParts = formatTerminalParts(title, procName);
                    windows.push({
                        kind: "terminal",
                        class: clientClass,
                        iconName: "terminal",
                        primary: termParts.primary,
                        detail: termParts.detail,
                        title: title,
                        address: client.address || ""
                    });
                } else {
                    var host = webAppHost(clientClass);
                    windows.push({
                        kind: "app",
                        class: clientClass,
                        iconName: iconName,
                        glyph: host ? (_webApps[host] ? _webApps[host].glyph : "󰖟") : "",
                        primary: getAppDisplayName(client, clientClass, iconName),
                        detail: title,
                        title: title,
                        address: client.address || ""
                    });
                }
            }

            var slot = ws.id > 0 ? (((ws.id - 1) % 10) + 1) : 0;
            var shortcutKey = slot === 10 ? "0" : String(slot);

            var isSpecial = String(ws.name || "").indexOf("special:") === 0;
            var isShared = isSpecial || (ws.id < 0 && String(ws.name || "") !== "");
            var workspaceData = {
                id: ws.id,
                name: ws.name,
                monitorName: monitor.name,
                isSpecial: isSpecial,
                shortcut: isSpecial ? (shortcuts[ws.name] || "") : (slot > 0 ? ("Super+" + shortcutKey) : ""),
                windows: windows,
                hasWindows: windows.length > 0 || (ws.toplevels && ws.toplevels.values && ws.toplevels.values.length > 0),
                isActive: monitor.activeWorkspace === ws
            };
            if (isShared) sharedWorkspaces.push(workspaceData);
            else monitorData.workspaces.push(workspaceData);
        }

        result.push(monitorData);
    }

    if (sharedWorkspaces.length) {
        result.push({ name: "", description: "Shared workspaces", workspaces: sharedWorkspaces, isSpecial: true });
    }
    return result;
}

function getMonitorWorkspaces(workspaces, monitorName) {
    var result = [];
    for (var i = 0; i < workspaces.length; i++) {
        var ws = workspaces[i];
        var wsMonitor = ws.monitor;
        if (wsMonitor && typeof wsMonitor === "object") wsMonitor = wsMonitor.name;
        if (wsMonitor === monitorName) {
            result.push(ws);
        }
    }
    // Sort by workspace ID
    result.sort(function(a, b) { return a.id - b.id; });
    return result;
}

// Compare objects, not ids: since Hyprland 0.57 every named and special workspace has id -1.
function getClientsForWorkspace(clients, workspace) {
    var result = [];
    for (var i = 0; i < clients.length; i++) {
        var client = clients[i];
        if (client.workspace === workspace) {
            result.push(client);
        }
    }
    return result;
}

// Web apps opened from a URL have no desktop entry to take a name or icon from.
var _webApps = {
    "mail.google.com": { name: "Gmail", glyph: "󰇮" },
    "calendar.google.com": { name: "Google Calendar", glyph: "󰃭" }
};

// Chromium classes such a window as chrome-<host>__<path>-<profile>.
function webAppHost(className) {
    var match = /^(?:chrome|brave)-([^_\/]+\.[a-z]{2,})__/i.exec(String(className || ""));
    return match ? match[1].toLowerCase() : "";
}

function getAppIconName(client, resolvedClass) {
    var className = String(resolvedClass !== undefined ? resolvedClass : clientClassOf(client)).toLowerCase();
    var title = String((client && client.title) || "").toLowerCase();

    // A mail subject or event name must not decide what kind of app this is.
    if (_webApps[webAppHost(className)]) return className;

    // Browser detection - show tab titles (check class first, then title patterns)
    if (className === "chromium" || className === "google-chrome" || className === "chrome" ||
        className === "firefox" || className === "brave-browser" || className === "brave" ||
        className === "vivaldi-stable" || className === "vivaldi" || className === "microsoft-edge" ||
        className === "edge" || className === "zen" || className === "helium") {
        return "browser";
    }
    // Fallback: detect browser from title patterns
    if (title.includes(" - chromium") || title.includes(" - chrome") ||
        title.includes(" - firefox") || title.includes(" - brave") ||
        title.endsWith(" - google chrome") || title.endsWith(" - mozilla firefox")) {
        return "browser";
    }

    // Terminal detection - foot, alacritty, kitty, ghostty, etc.
    if (className === "foot" || className === "alacritty" || className === "kitty" ||
        className === "com.mitchellh.ghostty" || className === "ghostty" ||
        className === "org.wezfurlong.wezterm" || className === "wezterm" ||
        className === "gnome-terminal" || className === "konsole") {
        return "terminal";
    }
    // Fallback: detect terminal from title patterns (user@host, bash, zsh, etc.)
    if (title.match(/^[\w-]+@[\w.-]+:.*/) ||
        title.match(/^(bash|zsh|fish|sh)\s*$/) ||
        title.startsWith("kiat@") || title.startsWith("root@")) {
        return "terminal";
    }

    // Code editors
    if (className === "code" || className === "code-url-handler" || className === "vscode" || className === "cursor") {
        return "code";
    }
    if (title.includes(" - visual studio code") || title.includes(" - code") ||
        title.includes(" - vscode") || title.includes(" - cursor")) {
        return "code";
    }

    // Discord
    if (className === "discord" || className === "vesktop" || title.includes("discord")) {
        return "discord";
    }

    return className;
}

function getAppDisplayName(client, resolvedClass, resolvedIcon) {
    var className = String(resolvedClass !== undefined ? resolvedClass : clientClassOf(client));
    var title = String((client && client.title) || "");
    var iconName = resolvedIcon !== undefined ? resolvedIcon : getAppIconName(client, className);

    // Browser - extract tab title
    if (iconName === "browser") {
        if (title.includes(" - ")) {
            var parts = title.split(" - ");
            parts.pop();
            return parts.join(" - ") || title;
        }
        return title || "Browser";
    }

    // Terminal - extract running command
    if (iconName === "terminal") {
        return parseTerminalTitle(title);
    }

    // Code editors
    if (iconName === "code") {
        if (title.includes(" - ")) {
            var codeParts = title.split(" - ");
            return codeParts[0];
        }
        return title || "Code";
    }

    // Discord
    if (iconName === "discord") {
        return "Discord";
    }

    var host = webAppHost(className);
    if (host) return _webApps[host] ? _webApps[host].name : host.replace(/^www\./, "");

    return className || title || "Unknown";
}

function formatTerminalParts(title, procName) {
    var proc = String(procName || "").trim();
    var cleaned = String(title || "").trim();
    if (!proc) return { primary: parseTerminalTitle(cleaned), detail: "" };

    var lowerProc = proc.toLowerCase();
    var isShell = lowerProc === "bash" || lowerProc === "zsh" || lowerProc === "fish" || lowerProc === "sh";

    var promptMatch = /^[\w-]+@[\w.-]+:(.*)$/.exec(cleaned);
    if (promptMatch) {
        var path = String(promptMatch[1] || "").trim();
        if (path.length > 32) path = "..." + path.substring(path.length - 29);
        if (isShell) return { primary: proc, detail: path };
        return { primary: proc, detail: (path && path !== "~") ? path : "" };
    }

    if (lowerProc === "copilot") {
        cleaned = cleaned.replace(/\s*-\s*GitHub Copilot$/i, "").trim();
    }

    var escaped = proc.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    var procSuffix = new RegExp("^(.*?)\\s+-\\s+" + escaped + "(?:\\s+-\\s+.*)?$", "i");
    var suffixMatch = procSuffix.exec(cleaned);
    if (suffixMatch && suffixMatch[1]) {
        cleaned = suffixMatch[1].trim();
    }

    if (!cleaned || cleaned.toLowerCase() === lowerProc) {
        return { primary: proc, detail: "" };
    }
    return { primary: proc, detail: cleaned };
}

function formatTerminalLabel(title, procName) {
    var parts = formatTerminalParts(title, procName);
    return parts.detail ? (parts.primary + " · " + parts.detail) : parts.primary;
}

function parseTerminalTitle(title) {
    if (!title) return "Terminal";

    var cleaned = title;

    // Check for SSH patterns: user@host:path
    if (cleaned.includes("@")) {
        var atIndex = cleaned.indexOf("@");
        var afterAt = cleaned.substring(atIndex + 1);
        if (afterAt.includes(":")) {
            var colonIndex = afterAt.indexOf(":");
            var host = afterAt.substring(0, colonIndex);
            var path = afterAt.substring(colonIndex + 1);
            if (path.startsWith("~")) path = path.substring(1);
            return "SSH: " + host + path;
        }
        return "SSH: " + afterAt.split(" ")[0];
    }

    // Check for running commands (Code CLI, Herdr, Amp, etc.)
    var knownCommands = ["code", "herdr", "amp", "nvim", "vim", "lazygit", "btop", "htop", "git", "npm", "yarn", "pnpm", "cargo", "go", "python", "node", "bun", "deno", "claude", "gemini", "copilot"];
    for (var i = 0; i < knownCommands.length; i++) {
        var cmd = knownCommands[i];
        var re = new RegExp("(^|\\W)" + cmd + "(\\W|$)", "i");
        if (re.test(cleaned)) {
            return cmd.charAt(0).toUpperCase() + cmd.slice(1);
        }
    }

    // Check for bash/zsh/fish with directory: user@host:~ or user@host:/path
    if (cleaned.includes("~") || cleaned.includes("/")) {
        var parts = cleaned.split(" ");
        var lastPart = parts[parts.length - 1];
        if (lastPart.includes("/") || lastPart.startsWith("~")) {
            if (lastPart.length > 30) {
                lastPart = "..." + lastPart.substring(lastPart.length - 27);
            }
            return lastPart;
        }
    }

    if (cleaned.match(/^[\w-]+@[\w.-]+:.*$/)) {
        return cleaned;
    }

    return "Terminal";
}