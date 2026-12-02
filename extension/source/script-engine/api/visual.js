// Workspace screenshot. ES5 only.
var PTMCP = PTMCP || {};

PTMCP.register("screenshot.capture", function (params) {
    var format = String(params.format || "PNG").toUpperCase();
    if (format === "JPEG") format = "JPG";
    if (format !== "PNG" && format !== "JPG") {
        throw PTMCP.err("INVALID_ARGUMENT", "format must be PNG or JPG");
    }
    var workspace = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
    if (!workspace.getWorkspaceImage) {
        throw PTMCP.err("UNSUPPORTED", "Workspace screenshots are not available in this PT version");
    }
    var bytes = workspace.getWorkspaceImage(format);
    if (!bytes || !bytes.length) {
        throw PTMCP.err("INTERNAL", "Packet Tracer returned an empty workspace image");
    }
    return {
        format: format,
        mime_type: format === "PNG" ? "image/png" : "image/jpeg",
        bytes: bytes.length,
        data: PTMCP.bytesToBase64(bytes)
    };
});
