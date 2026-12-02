// Topology read/write methods. ES5 only.
var PTMCP = PTMCP || {};

PTMCP.HIDDEN_DEVICE_TYPES = { 45: true };

PTMCP.linkTypeName = function (code) {
    for (var name in PTMCP.LINK_TYPES) {
        if (PTMCP.LINK_TYPES.hasOwnProperty(name) && PTMCP.LINK_TYPES[name] === code) {
            return name;
        }
    }
    return String(code);
};

PTMCP.interfaceRow = function (name, inUse, port) {
    var state = PTMCP.portStatus(port);
    var address = PTMCP.portAddress(port);
    return {
        name: name,
        in_use: inUse,
        light: state.light,
        portUp: state.portUp,
        protocolUp: state.protocolUp,
        ip: address.ip,
        mask: address.mask
    };
};

PTMCP.topologySnapshot = function () {
    var network = ipc.network();
    var linkCount = network.getLinkCount();
    var inUse = {};
    var i;
    var j;

    for (i = 0; i < linkCount; i++) {
        var link = network.getLinkAt(i);
        if (!link) continue;
        var linkPort1 = link.getPort1();
        var linkPort2 = link.getPort2();
        var owner1 = PTMCP.portOwner(linkPort1);
        var owner2 = PTMCP.portOwner(linkPort2);
        if (owner1 && linkPort1) inUse[owner1 + "|" + linkPort1.getName()] = true;
        if (owner2 && linkPort2) inUse[owner2 + "|" + linkPort2.getName()] = true;
    }

    var devices = [];
    var deviceIndex = {};
    var deviceNames = [];
    var interfaceNames = {};
    var deviceCount = network.getDeviceCount();
    for (i = 0; i < deviceCount; i++) {
        var device = network.getDeviceAt(i);
        if (!device) continue;
        var type = -1;
        try { type = device.getType(); } catch (e) {}
        if (PTMCP.HIDDEN_DEVICE_TYPES[type]) continue;
        var deviceName = String(device.getName());
        var ports = PTMCP.listPorts(device);
        var interfaces = [];
        var names = {};
        for (j = 0; j < ports.length; j++) {
            var port = ports[j];
            var portName = String(port.getName());
            names[portName] = true;
            interfaces.push(PTMCP.interfaceRow(
                portName,
                inUse[deviceName + "|" + portName] === true,
                port
            ));
        }
        deviceIndex[deviceName] = devices.length;
        deviceNames.push(deviceName);
        interfaceNames[deviceName] = names;
        devices.push({
            name: deviceName,
            model: PTMCP.safe(function () { return String(device.getModel()); }, "unknown"),
            type: type,
            interfaces: interfaces
        });
    }

    var links = [];
    for (i = 0; i < linkCount; i++) {
        var row = network.getLinkAt(i);
        if (!row) continue;
        var p1 = row.getPort1();
        var p2 = row.getPort2();
        var d1 = PTMCP.portOwner(p1);
        var d2 = PTMCP.portOwner(p2);
        if (!d1 || !d2) continue;
        var n1 = String(p1.getName());
        var n2 = String(p2.getName());
        var s1 = PTMCP.portStatus(p1);
        var s2 = PTMCP.portStatus(p2);
        links.push({
            from: { device: d1, port: n1 },
            to: { device: d2, port: n2 },
            type: PTMCP.linkTypeName(row.getConnectionType()),
            up: s1.portUp === true && s1.protocolUp === true &&
                s2.portUp === true && s2.protocolUp === true
        });
        if (interfaceNames[d1] && !interfaceNames[d1][n1]) {
            devices[deviceIndex[d1]].interfaces.push(PTMCP.interfaceRow(n1, true, p1));
            interfaceNames[d1][n1] = true;
        }
        if (interfaceNames[d2] && !interfaceNames[d2][n2]) {
            devices[deviceIndex[d2]].interfaces.push(PTMCP.interfaceRow(n2, true, p2));
            interfaceNames[d2][n2] = true;
        }
    }

    return {
        device_count: devices.length,
        link_count: links.length,
        devices: devices,
        links: links,
        project_path: PTMCP.projectPath()
    };
};

PTMCP.register("topology.snapshot", function () {
    return PTMCP.topologySnapshot();
});

