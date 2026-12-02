// Packet Tracer MCP method dispatcher. ES5 only.
var PTMCP = PTMCP || {};

PTMCP.methods = {};

PTMCP.register = function (name, fn) {
    PTMCP.methods[name] = fn;
};

PTMCP.requireDevice = function (name) {
    if (!name) throw PTMCP.err("INVALID_ARGUMENT", "device is required");
    var device = ipc.network().getDevice(name);
    if (!device) {
        throw PTMCP.err(
            "DEVICE_NOT_FOUND",
            "Device " + name + " does not exist",
            true,
            "Call pt_get_topology to list current device names"
        );
    }
    return device;
};

PTMCP.dispatch = function (method, paramsJson) {
    var started = Date.now();
    var params = {};
    try {
        if (paramsJson) params = JSON.parse(paramsJson);
    } catch (e) {
        return JSON.stringify({
            v: PTMCP.PROTOCOL,
            ok: false,
            error: {
                code: "INVALID_ARGUMENT",
                message: "params is not valid JSON",
                recoverable: true
            }
        });
    }

    try {
        var fn = PTMCP.methods[method];
        if (!fn) {
            throw PTMCP.err(
                "UNSUPPORTED",
                "Method " + method + " is not supported by this extension version",
                false,
                "Update the Packet Tracer MCP .pts extension or the MCP server"
            );
        }
        var data = fn(params || {});
        if (data === undefined || data === null) data = {};
        return JSON.stringify({
            v: PTMCP.PROTOCOL,
            ok: true,
            data: data,
            meta: {
                duration_ms: Date.now() - started,
                pt_version: PTMCP.ptVersion(),
                extension_version: PTMCP.VERSION
            }
        });
    } catch (error) {
        return JSON.stringify({
            v: PTMCP.PROTOCOL,
            ok: false,
            error: {
                code: error.code || "INTERNAL",
                message: error.message || String(error),
                recoverable: error.recoverable !== false,
                hint: error.hint || ""
            },
            meta: {
                duration_ms: Date.now() - started,
                pt_version: PTMCP.ptVersion(),
                extension_version: PTMCP.VERSION
            }
        });
    }
};
