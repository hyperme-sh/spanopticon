"""Bind the s3r.ch public client to the catalog's existing controlplane issuer."""
from uuid import UUID

from deployment.product_overlay import choices, fields, require

PAGES = ("/contacts", "/feed", "/feed/squad", "/forum", "/identity/devices", "/media")
PATHS = ("/", *(page + suffix for page in PAGES for suffix in ("", "/")))
ORIGINS = {
    "test": ("https://test.s3r.ch",),
    "production": ("https://s3r.ch", "https://www.s3r.ch"),
}
BROKERS = {"microsoft", "google", "github"}
CLIENT = "s3rch-web"


def _client(product, environment):
    binding = product["product_oidc"]
    fields(binding, {"issuer_network", "client_id", "public_client", "pkce",
                     "callback_urls", "providers"}, "product_oidc")
    require(product.get("network") == "s3r.ch" and product["plane_overlay"] == "s3rch"
            and product.get("login") is None and binding["issuer_network"] == "hyperme.sh"
            and binding["client_id"] == CLIENT and binding["public_client"] is True
            and binding["pkce"] == "S256", "Invalid shared issuer binding")
    choices(binding["providers"], BROKERS, "shared issuer brokers")
    require(set(binding["providers"]) == BROKERS, "Missing shared issuer broker")
    origins = ORIGINS[environment]
    redirects = [origin + path for origin in origins for path in PATHS]
    choices(binding["callback_urls"], set(redirects), "static sign-in pages")
    require(len(binding["callback_urls"]) == len(redirects), "Missing static sign-in page")
    return dict(clientId=CLIENT, enabled=True, publicClient=True, protocol="openid-connect",
                standardFlowEnabled=True, implicitFlowEnabled=False, directAccessGrantsEnabled=False,
                serviceAccountsEnabled=False, fullScopeAllowed=False,
                attributes={"pkce.code.challenge.method": "S256"},
                defaultClientScopes=["basic", "email", "profile", "acr"], optionalClientScopes=[],
                redirectUris=redirects, webOrigins=list(origins))


def _with_owner_contract(realm, client, source):
    """Select only client and mapper declarations, never fixture accounts or secrets."""
    require(source.get("realm") == "controlplane" and source.get("enabled") is True,
            "Expected the enabled controlplane realm declaration")
    clients = {c["clientId"]: c for c in source["clients"]}
    require(len(clients) == len(source["clients"]), "Duplicate client in realm declaration")
    for target in (realm["clients"][0], client):
        definition = clients.get(target["clientId"], {})
        require(definition.get("publicClient") is True and definition.get("protocolMappers"),
                "Missing shared issuer public client mappers")
        target["protocolMappers"] = definition["protocolMappers"]
    for name in ("hypermesh-host-setup", "hypermesh-native"):
        native = clients.get(name, {})
        require(native.get("publicClient") is True and "secret" not in native,
                "Missing shared issuer native public client")
        realm["clients"].append(native)
    realm["identityProviderMappers"] = source["identityProviderMappers"]


def bind_shared_issuer(catalog, outputs, source):
    tenants = catalog["tenants"]
    products = [t for t in tenants if "product_oidc" in t]
    if not products:
        return
    environment = catalog.get("environment")
    require(len(products) == 1 and environment in ORIGINS, "Expected one shared product and environment")
    product = products[0]
    client = _client(product, environment)
    issuers = [t for t in tenants if t.get("network") == product["product_oidc"]["issuer_network"]]
    require(len(issuers) == 1, "Expected one shared issuer network")
    issuer = issuers[0]
    for tenant in (issuer, product):
        require(tenant.get("plane", {}).get("environment", environment) == environment,
                "Shared issuer environment mismatch")
    realm = outputs[str(UUID(issuer["id"]))].get("realm.json")
    require(realm and realm["realm"] == "controlplane" and
            realm["clients"][0]["clientId"] == "controlplane-frontend",
            "Expected the controlplane portal issuer")
    require({row["alias"] for row in realm["identityProviders"]} == BROKERS,
            "Incomplete shared issuer broker registrations")
    if source is not None:
        _with_owner_contract(realm, client, source)
    realm["clients"].append(client)