PTMCP.register("device.info", function (params) {
    var device = PTMCP.requireDevice(params.device);
    var snapshot = PTMCP.topologySnapshot();
    var found = null;
    var related = [];
    var i;
    for (i = 0; i < snapshot.devices.length; i++) {
        if (snapshot.devices[i].name === params.device) {
            found = snapshot.devices[i];
            break;
        }
    }
    for (i = 0; i < snapshot.links.length; i++) {
        var link = snapshot.links[i];
        if (link.from.device === params.device || link.to.device === params.device) {
            related.push(link);
        }
    }
    if (!found) {
        throw PTMCP.err("DEVICE_NOT_FOUND", "Device " + params.device + " does not exist");
    }
    return { device: found, links: related };
});

PTMCP.register("device.add", function (params) {
    var name = String(params.name || "");
    var model = String(params.model || "");
    if (!name) throw PTMCP.err("INVALID_ARGUMENT", "name is required");
    if (!model) throw PTMCP.err("INVALID_ARGUMENT", "model is required");
    if (ipc.network().getDevice(name)) {
        throw PTMCP.err("INVALID_ARGUMENT", "Device " + name + " already exists");
    }
    var deviceType = PTMCP.deviceType(model);
    if (deviceType === undefined) {
        throw PTMCP.err(
            "MODEL_NOT_FOUND",
            "Unknown device model " + model,
            true,
            "Call pt_list_catalog(kind='devices') to list models supported by this PT version"
        );
    }
    var workspace = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
    var autoName = workspace.addDevice(
        deviceType,
        model,
        Number(params.x || 100),
        Number(params.y || 100)
    );
    if (!autoName) {
        throw PTMCP.err("INTERNAL", "Packet Tracer did not create device " + name);
    }
    var device = ipc.network().getDevice(autoName);
    if (!device) {
        throw PTMCP.err("INTERNAL", "Created device could not be resolved: " + autoName);
    }
    try {
        device.setName(name);
    } catch (error) {
        PTMCP.safe(function () { workspace.removeDevice(autoName); }, null);
        throw PTMCP.err("INTERNAL", "Could not rename new device: " + error.message);
    }
    if (deviceType <= 1 || deviceType === 16) {
        PTMCP.safe(function () { device.skipBoot(); }, null);
    }
    return { name: name, model: model, type: deviceType };
});

PTMCP.register("device.remove", function (params) {
    var names = params.names;
    if (!names || !names.length) throw PTMCP.err("INVALID_ARGUMENT", "names is required");
    var workspace = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
    var results = [];
    var succeeded = 0;
    for (var i = 0; i < names.length; i++) {
        var name = String(names[i]);
        var device = ipc.network().getDevice(name);
        if (!device) {
            results.push({ name: name, ok: false, error: "Device not found" });
            continue;
        }
        var ok = false;
        try { ok = workspace.removeDevice(name) === true; } catch (e) { ok = false; }
        results.push({ name: name, ok: ok, error: ok ? "" : "Packet Tracer refused removal" });
        if (ok) succeeded++;
    }
    return {
        total: names.length,
        succeeded: succeeded,
        failed: names.length - succeeded,
        results: results
    };
});

PTMCP.register("device.rename", function (params) {
    var device = PTMCP.requireDevice(params.device);
    var newName = String(params.new_name || "");
    if (!newName) throw PTMCP.err("INVALID_ARGUMENT", "new_name is required");
    if (ipc.network().getDevice(newName)) {
        throw PTMCP.err("INVALID_ARGUMENT", "Device " + newName + " already exists");
    }
    device.setName(newName);
    return { old_name: params.device, new_name: newName };
});

PTMCP.register("device.move", function (params) {
    var device = PTMCP.requireDevice(params.device);
    device.moveToLocation(Number(params.x), Number(params.y));
    return { device: params.device, x: Number(params.x), y: Number(params.y) };
});

PTMCP.register("device.setPower", function (params) {
    var device = PTMCP.requireDevice(params.device);
    device.setPower(params.power === true);
    return { device: params.device, power: params.power === true };
});

