// Packet Tracer MCP Script Module utilities.
// IMPORTANT: this file runs in Packet Tracer's Script Engine (ES5 only).
var PTMCP = PTMCP || {};

PTMCP.VERSION = "0.1.0";
PTMCP.PROTOCOL = 1;

PTMCP.err = function (code, message, recoverable, hint) {
    var error = new Error(message);
    error.code = code;
    error.recoverable = recoverable !== false;
    error.hint = hint || "";
    return error;
};

PTMCP.safe = function (fn, fallback) {
    try { return fn(); } catch (e) { return fallback; }
};

PTMCP.ptVersion = function () {
    try { return String(ipc.appWindow().getVersion()); } catch (e) { return "unknown"; }
};

PTMCP.projectPath = function () {
    try {
        var file = ipc.appWindow().getActiveFile();
        return String(file.getSavedFilename() || "");
    } catch (e) {
        return "";
    }
};

PTMCP.capabilities = function () {
    var caps = [];
    try { if (ipc.network()) { caps.push("topology.read"); caps.push("topology.write"); } } catch (e) {}
    try { if (ipc.simulation()) caps.push("simulation"); } catch (e2) {}
    try { if (ipc.appWindow().getActiveWorkspace().getLogicalWorkspace().getWorkspaceImage) caps.push("screenshot"); } catch (e3) {}
    try { if (ipc.hardwareFactory) caps.push("catalog.runtime"); } catch (e4) {}
    try { if (ipc.systemFileManager()) caps.push("file.mailbox"); } catch (e5) {}
    try { if (ipc.appWindow().fileSaveAsNoPrompt) caps.push("project.save_as"); } catch (e6) {}
    return caps;
};

// ---------------------------------------------------------------------------
// Bridge discovery. The Python server writes bridge.json with token, port and
// mailbox path. The Script Engine can read it through systemFileManager, while
// the WebView has no file-system access; it asks getBridgeConfigJson() via $se.
// ---------------------------------------------------------------------------
PTMCP.bridgeConfigPaths = function () {
    var paths = [];
    try {
        var userFolder = String(ipc.appWindow().getUserFolder());
        var home = userFolder.substring(0, userFolder.lastIndexOf("/"));
        if (home) {
            paths.push(home + "/AppData/Local/pt-mcp/bridge.json");
            paths.push(home + "/.config/pt-mcp/bridge.json");
            paths.push(home + "/.local/state/pt-mcp/bridge.json");
            paths.push(home + "/.local/share/pt-mcp/bridge.json");
        }
    } catch (e) {}
    return paths;
};

PTMCP.getBridgeConfig = function () {
    var fm;
    try { fm = ipc.systemFileManager(); } catch (e) { return null; }
    var paths = PTMCP.bridgeConfigPaths();
    for (var i = 0; i < paths.length; i++) {
        try {
            if (!fm.fileExists(paths[i])) continue;
            var raw = String(fm.getFileContents(paths[i]));
            raw = raw.replace(/^\uFEFF/, "");
            var cfg = JSON.parse(raw);
            if (cfg && cfg.token) return cfg;
        } catch (e2) {}
    }
    return null;
};

PTMCP.getBridgeConfigJson = function () {
    var cfg = PTMCP.getBridgeConfig();
    return JSON.stringify(cfg || {});
};

// ---------------------------------------------------------------------------
// Device / module / link catalogs. Prefer the running PT's own hardware
// factory; fall back to a conservative table for older or restricted builds.
// ---------------------------------------------------------------------------
PTMCP.FALLBACK_DEVICE_TYPES = {
    "1841": 0, "1941": 0, "2811": 0, "2901": 0, "2911": 0,
    "2620XM": 0, "2621XM": 0, "819HGW": 0, "829": 0,
    "2950-24": 1, "2950T-24": 1, "2960-24TT": 1,
    "3560-24PS": 16, "3650-24PS": 16,
    "PC-PT": 8, "Laptop-PT": 18, "Server-PT": 9,
    "Printer-PT": 10, "AccessPoint-PT": 7, "AccessPoint-PT-A": 7,
    "AccessPoint-PT-N": 7, "AccessPoint-PT-AC": 7,
    "Cloud-PT": 2, "Cloud-PT-Empty": 2, "Hub-PT": 4, "Repeater-PT": 5,
    "Switch-PT": 1, "Router-PT": 0,
    "7960": 12, "5505": 27, "5506-X": 27, "WLC-PT": 41,
    "WLC-2504": 41, "WLC-3504": 41
};

PTMCP.FALLBACK_MODULE_TYPES = {
    "HWIC-2T": 1, "WIC-2T": 2, "HWIC-4ESW": 1,
    "PT-ROUTER-NM-1CFE": 1, "PT-ROUTER-NM-1FFE": 1,
    "PT-ROUTER-NM-1S": 1, "PT-SWITCH-NM-1FGE": 4
};

PTMCP.LINK_TYPES = {
    "ethernet-straight": 8100, straight: 8100,
    "ethernet-cross": 8101, cross: 8101,
    roll: 8102, fiber: 8103, phone: 8104, cable: 8105,
    serial: 8106, auto: 8107, console: 8108, wireless: 8109,
    coaxial: 8110, octal: 8111, cellular: 8112, usb: 8113,
    custom_io: 8114
};

