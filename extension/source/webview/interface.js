// WebView-side bridge. Runs in Packet Tracer's QtWebEngine, not the ES5
// Script Engine, but deliberately stays ES5-compatible for older builds.
(function () {
    var se = window.$se || (typeof $se !== "undefined" ? $se : null);
    var dot = document.getElementById("dot");
    var statusText = document.getElementById("status");
    var ptVersion = document.getElementById("pt-version");
    var extVersion = document.getElementById("ext-version");
    var portText = document.getElementById("port");
    var log = document.getElementById("log");

    var socket = null;
    var config = {};
    var reconnectTimer = null;
    var retry = 1000;

    function setStatus(kind, text) {
        dot.className = "dot " + kind;
        statusText.textContent = text;
    }

    function addLog(text, isError) {
        var line = document.createElement("div");
        line.className = "line" + (isError ? " err" : "");
        var ts = document.createElement("span");
        ts.className = "ts";
        ts.textContent = new Date().toTimeString().slice(0, 8);
        line.appendChild(ts);
        line.appendChild(document.createTextNode(String(text)));
        log.appendChild(line);
        while (log.childNodes.length > 200) log.removeChild(log.firstChild);
        log.scrollTop = log.scrollHeight;
    }

    function readConfig() {
        try {
            if (!se) throw new Error("Script Engine bridge is unavailable");
            var raw = se("getBridgeConfigJson");
            config = JSON.parse(String(raw || "{}"));
        } catch (e) {
            config = {};
        }
        portText.textContent = config.port ? String(config.port) : "not configured";
        if (!config.token) {
            setStatus("bad", "bridge.json not found");
            addLog("Start the MCP server first; it writes bridge.json for this extension.", true);
            return false;
        }
        return true;
    }

    function scheduleReconnect() {
        if (reconnectTimer) return;
        reconnectTimer = setTimeout(function () {
            reconnectTimer = null;
            retry = Math.min(retry * 1.5, 5000);
            connect();
        }, retry);
    }

    function send(message) {
        if (!socket || socket.readyState !== 1) return;
        socket.send(JSON.stringify(message));
    }

    function handleRequest(message) {
        var started = Date.now();
        var id = message.id;
        var method = message.method;
        var params = message.params || {};
        var response;
        try {
            if (!se) throw new Error("Script Engine bridge is unavailable");
            var raw = se("dispatch", String(method), JSON.stringify(params));
            response = JSON.parse(String(raw));
        } catch (e) {
            response = {
                v: 1,
                ok: false,
                error: {
                    code: "INTERNAL",
                    message: "Extensions bridge dispatch failed: " + (e.message || String(e)),
                    recoverable: true
                }
            };
        }
        response.id = id;
        response.type = "response";
        send(response);
        var ok = response.ok === true;
        addLog(
            (ok ? "ok " : "err ") + method + " (" + (Date.now() - started) + " ms)",
            !ok
        );
    }

    function connect() {
        if (!readConfig()) {
            scheduleReconnect();
            return;
        }
        var url = "ws://127.0.0.1:" + String(config.port || 7531) + "/ws";
        setStatus("", "connecting");
        try {
            socket = new WebSocket(url);
        } catch (e) {
            setStatus("bad", "cannot connect");
            scheduleReconnect();
            return;
        }

        socket.onopen = function () {
            retry = 1000;
            send({
                v: 1,
                type: "hello",
                token: config.token,
                extension_version: "0.1.0",
                pt_version: "",
                capabilities: ["topology", "cli", "simulation", "screenshot"]
            });
            setStatus("ok", "connected");
            addLog("connected to " + url);
        };

        socket.onmessage = function (event) {
            var message;
            try { message = JSON.parse(event.data); } catch (e) { return; }
            if (message.type === "hello_ack") {
                extVersion.textContent = "0.1.0";
                return;
            }
            if (message.type === "request") {
                handleRequest(message);
            }
        };

        socket.onerror = function () {
            addLog("WebSocket error; the file mailbox remains available", true);
        };

        socket.onclose = function () {
            setStatus("", "reconnecting");
            socket = null;
            scheduleReconnect();
        };
    }

    function boot() {
        addLog("Packet Tracer MCP Bridge starting");
        if (!readConfig()) {
            setStatus("bad", "waiting for server config");
            scheduleReconnect();
            return;
        }
        try {
            extVersion.textContent = "0.1.0";
            var statusRaw = se("dispatch", "system.status", "{}");
            var status = JSON.parse(String(statusRaw || "{}"));
            if (status.ok) {
                ptVersion.textContent = String(status.data.pt_version || "-");
            }
        } catch (e) {}
        connect();
    }

    boot();
})();
