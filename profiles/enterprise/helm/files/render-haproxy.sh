#!/bin/sh
set -eu

# Each row is a service name, public hostname, internal DNS name and HTTP port.
awk -v certs="$2" '
function dns(name,    count, labels, i) {
    count = split(name, labels, ".")
    if (length(name) > 253) return 0
    for (i = 1; i <= count; i++) {
        if (length(labels[i]) > 63 || labels[i] !~ /^[a-z0-9]([a-z0-9-]*[a-z0-9])?$/) return 0
    }
    return count > 0
}
NF != 4 || !dns($1) || $1 ~ /\./ || !dns($2) || $2 !~ /\./ || !dns($3) ||
    $4 !~ /^[0-9]+$/ || $4 < 1 || $4 > 65535 || seen_service[$1]++ || seen_host[$2]++ {
    print "Invalid or duplicate HAProxy backend at line " NR > "/dev/stderr"
    invalid = 1
    next
}
{
    service[NR] = $1
    hostname[NR] = $2
    address[NR] = $3 ":" $4
}
END {
    if (invalid || !NR) {
        if (!NR) print "HAProxy requires at least one enabled HTTP service" > "/dev/stderr"
        exit 1
    }
    print "global"
    print "    log stdout format raw local0"
    print "    ssl-default-bind-options ssl-min-ver TLSv1.2"
    print ""
    print "defaults"
    print "    mode http"
    print "    log global"
    print "    timeout connect 5s"
    print "    timeout client 120s"
    print "    timeout server 120s"
    print "    timeout tunnel 1h"
    print ""
    print "resolvers container_dns"
    print "    parse-resolv-conf"
    print "    hold valid 10s"
    print ""
    print "frontend http"
    print "    bind :8080"
    print "    http-request set-var(txn.hostname) req.hdr(host),lower,field(1,:)"
    for (i = 1; i <= NR; i++) print "    acl known_host var(txn.hostname) -m str " hostname[i]
    print "    http-request return status 404 unless known_host"
    print "    http-request redirect prefix https://%[var(txn.hostname)] code 308"
    print ""
    print "frontend https"
    print "    bind :8443 ssl crt " certs " strict-sni alpn h2,http/1.1"
    print "    http-request set-var(txn.hostname) req.hdr(host),lower,field(1,:)"
    print "    acl sni_matches ssl_fc_sni,lower,strcmp(txn.hostname) eq 0"
    print "    http-request return status 421 unless sni_matches"
    for (i = 1; i <= NR; i++) print "    acl known_host var(txn.hostname) -m str " hostname[i]
    print "    http-request return status 404 unless known_host"
    print "    http-request del-header X-Forwarded- -m beg"
    print "    http-request del-header Forwarded"
    print "    http-request del-header X-Real-IP"
    print "    http-request set-header X-Forwarded-For %[src]"
    print "    http-request set-header X-Forwarded-Proto https"
    print "    http-request set-header X-Forwarded-Host %[var(txn.hostname)]"
    print "    http-request set-header Host %[var(txn.hostname)]"
    for (i = 1; i <= NR; i++) {
        print "    use_backend " service[i] " if { var(txn.hostname) -m str " hostname[i] " }"
    }
    for (i = 1; i <= NR; i++) {
        print ""
        print "backend " service[i]
        print "    server http " address[i] " check resolvers container_dns init-addr none"
    }
}
' "$1"