PTMCP._deviceTypes = null;
PTMCP._moduleTypes = null;

PTMCP.deviceTypes = function () {
    if (PTMCP._deviceTypes) return PTMCP._deviceTypes;
    var map = {};
    try {
        var factory = ipc.hardwareFactory().devices();
        var count = factory.getAvailableDeviceCount();
        for (var i = 0; i < count; i++) {
            var descriptor = factory.getAvailableDeviceAt(i);
            if (!descriptor) continue;
            var model = String(descriptor.getModel());
            map[model] = descriptor.getType();
        }
    } catch (e) {}
    for (var key in PTMCP.FALLBACK_DEVICE_TYPES) {
        if (map[key] === undefined) map[key] = PTMCP.FALLBACK_DEVICE_TYPES[key];
    }
    PTMCP._deviceTypes = map;
    return map;
};

PTMCP.moduleTypes = function () {
    if (PTMCP._moduleTypes) return PTMCP._moduleTypes;
    var map = {};
    try {
        var factory = ipc.hardwareFactory().modules();
        var count = factory.getAvailableModuleCount();
        for (var i = 0; i < count; i++) {
            var descriptor = factory.getAvailableModuleAt(i);
            if (!descriptor) continue;
            var model = String(descriptor.getModel());
            map[model] = descriptor.getType();
        }
    } catch (e) {}
    for (var key in PTMCP.FALLBACK_MODULE_TYPES) {
        if (map[key] === undefined) map[key] = PTMCP.FALLBACK_MODULE_TYPES[key];
    }
    PTMCP._moduleTypes = map;
    return map;
};

PTMCP.deviceType = function (model) {
    var map = PTMCP.deviceTypes();
    if (map[model] !== undefined) return map[model];
    // Some PT builds only expose a partial flat list. Ask the factory for the
    // model directly across the known DeviceType range before giving up.
    try {
        var factory = ipc.hardwareFactory().devices();
        for (var type = 0; type <= 50; type++) {
            try {
                var descriptor = factory.getDescriptor(type, model);
                if (descriptor && String(descriptor.getModel()) === model) {
                    map[model] = type;
                    return type;
                }
            } catch (e) {}
        }
    } catch (e2) {}
    return undefined;
};

PTMCP.moduleType = function (model) {
    var map = PTMCP.moduleTypes();
    if (map[model] !== undefined) return map[model];
    try {
        var factory = ipc.hardwareFactory().modules();
        var ranges = [[0, 32], [2000, 2000]];
        for (var r = 0; r < ranges.length; r++) {
            for (var type = ranges[r][0]; type <= ranges[r][1]; type++) {
                try {
                    var descriptor = factory.getDescriptor(type, model);
                    if (descriptor && String(descriptor.getModel()) === model) {
                        map[model] = type;
                        return type;
                    }
                } catch (e) {}
            }
        }
    } catch (e2) {}
    return undefined;
};

PTMCP.deviceCatalog = function () {
    var map = PTMCP.deviceTypes();
    var rows = [];
    for (var model in map) {
        if (map.hasOwnProperty(model)) rows.push({ model: model, type: map[model] });
    }
    return rows;
};

PTMCP.moduleCatalog = function () {
    var map = PTMCP.moduleTypes();
    var rows = [];
    for (var model in map) {
        if (map.hasOwnProperty(model)) rows.push({ model: model, type: map[model] });
    }
    return rows;
};

PTMCP.linkCatalog = function () {
    var rows = [];
    for (var name in PTMCP.LINK_TYPES) {
        if (PTMCP.LINK_TYPES.hasOwnProperty(name)) {
            rows.push({ name: name, code: PTMCP.LINK_TYPES[name] });
        }
    }
    return rows;
};

// ---------------------------------------------------------------------------
// Port helpers
// ---------------------------------------------------------------------------
PTMCP.LIGHT_NAMES = ["off", "amber", "green", "blink"];

PTMCP.portStatus = function (port) {
    var status = { light: null, portUp: null, protocolUp: null };
    try { status.light = PTMCP.LIGHT_NAMES[port.getLightStatus()] || String(port.getLightStatus()); } catch (e) {}
    try { status.portUp = port.isPortUp() === true; } catch (e2) {}
    try { status.protocolUp = port.isProtocolUp() === true; } catch (e3) {}
    return status;
};

PTMCP.portAddress = function (port) {
    var value = { ip: null, mask: null };
    try { if (port.getIpAddress) value.ip = String(port.getIpAddress()); } catch (e) {}
    try { if (port.getSubnetMask) value.mask = String(port.getSubnetMask()); } catch (e2) {}
    if (!value.ip) {
        try { if (port.getIp) value.ip = String(port.getIp()); } catch (e3) {}
    }
    return value;
};

PTMCP.portOwner = function (port) {
    try {
        if (port && port.getOwnerDevice) return String(port.getOwnerDevice().getName());
    } catch (e) {}
    return null;
};

