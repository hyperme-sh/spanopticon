#!/usr/bin/env python3
"""Generate the opt-in HAProxy override from a resolved Compose service selection."""

import argparse
from ipaddress import IPv4Address, IPv4Network
import json
from pathlib import Path
import sys

CHART_FILES = Path(__file__).resolve().parent / "helm/files"
TRUST_SETTINGS = {"edge": "CPEDGE_TRUSTED_PROXY_CIDRS", "gateway": "FORWARDED_ALLOW_IPS"}
START = (
    "sh /etc/haproxy/render.sh /etc/haproxy/backends /etc/haproxy/tls > /tmp/haproxy.cfg"
    " && exec haproxy -W -db -f /tmp/haproxy.cfg"
)


def hostnames(assignments):
    result = {}
    for assignment in assignments:
        service, separator, hostname = assignment.partition("=")
        if not separator or not service or not hostname or service in result:
            raise ValueError("Provide each --hostname once in SERVICE=HOSTNAME form")
        result[service] = hostname.lower()
    return result


def overlay(services, args):
    if not services or "haproxy" in services:
        raise ValueError("Select at least one application service without the HAProxy override")
    if args.subnet.num_addresses < 8:
        raise ValueError("Use an IPv4 subnet with room for HAProxy and the application services")
    dynamic_range = args.dynamic_range or list(args.subnet.subnets())[1]
    proxy_ip = args.proxy_ip or args.subnet.network_address + 2
    if not dynamic_range.subnet_of(args.subnet):
        raise ValueError("The dynamic range must be inside the Compose subnet")
    if (proxy_ip not in args.subnet or proxy_ip in dynamic_range
            or proxy_ip in (args.subnet.network_address, args.subnet.broadcast_address)
            or proxy_ip == args.subnet.network_address + 1):
        raise ValueError("The HAProxy IP must be usable in the subnet and outside its dynamic range")

    overrides = hostnames(args.hostname)
    rows = []
    settings = {}
    public_hosts = set()
    for name, service in sorted(services.items()):
        ports = service.get("expose", [])
        if len(ports) != 1 or service.get("ports"):
            raise ValueError(f"{name} needs one internal HTTP port and no published port")
        hostname = overrides.get(name)
        if not hostname:
            if not args.domain:
                raise ValueError(f"Provide --domain or --hostname for {name}")
            hostname = f"{name}.{args.domain.lower()}"
        if (hostname in public_hosts or not all(char.isascii() and (char.isalnum() or char in ".-")
                                               for char in hostname)):
            raise ValueError(f"Invalid or duplicate HAProxy hostname for {name}")
        public_hosts.add(hostname)
        rows.append(f"{name} {hostname} {name} {ports[0]}")
        if name in TRUST_SETTINGS:
            settings[name] = {"environment": {TRUST_SETTINGS[name]: f"{proxy_ip}/32"}}

    settings["haproxy"] = {
        "image": (CHART_FILES / "haproxy-image").read_text().strip(),
        "profiles": ["haproxy"],
        "restart": "unless-stopped",
        "command": ["sh", "-ec", START],
        "ports": ["80:8080", "443:8443"],
        "networks": {"default": {"ipv4_address": str(proxy_ip)}},
        "configs": [
            {"source": "haproxy_backends", "target": "/etc/haproxy/backends"},
            {"source": "haproxy_renderer", "target": "/etc/haproxy/render.sh"},
        ],
        "volumes": [{
            "type": "bind",
            "source": str(args.cert_dir.resolve()).replace("$", "$$"),
            "target": "/etc/haproxy/tls",
            "read_only": True,
            "bind": {"create_host_path": False},
        }],
    }
    return {
        "services": settings,
        "configs": {
            "haproxy_backends": {"content": "\n".join(rows) + "\n"},
            "haproxy_renderer": {"file": str(CHART_FILES / "render-haproxy.sh").replace("$", "$$")},
        },
        "networks": {"default": {"ipam": {"config": [{
            "subnet": str(args.subnet), "ip_range": str(dynamic_range),
        }]}}},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain", help="Default domain for service hostnames")
    parser.add_argument("--hostname", action="append", default=[], metavar="SERVICE=HOSTNAME")
    parser.add_argument("--cert-dir", type=Path, required=True)
    parser.add_argument("--subnet", type=IPv4Network, required=True, help="Unused deployment subnet")
    parser.add_argument("--dynamic-range", type=IPv4Network, help="Defaults to the upper half of the subnet")
    parser.add_argument("--proxy-ip", type=IPv4Address, help="Defaults to the second usable address")
    args = parser.parse_args()
    try:
        services = json.load(sys.stdin).get("services", {})
        json.dump(overlay(services, args), sys.stdout, indent=2)
        print()
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
