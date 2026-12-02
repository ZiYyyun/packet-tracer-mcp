// Project file methods. ES5 only.
var PTMCP = PTMCP || {};

PTMCP.register("project.new", function (params) {
    if (params.confirm !== true) {
        throw PTMCP.err(
            "INVALID_ARGUMENT",
            "confirm=true is required because unsaved changes are discarded"
        );
    }
    var app = ipc.appWindow();
    if (!app.fileNew) {
        throw PTMCP.err("UNSUPPORTED", "This Packet Tracer version cannot create files from IPC");
    }
    var created = app.fileNew(false);
    if (created !== true) {
        throw PTMCP.err("INTERNAL", "Packet Tracer refused to create a new project");
    }
    return { new: true };
});

PTMCP.register("project.open", function (params) {
    var path = String(params.path || "");
    if (!path) throw PTMCP.err("INVALID_ARGUMENT", "path is required");
    var result = ipc.appWindow().fileOpen(path);
    return {
        path: path,
        result: String(result),
        opened: String(result) === "0" || String(result) === "eFileReturnOk"
    };
});

PTMCP.register("project.save", function () {
    var app = ipc.appWindow();
    var saved = app.fileSave();
    return { saved: saved === true, path: PTMCP.projectPath() };
});

PTMCP.register("project.save_as", function (params) {
    var path = String(params.path || "");
    if (!path) throw PTMCP.err("INVALID_ARGUMENT", "path is required");
    var app = ipc.appWindow();
    if (app.fileSaveAsNoPrompt) {
        app.fileSaveAsNoPrompt(path, true);
    } else if (app.fileSaveAs) {
        app.fileSaveAs(path);
    } else {
        throw PTMCP.err("UNSUPPORTED", "This Packet Tracer version cannot save files from IPC");
    }
    return { saved: true, path: PTMCP.projectPath() || path };
});

PTMCP.register("project.info", function () {
    return {
        path: PTMCP.projectPath(),
        pt_version: PTMCP.ptVersion()
    };
});