PTMCP.register("module.add", function (params) {
    var device = PTMCP.requireDevice(params.device);
    var model = String(params.model || "");
    var moduleType = PTMCP.moduleType(model);
    if (moduleType === undefined) {
        throw PTMCP.err(
            "MODEL_NOT_FOUND",
            "Unknown module model " + model,
            true,
            "Call pt_list_catalog(kind='modules') for supported modules"
        );
    }
    var slots = [];
    var requested = params.slot === undefined ? "" : String(params.slot);
    if (requested) {
        slots.push(requested);
        if (/^\d+$/.test(requested)) {
            slots.push("0/" + requested);
            slots.push(requested + "/0");
        }
    } else {
        slots.push("0", "0/0", "0/1", "0/2");
    }
    var power = true;
    try { power = device.getPower(); device.setPower(false); } catch (e) {}
    var added = false;
    var used = "";
    for (var i = 0; i < slots.length; i++) {
        try {
            if (device.addModule(slots[i], moduleType, model) === true) {
                added = true;
                used = slots[i];
                break;
            }
        } catch (e2) {}
    }
    if (power) {
        PTMCP.safe(function () { device.setPower(true); device.skipBoot(); }, null);
    }
    if (!added) {
        throw PTMCP.err(
            "MODULE_INCOMPATIBLE",
            "Could not install " + model + " in " + params.device +
            " (slots tried: " + slots.join(", ") + ")",
            true,
            "Check that the bay is free and the module is supported by this device"
        );
    }
    return { device: params.device, model: model, slot: used };
});

PTMCP.autoLinkCandidates = function (device1, port1, device2, port2) {
    var type1 = -1;
    var type2 = -1;
    var p1 = device1.getPort(port1);
    var p2 = device2.getPort(port2);
    if (p1) PTMCP.safe(function () { type1 = p1.getType(); }, null);
    if (p2) PTMCP.safe(function () { type2 = p2.getType(); }, null);
    var copper = { 2: true, 3: true, 4: true };
    if (copper[type1] && copper[type2]) {
        var switchLike = { 1: true, 3: true, 4: true, 5: true, 16: true };
        var d1 = -1;
        var d2 = -1;
        PTMCP.safe(function () { d1 = device1.getType(); }, null);
        PTMCP.safe(function () { d2 = device2.getType(); }, null);
        if (switchLike[d1] === switchLike[d2]) return ["cross", "straight"];
        return ["straight", "cross"];
    }
    if (type1 === 7 || type2 === 7 || type1 === 8 || type2 === 8) {
        return ["serial", "straight", "cross"];
    }
    if (type1 === 5 || type2 === 5 || type1 === 6 || type2 === 6) {
        return ["fiber", "straight"];
    }
    if (type1 === 0 || type2 === 0 || type1 === 1 || type2 === 1 ||
        type1 === 42 || type2 === 42 || type1 === 43 || type2 === 43) {
        return ["console", "roll"];
    }
    return ["straight", "cross"];
};

PTMCP.register("link.add", function (params) {
    var device1 = PTMCP.requireDevice(params.device1);
    var device2 = PTMCP.requireDevice(params.device2);
    var cable = String(params.cable || "auto");
    var candidates;
    if (cable === "auto") {
        candidates = PTMCP.autoLinkCandidates(
            device1, String(params.port1), device2, String(params.port2)
        );
    } else {
        if (PTMCP.LINK_TYPES[cable] === undefined) {
            throw PTMCP.err("LINK_INVALID", "Unknown cable type " + cable);
        }
        candidates = [cable];
    }
    var workspace = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
    var created = false;
    var used = "";
    for (var i = 0; i < candidates.length; i++) {
        var code = PTMCP.LINK_TYPES[candidates[i]];
        try {
            if (workspace.createLink(
                params.device1, params.port1,
                params.device2, params.port2,
                code
            ) === true) {
                created = true;
                used = candidates[i];
                break;
            }
        } catch (e) {}
    }
    if (!created) {
        throw PTMCP.err(
            "LINK_INVALID",
            "Failed to connect " + params.device1 + ":" + params.port1 +
            " to " + params.device2 + ":" + params.port2,
            true,
            "Check that both ports exist, are free, and match the cable type"
        );
    }
    return {
        from: { device: params.device1, port: params.port1 },
        to: { device: params.device2, port: params.port2 },
        cable: used,
        up: true
    };
});

PTMCP.register("link.remove", function (params) {
    var links = params.links || [];
    if (!links.length) throw PTMCP.err("INVALID_ARGUMENT", "links is required");
    var workspace = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
    var results = [];
    var removed = 0;
    for (var i = 0; i < links.length; i++) {
        var device = String(links[i].device || "");
        var port = String(links[i].port || "");
        var ok = false;
        try { ok = workspace.deleteLink(device, port) === true; } catch (e) { ok = false; }
        results.push({ device: device, port: port, ok: ok });
        if (ok) removed++;
    }
    return { removed: removed, total: links.length, results: results };
});
