// Simulation and PDU methods. ES5 only.
var PTMCP = PTMCP || {};

PTMCP.TRAFFIC_NAMES = {
    "0": "ICMP", "1": "TCP", "2": "UDP", "3": "RIPv1", "4": "RIPv2",
    "5": "ARP", "6": "CDP", "7": "DHCP", "11": "STP", "12": "OSPF",
    "13": "DTP", "17": "HTTP", "18": "HTTPS", "19": "DNS", "36": "BGP",
    "1000": "Custom",
    "eTrafficType_Icmp": "ICMP", "eTrafficType_Tcp": "TCP",
    "eTrafficType_Udp": "UDP", "eTrafficType_Arp": "ARP",
    "eTrafficType_Dhcp": "DHCP", "eTrafficType_Ospf": "OSPF",
    "eTrafficType_Http": "HTTP", "eTrafficType_Https": "HTTPS",
    "eTrafficType_Dns": "DNS", "eTrafficType_Bgp": "BGP"
};

PTMCP.frameStatus = function (frame) {
    if (frame.isFrameAccepted && frame.isFrameAccepted()) return "accepted";
    if (frame.isFrameDropped && frame.isFrameDropped()) return "dropped";
    if (frame.isFrameNotForwarded && frame.isFrameNotForwarded()) return "not_forwarded";
    if (frame.isFrameUnexpected && frame.isFrameUnexpected()) return "unexpected";
    if (frame.isFrameCollidedOnLink && frame.isFrameCollidedOnLink()) return "collision";
    if (frame.isFrameCollidedAtDevice && frame.isFrameCollidedAtDevice()) return "collision";
    if (frame.isFrameBuffered && frame.isFrameBuffered()) return "buffered";
    if (frame.isFrameOnTransit && frame.isFrameOnTransit()) return "in_transit";
    if (frame.isFrameSent && frame.isFrameSent()) return "sent";
    return "unknown";
};

PTMCP.register("simulation.setMode", function (params) {
    var simulation = ipc.simulation();
    var enabled = params.enabled === true;
    var current = simulation.isSimulationMode();
    if (current !== enabled) simulation.setSimulationMode(enabled);
    return { mode: enabled ? "simulation" : "realtime", changed: current !== enabled };
});

PTMCP.register("simulation.sendPdu", function (params) {
    var simulation = ipc.simulation();
    var enabled = false;
    if (!simulation.isSimulationMode()) {
        simulation.setSimulationMode(true);
        enabled = true;
    }
    PTMCP.requireDevice(params.source);
    PTMCP.requireDevice(params.destination);
    var code = ipc.appWindow().getUserCreatedPDU().addSimplePdu(
        params.source, params.destination
    );
    if (code && String(code) !== "0") {
        throw PTMCP.err(
            "INTERNAL",
            "Packet Tracer rejected the PDU (ADD_PDU_ERROR=" + String(code) + ")"
        );
    }
    return {
        message: "ICMP PDU added from " + params.source + " to " + params.destination,
        simulationModeEnabled: enabled
    };
});

PTMCP.register("simulation.step", function (params) {
    var simulation = ipc.simulation();
    if (!simulation.isSimulationMode()) {
        throw PTMCP.err(
            "INVALID_ARGUMENT",
            "Not in simulation mode. Call pt_set_simulation_mode(true) first."
        );
    }
    var direction = String(params.direction || "forward");
    if (direction === "reset") {
        simulation.resetSimulation();
        return { message: "Simulation reset" };
    }
    var steps = Math.max(1, Math.min(Number(params.steps || 1), 100));
    for (var i = 0; i < steps; i++) {
        if (direction === "forward") simulation.forward();
        else if (direction === "backward") simulation.backward();
        else throw PTMCP.err("INVALID_ARGUMENT", "Unknown direction: " + direction);
    }
    return {
        message: direction + " " + steps + " step(s)",
        currentTime: simulation.getCurrentSimTime(),
        frameCount: simulation.getFrameInstanceCount()
    };
});

PTMCP.register("simulation.status", function () {
    var simulation = ipc.simulation();
    var enabled = simulation.isSimulationMode();
    var result = { mode: enabled ? "simulation" : "realtime" };
    if (enabled) {
        result.currentTime = simulation.getCurrentSimTime();
        result.frameCount = simulation.getFrameInstanceCount();
        result.currentFrameIndex = simulation.getCurrentFrameInstanceIndex();
    }
    return result;
});

PTMCP.register("simulation.pduResults", function (params) {
    var simulation = ipc.simulation();
    if (!simulation.isSimulationMode()) {
        throw PTMCP.err(
            "INVALID_ARGUMENT",
            "Not in simulation mode. Call pt_set_simulation_mode(true) first."
        );
    }
    var filter = null;
    if (params.types && params.types.length) {
        filter = {};
        for (var t = 0; t < params.types.length; t++) {
            filter[String(params.types[t]).toUpperCase()] = true;
        }
    }
    var total = simulation.getFrameInstanceCount();
    var frames = [];
    for (var i = 0; i < total; i++) {
        var frame = simulation.getFrameInstanceAt(i);
        if (!frame) continue;
        var rawType = String(frame.getUserTrafficType());
        var typeName = PTMCP.TRAFFIC_NAMES[rawType] || rawType;
        if (filter && !filter[typeName.toUpperCase()]) continue;
        frames.push({
            index: i,
            source: String(frame.getSourceString ? frame.getSourceString() : ""),
            destination: String(frame.getDestinationString ? frame.getDestinationString() : ""),
            trafficType: typeName,
            status: PTMCP.frameStatus(frame)
        });
    }
    return { totalFrames: total, shown: frames.length, frames: frames };
});
