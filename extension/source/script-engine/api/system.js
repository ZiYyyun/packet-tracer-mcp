// System / catalog methods. ES5 only.
var PTMCP = PTMCP || {};

PTMCP.register("system.status", function () {
    return {
        pt_version: PTMCP.ptVersion(),
        extension_version: PTMCP.VERSION,
        protocol: PTMCP.PROTOCOL,
        project_path: PTMCP.projectPath(),
        device_count: PTMCP.safe(function () { return ipc.network().getDeviceCount(); }, 0),
        link_count: PTMCP.safe(function () { return ipc.network().getLinkCount(); }, 0),
        capabilities: PTMCP.capabilities(),
        fake: false
    };
});

PTMCP.register("catalog.list", function (params) {
    var kind = String(params.kind || "all");
    var result = {};
    if (kind === "all" || kind === "devices") {
        result.devices = PTMCP.deviceCatalog();
    }
    if (kind === "all" || kind === "modules") {
        result.modules = PTMCP.moduleCatalog();
    }
    if (kind === "all" || kind === "links") {
        result.links = PTMCP.linkCatalog();
    }
    return result;
});
