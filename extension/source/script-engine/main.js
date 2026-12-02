// Packet Tracer MCP Script Module entry point. ES5 only.
var PTMCP = PTMCP || {};

PTMCP.HtmlWindow = function () {
    this.webview = null;
    this.webviewId = "";
};

PTMCP.HtmlWindow.prototype.show = function () {
    if (typeof webViewManager === "undefined") {
        throw PTMCP.err("UNSUPPORTED", "WebView manager is not available in this PT version");
    }
    var self = this;
    if (!this.webviewId || webViewManager.getWebView(this.webviewId) == null) {
        this.webview = webViewManager.createWebView(
            "Packet Tracer MCP Bridge", "this-sm:index.html", 760, 480
        );
        this.webviewId = this.webview.getWebViewId();
        this.webview.registerEvent("closed", this, this.onClosed);
        PTMCP.safe(function () { self.webview.setMinimumWidth(420); }, null);
        PTMCP.safe(function () { self.webview.setMinimumHeight(280); }, null);
    }
    this.webview.hide();
    this.webview.show();
};

PTMCP.HtmlWindow.prototype.onClosed = function () {
    var self = this;
    PTMCP.safe(function () {
        self.webview.unregisterEvent("closed", self, self.onClosed);
    }, null);
    this.webviewId = "";
};

var _ptmcpWindow = null;
var _ptmcpMenuUuid = "";

function ptmcpOpenWindow() {
    if (!_ptmcpWindow) _ptmcpWindow = new PTMCP.HtmlWindow();
    _ptmcpWindow.show();
}

function ptmcpLog(message) {
    if (typeof dprint === "function") {
        PTMCP.safe(function () { dprint("[Packet Tracer MCP] " + message); }, null);
    }
}

// ---------------------------------------------------------------------------
// File mailbox: works even when the status window is closed.
// ---------------------------------------------------------------------------
PTMCP._mailboxTimer = null;

PTMCP._scheduleMailbox = function (delay) {
    PTMCP._mailboxTimer = setTimeout(PTMCP._mailboxTick, delay);
};

PTMCP._mailboxTick = function () {
    var worked = false;
    try {
        var config = PTMCP.getBridgeConfig();
        if (!config || !config.mailbox) {
            PTMCP._scheduleMailbox(1500);
            return;
        }
        var fm = ipc.systemFileManager();
        var dir = String(config.mailbox);
        try {
            if (!fm.directoryExists(dir)) fm.makeDirectory(dir);
        } catch (e) {}

        try {
            fm.writePlainTextToFile(dir + "/alive.txt", String(Date.now()));
        } catch (e2) {}

        var files = [];
        try { files = fm.getFilesInDirectory(dir) || []; } catch (e3) { files = []; }
        var now = Math.floor(Date.now() / 1000);

        for (var i = 0; i < files.length; i++) {
            var file = String(files[i]);
            if (file === "." || file === "..") continue;

            if (file.indexOf("req_") === 0 || file.indexOf("res_") === 0) {
                try {
                    var age = now - fm.getFileModificationTime(dir + "/" + file);
                    if (age > 60) { fm.removeFile(dir + "/" + file); continue; }
                } catch (e4) {}
            }
            if (file.indexOf("req_") !== 0) continue;
            if (file.substring(file.length - 5) !== ".json") continue;

            var path = dir + "/" + file;
            var raw = "";
            try { raw = String(fm.getFileContents(path)); } catch (e5) { continue; }
            var request = null;
            try { request = JSON.parse(raw); } catch (e6) { continue; }

            var id = String(request.id || file.substring(4, file.length - 5));
            var response;
            if (String(request.token || "") !== String(config.token || "")) {
                response = {
                    v: PTMCP.PROTOCOL,
                    id: id,
                    type: "response",
                    ok: false,
                    error: {
                        code: "AUTH_FAILED",
                        message: "Mailbox token does not match",
                        recoverable: false
                    }
                };
            } else {
                response = JSON.parse(
                    PTMCP.dispatch(String(request.method || ""), JSON.stringify(request.params || {}))
                );
                response.id = id;
                response.type = "response";
            }
            try {
                fm.writePlainTextToFile(
                    dir + "/res_" + id + ".json",
                    JSON.stringify(response)
                );
            } catch (e7) {}
            try { fm.removeFile(path); } catch (e8) {}
            worked = true;
        }
        PTMCP._scheduleMailbox(worked ? 250 : 1000);
    } catch (error) {
        PTMCP._scheduleMailbox(1500);
    }
};

PTMCP.startMailbox = function () {
    if (PTMCP._mailboxTimer) return;
    PTMCP._mailboxTick();
};

function main() {
    try {
        var menu = ipc.appWindow().getMenuBar().getExtensionsPopupMenu();
        _ptmcpMenuUuid = menu.insertItem("", "Packet Tracer MCP Bridge");
        var item = menu.getMenuItemByUuid(_ptmcpMenuUuid);
        item.registerEvent("onClicked", null, ptmcpOpenWindow);
    } catch (error) {
        ptmcpLog("menu registration failed: " + error.message);
    }
    PTMCP.startMailbox();
    ptmcpLog("extension " + PTMCP.VERSION + " started");
}

function cleanUp() {
    try {
        if (_ptmcpMenuUuid) {
            var menu = ipc.appWindow().getMenuBar().getExtensionsPopupMenu();
            menu.removeItemUuid(_ptmcpMenuUuid);
            _ptmcpMenuUuid = "";
        }
    } catch (e) {}
    if (PTMCP._mailboxTimer) {
        try { clearTimeout(PTMCP._mailboxTimer); } catch (e2) {}
        PTMCP._mailboxTimer = null;
    }
    if (_ptmcpWindow && _ptmcpWindow.webview) {
        PTMCP.safe(function () { _ptmcpWindow.webview.close(); }, null);
    }
    ptmcpLog("extension stopped");
}