PTMCP.listPorts = function (device) {
    var ports = [];
    var seen = {};
    var i;
    try {
        if (device.getPortCount && device.getPortAt) {
            var count = device.getPortCount();
            for (i = 0; i < count; i++) {
                var port = device.getPortAt(i);
                if (port) {
                    var name = String(port.getName());
                    if (!seen[name]) { seen[name] = true; ports.push(port); }
                }
            }
        } else if (device.getPorts) {
            var names = device.getPorts();
            for (i = 0; i < names.length; i++) {
                var item = device.getPort(names[i]);
                if (item && !seen[names[i]]) { seen[names[i]] = true; ports.push(item); }
            }
        }
    } catch (e) {}
    return ports;
};

PTMCP.findHostPort = function (device, requested) {
    if (requested) {
        var chosen = device.getPort(requested);
        if (chosen) return chosen;
    }
    var preferred = ["FastEthernet0", "GigabitEthernet0/0", "Ethernet0"];
    var i;
    for (i = 0; i < preferred.length; i++) {
        var p = device.getPort(preferred[i]);
        if (p) return p;
    }
    var ports = PTMCP.listPorts(device);
    for (i = 0; i < ports.length; i++) {
        var type = -1;
        try { type = ports[i].getType(); } catch (e) {}
        if (type === 2 || type === 3 || type === 4) return ports[i];
    }
    return ports.length ? ports[0] : null;
};

// ---------------------------------------------------------------------------
// Console text helpers
// ---------------------------------------------------------------------------
PTMCP.trimRight = function (text) {
    return String(text || "").replace(/\s+$/, "");
};

PTMCP.cleanConsole = function (full, promptBefore, command, promptNow) {
    var text = String(full || "").replace(/\r/g, "");
    text = text.replace(/[ \t]*--More--[ \t]*[\b ]*/g, "");
    var marker = String(promptBefore || "") + String(command || "");
    var at = marker ? text.lastIndexOf(marker) : -1;
    if (at >= 0) {
        text = text.substring(at + marker.length);
    } else {
        var commandAt = text.lastIndexOf(String(command || ""));
        if (commandAt >= 0) text = text.substring(commandAt + String(command || "").length);
    }
    var lines = text.split("\n");
    var prompt = PTMCP.trimRight(promptNow || "");
    for (var i = lines.length - 1; i >= 0; i--) {
        var line = lines[i].replace(/^\s+|\s+$/g, "");
        if (!line) { lines.splice(i, 1); continue; }
        if (prompt && line === prompt) { lines.splice(i, 1); break; }
        if (/^%[A-Z0-9_]+-\d+-[A-Z0-9_]+:/.test(line)) continue;
        break;
    }
    return lines.join("\n").replace(/^\n+/, "").replace(/\s+$/, "");
};

PTMCP.outputDone = function (full, prompt) {
    var want = PTMCP.trimRight(prompt || "").replace(/^\s+/, "");
    if (!want || !/[>#]$/.test(want)) return false;
    var lines = String(full || "").replace(/\r/g, "").split("\n");
    for (var i = lines.length - 1; i >= 0; i--) {
        var line = lines[i].replace(/^\s+|\s+$/g, "");
        if (!line) continue;
        if (/^%[A-Z0-9_]+-\d+-[A-Z0-9_]+:/.test(line)) continue;
        return line === want;
    }
    return false;
};

PTMCP.isRejected = function (output) {
    var text = String(output || "").toLowerCase();
    var markers = ["% invalid input", "% incomplete command", "% ambiguous command",
                   "% unknown command", "% error", "error:"];
    for (var i = 0; i < markers.length; i++) {
        if (text.indexOf(markers[i]) >= 0) return true;
    }
    return false;
};

PTMCP.validIpv4 = function (value) {
    if (!value || typeof value !== "string") return false;
    var parts = value.split(".");
    if (parts.length !== 4) return false;
    for (var i = 0; i < 4; i++) {
        if (!/^\d+$/.test(parts[i])) return false;
        var n = parseInt(parts[i], 10);
        if (n < 0 || n > 255) return false;
    }
    return true;
};

// ---------------------------------------------------------------------------
// Base64 for workspace images. QtScript has no btoa, and getWorkspaceImage
// returns signed bytes on some versions.
// ---------------------------------------------------------------------------
PTMCP.BASE64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

PTMCP.bytesToBase64 = function (bytes) {
    var n = bytes.length;
    var parts = [];
    for (var i = 0; i < n; i += 3) {
        var b0 = bytes[i] & 0xFF;
        var b1 = i + 1 < n ? bytes[i + 1] & 0xFF : 0;
        var b2 = i + 2 < n ? bytes[i + 2] & 0xFF : 0;
        var triple = (b0 << 16) | (b1 << 8) | b2;
        parts.push(
            PTMCP.BASE64.charAt((triple >> 18) & 63) +
            PTMCP.BASE64.charAt((triple >> 12) & 63) +
            (i + 1 < n ? PTMCP.BASE64.charAt((triple >> 6) & 63) : "=") +
            (i + 2 < n ? PTMCP.BASE64.charAt(triple & 63) : "=")
        );
    }
    return parts.join("");
};
