// Host configuration. ES5 only.
var PTMCP = PTMCP || {};

PTMCP.register("host.configure", function (params) {
    var device = PTMCP.requireDevice(params.device);
    var port = PTMCP.findHostPort(device, params.port);
    if (!port) {
        throw PTMCP.err("PORT_NOT_FOUND", "No usable Ethernet port found on " + params.device);
    }
    var ip = params.ip;
    var mask = params.mask;
    if (ip !== undefined && ip !== null && ip !== "") {
        if (!PTMCP.validIpv4(String(ip))) {
            throw PTMCP.err("INVALID_ARGUMENT", "Invalid IPv4 address: " + ip);
        }
    }
    if (mask !== undefined && mask !== null && mask !== "") {
        if (!PTMCP.validIpv4(String(mask))) {
            throw PTMCP.err("INVALID_ARGUMENT", "Invalid subnet mask: " + mask);
        }
    }
    if (params.dhcp_enabled !== undefined && params.dhcp_enabled !== null) {
        PTMCP.safe(function () { device.setDhcpFlag(params.dhcp_enabled === true); }, null);
    }
    if (ip && mask) {
        port.setIpSubnetMask(String(ip), String(mask));
    }
    if (params.gateway) {
        var gatewaySet = false;
        try {
            if (port.setDefaultGateway) {
                port.setDefaultGateway(String(params.gateway));
                gatewaySet = true;
            }
        } catch (e) {}
        if (!gatewaySet) {
            PTMCP.safe(function () { device.setDefaultGateway(String(params.gateway)); }, null);
        }
    }
    if (params.dns) {
        PTMCP.safe(function () { port.setDnsServerIp(String(params.dns)); }, null);
    }
    var address = PTMCP.portAddress(port);
    return {
        device: params.device,
        port: String(port.getName()),
        ip: address.ip,
        mask: address.mask,
        gateway: params.gateway || null,
        dns: params.dns || null,
        dhcp: params.dhcp_enabled === true
    };
});
