"""Render reviewable guest-only Squid/nftables files without applying either."""

import argparse
import ipaddress
import json
from pathlib import Path
import re


LAB = ipaddress.IPv4Network("198.18.0.0/15")
NONPUBLIC = (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16",
    "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24", "192.168.0.0/16", "198.18.0.0/15",
    "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4",
)
FQDN = re.compile(r"(?:[a-z][a-z0-9-]{0,62}\.)+[a-z][a-z0-9-]{0,62}\Z")


def render(config):
    """The dedicated proxy UID resolves/connects; the runner UID gets loopback proxy access only."""
    mode = config["mode"]
    runner = config["runner_uid"]
    proxy = config["proxy_uid"]
    interface = config["interface"]
    dns = ipaddress.IPv4Address(config["resolver"])
    domains = config["domains"]
    if mode not in {"dummy", "service-candidate"}:
        raise ValueError("unknown policy mode")
    if any(type(uid) is not int or not 1 <= uid <= 60000 for uid in (runner, proxy)) or runner == proxy:
        raise ValueError("runner and proxy need distinct non-root numeric UIDs")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,14}", interface) or interface == "lo":
        raise ValueError("specify one isolated guest interface")
    if dns.is_multicast or dns.is_unspecified or dns.is_loopback or dns.is_link_local or dns.is_reserved:
        raise ValueError("specify one approved IPv4 resolver outside loopback and link-local ranges")
    if not isinstance(domains, list) or not 1 <= len(domains) <= 32 or any(
        not isinstance(domain, str) or len(domain) > 253 or not FQDN.fullmatch(domain)
        or any(label.endswith("-") for label in domain.split(".")) for domain in domains
    ):
        raise ValueError("supply exact lowercase domain names without wildcards")
    if len(set(domains)) != len(domains):
        raise ValueError("duplicate domain")
    if mode == "dummy":
        addresses = [ipaddress.IPv4Address(value) for value in config["dummy_tls_addresses"]]
        if not addresses or len(addresses) > 8 or any(value not in LAB for value in addresses) or dns not in LAB:
            raise ValueError("dummy DNS and TLS peers must use the disconnected 198.18.0.0/15 lab")
        if any(not domain.endswith(".test") for domain in domains):
            raise ValueError("dummy names must end in .test")
        destinations = "ip daddr { " + ", ".join(str(address) for address in sorted(set(addresses))) + " }"
    else:
        # The squid domain check is still required for public IPv4; nft blocks internal addresses.
        if dns in LAB or config.get("dummy_tls_addresses") or any(domain.endswith(".test") for domain in domains):
            raise ValueError("service candidate cannot use dummy data")
        blocked = [str(ipaddress.IPv4Network(value, strict=True)) for value in config["additional_denied_ipv4"]]
        networks = ipaddress.collapse_addresses(ipaddress.IPv4Network(value) for value in (*NONPUBLIC, *blocked))
        destinations = "ip daddr != { " + ", ".join(map(str, networks)) + " }"

    squid = f"""# D-09 {mode}. Dedicated guest only. Full standalone Squid configuration candidate.
http_port 127.0.0.1:3128
dns_nameservers {dns}
acl local_client src 127.0.0.1/32
acl tls_tunnel method CONNECT
acl tls_port port 443
acl approved_domain dstdomain -n {' '.join(domains)}
http_access allow local_client tls_tunnel tls_port approved_domain
http_access deny all
cache deny all
logformat ans_destination %ts.%03tu %Ss/%03>Hs %rm %>rd
access_log stdio:/var/log/squid/ans-egress.log ans_destination tls_tunnel
"""
    nft = f"""# D-09 {mode}. Check with nft -c -f before use on the dedicated, disconnected guest.
table inet ans_phase1 {{
    chain input {{
        type filter hook input priority filter; policy drop;
        iifname "lo" ip saddr 127.0.0.1 tcp dport 3128 accept
        iifname "lo" ip saddr 127.0.0.1 tcp sport 3128 ct state established accept
        iifname "{interface}" meta nfproto ipv4 ct state established,related accept
    }}
    chain forward {{
        type filter hook forward priority filter; policy drop;
    }}
    chain output {{
        type filter hook output priority filter; policy drop;
        oifname "lo" meta skuid {runner} ip daddr 127.0.0.1 tcp dport 3128 accept
        oifname "lo" meta skuid {proxy} ip daddr 127.0.0.1 tcp sport 3128 ct state established accept
        oifname "{interface}" meta skuid {proxy} ip daddr {dns} udp dport 53 accept
        oifname "{interface}" meta skuid {proxy} ip daddr {dns} tcp dport 53 accept
        oifname "{interface}" meta skuid {proxy} {destinations} tcp dport 443 accept
    }}
}}
"""
    return {"squid.conf": squid, "ans-phase1.nft": nft}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    files = render(json.loads(args.config.read_text(encoding="utf-8")))
    if args.output is None:
        for name, body in files.items():
            print(f"--- {name} ---\n{body}", end="")
        return
    output = args.output.resolve()
    checkout = Path(__file__).resolve().parents[3]
    if output.is_relative_to(checkout):
        parser.error("write rendered files outside the checkout")
    output.mkdir(mode=0o700)
    for name, body in files.items():
        with (output / name).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(body)
    print(f"Rendered both policy candidates to {output}; no rules applied.")


if __name__ == "__main__":
    main()
