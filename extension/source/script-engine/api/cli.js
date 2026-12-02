// Step-based console session. ES5 only.
//
// The server sends one command, then polls cli.read until the prompt reappears.
// This returns control to Packet Tracer between calls, so output keeps flowing
// and the GUI does not freeze on long commands such as ping.
var PTMCP = PTMCP || {};

PTMCP._cliSessions = {};

PTMCP.cliSession = function (deviceName) {
    return PTMCP._cliSessions[String(deviceName)];
};

PTMCP.register("cli.begin", function (params) {
    var device = PTMCP.requireDevice(params.device);
    var cli = null;
    try {
        if (device.getCommandLine) cli = device.getCommandLine();
    } catch (e) {}
    if (!cli) {
        throw PTMCP.err(
            "UNSUPPORTED",
            "Device " + params.device + " does not expose a command line",
            false,
            "Use pt_configure_host for host IP settings"
        );
    }
    PTMCP._cliSessions[String(params.device)] = {
        cli: cli,
        promptBefore: "",
        command: "",
        sentAt: 0
    };
    return {
        device: params.device,
        prompt: String(cli.getPrompt ? (cli.getPrompt() || "") : ""),
        mode: String(cli.getMode ? (cli.getMode() || "") : "")
    };
});

PTMCP.register("cli.send", function (params) {
    var deviceName = String(params.device);
    var session = PTMCP.cliSession(deviceName);
    if (!session) {
        throw PTMCP.err("INVALID_ARGUMENT", "Call cli.begin before cli.send");
    }
    var command = String(params.command === undefined ? "" : params.command);
    session.promptBefore = String(
        session.cli.getPrompt ? (session.cli.getPrompt() || "") : ""
    );
    session.command = command;
    session.sentAt = Date.now();
    session.cli.enterCommand(command);
    return { device: deviceName, command: command, promptBefore: session.promptBefore };
});

PTMCP.register("cli.read", function (params) {
    var deviceName = String(params.device);
    var session = PTMCP.cliSession(deviceName);
    if (!session) throw PTMCP.err("INVALID_ARGUMENT", "No active CLI session");
    var cli = session.cli;
    var full = String(cli.getOutput ? (cli.getOutput() || "") : "");
    var prompt = String(cli.getPrompt ? (cli.getPrompt() || "") : "");
    var output = PTMCP.cleanConsole(full, session.promptBefore, session.command, prompt);
    var more = output.indexOf("--More--") >= 0 || full.indexOf("--More--") >= 0;
    if (more) {
        PTMCP.safe(function () { cli.enterChar(32, 0); }, null);
    }
    var settled = Date.now() - session.sentAt >= 120;
    var done = settled && PTMCP.outputDone(full, prompt) && !more;
    return {
        device: deviceName,
        output: output,
        prompt: prompt,
        done: done
    };
});

PTMCP.register("cli.interrupt", function (params) {
    var session = PTMCP.cliSession(params.device);
    if (!session) return { interrupted: false };
    PTMCP.safe(function () { session.cli.enterChar(3, 0); }, null);
    return {
        interrupted: true,
        prompt: String(session.cli.getPrompt ? (session.cli.getPrompt() || "") : "")
    };
});

PTMCP.register("cli.finish", function (params) {
    var deviceName = String(params.device);
    var session = PTMCP.cliSession(deviceName);
    if (!session) return { closed: false };
    delete PTMCP._cliSessions[deviceName];
    return { closed: true };
});
