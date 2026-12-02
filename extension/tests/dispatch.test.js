// Offline tests for the ES5 Script Engine logic with a mocked PT IPC object.
// Run with: node --test extension/tests
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const SOURCE_DIR = path.join(__dirname, "..", "source", "script-engine");
const FILES = [
    "util.js",
    "core.js",
    path.join("api", "system.js"),
    path.join("api", "topology.js"),
    path.join("api", "host.js"),
    path.join("api", "cli.js"),
    path.join("api", "simulation.js"),
    path.join("api", "project.js"),
    path.join("api", "visual.js"),
];

function mockPort(name) {
    let ip = null;
    let mask = null;
    return {
        getName: () => name,
        getType: () => 3,
        getLightStatus: () => 2,
        isPortUp: () => true,
        isProtocolUp: () => true,
        getIpAddress: () => ip,
        getSubnetMask: () => mask,
        setIpSubnetMask: (newIp, newMask) => { ip = newIp; mask = newMask; },
        setDefaultGateway: () => {},
        setDnsServerIp: () => {},
        setPower: () => {},
    };
}

function mockDevice(name, model, type) {
    const portNames = model === "2960-24TT"
        ? ["FastEthernet0/1", "GigabitEthernet0/1"]
        : model === "PC-PT"
            ? ["FastEthernet0"]
            : ["GigabitEthernet0/0", "GigabitEthernet0/1"];
    const ports = {};
    portNames.forEach((port) => { ports[port] = mockPort(port); });
    let currentName = name;
    let powered = true;
    return {
        getName: () => currentName,
        getModel: () => model,
        getType: () => type,
        setName: (newName) => { currentName = newName; },
        getPortCount: () => portNames.length,
        getPortAt: (index) => ports[portNames[index]],
        getPort: (portName) => ports[portName] || null,
        getPower: () => powered,
        setPower: (value) => { powered = value; },
        skipBoot: () => {},
        getCommandLine: () => ({
            getPrompt: () => "R1#",
            getMode: () => "enable",
            getOutput: () => "R1#",
            enterCommand: () => {},
            enterChar: () => {},
        }),
    };
}

function createContext() {
    const devices = new Map();
    let counter = 0;
    const workspace = {
        addDevice(type, model) {
            counter += 1;
            const name = "Device" + counter;
            devices.set(name, mockDevice(name, model, type));
            return name;
        },
        removeDevice(name) {
            devices.delete(name);
            return true;
        },
        createLink() { return true; },
        deleteLink() { return true; },
        getWorkspaceImage() { return [0x89, 0x50, 0x4e, 0x47]; },
    };
    const appWindow = {
        getVersion: () => "9.0.1-test",
        getUserFolder: () => "C:/Users/testuser/Cisco Packet Tracer 9.0.1",
        getActiveFile: () => ({
            getSavedFilename: () => "C:/Users/testuser/Documents/test.pkt",
        }),
        getActiveWorkspace: () => ({ getLogicalWorkspace: () => workspace }),
        getMenuBar: () => ({
            getExtensionsPopupMenu: () => ({
                insertItem: () => "menu-1",
                getMenuItemByUuid: () => ({ registerEvent: () => {} }),
                removeItemUuid: () => {},
            }),
        }),
        getCommandLine: () => null,
        fileNew: () => true,
        fileOpen: () => "0",
        fileSave: () => true,
        fileSaveAsNoPrompt: () => {},
    };
    const network = {
        getDeviceCount: () => devices.size,
        getDeviceAt: (index) => Array.from(devices.values())[index],
        getDevice: (name) => devices.get(name) || null,
        getLinkCount: () => 0,
        getLinkAt: () => null,
    };
    const context = {
        console,
        JSON,
        Date,
        Math,
        parseInt,
        parseFloat,
        setTimeout,
        clearTimeout,
        ipc: {
            appWindow: () => appWindow,
            network: () => network,
            simulation: () => ({
                isSimulationMode: () => false,
                setSimulationMode: () => {},
                getCurrentSimTime: () => 0,
                getFrameInstanceCount: () => 0,
                getCurrentFrameInstanceIndex: () => 0,
            }),
            systemFileManager: () => ({
                fileExists: () => false,
                getFileContents: () => "",
                directoryExists: () => true,
                makeDirectory: () => {},
                writePlainTextToFile: () => {},
                getFilesInDirectory: () => [],
                getFileModificationTime: () => 0,
                removeFile: () => {},
            }),
        },
        webViewManager: null,
        dprint: () => {},
    };
    vm.createContext(context);
    for (const file of FILES) {
        const code = fs.readFileSync(path.join(SOURCE_DIR, file), "utf8");
        vm.runInContext(code, context, { filename: file });
    }
    return context;
}

function call(context, method, params) {
    const raw = context.PTMCP.dispatch(method, JSON.stringify(params || {}));
    return JSON.parse(raw);
}

test("system.status reports PT and extension versions", () => {
    const ctx = createContext();
    const result = call(ctx, "system.status");
    assert.equal(result.ok, true);
    assert.equal(result.data.pt_version, "9.0.1-test");
    assert.equal(result.data.extension_version, "0.1.0");
});

test("catalog falls back to known models when hardwareFactory is absent", () => {
    const ctx = createContext();
    const result = call(ctx, "catalog.list", { kind: "devices" });
    assert.equal(result.ok, true);
    assert.ok(result.data.devices.some((row) => row.model === "2911"));
    assert.ok(result.data.devices.some((row) => row.model === "2960-24TT"));
});

test("device.add and topology.snapshot round-trip", () => {
    const ctx = createContext();
    const added = call(ctx, "device.add", {
        name: "R1", model: "2911", x: 10, y: 20,
    });
    assert.equal(added.ok, true);
    assert.equal(added.data.name, "R1");
    const topology = call(ctx, "topology.snapshot");
    assert.equal(topology.ok, true);
    assert.equal(topology.data.device_count, 1);
    assert.equal(topology.data.devices[0].name, "R1");
});

test("unknown model returns MODEL_NOT_FOUND", () => {
    const ctx = createContext();
    const result = call(ctx, "device.add", { name: "X", model: "not-a-model" });
    assert.equal(result.ok, false);
    assert.equal(result.error.code, "MODEL_NOT_FOUND");
});

test("unknown method returns UNSUPPORTED", () => {
    const ctx = createContext();
    const result = call(ctx, "no.such.method");
    assert.equal(result.ok, false);
    assert.equal(result.error.code, "UNSUPPORTED");
});
