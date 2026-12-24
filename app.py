"""ArcGIS organization dashboard: members, licenses, and ownership."""

import base64
import concurrent.futures
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from datetime import date, datetime, timezone
from pathlib import Path

from flask import Flask, Response, jsonify, redirect, request, send_from_directory, session
from arcgis.gis import GIS

from history_db import list_activity, login_counts_last_week, record_activity
from mailer import mail_settings, send_admin_email

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "upgrade-users-local")

# The background portal connection stays in this process.
_gis_cache = {}
_BACKGROUND_KEY = ("background",)
_inventory_cache = {}
_owned_cache = {}
_extension_cache = {}
_people_cache = {}
_icon_cache = {}
_INVENTORY_TTL = 300
_OWNED_TTL = 45
_DIST = Path(__file__).resolve().parent / "web" / "dist"

BUILTIN_ROLES = {
    "org_admin": "Administrator",
    "org_facilitator": "Facilitator",
    "org_publisher": "Publisher",
    "org_user": "User",
    "iAAAAAAAAAAAAAAA": "Viewer",
    "iBBBBBBBBBBBBBBB": "Data Editor",
}

BUILTIN_ROLE_DESCRIPTIONS = {
    "org_admin": "Manages the organization, members, content, and settings.",
    "org_facilitator": "Creates and publishes content, and manages members in groups.",
    "org_publisher": "Creates and publishes content, and can manage groups.",
    "org_user": "Uses maps and apps shared with the organization, and can create content when the user type allows it.",
    "iAAAAAAAAAAAAAAA": "Views content shared with the member. Cannot create or own items.",
    "iBBBBBBBBBBBBBBB": "Edits features in layers that are shared with the member.",
}

# portals/self/roles omits these default roles. Viewer and Data Editor are
# included by that listing on current portals, and are added only if missing.
_ALWAYS_DEFAULT_ROLES = ("org_admin", "org_publisher", "org_user")
_OPTIONAL_DEFAULT_ROLES = ("org_facilitator", "iAAAAAAAAAAAAAAA", "iBBBBBBBBBBBBBBB")

VIEWER_TYPE_IDS = {"viewerut", "basicut"}

FALLBACK_USER_TYPES = {
    "viewerUT": "Viewer",
    "editorUT": "Contributor",
    "fieldWorkerUT": "Mobile Worker",
    "creatorUT": "Creator",
    "GISProfessionalBasicUT": "GIS Professional Basic",
    "GISProfessionalStdUT": "Professional",
    "GISProfessionalAdvUT": "Professional Plus",
    "insightsAnalystUT": "Insights Analyst",
    "storytellerUT": "Storyteller",
    "liteUT": "Lite",
    "basicUT": "Viewer",
    "standardUT": "Editor",
    "advancedUT": "Creator",
    "IndoorsUserUT": "Indoors User",
}

FALLBACK_TYPE_DESCRIPTIONS = {
    "viewerUT": "Views maps, apps, and data shared with the organization.",
    "basicUT": "Views maps, apps, and data shared with the organization.",
    "editorUT": "Views and edits data shared with the organization.",
    "standardUT": "Views and edits data shared with the organization.",
    "fieldWorkerUT": "Collects and updates data in the field.",
    "creatorUT": "Creates maps, apps, and other content, and can share them.",
    "advancedUT": "Creates maps, apps, and other content, and can share them.",
    "GISProfessionalBasicUT": "Creates content and uses ArcGIS Pro Basic.",
    "GISProfessionalStdUT": "Creates content and uses ArcGIS Pro Standard.",
    "GISProfessionalAdvUT": "Creates content and uses ArcGIS Pro Advanced.",
    "insightsAnalystUT": "Uses ArcGIS Insights for analysis.",
    "storytellerUT": "Creates story maps.",
    "liteUT": "A limited user type for viewing shared content.",
    "IndoorsUserUT": "Uses ArcGIS Indoors maps and apps.",
}

# Functional limits of the standard user types. Included apps come from the portal.
USER_TYPE_CAPABILITIES = {
    "viewerUT": {
        "privileges": [
            "View maps, apps, and data shared with the organization.",
            "Join groups.",
        ],
        "restrictions": [
            "Cannot create or own items.",
            "Cannot edit data.",
            "Cannot publish layers.",
            "Cannot share content.",
            "Cannot run analysis.",
        ],
    },
    "editorUT": {
        "privileges": [
            "View maps, apps, and data shared with the organization.",
            "Edit features in maps and apps shared with the member.",
            "Join groups.",
        ],
        "restrictions": [
            "Cannot create or own items.",
            "Cannot publish layers.",
            "Cannot share content.",
            "Cannot run analysis.",
        ],
    },
    "fieldWorkerUT": {
        "privileges": [
            "View and edit data shared with the organization.",
            "Collect and update data in field apps.",
            "Join groups.",
        ],
        "restrictions": [
            "Cannot create maps, apps, or other new items.",
            "Cannot publish layers.",
            "Cannot share content.",
            "Cannot run analysis.",
        ],
    },
    "creatorUT": {
        "privileges": [
            "Create maps, apps, and other content.",
            "Publish hosted layers.",
            "Share content with groups, the organization, or the public when the role allows it.",
            "Edit and collect data.",
            "Run analysis in included apps.",
        ],
        "restrictions": [
            "ArcGIS Pro is not included.",
        ],
    },
    "GISProfessionalBasicUT": {
        "privileges": [
            "Everything a Creator can do.",
            "Use ArcGIS Pro Basic.",
        ],
        "restrictions": [
            "ArcGIS Pro Standard and Advanced tools are not included.",
        ],
    },
    "GISProfessionalStdUT": {
        "privileges": [
            "Everything a Creator can do.",
            "Use ArcGIS Pro Standard.",
        ],
        "restrictions": [
            "ArcGIS Pro Advanced and its advanced extensions are not included.",
        ],
    },
    "GISProfessionalAdvUT": {
        "privileges": [
            "Everything a Creator can do.",
            "Use ArcGIS Pro Advanced.",
            "Use the advanced ArcGIS Pro extensions included with this user type.",
        ],
        "restrictions": [],
    },
    "insightsAnalystUT": {
        "privileges": [
            "Use ArcGIS Insights.",
            "View content shared with the organization.",
        ],
        "restrictions": [
            "Cannot administer the organization.",
            "ArcGIS Pro is not included.",
        ],
    },
    "storytellerUT": {
        "privileges": [
            "Create story maps.",
            "View content shared with the organization.",
        ],
        "restrictions": [
            "Cannot publish hosted feature layers.",
            "Cannot administer the organization.",
            "ArcGIS Pro is not included.",
        ],
    },
    "liteUT": {
        "privileges": [
            "View a limited set of content shared with the organization.",
        ],
        "restrictions": [
            "Cannot create, edit, publish, or share content.",
            "ArcGIS Pro is not included.",
        ],
    },
    "IndoorsUserUT": {
        "privileges": [
            "Use ArcGIS Indoors maps and apps.",
            "View indoor maps shared with the organization.",
        ],
        "restrictions": [
            "Cannot administer the organization.",
            "ArcGIS Pro is not included.",
        ],
    },
}

USER_TYPE_CAPABILITIES["basicUT"] = USER_TYPE_CAPABILITIES["viewerUT"]
USER_TYPE_CAPABILITIES["standardUT"] = USER_TYPE_CAPABILITIES["editorUT"]
USER_TYPE_CAPABILITIES["advancedUT"] = USER_TYPE_CAPABILITIES["creatorUT"]

# These user types cannot own items or groups. ArcGIS rejects the change until content is moved.
_CANNOT_OWN_CONTENT = {
    "viewerut",
    "basicut",
    "editorut",
    "standardut",
    "fieldworkerut",
    "liteut",
}
_CREATOR_ROLES = {"org_admin", "org_publisher", "org_user"}
_EDITOR_ROLES = {"ibbbbbbbbbbbbbbb"}
_VIEWER_ROLES = {"iaaaaaaaaaaaaaaa"}


def cannot_own_content(type_id):
    return str(type_id or "").lower() in _CANNOT_OWN_CONTENT


def _role_codes(privilege_codes):
    return [str(code) for code in (privilege_codes or [])]


def role_cannot_own_items(role_id, privilege_codes):
    """True when this role cannot keep items. Built-in Viewer and Data Editor are the fallback."""
    codes = _role_codes(privilege_codes)
    if codes:
        return "portal:user:createItem" not in codes
    return str(role_id or "").lower() in _VIEWER_ROLES | _EDITOR_ROLES


def role_cannot_own_groups(role_id, privilege_codes):
    """True when this role cannot keep groups."""
    codes = _role_codes(privilege_codes)
    if codes:
        return "portal:user:createGroup" not in codes
    return str(role_id or "").lower() in _VIEWER_ROLES | _EDITOR_ROLES


def _type_kind(type_id):
    key = str(type_id or "").lower()
    if key in {"viewerut", "basicut", "liteut"}:
        return "viewer"
    if key in {"editorut", "standardut"}:
        return "contributor"
    if key == "fieldworkerut":
        return "mobile"
    if key == "storytellerut":
        return "storyteller"
    if key == "insightsanalystut":
        return "insights"
    if key == "indoorsuserut":
        return "indoors"
    return None


def role_type_conflicts(type_id, role_id, privilege_codes):
    """Reasons the role's privileges exceed the user type. Empty when they fit."""
    kind = _type_kind(type_id)
    if kind is None:
        return []
    codes = [str(code) for code in (privilege_codes or [])]
    role_key = str(role_id or "").lower()
    if not codes:
        if role_key in _CREATOR_ROLES and kind in {"viewer", "contributor", "mobile", "lite", "storyteller", "insights", "indoors"}:
            return ["includes organization or publishing privileges"]
        if role_key in _EDITOR_ROLES and kind in {"viewer", "lite"}:
            return ["can edit data"]
        return []
    reasons = []
    if any(code.startswith("portal:admin:") for code in codes):
        reasons.append("includes organization administration")
    if any(code.startswith("portal:publisher:") for code in codes):
        reasons.append("can publish layers")
    if kind in {"viewer", "contributor", "mobile", "lite"} and any(code.startswith("portal:user:create") for code in codes):
        reasons.append("can create items or groups")
    if kind in {"viewer", "contributor", "mobile", "lite"} and any(code.startswith("portal:user:share") for code in codes):
        reasons.append("can share content")
    if kind in {"viewer", "lite"} and any(code.startswith("features:") for code in codes):
        reasons.append("can edit data")
    if kind in {"storyteller", "insights", "indoors"} and any(code.startswith("portal:user:createGroup") for code in codes):
        reasons.append("can create groups")
    return reasons


def member_change_blockers(type_id, role_id, type_name, role_name, remaining, current_type, current_role, item_count, group_count, privilege_codes, admin_count):
    """Problems that stop this type and role from being saved."""
    reasons = []
    type_changed = type_id != current_type
    role_changed = role_id != current_role
    if type_changed and remaining == 0:
        reasons.append(f"No {type_name} licenses are left.")
    type_blocks_ownership = type_changed and cannot_own_content(type_id)
    if type_blocks_ownership:
        if item_count:
            noun = "item" if item_count == 1 else "items"
            reasons.append(f"This member owns {item_count} {noun}. Move them before changing the user type to {type_name}.")
        if group_count:
            noun = "group" if group_count == 1 else "groups"
            reasons.append(f"This member owns {group_count} {noun}. Move them before changing the user type to {type_name}.")
    if role_changed and not type_blocks_ownership:
        if item_count and role_cannot_own_items(role_id, privilege_codes):
            noun = "item" if item_count == 1 else "items"
            reasons.append(f"This member owns {item_count} {noun}. Move them before changing the role to {role_name}.")
        if group_count and role_cannot_own_groups(role_id, privilege_codes):
            noun = "group" if group_count == 1 else "groups"
            reasons.append(f"This member owns {group_count} {noun}. Move them before changing the role to {role_name}.")
    if str(current_role) == "org_admin" and str(role_id) != "org_admin" and (admin_count or 0) <= 1:
        reasons.append("This is the only administrator. Assign another administrator before changing this role.")
    if type_changed or role_changed:
        conflicts = role_type_conflicts(type_id, role_id, privilege_codes)
        if conflicts:
            if len(conflicts) == 1:
                detail = conflicts[0]
            elif len(conflicts) == 2:
                detail = f"{conflicts[0]} and {conflicts[1]}"
            else:
                detail = ", ".join(conflicts[:-1]) + f", and {conflicts[-1]}"
            reasons.append(f"The {role_name} role {detail}, which a {type_name} cannot do.")
    return reasons

PRIVILEGE_LABELS = {
    "portal:admin:viewUsers": "View all member accounts",
    "portal:admin:updateUsers": "Update member accounts",
    "portal:admin:deleteUsers": "Delete member accounts",
    "portal:admin:inviteUsers": "Invite members",
    "portal:admin:disableUsers": "Enable and disable members",
    "portal:admin:changeUserRoles": "Change a member's role",
    "portal:admin:manageLicenses": "Assign licenses to members",
    "portal:admin:viewGroups": "View all groups",
    "portal:admin:updateGroups": "Update any group",
    "portal:admin:deleteGroups": "Delete groups",
    "portal:admin:reassignGroups": "Change group ownership",
    "portal:admin:assignToGroups": "Add and remove group members",
    "portal:admin:createUpdateCapableGroup": "Create groups that members can update",
    "portal:admin:viewItems": "View all content",
    "portal:admin:updateItems": "Update any item",
    "portal:admin:deleteItems": "Delete any item",
    "portal:admin:reassignItems": "Change item ownership",
    "portal:admin:shareToGroup": "Share other members' content with groups",
    "portal:admin:shareToOrg": "Share other members' content with the organization",
    "portal:admin:shareToPublic": "Share other members' content publicly",
    "portal:user:createItem": "Create and own content",
    "portal:user:shareToGroup": "Share their own content with groups",
    "portal:user:shareToOrg": "Share their own content with the organization",
    "portal:user:shareToPublic": "Share their own content publicly",
    "portal:user:joinGroup": "Join groups",
    "portal:user:createGroup": "Create groups",
    "portal:user:joinNonOrgGroup": "Join groups outside the organization",
    "portal:user:viewOrgUsers": "See other members of the organization",
    "portal:publisher:publishFeatures": "Publish feature layers",
    "portal:publisher:publishTiles": "Publish tile layers",
    "portal:publisher:publishScenes": "Publish scene layers",
    "portal:publisher:publishTiledImagery": "Publish tiled imagery layers",
    "portal:publisher:publishDynamicImagery": "Publish dynamic imagery layers",
    "portal:publisher:publishServerServices": "Publish server services",
    "portal:publisher:publishKnowledgeGraph": "Publish knowledge graphs",
    "portal:publisher:bulkPublishFromDataStores": "Bulk-publish from data stores",
    "portal:publisher:createDataPipelines": "Create data pipelines",
    "features:user:edit": "Edit features",
    "features:user:fullEdit": "Add, update, and delete features",
    "opendata:user:openDataAdmin": "Administer open data",
    "opendata:user:designateGroup": "Designate open data groups",
    "premium:user:geocode": "Geocode addresses",
    "premium:user:networkanalysis": "Run network analysis",
    "premium:user:spatialanalysis": "Run spatial analysis",
    "premium:user:geoenrichment": "Use geoenrichment",
    "premium:user:demographics": "Use demographic data",
}


def load_env_file():
    env_path = Path(__file__).with_name(".env")
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def connect(url, username, password):
    portal = (url or "").strip() or "https://www.arcgis.com"
    return GIS(portal, username.strip(), password)


def dummy_username():
    load_env_file()
    return os.environ.get("ARCGIS_DUMMY_USERNAME", "").strip()


def keycloak_settings():
    load_env_file()
    base = (os.environ.get("KEYCLOAK_URL") or "").rstrip("/")
    realm = (os.environ.get("KEYCLOAK_REALM") or "").strip()
    client_id = (os.environ.get("KEYCLOAK_CLIENT_ID") or "").strip()
    client_secret = os.environ.get("KEYCLOAK_CLIENT_SECRET") or ""
    required_role = (os.environ.get("KEYCLOAK_REQUIRED_ROLE") or "").strip()
    admin_role = (os.environ.get("KEYCLOAK_ADMIN_ROLE") or required_role).strip()
    requester_role = (os.environ.get("KEYCLOAK_REQUESTER_ROLE") or "").strip()
    redirect_uri = resolve_keycloak_redirect_uri()
    enabled = bool(base and realm and client_id and client_secret)
    realm_root = f"{base}/realms/{urllib.parse.quote(realm)}" if base and realm else ""
    return {
        "enabled": enabled,
        "base": base,
        "realm": realm,
        "client_id": client_id,
        "client_secret": client_secret,
        "required_role": required_role,
        "admin_role": admin_role,
        "requester_role": requester_role,
        "redirect_uri": redirect_uri,
        "authorize_url": f"{realm_root}/protocol/openid-connect/auth" if realm_root else "",
        "token_url": f"{realm_root}/protocol/openid-connect/token" if realm_root else "",
        "userinfo_url": f"{realm_root}/protocol/openid-connect/userinfo" if realm_root else "",
        "logout_url": f"{realm_root}/protocol/openid-connect/logout" if realm_root else "",
    }


def _configured_redirect_uris():
    raw = ",".join(
        value
        for value in (
            os.environ.get("KEYCLOAK_REDIRECT_URIS") or "",
            os.environ.get("KEYCLOAK_REDIRECT_URI") or "",
        )
        if value.strip()
    )
    uris = []
    for part in raw.split(","):
        value = part.strip()
        if value and value not in uris:
            uris.append(value)
    return uris


def _request_origin():
    forwarded_host = (request.headers.get("X-Forwarded-Host") or "").split(",")[0].strip()
    forwarded_proto = (request.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip()
    if forwarded_host:
        scheme = forwarded_proto or request.scheme or "https"
        return f"{scheme}://{forwarded_host}".rstrip("/")
    return request.url_root.rstrip("/")


def _same_redirect_host(left, right):
    parsed_left = urllib.parse.urlparse(left)
    parsed_right = urllib.parse.urlparse(right)
    if parsed_left.scheme.lower() != parsed_right.scheme.lower():
        return False
    left_host = (parsed_left.hostname or "").lower()
    right_host = (parsed_right.hostname or "").lower()
    if left_host in {"localhost", "127.0.0.1"} and right_host in {"localhost", "127.0.0.1"}:
        return (parsed_left.port or 80) == (parsed_right.port or 80)
    return parsed_left.netloc.lower() == parsed_right.netloc.lower()


def resolve_keycloak_redirect_uri():
    """Pick the callback URL for this request. Local and deployed hosts can both be listed."""
    current = _request_origin() + "/api/auth/keycloak/callback"
    allowed = _configured_redirect_uris()
    if not allowed:
        return current
    for uri in allowed:
        if uri.rstrip("/") == current.rstrip("/") or _same_redirect_host(uri, current):
            return uri
    if len(allowed) == 1:
        return allowed[0]
    return current


def resolve_app_role(token_roles):
    """Map Keycloak roles to workspace admin or requester. Admin wins when both match."""
    settings = keycloak_settings()
    roles = {str(role) for role in (token_roles or set())}
    admin_role = settings["admin_role"]
    requester_role = settings["requester_role"]
    if admin_role and admin_role in roles:
        return "admin"
    if requester_role and requester_role in roles:
        return "requester"
    return None


def _http_json(method, url, data=None, headers=None):
    body = None
    req_headers = {"Accept": "application/json", **(headers or {})}
    if data is not None:
        if isinstance(data, dict):
            body = urllib.parse.urlencode(data).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
        else:
            body = data
    request_obj = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(request_obj, timeout=30) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(detail or str(exc)) from exc


def _token_roles(payload):
    roles = set()
    realm = payload.get("realm_access") if isinstance(payload, dict) else None
    if isinstance(realm, dict):
        for role in realm.get("roles") or []:
            if role:
                roles.add(str(role))
    resource = payload.get("resource_access") if isinstance(payload, dict) else None
    if isinstance(resource, dict):
        for entry in resource.values():
            if not isinstance(entry, dict):
                continue
            for role in entry.get("roles") or []:
                if role:
                    roles.add(str(role))
    return roles


def _decode_jwt_claims(token):
    if not token or token.count(".") < 2:
        return {}
    try:
        payload = token.split(".")[1]
        padding = "=" * (-len(payload) % 4)
        raw = base64.urlsafe_b64decode(payload + padding)
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def keycloak_usernames(claims, userinfo=None):
    info = userinfo if isinstance(userinfo, dict) else {}
    values = []
    for source in (claims, info):
        for key in ("preferred_username", "username", "upn", "email"):
            value = source.get(key)
            if value:
                values.append(str(value).strip())
    usernames = []
    seen = set()
    for value in values:
        if not value:
            continue
        candidates = [value]
        if "@" in value:
            candidates.append(value.split("@", 1)[0])
        for item in candidates:
            key = item.lower()
            if key in seen:
                continue
            seen.add(key)
            usernames.append(item)
    return usernames


def person_is_viewer(person):
    type_id = str((person or {}).get("user_type_id") or "").strip().lower()
    if type_id in VIEWER_TYPE_IDS:
        return True
    return str((person or {}).get("user_type") or "").strip().lower() == "viewer"


def remember_org_member(portal_url, person, app_role="admin", email=""):
    """Record a Keycloak-authenticated org member. Portal actions still use the background account."""
    username = person["username"]
    session["signed_in"] = True
    session["portal_url"] = (portal_url or "").strip() or "https://www.arcgis.com"
    session["username"] = username
    session["app_role"] = app_role if app_role in {"admin", "requester"} else "admin"
    session["is_viewer"] = person_is_viewer(person) if session["app_role"] == "admin" else False
    session["auth_method"] = "keycloak"
    session["email"] = (email or "").strip()
    session["organization"] = org_title(background_gis(portal_url))
    session["summary"] = {
        "username": username,
        "full_name": person.get("full_name") or "",
        "user_type": person.get("user_type") or "",
        "role": person.get("role") or "",
    }


def background_credentials():
    """The env account that performs portal actions. The portal address comes from sign-in."""
    load_env_file()
    username = os.environ.get("ARCGIS_USERNAME", "").strip()
    password = os.environ.get("ARCGIS_PASSWORD", "")
    if not username or not password:
        return None
    return username, password


def background_gis(portal_url=None):
    found = background_credentials()
    if not found:
        raise RuntimeError("The background account is not configured.")
    portal = (portal_url or session.get("portal_url") or "").strip()
    if not portal:
        raise RuntimeError("Choose a portal when signing in.")
    username, password = found
    key = (_BACKGROUND_KEY, portal, username.lower())
    cached = _gis_cache.get(key)
    if cached is not None:
        return cached
    gis = connect(portal, username, password)
    _gis_cache[key] = gis
    return gis


def _org_id(gis):
    try:
        return str(gis.properties["id"] or "")
    except Exception:
        return ""


def current_gis():
    """Portal connection for a request. Requires an application sign-in, then uses the background account."""
    if not session.get("signed_in"):
        return None
    return background_gis()


def signed_in_is_viewer(gis):
    """True when the signed-in account's user type is Viewer."""
    me = getattr(getattr(gis, "users", None), "me", None)
    if me is None:
        return False
    type_id = (getattr(me, "userLicenseTypeId", None) or "")
    if not type_id and hasattr(me, "get"):
        type_id = me.get("userLicenseTypeId") or ""
    type_id = str(type_id).strip()
    if type_id.lower() in VIEWER_TYPE_IDS:
        return True
    try:
        for item in _license_records(gis):
            if item.get("id") != type_id:
                continue
            name = (item.get("name") or item.get("title") or "").strip().lower()
            return name == "viewer"
    except Exception:
        return False
    return False


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _count_map(gis, kind):
    try:
        rows = gis.users.counts(kind, as_df=False)
    except Exception:
        return {}
    mapping = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        key = row.get("key") or row.get("id")
        if key:
            mapping[key] = _as_int(row.get("count")) or 0
    return mapping


def _license_records(gis):
    raw = gis.users.license_types
    if isinstance(raw, dict):
        raw = raw.get("userLicenseTypes") or raw.get("licenseTypes") or []
    return [item for item in (raw or []) if isinstance(item, dict) and item.get("id")]


def _unique(values):
    seen = set()
    unique = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            unique.append(value)
    return unique


def _product_names(nodes):
    names = []
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        children = node.get("apps") if isinstance(node.get("apps"), list) else []
        title = (node.get("title") or node.get("name") or "").strip()
        if children:
            names.extend(_product_names(children))
        elif title:
            names.append(title)
    return _unique(names)


def privilege_label(code):
    if code in PRIVILEGE_LABELS:
        return PRIVILEGE_LABELS[code]
    action = str(code).split(":")[-1]
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", action).replace("_", " ")
    return words[:1].upper() + words[1:] if words else str(code)


def _privilege_codes(role):
    try:
        raw = role.privileges
    except Exception:
        return None
    return _normalize_privileges(raw)


def _normalize_privileges(raw):
    if isinstance(raw, dict):
        raw = raw.get("privileges") or []
    if isinstance(raw, str):
        raw = [raw]
    if raw is None:
        return []
    return _unique(code for code in raw if isinstance(code, str))


def _portal_role_records(gis):
    """Every role from portals/self/roles, following every page."""
    start = 1
    seen_starts = set()
    rows = []
    seen_ids = set()
    while isinstance(start, int) and start > 0 and start not in seen_starts:
        seen_starts.add(start)
        page = gis._con.post(
            "portals/self/roles",
            {"f": "json", "start": start, "num": 100},
        )
        if not isinstance(page, dict) or page.get("error"):
            detail = page.get("error") if isinstance(page, dict) else page
            message = detail.get("message") if isinstance(detail, dict) else detail
            raise RuntimeError(message or "Could not list organization roles.")
        for role in page.get("roles") or []:
            if not isinstance(role, dict):
                continue
            role_id = str(role.get("id") or "").strip()
            if not role_id or role_id in seen_ids:
                continue
            seen_ids.add(role_id)
            rows.append(role)
        try:
            start = int(page.get("nextStart", -1))
        except (TypeError, ValueError):
            break
    return rows


def _role_privileges_from_portal(gis, role_id):
    try:
        response = gis._con.post(
            f"portals/self/roles/{role_id}/privileges",
            {"f": "json"},
        )
    except Exception:
        return None
    if not isinstance(response, dict) or response.get("error"):
        return None
    if "privileges" not in response:
        return None
    return _normalize_privileges(response.get("privileges"))


def _portal_roles(gis, assigned_roles=None):
    """Portal roles plus the default roles the roles listing leaves out."""
    assigned_roles = assigned_roles or {}
    records = []
    seen = set()
    try:
        listed = _portal_role_records(gis)
    except Exception:
        app.logger.warning("Could not list portal roles", exc_info=True)
        listed = []
    for role in listed:
        role_id = str(role.get("id") or "").strip()
        if not role_id or role_id in seen:
            continue
        seen.add(role_id)
        records.append(
            {
                "id": role_id,
                "name": (role.get("name") or BUILTIN_ROLES.get(role_id) or role_id).strip(),
                "description": (role.get("description") or "").strip(),
            }
        )
    for role_id in _ALWAYS_DEFAULT_ROLES:
        if role_id in seen:
            continue
        seen.add(role_id)
        records.append(
            {
                "id": role_id,
                "name": BUILTIN_ROLES[role_id],
                "description": BUILTIN_ROLE_DESCRIPTIONS.get(role_id, ""),
            }
        )
    for role_id in _OPTIONAL_DEFAULT_ROLES:
        if role_id in seen:
            continue
        privileges = _role_privileges_from_portal(gis, role_id)
        if privileges is None and not assigned_roles.get(role_id):
            continue
        seen.add(role_id)
        records.append(
            {
                "id": role_id,
                "name": BUILTIN_ROLES.get(role_id, role_id),
                "description": BUILTIN_ROLE_DESCRIPTIONS.get(role_id, ""),
            }
        )
    for role_id in assigned_roles:
        if not role_id or role_id in seen:
            continue
        seen.add(role_id)
        records.append(
            {
                "id": role_id,
                "name": BUILTIN_ROLES.get(role_id, role_id),
                "description": BUILTIN_ROLE_DESCRIPTIONS.get(role_id, ""),
            }
        )
    return records


def _type_limits(type_id, included_apps):
    caps = USER_TYPE_CAPABILITIES.get(type_id, {"privileges": [], "restrictions": []})
    privileges = list(caps["privileges"])
    app_names = " ".join(included_apps).lower()
    restrictions = []
    for line in caps["restrictions"]:
        if "arcgis pro" in line.lower() and "arcgis pro" in app_names:
            continue
        restrictions.append(line)
    return privileges, restrictions


def license_inventory(gis, detailed=True):
    """User types with seats left, and roles with how many members have each role."""
    key = (session.get("portal_url"), session.get("username"), bool(detailed))
    now = time.monotonic()
    hit = _inventory_cache.get(key)
    if hit and now - hit[0] < _INVENTORY_TTL:
        return hit[1]
    assigned_types = _count_map(gis, "user_type")
    user_types = []
    seen_types = set()
    try:
        records = _license_records(gis)
    except Exception:
        records = []
    parsed = []
    for item in records:
        type_id = item["id"]
        seen_types.add(type_id)
        included_apps = _product_names(item.get("apps"))
        extensions = _product_names(item.get("extensions"))
        parsed.append((item, type_id, included_apps, extensions))
    every_app = _unique(name for _, _, apps, _ in parsed for name in apps)
    every_extension = _unique(name for _, _, _, extensions in parsed for name in extensions)
    for item, type_id, included_apps, extensions in parsed:
        name = item.get("name") or item.get("title") or FALLBACK_USER_TYPES.get(type_id, type_id)
        description = (item.get("description") or "").strip() or FALLBACK_TYPE_DESCRIPTIONS.get(type_id, "")
        max_users = _as_int(item.get("maxUsers"))
        used = assigned_types.get(type_id, 0)
        remaining = None if max_users is None or max_users < 0 else max(max_users - used, 0)
        privileges, restrictions = _type_limits(type_id, included_apps)
        if not privileges and description:
            privileges = [description]
        restrictions.extend(f"Does not include {app_name}." for app_name in every_app if app_name not in included_apps)
        restrictions.extend(
            f"Does not include the {extension_name} extension."
            for extension_name in every_extension
            if extension_name not in extensions
        )
        if any(line.startswith("Does not include") and "arcgis pro" in line.lower() for line in restrictions):
            restrictions = [line for line in restrictions if line != "ArcGIS Pro is not included."]
        if not restrictions:
            restrictions = ["No user-type restrictions beyond the role assigned to the member."]
        user_types.append(
            {
                "id": type_id,
                "name": name,
                "description": description,
                "remaining": remaining,
                "assigned": used,
                "privileges": privileges,
                "included_apps": included_apps,
                "extensions": extensions,
                "restrictions": restrictions,
                "cannot_own": cannot_own_content(type_id),
            }
        )
    for type_id, used in assigned_types.items():
        if type_id in seen_types:
            continue
        privileges, restrictions = _type_limits(type_id, [])
        user_types.append(
            {
                "id": type_id,
                "name": FALLBACK_USER_TYPES.get(type_id, type_id),
                "description": FALLBACK_TYPE_DESCRIPTIONS.get(type_id, ""),
                "remaining": None,
                "assigned": used,
                "privileges": privileges,
                "included_apps": [],
                "extensions": [],
                "restrictions": restrictions or ["No user-type restrictions beyond the role assigned to the member."],
                "cannot_own": cannot_own_content(type_id),
            }
        )
    user_types.sort(key=lambda item: item["name"].lower())

    assigned_roles = _count_map(gis, "role")
    roles = []
    seen_roles = set()
    role_records = _portal_roles(gis, assigned_roles)
    privilege_lists = {}
    if detailed:
        for role in role_records:
            privilege_lists[role["id"]] = _role_privileges_from_portal(gis, role["id"])
    admin_codes = privilege_lists.get("org_admin") if detailed else []
    if detailed and not admin_codes:
        admin_codes = _unique(
            code for codes in privilege_lists.values() if codes for code in codes
        )

    def role_row(role_id, role_name, description, assigned):
        if not detailed:
            return {
                "id": role_id,
                "name": role_name,
                "description": description,
                "assigned": assigned,
                "privileges": [],
                "restrictions": [],
                "privilege_codes": [],
            }
        codes = privilege_lists.get(role_id)
        if codes is None and role_id not in privilege_lists:
            privileges = []
            restrictions = ["This role's privileges were not returned by the portal."]
        elif codes is None:
            privileges = []
            restrictions = ["This role's privileges could not be read."]
        else:
            privileges = [privilege_label(code) for code in codes]
            withheld = [privilege_label(code) for code in admin_codes if code not in codes]
            if role_id == "org_admin" or (admin_codes and not withheld):
                restrictions = ["No organization privileges are withheld from this role."]
            elif not admin_codes:
                restrictions = ["The Administrator privilege list could not be compared."] if codes else ["This role has no privileges."]
            else:
                restrictions = [f"Cannot {label[:1].lower() + label[1:]}." for label in withheld]
        return {
            "id": role_id,
            "name": role_name,
            "description": description,
            "assigned": assigned,
            "privileges": privileges,
            "restrictions": restrictions,
            "privilege_codes": list(codes or []),
        }

    for role in role_records:
        role_id = role["id"]
        if role_id in seen_roles:
            continue
        seen_roles.add(role_id)
        roles.append(
            role_row(
                role_id,
                role["name"],
                role["description"] or BUILTIN_ROLE_DESCRIPTIONS.get(role_id, ""),
                assigned_roles.get(role_id, 0),
            )
        )
    roles.sort(key=lambda item: item["name"].lower())
    result = (user_types, roles)
    _inventory_cache[key] = (time.monotonic(), result)
    return result


def member_snapshot(user, user_types, roles):
    type_id = getattr(user, "userLicenseTypeId", None) or ""
    role_id = getattr(user, "roleId", None) or getattr(user, "role", None) or ""
    type_names = {item["id"]: item["name"] for item in user_types}
    role_names = {item["id"]: item["name"] for item in roles}
    role_names.update(BUILTIN_ROLES)
    return {
        "username": user.username,
        "full_name": getattr(user, "fullName", None) or user.username,
        "user_type_id": type_id,
        "role_id": role_id,
        "user_type": type_names.get(type_id) or FALLBACK_USER_TYPES.get(type_id, type_id or "—"),
        "role": role_names.get(role_id, role_id or "—"),
    }


def org_title(gis):
    props = getattr(gis, "properties", None)
    if props is None:
        return "ArcGIS organization"
    name = getattr(props, "name", None)
    if name:
        return name
    if isinstance(props, dict):
        return props.get("name") or "ArcGIS organization"
    return "ArcGIS organization"


def _result_error(result, fallback):
    if result is True:
        return None
    if isinstance(result, dict):
        messages = []
        for item in result.get("results") or []:
            if not isinstance(item, dict):
                continue
            if item.get("status") is False or item.get("success") is False:
                error = item.get("error") or {}
                if isinstance(error, dict):
                    messages.append(error.get("message") or error.get("details") or "")
                elif error:
                    messages.append(str(error))
        messages = [message for message in messages if message]
        if messages:
            return " ".join(messages)
        error = result.get("error")
        if isinstance(error, dict) and error.get("message"):
            return error["message"]
        if result.get("message"):
            return result["message"]
    return fallback


def _update_type(user, user_type):
    try:
        result = user.update_license_type(user_type)
    except Exception as exc:
        return str(exc)
    return _result_error(result, "The portal rejected the user type change.")


def _update_role(user, role):
    try:
        result = user.update_role(role)
    except Exception as exc:
        return str(exc)
    return _result_error(result, "The portal rejected the role change. It may not be compatible with this user type.")


def apply_member_change(user, new_type, new_role):
    """Change whichever of user type and role differs. Try the other order if both are required."""
    current_type = getattr(user, "userLicenseTypeId", None) or ""
    current_role = getattr(user, "roleId", None) or getattr(user, "role", None) or ""
    type_changed = bool(new_type) and new_type != current_type
    role_changed = bool(new_role) and new_role != current_role
    if not type_changed and not role_changed:
        return "Choose a different user type or role."

    if type_changed and role_changed:
        type_error = _update_type(user, new_type)
        if type_error is None:
            role_error = _update_role(user, new_role)
            if role_error:
                return f"User type was updated. Role was not changed: {role_error}"
            return None
        role_error = _update_role(user, new_role)
        if role_error:
            return type_error
        type_error = _update_type(user, new_type)
        if type_error:
            return f"Role was updated. User type was not changed: {type_error}"
        return None

    if type_changed:
        return _update_type(user, new_type)
    return _update_role(user, new_role)


def _ensure_option(options, selected_id, name):
    if selected_id and not any(item["id"] == selected_id for item in options):
        options.append(
            {
                "id": selected_id,
                "name": name or selected_id,
                "description": "",
                "remaining": None,
                "assigned": None,
                "cannot_own": cannot_own_content(selected_id),
                "privilege_codes": [],
                "privileges": [],
                "restrictions": [],
            }
        )


def member_brief(user):
    type_id = getattr(user, "userLicenseTypeId", None) or ""
    role_id = getattr(user, "roleId", None) or getattr(user, "role", None) or ""
    try:
        user_id = user.get("id") or user.username
    except Exception:
        user_id = user.username
    return {
        "id": user_id,
        "username": user.username,
        "full_name": getattr(user, "fullName", None) or "",
        "user_type_id": type_id,
        "user_type": FALLBACK_USER_TYPES.get(type_id, type_id or "—"),
        "role_id": role_id,
        "role": BUILTIN_ROLES.get(role_id, role_id or "—"),
    }


def member_in_org(gis, user):
    try:
        org_id = gis.properties["id"]
    except Exception:
        return True
    user_org = getattr(user, "orgId", None)
    if not user_org:
        return True
    return str(user_org) == str(org_id)


# -1 keeps paging until the portal reports no further users.
_SEARCH_LIMIT = -1


def _user_pages(gis, query, user_type=None, role=None):
    org_id = ""
    try:
        org_id = str(gis.properties["id"] or "")
    except Exception:
        org_id = ""
    if org_id:
        query = f"{query} accountid:{org_id}".strip() if query else f"accountid:{org_id}"
    start = 1
    seen = set()
    rows = []
    truncated = False
    while start > 0 and start not in seen:
        if _SEARCH_LIMIT >= 0 and len(rows) >= _SEARCH_LIMIT:
            truncated = True
            break
        page_size = 100 if _SEARCH_LIMIT < 0 else min(100, _SEARCH_LIMIT - len(rows))
        seen.add(start)
        params = {
            "f": "json",
            "q": query,
            "start": start,
            "num": page_size,
            "sortField": "username",
            "sortOrder": "asc",
            "excludeSystemUsers": "true",
        }
        if user_type:
            params["userLicenseType"] = user_type
        if role:
            params["role"] = role
        page = gis._con.post("community/users", params)
        if not isinstance(page, dict) or page.get("error"):
            break
        rows.extend(item for item in (page.get("results") or []) if isinstance(item, dict))
        try:
            start = int(page.get("nextStart", -1))
        except (TypeError, ValueError):
            break
    if start > 0:
        truncated = True
    return rows, truncated


def _org_user_pages(gis):
    """Every organization member from portals/self/users, including license type and role."""
    start = 1
    seen = set()
    rows = []
    while start > 0 and start not in seen:
        seen.add(start)
        page = gis._con.post(
            "portals/self/users",
            {
                "f": "json",
                "start": start,
                "num": 100,
                "sortField": "username",
                "sortOrder": "asc",
                "excludeSystemUsers": "true",
            },
        )
        if not isinstance(page, dict) or page.get("error"):
            detail = (page or {}).get("error") if isinstance(page, dict) else None
            message = detail.get("message") if isinstance(detail, dict) else detail
            raise RuntimeError(message or "Could not list organization members.")
        rows.extend(item for item in (page.get("users") or page.get("results") or []) if isinstance(item, dict))
        try:
            start = int(page.get("nextStart", -1))
        except (TypeError, ValueError):
            break
    return rows


def _hydrate_member_row(gis, row):
    """Fill missing license type, role, and last sign-in from the full user record."""
    if row.get("userLicenseTypeId") and (row.get("roleId") or row.get("role")) and "lastLogin" in row:
        return row
    username = str(row.get("username") or "").strip()
    if not username:
        return row
    try:
        user = gis.users.get(username)
    except Exception:
        return row
    if user is None:
        return row
    enriched = dict(row)
    for field in ("id", "fullName", "userLicenseTypeId", "roleId", "role", "lastLogin"):
        value = getattr(user, field, None)
        if value is None and hasattr(user, "get"):
            try:
                value = user.get(field)
            except Exception:
                value = None
        if field == "lastLogin":
            if value is not None and "lastLogin" not in enriched:
                enriched[field] = value
            continue
        if value and not enriched.get(field):
            enriched[field] = value
    return enriched


def _person_from_dict(record, type_names, role_names):
    username = str(record.get("username") or "").strip()
    if not username:
        return None
    type_id = record.get("userLicenseTypeId") or record.get("userType") or ""
    role_id = record.get("roleId") or ""
    if not role_id:
        role_value = record.get("role") or ""
        # Built-in role names sometimes arrive without a roleId.
        if role_value in BUILTIN_ROLES:
            role_id = role_value
        elif role_value in BUILTIN_ROLES.values():
            role_id = next(key for key, name in BUILTIN_ROLES.items() if name == role_value)
        else:
            role_id = role_value
    return {
        "id": record.get("id") or username,
        "username": username,
        "full_name": record.get("fullName") or record.get("fullname") or "",
        "user_type_id": type_id,
        "user_type": type_names.get(type_id) or FALLBACK_USER_TYPES.get(type_id, type_id or "—"),
        "role_id": role_id,
        "role": role_names.get(role_id) or BUILTIN_ROLES.get(role_id, role_id or "—"),
        "last_login": _login_millis(record.get("lastLogin")),
    }


def _login_millis(value):
    """Portal lastLogin is milliseconds. -1 and 0 mean the member has never signed in."""
    millis = _item_millis(value)
    if millis is None or millis <= 0:
        return None
    return millis


def _login_iso(millis):
    if not millis:
        return ""
    return datetime.fromtimestamp(millis / 1000, tz=timezone.utc).isoformat()


def _person_matches(person, text):
    needle = (text or "").strip().lower()
    if not needle:
        return False
    fields = [
        person.get("username") or "",
        person.get("full_name") or "",
        person.get("id") or "",
        person.get("user_type") or "",
        person.get("user_type_id") or "",
        person.get("role") or "",
        person.get("role_id") or "",
    ]
    for field in fields:
        value = field.lower()
        if needle == value or value.startswith(needle):
            return True
        if len(needle) >= 2 and needle in value:
            return True
    return False


def search_members(gis, text):
    """Members from the cached org list. Empty text returns every member."""
    text = (text or "").strip()
    people = list(org_people(gis))
    if text:
        people = [person for person in people if _person_matches(person, text)]
    people.sort(key=lambda person: ((person.get("full_name") or person["username"]).lower(), person["username"].lower()))
    truncated = False
    if _SEARCH_LIMIT >= 0 and len(people) > _SEARCH_LIMIT:
        truncated = True
        people = people[:_SEARCH_LIMIT]
    return people, truncated


def _search_token(text):
    return re.sub(r"\s+", " ", re.sub(r"[^\w.@+\- ]", " ", text, flags=re.UNICODE)).strip()


def _or_query(text, fields):
    token = _search_token(text)
    if not token:
        return ""
    quoted = '"' + token.replace('"', "") + '"'
    parts = [f"{field}:{quoted}" for field in fields]
    if " " not in token:
        parts.append(f"{fields[0]}:{token}*")
    return "(" + " OR ".join(parts) + ")"


def search_items(gis, text):
    query = _or_query(text, ("title", "owner", "type", "tags"))
    if not query:
        return []
    try:
        found = gis.content.search(query=query, max_items=-1, sort_field="title", sort_order="asc") or []
    except Exception:
        app.logger.warning("Item search failed for %s", text, exc_info=True)
        return []
    rows = []
    seen = set()
    for item in found:
        item_id = getattr(item, "id", None)
        if not item_id or item_id in seen:
            continue
        seen.add(item_id)
        rows.append(
            {
                "id": item_id,
                "title": getattr(item, "title", None) or item_id,
                "type": getattr(item, "type", None) or "",
                "owner": getattr(item, "owner", None) or "",
                "created": _item_millis(getattr(item, "created", None)),
                "modified": _item_millis(getattr(item, "modified", None)),
                "access": getattr(item, "access", None) or "",
                "groups": [],
            }
        )
    _attach_shared_groups(gis, rows)
    rows.sort(key=lambda row: (row["title"] or "").lower())
    return rows


def search_groups(gis, text):
    query = _or_query(text, ("title", "owner"))
    if not query:
        return []
    try:
        found = gis.groups.search(query=query, max_groups=10**9, sort_field="title", sort_order="asc") or []
    except Exception:
        app.logger.warning("Group search failed for %s", text, exc_info=True)
        return []
    rows = []
    seen = set()
    for group in found:
        group_id = getattr(group, "id", None) or getattr(group, "groupid", None)
        if not group_id or group_id in seen:
            continue
        seen.add(group_id)
        rows.append(
            {
                "id": group_id,
                "title": getattr(group, "title", None) or group_id,
                "owner": getattr(group, "owner", None) or "",
            }
        )
    rows.sort(key=lambda row: (row["title"] or "").lower())
    return rows


def find_member(gis, username):
    username = (username or "").strip()
    if not username:
        return None
    needle = username.lower()
    for person in org_people(gis):
        if person["username"].lower() == needle or str(person.get("id") or "").lower() == needle:
            return person
    try:
        user = gis.users.get(username)
    except Exception:
        return None
    if user is None or not getattr(user, "username", None):
        return None
    if not member_in_org(gis, user):
        return None
    person = member_brief(user)
    try:
        user_types, roles = license_inventory(gis, detailed=False)
    except Exception:
        user_types, roles = [], []
    type_names = {**FALLBACK_USER_TYPES, **{item["id"]: item["name"] for item in user_types}}
    role_names = {**BUILTIN_ROLES, **{item["id"]: item["name"] for item in roles}}
    person["user_type"] = type_names.get(person["user_type_id"], person["user_type"])
    person["role"] = role_names.get(person["role_id"], person["role"])
    remember_org_person(person)
    return person


def _owner_query(username):
    if '"' in username:
        return f"owner:{username}"
    return f'owner:"{username}"'


def _cache_key(kind, username):
    return (session.get("portal_url"), session.get("username"), kind, username.lower())


def _cached_owned(kind, username, loader):
    key = _cache_key(kind, username)
    now = time.monotonic()
    hit = _owned_cache.get(key)
    if hit and now - hit[0] < _OWNED_TTL:
        return hit[1]
    value = loader()
    _owned_cache[key] = (now, value)
    return value


def _forget_owned(username):
    username = (username or "").lower()
    for key in list(_owned_cache):
        if key[0] == session.get("portal_url") and key[3] == username:
            _owned_cache.pop(key, None)


def _load_org_people(gis):
    """Fetch every organization member once, with user type and role, and keep them for this portal."""
    portal = session.get("portal_url") or ""
    try:
        user_types, roles = license_inventory(gis, detailed=False)
    except Exception:
        user_types, roles = [], []
    type_names = {**FALLBACK_USER_TYPES, **{item["id"]: item["name"] for item in user_types}}
    role_names = {**BUILTIN_ROLES, **{item["id"]: item["name"] for item in roles}}
    try:
        rows = _org_user_pages(gis)
    except Exception:
        app.logger.warning("portals/self/users failed; falling back to community user search", exc_info=True)
        rows, _truncated = _user_pages(gis, "")
    incomplete = [
        row for row in rows
        if isinstance(row, dict) and row.get("username") and (
            not row.get("userLicenseTypeId")
            or not (row.get("roleId") or row.get("role"))
            or "lastLogin" not in row
        )
    ]
    if incomplete:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            enriched = list(pool.map(lambda row: _hydrate_member_row(gis, row), incomplete))
        by_name = {str(row.get("username") or "").lower(): row for row in enriched}
        rows = [
            by_name.get(str(row.get("username") or "").lower(), row) if isinstance(row, dict) else row
            for row in rows
        ]
    people = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        person = _person_from_dict(row, type_names, role_names)
        if not person:
            continue
        key = person["username"].lower()
        if key in seen:
            continue
        seen.add(key)
        people.append(person)
    people.sort(key=lambda item: ((item.get("full_name") or item["username"]).lower(), item["username"].lower()))
    _people_cache[portal] = people
    return people


def org_people(gis):
    """Members loaded at sign-in. Loads once if the cache is empty."""
    portal = session.get("portal_url") or ""
    hit = _people_cache.get(portal)
    if hit is not None:
        return hit
    return _load_org_people(gis)


def remember_org_person(person):
    """Update one member in the stored org list after a type or role change."""
    if not person or not person.get("username"):
        return
    portal = session.get("portal_url") or ""
    people = list(_people_cache.get(portal) or [])
    key = person["username"].lower()
    updated = False
    for index, item in enumerate(people):
        if item["username"].lower() == key:
            people[index] = {**item, **person}
            updated = True
            break
    if not updated:
        people.append(person)
    people.sort(key=lambda item: ((item.get("full_name") or item["username"]).lower(), item["username"].lower()))
    _people_cache[portal] = people


def _forget_people():
    portal = session.get("portal_url") or ""
    _people_cache.pop(portal, None)


def _forget_inventory():
    portal = session.get("portal_url")
    account = session.get("username")
    for key in list(_inventory_cache):
        if key[0] == portal and key[1] == account:
            _inventory_cache.pop(key, None)
    _forget_extensions()


def _content_pages(gis, owner, folder_id=None):
    """Every page of a member's folder. The item search index stops at 10,000."""
    start = 1
    seen = set()
    while isinstance(start, int) and start > 0:
        if start in seen:
            break
        seen.add(start)
        page = gis._portal._contents_page(owner, folder_id, start, 100)
        if not isinstance(page, dict):
            break
        if page.get("error"):
            detail = page["error"]
            message = detail.get("message") if isinstance(detail, dict) else detail
            raise RuntimeError(message or "Could not read this member's content.")
        yield page
        try:
            start = int(page.get("nextStart", -1))
        except (TypeError, ValueError):
            break


def _item_millis(value):
    """ArcGIS stores item times as milliseconds, or as a datetime on Item objects."""
    if value is None or value == "":
        return None
    if hasattr(value, "timestamp"):
        try:
            return int(value.timestamp() * 1000)
        except Exception:
            return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    if number < 10_000_000_000:
        number *= 1000
    return number


def _add_item(rows, seen, item, folder):
    if not isinstance(item, dict):
        return
    item_id = item.get("id")
    if not item_id or item_id in seen:
        return
    seen.add(item_id)
    rows.append(
        {
            "id": item_id,
            "title": item.get("title") or item_id,
            "type": item.get("type") or "",
            "folder": folder or "Root",
            "created": _item_millis(item.get("created")),
            "modified": _item_millis(item.get("modified")),
            "access": item.get("access") or "",
            "groups": [],
        }
    )


def _item_groups(gis, item_id):
    """Groups this item is shared with, as id/title pairs."""
    response = gis._con.post(f"content/items/{item_id}/groups", {"f": "json"})
    if not isinstance(response, dict) or response.get("error"):
        return []
    groups = []
    seen = set()
    for key in ("admin", "member", "other"):
        for group in response.get(key) or []:
            if isinstance(group, dict):
                group_id = group.get("id") or ""
                title = group.get("title") or group_id
            else:
                group_id = str(group)
                title = group_id
            if not group_id or group_id in seen:
                continue
            seen.add(group_id)
            groups.append({"id": group_id, "title": title})
    return groups


def _shared_group_titles(gis, item_id):
    """Titles of every group this item is shared with."""
    titles = [group["title"] for group in _item_groups(gis, item_id) if group.get("title")]
    titles.sort(key=str.lower)
    return titles


def _group_usernames(gis, group_id):
    try:
        group = gis.groups.get(group_id)
        members = group.get_members() if group is not None else None
    except Exception:
        members = None
    if not isinstance(members, dict):
        return set()
    names = set()
    owner = members.get("owner")
    if owner:
        names.add(str(owner).lower())
    for key in ("admins", "users"):
        for value in members.get(key) or []:
            if value:
                names.add(str(value).lower())
    return names


def _group_roster(gis, group_id):
    group = gis.groups.get(group_id)
    if group is None:
        return {"id": group_id, "title": group_id, "managers": [], "members": []}
    try:
        members = group.get_members() or {}
    except Exception:
        members = {}
    owner = str(members.get("owner") or "") if isinstance(members, dict) else ""
    admins = [str(value) for value in (members.get("admins") or []) if value] if isinstance(members, dict) else []
    users = [str(value) for value in (members.get("users") or []) if value] if isinstance(members, dict) else []
    managers = []
    seen = set()
    for name, kind in [(owner, "owner")] + [(name, "manager") for name in admins]:
        key = name.lower()
        if not name or key in seen:
            continue
        seen.add(key)
        managers.append({"username": name, "kind": kind})
    member_rows = []
    for name in users:
        key = name.lower()
        if not name or key in seen:
            continue
        seen.add(key)
        member_rows.append({"username": name, "kind": "member"})
    return {
        "id": group_id,
        "title": getattr(group, "title", None) or group_id,
        "managers": managers,
        "members": member_rows,
    }


def _people_by_username(gis):
    return {person["username"].lower(): person for person in org_people(gis)}


def _enrich_group_people(gis, rows, known):
    people = []
    for row in rows:
        username = row["username"]
        person = known.get(username.lower())
        if person is None:
            person = find_member(gis, username)
            if person:
                known[username.lower()] = person
        if person:
            people.append({**person, "group_role": row.get("kind") or ""})
        else:
            people.append({
                "username": username,
                "full_name": username,
                "user_type": "",
                "role": "",
                "group_role": row.get("kind") or "",
            })
    people.sort(key=lambda item: ((item.get("full_name") or item["username"]).lower(), item["username"].lower()))
    return people


def item_group_recipients(gis, owner, item_ids):
    group_ids = None
    group_titles = {}
    for item_id in item_ids:
        groups = _item_groups(gis, item_id)
        ids = {group["id"] for group in groups if group.get("id")}
        for group in groups:
            group_titles[group["id"]] = group.get("title") or group["id"]
        if group_ids is None:
            group_ids = ids
        else:
            group_ids &= ids
    if not group_ids:
        return {"groups": [], "managers": [], "members": []}
    rosters = [_group_roster(gis, group_id) for group_id in group_ids]
    owner_key = str(owner).lower()
    manager_sets = []
    member_sets = []
    names = {}
    kinds = {}
    for roster in rosters:
        managers = set()
        members = set()
        for row in roster["managers"]:
            key = row["username"].lower()
            names[key] = row["username"]
            kinds[key] = row["kind"]
            if key != owner_key:
                managers.add(key)
        for row in roster["members"]:
            key = row["username"].lower()
            names[key] = row["username"]
            kinds.setdefault(key, row["kind"])
            if key != owner_key:
                members.add(key)
        manager_sets.append(managers)
        member_sets.append(members)
    manager_keys = set.intersection(*manager_sets) if manager_sets else set()
    member_keys = (set.intersection(*member_sets) if member_sets else set()) - manager_keys
    known = _people_by_username(gis)
    return {
        "groups": [{"id": group_id, "title": group_titles.get(group_id) or group_id} for group_id in sorted(group_ids, key=lambda value: (group_titles.get(value) or value).lower())],
        "managers": _enrich_group_people(gis, [{"username": names[key], "kind": kinds.get(key, "manager")} for key in manager_keys], known),
        "members": _enrich_group_people(gis, [{"username": names[key], "kind": kinds.get(key, "member")} for key in member_keys], known),
    }


def _ensure_group_member(gis, group_id, username):
    if username.lower() in _group_usernames(gis, group_id):
        return
    response = gis._con.post(
        f"community/groups/{group_id}/addUsers",
        {"f": "json", "users": username},
    )
    if not isinstance(response, dict) or response.get("error"):
        detail = response.get("error") if isinstance(response, dict) else response
        message = detail.get("message") if isinstance(detail, dict) else detail
        raise RuntimeError(message or f"Could not add {username} to the group.")
    not_added = [str(value).lower() for value in (response.get("notAdded") or [])]
    if username.lower() in not_added and username.lower() not in _group_usernames(gis, group_id):
        raise RuntimeError(f"Could not add {username} to the group.")


def _share_item_with_groups(gis, owner, item_id, group_ids, access):
    access = (access or "private").lower()
    payload = {
        "f": "json",
        "everyone": "true" if access == "public" else "false",
        "org": "true" if access in {"org", "public"} else "false",
        "groups": ",".join(group_ids),
        "confirmItemControl": "true",
    }
    response = gis._con.post(f"content/users/{owner}/items/{item_id}/share", payload)
    if not isinstance(response, dict) or response.get("error"):
        detail = response.get("error") if isinstance(response, dict) else response
        message = detail.get("message") if isinstance(detail, dict) else detail
        raise RuntimeError(message or "Could not share the item with its groups.")


def _keep_item_groups(gis, item_id, target, group_ids, access):
    for group_id in group_ids:
        try:
            _ensure_group_member(gis, group_id, target)
        except Exception:
            app.logger.warning("Could not add %s to group %s for item %s", target, group_id, item_id, exc_info=True)
    if group_ids or (access or "").lower() in {"org", "public", "shared"}:
        try:
            _share_item_with_groups(gis, target, item_id, group_ids, access)
        except Exception:
            app.logger.warning("Could not share item %s with groups after reassign to %s", item_id, target, exc_info=True)


def _attach_shared_groups(gis, rows):
    if not rows:
        return

    def titles(item_id):
        try:
            return _shared_group_titles(gis, item_id)
        except Exception:
            app.logger.warning("Group sharing lookup failed for %s", item_id, exc_info=True)
            return []

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        found = list(pool.map(lambda row: titles(row["id"]), rows))
    for row, groups in zip(rows, found):
        row["groups"] = groups


def list_owned_items(gis, username):
    def load():
        rows = []
        seen = set()
        try:
            folders = []
            root_items = []
            for index, page in enumerate(_content_pages(gis, username)):
                if index == 0:
                    folders = [folder for folder in (page.get("folders") or []) if isinstance(folder, dict)]
                root_items.extend(item for item in (page.get("items") or []) if isinstance(item, dict))
            # Folder items first. Some portals also return them on the root listing,
            # and the first label wins.
            for folder in folders:
                folder_id = folder.get("id")
                if not folder_id:
                    continue
                folder_name = folder.get("title") or folder.get("name") or "Folder"
                for page in _content_pages(gis, username, folder_id):
                    for item in page.get("items") or []:
                        _add_item(rows, seen, item, folder_name)
            for item in root_items:
                _add_item(rows, seen, item, "Root")
        except Exception:
            app.logger.warning("Content paging failed for %s", username, exc_info=True)
            if not rows:
                try:
                    found = gis.content.search(query=_owner_query(username), max_items=10000) or []
                except Exception:
                    found = []
                folder_titles = {folder["id"]: folder["title"] for folder in _user_folders(gis, username)}
                for item in found:
                    folder_id = getattr(item, "ownerFolder", None) or ""
                    _add_item(
                        rows,
                        seen,
                        {
                            "id": getattr(item, "id", None),
                            "title": getattr(item, "title", None),
                            "type": getattr(item, "type", None),
                            "created": getattr(item, "created", None),
                            "modified": getattr(item, "modified", None),
                            "access": getattr(item, "access", None),
                        },
                        folder_titles.get(folder_id) or "Root",
                    )
        _attach_shared_groups(gis, rows)
        rows.sort(key=lambda row: (row["title"] or "").lower())
        return rows

    return _cached_owned("items", username, load)


def list_owned_groups(gis, username):
    def load():
        rows = {}

        def add(group_id, title, owner):
            if not group_id or group_id in rows:
                return
            if owner and str(owner).lower() != str(username).lower():
                return
            rows[group_id] = {"id": group_id, "title": title or group_id, "owner": owner or username}

        try:
            found = gis.groups.search(query=_owner_query(username), max_groups=10**9) or []
        except Exception:
            app.logger.warning("Group search failed for %s", username, exc_info=True)
            found = []
        for group in found:
            add(
                getattr(group, "id", None) or getattr(group, "groupid", None),
                getattr(group, "title", None),
                getattr(group, "owner", None) or username,
            )
        try:
            user = gis.users.get(username)
            owned = user.get("groups") if user is not None else []
        except Exception:
            owned = []
        for group in owned or []:
            if isinstance(group, dict):
                add(group.get("id"), group.get("title"), group.get("owner"))
        result = list(rows.values())
        result.sort(key=lambda row: row["title"].lower())
        return result

    return _cached_owned("groups", username, load)


def _move_message(kind, moved, failed, target):
    if moved and not failed:
        noun = kind if len(moved) == 1 else f"{kind}s"
        return f"Moved {len(moved)} {noun} to {target}.", "success"
    if moved and failed:
        return f"Moved {len(moved)}. Could not move {len(failed)}: {'; '.join(failed)}", "error"
    if failed:
        return f"Could not move {kind}s. {'; '.join(failed)}", "error"
    return f"Select at least one {kind}.", "error"


def _user_folders(gis, username):
    folders = []
    seen = set()
    try:
        for page in _content_pages(gis, username):
            for folder in page.get("folders") or []:
                if not isinstance(folder, dict):
                    continue
                folder_id = folder.get("id")
                title = folder.get("title") or folder.get("name") or ""
                if folder_id and title and folder_id not in seen:
                    seen.add(folder_id)
                    folders.append({"id": folder_id, "title": title})
            break
    except Exception:
        return []
    return folders


_MIGRATION_FOLDER = re.compile(r"^(?P<rest>.+)_(?P<date>20\d{2}-\d{2}-\d{2})$")


def _folder_token(value, fallback):
    text = re.sub(r'[\\/:*?"<>|]+', "-", str(value or "")).strip(" ._")
    return text or fallback


def _migration_folder_title(old_owner, old_folder):
    owner = _folder_token(old_owner, "owner")
    folder = _folder_token(old_folder, "Folder")
    return f"{owner}_{folder}_{date.today().isoformat()}"


def _folder_containing_item(gis, username, item_id, folders=None):
    """Return the folder that currently holds this item, or None for the root folder."""
    for folder in folders if folders is not None else _user_folders(gis, username):
        try:
            for page in _content_pages(gis, username, folder["id"]):
                for item in page.get("items") or []:
                    if isinstance(item, dict) and item.get("id") == item_id:
                        return folder
        except Exception:
            app.logger.warning("Could not read folder %s for %s", folder.get("id"), username, exc_info=True)
    return None


def _source_folder(gis, item, owner, listed_folder, folders):
    folder_id = str(getattr(item, "ownerFolder", None) or "").strip()
    if folder_id:
        match = next((folder for folder in folders if folder["id"] == folder_id), None)
        if match:
            return match
    title = (listed_folder or "").strip()
    if title and title != "Root":
        match = next((folder for folder in folders if folder["title"].casefold() == title.casefold()), None)
        if match:
            return match
    found = _folder_containing_item(gis, owner, getattr(item, "id", None) or "", folders)
    if found:
        return found
    if title and title != "Root":
        return {"id": "", "title": title}
    return None


def parse_migration_folder(title, usernames):
    title = (title or "").strip()
    match = _MIGRATION_FOLDER.match(title)
    if not match:
        return None
    rest = match.group("rest")
    migrated = match.group("date")
    rest_cf = rest.casefold()
    old_owner = ""
    old_folder = ""
    for name in sorted((usernames or []), key=len, reverse=True):
        if not name:
            continue
        prefix = name.casefold() + "_"
        if rest_cf.startswith(prefix):
            old_owner = name
            old_folder = rest[len(name) + 1 :]
            break
        if rest_cf == name.casefold():
            old_owner = name
            old_folder = "Folder"
            break
    if not old_owner:
        owner, sep, folder = rest.partition("_")
        if not sep or not owner or not folder:
            return None
        old_owner, old_folder = owner, folder
    if not old_folder:
        return None
    return {"old_owner": old_owner, "old_folder": old_folder, "date": migrated}


def _attach_rollback(gis, records):
    usernames = [person["username"] for person in org_people(gis)]
    for row in records:
        row["rollback"] = parse_migration_folder(row.get("folder"), usernames)


def _ensure_user_folder(gis, username, title):
    wanted = title.casefold()
    for folder in _user_folders(gis, username):
        if folder["title"].casefold() == wanted:
            return folder
    response = gis._con.post(
        f"content/users/{username}/createFolder",
        {"f": "json", "title": title},
    )
    created = {}
    if isinstance(response, dict):
        if isinstance(response.get("folder"), dict):
            created = response["folder"]
        elif response.get("id"):
            created = response
    folder_id = created.get("id")
    folder_title = created.get("title") or title
    if folder_id:
        return {"id": folder_id, "title": folder_title}
    for folder in _user_folders(gis, username):
        if folder["title"].casefold() == wanted:
            return folder
    detail = ""
    if isinstance(response, dict) and response.get("error"):
        error = response["error"]
        detail = error.get("message") if isinstance(error, dict) else str(error)
    raise RuntimeError(detail or f"Could not create folder {title} for {username}.")


def _item_move_paths(username, item_id, current_folder_id):
    paths = []
    if current_folder_id:
        paths.append(f"content/users/{username}/{current_folder_id}/items/{item_id}/move")
    paths.append(f"content/users/{username}/items/{item_id}/move")
    return paths


def _move_item_to_root(gis, username, item_id, current_folder_id=None):
    current = current_folder_id
    if current is None:
        found = _folder_containing_item(gis, username, item_id)
        current = found["id"] if found else ""
    if not current:
        return True
    for path in _item_move_paths(username, item_id, current):
        response = gis._con.post(path, {"f": "json", "folder": "/"})
        if isinstance(response, dict) and response.get("success") is True:
            return True
    return False


def _move_item_to_folder(gis, username, item_id, folder_id, current_folder_id=None):
    if not folder_id:
        return False
    current = current_folder_id
    if current is None:
        found = _folder_containing_item(gis, username, item_id)
        current = found["id"] if found else ""
    if current == folder_id:
        return True
    for path in _item_move_paths(username, item_id, current):
        response = gis._con.post(path, {"f": "json", "folder": folder_id})
        if isinstance(response, dict) and response.get("success") is True:
            return True
    return False


def _reassign_item(gis, owner, item_id, target, target_folder_title, source_folder_id):
    payload = {
        "f": "json",
        "targetUsername": target,
        "targetFolderName": target_folder_title or "/",
    }
    paths = []
    if source_folder_id:
        paths.append(f"content/users/{owner}/{source_folder_id}/items/{item_id}/reassign")
    paths.append(f"content/users/{owner}/items/{item_id}/reassign")
    last = None
    for path in paths:
        last = gis._con.post(path, payload)
        if isinstance(last, dict) and last.get("success") is True:
            return True, last
    return False, last


def reassign_items(gis, item_ids, target, owner):
    moved = []
    failed = []
    owned = {row["id"]: row for row in list_owned_items(gis, owner)}
    dest_folders = {}
    owner_folders = {}
    for item_id in item_ids:
        title = item_id
        try:
            item = gis.content.get(item_id)
            if item is None:
                failed.append(f"{item_id}: item was not found")
                continue
            title = getattr(item, "title", None) or item_id
            item_owner = getattr(item, "owner", None) or owner
            group_ids = [group["id"] for group in _item_groups(gis, item_id)]
            access = getattr(item, "access", None) or "private"
            if item_owner not in owner_folders:
                owner_folders[item_owner] = _user_folders(gis, item_owner)
            source = _source_folder(
                gis,
                item,
                item_owner,
                (owned.get(item_id) or {}).get("folder") or "Root",
                owner_folders[item_owner],
            )
            source_title = (source or {}).get("title") or "Root"
            if not source_title or source_title == "Root":
                source_title = "Root"
            dest_folder = dest_folders.get(source_title)
            if dest_folder is None:
                dest_folder = _ensure_user_folder(
                    gis,
                    target,
                    _migration_folder_title(item_owner, source_title),
                )
                dest_folders[source_title] = dest_folder
            ok, response = _reassign_item(
                gis,
                item_owner,
                item_id,
                target,
                dest_folder["title"],
                source.get("id") if source else "",
            )
            if ok:
                if not _move_item_to_folder(gis, target, item_id, dest_folder["id"]):
                    failed.append(f"{title}: moved to {target}, but not into {dest_folder['title']}")
                    continue
                _keep_item_groups(gis, item_id, target, group_ids, access)
                moved.append(title)
            else:
                detail = ""
                if isinstance(response, dict) and response.get("error"):
                    error = response["error"]
                    detail = error.get("message") if isinstance(error, dict) else str(error)
                failed.append(f"{title}: {detail}" if detail else title)
        except Exception as exc:
            failed.append(f"{title}: {exc}")
    return moved, failed


def rollback_items(gis, item_ids, owner):
    moved = []
    failed = []
    owned = {row["id"]: row for row in list_owned_items(gis, owner)}
    usernames = [person["username"] for person in org_people(gis)]
    dest_folders = {}
    returned_to = set()
    for item_id in item_ids:
        row = owned.get(item_id) or {}
        title = row.get("title") or item_id
        try:
            parsed = parse_migration_folder(row.get("folder"), usernames)
            if parsed is None:
                failed.append(f"{title}: folder name does not include the original owner")
                continue
            target = parsed["old_owner"]
            if target.lower() == str(owner).lower():
                failed.append(f"{title}: already owned by {target}")
                continue
            member = find_member(gis, target)
            if member is None:
                failed.append(f"{title}: no member named {target}")
                continue
            target_name = member["username"]
            old_folder = parsed["old_folder"]
            to_root = old_folder.casefold() == "root"
            dest_folder = None
            if not to_root:
                key = (target_name.lower(), old_folder.casefold())
                dest_folder = dest_folders.get(key)
                if dest_folder is None:
                    dest_folder = _ensure_user_folder(gis, target_name, old_folder)
                    dest_folders[key] = dest_folder
            item = gis.content.get(item_id)
            if item is None:
                failed.append(f"{item_id}: item was not found")
                continue
            title = getattr(item, "title", None) or title
            item_owner = getattr(item, "owner", None) or owner
            group_ids = [group["id"] for group in _item_groups(gis, item_id)]
            access = getattr(item, "access", None) or "private"
            source = _source_folder(gis, item, item_owner, row.get("folder") or "Root", _user_folders(gis, item_owner))
            ok, _response = _reassign_item(
                gis,
                item_owner,
                item_id,
                target_name,
                dest_folder["title"] if dest_folder else "/",
                source.get("id") if source else "",
            )
            if ok:
                placed = (
                    _move_item_to_root(gis, target_name, item_id)
                    if to_root
                    else _move_item_to_folder(gis, target_name, item_id, dest_folder["id"])
                )
                if not placed:
                    where = "Root" if to_root else dest_folder["title"]
                    failed.append(f"{title}: returned to {target_name}, but not into {where}")
                    continue
                _keep_item_groups(gis, item_id, target_name, group_ids, access)
                moved.append(title)
                returned_to.add(target_name)
            else:
                failed.append(title)
        except Exception as exc:
            failed.append(f"{title}: {exc}")
    return moved, failed, sorted(returned_to)


def reassign_groups(gis, group_ids, target):
    moved = []
    failed = []
    for group_id in group_ids:
        title = group_id
        try:
            group = gis.groups.get(group_id)
            if group is None:
                failed.append(f"{group_id}: group was not found")
                continue
            title = getattr(group, "title", None) or group_id
            if group.reassign_to(target) is True:
                moved.append(title)
            else:
                failed.append(title)
        except Exception as exc:
            failed.append(f"{title}: {exc}")
    return moved, failed


def account_summary(gis):
    me = gis.users.me
    type_id = (getattr(me, "userLicenseTypeId", None) or "")
    if not type_id and hasattr(me, "get"):
        type_id = me.get("userLicenseTypeId") or ""
    role_id = getattr(me, "roleId", None) or getattr(me, "role", None) or ""
    if not role_id and hasattr(me, "get"):
        role_id = me.get("roleId") or me.get("role") or ""
    type_name = FALLBACK_USER_TYPES.get(str(type_id), str(type_id) or "—")
    try:
        for item in _license_records(gis):
            if item.get("id") == type_id:
                type_name = item.get("name") or item.get("title") or type_name
                break
    except Exception:
        pass
    role_name = BUILTIN_ROLES.get(str(role_id), str(role_id) or "—")
    try:
        for role in _portal_roles(gis):
            if role["id"] == role_id:
                role_name = role["name"] or role_name
                break
    except Exception:
        pass
    return {
        "username": getattr(me, "username", None) or session.get("username") or "",
        "full_name": getattr(me, "fullName", None) or "",
        "user_type": type_name,
        "role": role_name,
        "organization": org_title(gis),
    }


def remember_person(user_gis, portal_url, username):
    """Record who signed in through the application. Their connection is not used for later actions."""
    summary = account_summary(user_gis)
    session["signed_in"] = True
    session["portal_url"] = (portal_url or "").strip() or "https://www.arcgis.com"
    session["username"] = username.strip()
    session["is_viewer"] = signed_in_is_viewer(user_gis)
    session["app_role"] = "viewer" if session["is_viewer"] else "admin"
    session["auth_method"] = "password"
    session["email"] = ""
    session["organization"] = summary.get("organization") or org_title(user_gis)
    session["summary"] = {
        "username": summary.get("username") or username.strip(),
        "full_name": summary.get("full_name") or "",
        "user_type": summary.get("user_type") or "",
        "role": summary.get("role") or "",
    }


def current_app_role():
    role = session.get("app_role")
    if role in {"admin", "requester", "viewer"}:
        return role
    if session.get("is_viewer"):
        return "viewer"
    return "admin" if session.get("signed_in") else ""


def _empty_session():
    return {
        "signed_in": False,
        "can_manage": False,
        "can_request": False,
        "app_role": "",
        "organization": "",
        "account": "",
        "full_name": "",
        "user_type": "",
        "role": "",
        "email": "",
        "people_ready": False,
        "people_count": 0,
        "dummy_username": dummy_username(),
        "keycloak_enabled": keycloak_settings()["enabled"],
        "admin_email_configured": mail_settings()["configured"],
    }


def public_session():
    if not session.get("signed_in"):
        return _empty_session()
    summary = session.get("summary") or {}
    portal = session.get("portal_url") or ""
    people = _people_cache.get(portal)
    app_role = current_app_role()
    return {
        "signed_in": True,
        "can_manage": app_role == "admin",
        "can_request": app_role in {"admin", "requester"},
        "app_role": app_role,
        "organization": session.get("organization") or "",
        "account": summary.get("username") or session.get("username") or "",
        "full_name": summary.get("full_name") or "",
        "user_type": summary.get("user_type") or "",
        "role": summary.get("role") or "",
        "email": session.get("email") or "",
        "people_ready": people is not None or app_role == "requester",
        "people_count": len(people or []),
        "dummy_username": dummy_username(),
        "keycloak_enabled": keycloak_settings()["enabled"],
        "admin_email_configured": mail_settings()["configured"],
    }


def require_gis():
    try:
        gis = current_gis()
    except Exception as exc:
        return None, (jsonify({"error": f"Could not use the background account. {exc}"}), 503)
    if gis is None:
        return None, (jsonify({"error": "Sign in required.", **_empty_session()}), 401)
    return gis, None


def require_manager():
    gis, error = require_gis()
    if error is not None:
        return None, error
    if current_app_role() != "admin":
        return None, (jsonify({"error": "Administrators only."}), 403)
    return gis, None


def require_signed_in_user():
    gis, error = require_gis()
    if error is not None:
        return None, error
    if not session.get("signed_in"):
        return None, (jsonify({"error": "Sign in required."}), 401)
    return gis, None


def require_requester_or_admin():
    gis, error = require_signed_in_user()
    if error is not None:
        return None, error
    if current_app_role() not in {"admin", "requester"}:
        return None, (jsonify({"error": "This area is for administrators and requesters."}), 403)
    return gis, None


def _actor():
    summary = session.get("summary") or {}
    return {
        "actor_username": summary.get("username") or session.get("username") or "",
        "actor_full_name": summary.get("full_name") or "",
        "organization": session.get("organization") or "",
        "portal_url": session.get("portal_url") or "",
    }


def log_activity(action, summary, target_username="", details=None):
    """Save one workspace action for the History tab."""
    payload = dict(details or {})
    actor = _actor()
    payload.setdefault("actor_username", actor["actor_username"])
    payload.setdefault("actor_full_name", actor["actor_full_name"])
    record_activity(
        action=action,
        summary=summary,
        target_username=target_username or "",
        details=payload,
        **actor,
    )


def _person_bits(person):
    if isinstance(person, dict):
        username = person.get("username") or ""
        full_name = person.get("full_name") or person.get("fullName") or ""
    else:
        username = getattr(person, "username", None) or ""
        full_name = getattr(person, "fullName", None) or ""
    return str(username or ""), str(full_name or "")


def _title_phrase(titles, kind):
    names = [str(title) for title in titles if title]
    noun = kind if len(names) == 1 else f"{kind}s"
    if not names:
        return ""
    if len(names) <= 8:
        return f"{len(names)} {noun} ({', '.join(names)})"
    return f"{len(names)} {noun}"


def log_login(method, username, full_name="", organization="", portal_url=""):
    """Save a successful sign-in for the History tab."""
    method_label = "Keycloak" if method == "keycloak" else "password"
    summary_row = session.get("summary") or {}
    user_type = summary_row.get("user_type") or ""
    role = summary_row.get("role") or ""
    app_role = session.get("app_role") or ""
    record_activity(
        action="user_login",
        summary=f"{username} signed in via {method_label}.",
        actor_username=username or "",
        actor_full_name=full_name or summary_row.get("full_name") or "",
        organization=organization or "",
        portal_url=portal_url or "",
        target_username=username or "",
        details={
            "method": method,
            "user_type": user_type,
            "role": role,
            "app_role": app_role,
            "what": f"Signed in via {method_label}" + (f" as {user_type}, {role}" if user_type or role else ""),
        },
    )


def log_transfer(action, kind, titles, source, target, failed=None):
    """Record an item or group move, including a move the portal rejected."""
    names = [str(title) for title in (titles or []) if title]
    problems = [str(item) for item in (failed or []) if item]
    if not names and not problems:
        return
    source_username, source_name = _person_bits(source)
    target_username, target_name = _person_bits(target)
    if isinstance(target, (list, tuple, set)):
        target_username = ", ".join(str(item) for item in target if item)
        target_name = ""
    actor_name = _actor()["actor_username"] or "Someone"
    phrase = _title_phrase(names, kind)
    if names and not problems:
        summary = f"{actor_name} reassigned {phrase} from {source_username} to {target_username}."
        outcome = "success"
    elif names and problems:
        summary = f"{actor_name} reassigned {phrase} from {source_username} to {target_username}. {len(problems)} failed."
        outcome = "partial"
    else:
        summary = f"{actor_name} could not reassign {kind}s from {source_username} to {target_username}."
        outcome = "failed"
    key = "items" if kind == "item" else "groups"
    log_activity(
        action,
        summary,
        target_username=target_username,
        details={
            "what": phrase or f"{kind} reassignment failed",
            "from": source_username,
            "to": target_username,
            "from_username": source_username,
            "from_name": source_name,
            "to_username": target_username,
            "to_name": target_name,
            key: names,
            "failed": problems,
            "outcome": outcome,
        },
    )


def _body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _ids():
    selected = _body().get("ids") or []
    if isinstance(selected, str):
        return [selected]
    return [str(item) for item in selected if item]


def _ownership_lookup(gis):
    source = _body() if request.method == "POST" else request.args
    owner_query = (source.get("owner") or "").strip()
    target_query = (source.get("target") or "").strip()
    owner = find_member(gis, owner_query) if owner_query else None
    target = find_member(gis, target_query) if target_query else None
    same_user = bool(owner and target and owner["username"].lower() == target["username"].lower())
    if same_user:
        target = None
    return {
        "owner_query": owner_query,
        "target_query": target_query,
        "owner": owner,
        "target": target,
        "same_user": same_user,
    }

@app.route("/api/auth/keycloak/login")
def api_keycloak_login():
    settings = keycloak_settings()
    if not settings["enabled"]:
        return jsonify({"error": "Keycloak sign-in is not configured."}), 503
    if background_credentials() is None:
        return jsonify({"error": "The background account is not configured."}), 503
    portal_url = (request.args.get("portal_url") or "").strip()
    if not portal_url:
        return jsonify({"error": "Choose a portal before signing in."}), 400
    if not settings["admin_role"] and not settings["requester_role"]:
        return jsonify({"error": "Set KEYCLOAK_ADMIN_ROLE and/or KEYCLOAK_REQUESTER_ROLE in .env."}), 503
    state = secrets.token_urlsafe(24)
    redirect_uri = settings["redirect_uri"]
    session["keycloak_state"] = state
    session["keycloak_portal_url"] = portal_url
    session["keycloak_redirect_uri"] = redirect_uri
    query = urllib.parse.urlencode({
        "client_id": settings["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid profile email",
        "state": state,
    })
    return redirect(f"{settings['authorize_url']}?{query}")


@app.route("/api/auth/keycloak/callback")
def api_keycloak_callback():
    settings = keycloak_settings()
    if not settings["enabled"]:
        return redirect("/?auth_error=" + urllib.parse.quote("Keycloak sign-in is not configured."))
    error = request.args.get("error")
    if error:
        detail = request.args.get("error_description") or error
        return redirect("/?auth_error=" + urllib.parse.quote(detail))
    state = request.args.get("state") or ""
    code = request.args.get("code") or ""
    if not code or not state or state != session.get("keycloak_state"):
        return redirect("/?auth_error=" + urllib.parse.quote("Keycloak sign-in failed. Try again."))
    portal_url = session.pop("keycloak_portal_url", None) or ""
    redirect_uri = session.pop("keycloak_redirect_uri", None) or settings["redirect_uri"]
    session.pop("keycloak_state", None)
    if not portal_url:
        return redirect("/?auth_error=" + urllib.parse.quote("Choose a portal before signing in."))
    try:
        token = _http_json(
            "POST",
            settings["token_url"],
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "client_id": settings["client_id"],
                "client_secret": settings["client_secret"],
            },
        )
    except Exception as exc:
        return redirect("/?auth_error=" + urllib.parse.quote(f"Could not complete Keycloak sign-in. {exc}"))
    access_token = token.get("access_token") or ""
    claims = _decode_jwt_claims(access_token)
    roles = _token_roles(claims)
    app_role = resolve_app_role(roles)
    if app_role is None:
        needed = [value for value in (settings["admin_role"], settings["requester_role"]) if value]
        detail = " or ".join(needed) if needed else "a configured workspace role"
        return redirect("/?auth_error=" + urllib.parse.quote(f"Access denied. Keycloak role {detail} is required."))
    userinfo = {}
    try:
        userinfo = _http_json(
            "GET",
            settings["userinfo_url"],
            headers={"Authorization": f"Bearer {access_token}"},
        )
    except Exception:
        userinfo = {}
    email = str(userinfo.get("email") or claims.get("email") or "").strip()
    try:
        actor = background_gis(portal_url)
    except Exception as exc:
        return redirect("/?auth_error=" + urllib.parse.quote(f"Could not use the background account. {exc}"))
    person = None
    for username in keycloak_usernames(claims, userinfo):
        person = find_member(actor, username)
        if person is not None:
            break
    if person is None:
        return redirect("/?auth_error=" + urllib.parse.quote("This Keycloak account is not a member of the selected portal."))
    remember_org_member(portal_url, person, app_role=app_role, email=email)
    log_login(
        "keycloak",
        person["username"],
        full_name=person.get("full_name") or "",
        organization=session.get("organization") or "",
        portal_url=portal_url,
    )
    if app_role == "requester":
        return redirect("/history")
    try:
        people = _load_org_people(actor)
    except Exception as exc:
        app.logger.warning("Could not preload organization members after Keycloak sign-in", exc_info=True)
        _forget_people()
        session.clear()
        return redirect("/?auth_error=" + urllib.parse.quote(f"Could not load organization members. {exc}"))
    return redirect("/users/many")


@app.route("/api/session", methods=["GET", "POST", "DELETE"])
def api_session():
    if request.method == "DELETE":
        if session.get("signed_in"):
            summary_row = session.get("summary") or {}
            username = summary_row.get("username") or session.get("username") or ""
            log_activity(
                "user_logout",
                f"{username} signed out.",
                target_username=username,
                details={"what": "Signed out", "method": session.get("auth_method") or ""},
            )
        _forget_inventory()
        _forget_people()
        session.clear()
        return jsonify(_empty_session())

    if request.method == "POST":
        body = _body()
        portal_url = body.get("portal_url") or "https://www.arcgis.com"
        username = (body.get("username") or "").strip()
        password = body.get("password") or ""
        if not username or not password:
            return jsonify({"error": "Enter a username and password."}), 400
        if background_credentials() is None:
            return jsonify({"error": "The background account is not configured."}), 503
        try:
            user_gis = connect(portal_url, username, password)
        except Exception as exc:
            return jsonify({"error": f"Could not sign in. {exc}"}), 401
        try:
            actor = background_gis(portal_url)
        except Exception as exc:
            return jsonify({"error": f"Could not use the background account. {exc}"}), 503
        user_org = _org_id(user_gis)
        actor_org = _org_id(actor)
        if user_org and actor_org and user_org != actor_org:
            return jsonify({"error": "This account is not in the background account's organization."}), 403
        remember_person(user_gis, portal_url, username)
        summary = session.get("summary") or {}
        log_login(
            "password",
            summary.get("username") or username,
            full_name=summary.get("full_name") or "",
            organization=session.get("organization") or "",
            portal_url=portal_url,
        )
        try:
            people = _load_org_people(actor)
        except Exception as exc:
            app.logger.warning("Could not preload organization members after sign-in", exc_info=True)
            _forget_people()
            session.clear()
            return jsonify({"error": f"Could not load organization members. {exc}"}), 502
        payload = public_session()
        payload["people_ready"] = True
        payload["people_count"] = len(people)
        return jsonify(payload)

    if not session.get("signed_in"):
        return jsonify(_empty_session())
    gis, error = require_gis()
    if error is not None:
        return error
    try:
        people = org_people(gis)
    except Exception as exc:
        app.logger.warning("Could not restore organization members for the session", exc_info=True)
        _forget_people()
        session.clear()
        return jsonify({"error": f"Could not load organization members. {exc}", **_empty_session()}), 502
    payload = public_session()
    payload["people_ready"] = True
    payload["people_count"] = len(people)
    return jsonify(payload)


@app.route("/api/people")
def api_people():
    gis, error = require_gis()
    if error is not None:
        return error
    try:
        people = org_people(gis)
    except Exception as exc:
        return jsonify({"error": f"Could not load organization members. {exc}"}), 502
    return jsonify({"people": people, "count": len(people)})


@app.route("/api/users")
def api_users():
    gis, error = require_gis()
    if error is not None:
        return error
    query = (request.args.get("q") or "").strip()
    username = (request.args.get("username") or "").strip()
    text = query or username
    include_details = request.args.get("details") == "1"
    people, truncated = search_members(gis, text)
    person = None
    if username:
        person = next((item for item in people if item["username"].lower() == username.lower()), None)
        if person is None:
            person = find_member(gis, username)
    elif len(people) == 1:
        person = people[0]
    items = []
    groups = []
    if include_details and person:
        items = list_owned_items(gis, person["username"])
        groups = list_owned_groups(gis, person["username"])
    return jsonify({
        "query": text,
        "people": people,
        "person": person,
        "items": items,
        "groups": groups,
        "truncated": truncated,
    })


@app.route("/api/search")
def api_search():
    gis, error = require_gis()
    if error is not None:
        return error
    text = (request.args.get("q") or "").strip()
    kind = (request.args.get("kind") or "all").strip().lower()
    if kind not in {"all", "users", "items", "groups"}:
        kind = "all"
    if not text:
        return jsonify({"query": "", "kind": kind, "people": [], "items": [], "groups": [], "truncated": False})
    people, truncated = ([], False)
    items = []
    groups = []
    if kind in {"all", "users"}:
        people, truncated = search_members(gis, text)
    if kind in {"all", "items"}:
        items = search_items(gis, text)
    if kind in {"all", "groups"}:
        groups = search_groups(gis, text)
    return jsonify({
        "query": text,
        "kind": kind,
        "people": people,
        "items": items,
        "groups": groups,
        "truncated": truncated,
    })


@app.route("/api/members/<username>", methods=["GET", "POST"])
def api_member(username):
    gis, error = require_manager()
    if error is not None:
        return error
    user = gis.users.get(username)
    if user is None or not getattr(user, "username", None) or not member_in_org(gis, user):
        return jsonify({"error": f"No member named {username}."}), 404
    try:
        user_types, roles = license_inventory(gis, detailed=True)
    except Exception as exc:
        return jsonify({"error": f"Could not load user types and roles. {exc}"}), 502
    owned_items = list_owned_items(gis, user.username)
    owned_groups = list_owned_groups(gis, user.username)
    item_count = len(owned_items)
    group_count = len(owned_groups)
    admin_count = next((item.get("assigned") or 0 for item in roles if item["id"] == "org_admin"), 0)

    if request.method == "POST":
        body = _body()
        snapshot = member_snapshot(user, user_types, roles)
        selected_type = body.get("user_type") or snapshot["user_type_id"]
        selected_role = body.get("role") or snapshot["role_id"]
        known_types = {item["id"] for item in user_types}
        known_roles = {item["id"] for item in roles}
        if selected_type not in known_types or selected_role not in known_roles:
            return jsonify({"error": "Choose a user type and role from the lists."}), 400
        type_row = next(item for item in user_types if item["id"] == selected_type)
        role_row = next(item for item in roles if item["id"] == selected_role)
        blockers = member_change_blockers(
            selected_type,
            selected_role,
            type_row["name"],
            role_row["name"],
            type_row.get("remaining"),
            snapshot["user_type_id"],
            snapshot["role_id"],
            item_count,
            group_count,
            role_row.get("privilege_codes") or [],
            admin_count,
        )
        if blockers:
            return jsonify({"error": blockers[0], "blockers": blockers}), 400
        problem = apply_member_change(user, selected_type, selected_role)
        if problem:
            if "was updated" in problem:
                log_activity(
                    "member_update",
                    f"{(_actor()['actor_username'] or 'Someone')} changed {user.username}. {problem}",
                    target_username=user.username,
                    details={
                        "what": problem,
                        "username": user.username,
                        "outcome": "partial",
                        "before": {
                            "user_type": snapshot["user_type"],
                            "user_type_id": snapshot["user_type_id"],
                            "role": snapshot["role"],
                            "role_id": snapshot["role_id"],
                        },
                        "after": {
                            "user_type": type_row["name"],
                            "user_type_id": selected_type,
                            "role": role_row["name"],
                            "role_id": selected_role,
                        },
                    },
                )
            return jsonify({"error": problem}), 400
        _forget_inventory()
        _forget_owned(user.username)
        changes = []
        details = {
            "username": user.username,
            "before": {
                "user_type": snapshot["user_type"],
                "user_type_id": snapshot["user_type_id"],
                "role": snapshot["role"],
                "role_id": snapshot["role_id"],
            },
            "after": {
                "user_type": type_row["name"],
                "user_type_id": selected_type,
                "role": role_row["name"],
                "role_id": selected_role,
            },
        }
        if selected_type != snapshot["user_type_id"]:
            changes.append(f"user type {snapshot['user_type']} → {type_row['name']}")
        if selected_role != snapshot["role_id"]:
            changes.append(f"role {snapshot['role']} → {role_row['name']}")
        what = ", ".join(changes) or "member settings"
        actor_name = _actor()["actor_username"] or "Someone"
        member_name = getattr(user, "fullName", None) or user.username
        log_activity(
            "member_update",
            f"{actor_name} changed {member_name} ({user.username}): {what}.",
            target_username=user.username,
            details={
                **details,
                "what": what,
                "from_name": f"{snapshot['user_type']} · {snapshot['role']}",
                "to_name": f"{type_row['name']} · {role_row['name']}",
                "outcome": "success",
            },
        )
        user = gis.users.get(username) or user
        try:
            user_types, roles = license_inventory(gis, detailed=True)
        except Exception:
            pass
        admin_count = next((item.get("assigned") or 0 for item in roles if item["id"] == "org_admin"), 0)

    snapshot = member_snapshot(user, user_types, roles)
    remember_org_person(snapshot)
    _ensure_option(user_types, snapshot["user_type_id"], snapshot["user_type"])
    _ensure_option(roles, snapshot["role_id"], snapshot["role"])
    return jsonify({
        "member": snapshot,
        "user_types": user_types,
        "roles": roles,
        "item_count": item_count,
        "group_count": group_count,
        "admin_count": admin_count,
        "items": owned_items,
        "groups": owned_groups,
    })


def _selected_owned_ids(owned, requested_ids):
    owned_ids = [row["id"] for row in owned]
    wanted = [str(value) for value in (requested_ids or []) if value]
    if wanted:
        allowed = set(owned_ids)
        return [item_id for item_id in wanted if item_id in allowed]
    return owned_ids


@app.route("/api/members/<username>/reassign", methods=["POST"])
def api_member_reassign(username):
    """Move selected items and groups this member owns to another member."""
    gis, error = require_manager()
    if error is not None:
        return error
    user = gis.users.get(username)
    if user is None or not getattr(user, "username", None) or not member_in_org(gis, user):
        return jsonify({"error": f"No member named {username}."}), 404
    body = _body()
    target_query = (body.get("target") or "").strip()
    if not target_query:
        return jsonify({"error": "Enter the username that should receive them."}), 400
    target = find_member(gis, target_query)
    if target is None:
        return jsonify({"error": f"No member named {target_query}."}), 404
    if target["username"].lower() == str(user.username).lower():
        return jsonify({"error": "The new user must be different from this member."}), 400
    requested = body.get("kinds") or []
    if isinstance(requested, str):
        requested = [requested]
    item_ids = body.get("item_ids") or []
    group_ids = body.get("group_ids") or []
    if not requested:
        if item_ids:
            requested.append("items")
        if group_ids:
            requested.append("groups")
    kinds = [kind for kind in requested if kind in ("items", "groups")]
    if not kinds:
        return jsonify({"error": "Select at least one item or group."}), 400

    lines = []
    failed = []
    item_failed = []
    group_failed = []
    moved_any = False
    moved_items = []
    moved_groups = []
    if "items" in kinds:
        owned = list_owned_items(gis, user.username)
        selected = _selected_owned_ids(owned, item_ids)
        if selected:
            moved, item_failed = reassign_items(gis, selected, target["username"], user.username)
            if moved:
                moved_any = True
                moved_items = moved
                noun = "item" if len(moved) == 1 else "items"
                lines.append(f"Reassigned {len(moved)} {noun} to {target['username']}.")
            failed.extend(item_failed)
    if "groups" in kinds:
        owned = list_owned_groups(gis, user.username)
        selected = _selected_owned_ids(owned, group_ids)
        if selected:
            moved, group_failed = reassign_groups(gis, selected, target["username"])
            if moved:
                moved_any = True
                moved_groups = moved
                noun = "group" if len(moved) == 1 else "groups"
                lines.append(f"Reassigned {len(moved)} {noun} to {target['username']}.")
            failed.extend(group_failed)
    _forget_owned(user.username)
    _forget_owned(target["username"])
    owned_items = list_owned_items(gis, user.username)
    owned_groups = list_owned_groups(gis, user.username)
    item_count = len(owned_items)
    group_count = len(owned_groups)
    if failed:
        detail = "; ".join(failed)
        if moved_any:
            message = f"{' '.join(lines)} Could not reassign {len(failed)}: {detail}"
        else:
            message = f"Could not reassign them. {detail}"
    elif moved_any:
        message = " ".join(lines)
    else:
        message = "This member has nothing to reassign."
    if moved_items or item_failed:
        log_transfer("item_reassign", "item", moved_items, user, target, item_failed)
    if moved_groups or group_failed:
        log_transfer("group_reassign", "group", moved_groups, user, target, group_failed)
    return jsonify({
        "ok": moved_any and not failed,
        "message": message,
        "item_count": item_count,
        "group_count": group_count,
        "items": owned_items,
        "groups": owned_groups,
    })


# User types that can view and edit, so they can hold an editing user-type extension
# when the portal does not send its own compatible-type list.
_EDITING_TYPE_IDS = (
    "editorUT",
    "contributorUT",
    "fieldWorkerUT",
    "mobileWorkerUT",
    "creatorUT",
    "GISProfessionalBasicUT",
    "GISProfessionalStdUT",
    "GISProfessionalAdvUT",
    "professionalUT",
    "professionalPlusUT",
    "IndoorsUserUT",
)
_PRO_CORE = {
    "desktopbasicn",
    "desktopstdn",
    "desktopadvn",
    "desktopbasic",
    "desktopstd",
    "desktopadv",
}
_TYPE_KEYS = ("compatibleUserTypes", "supportedUserTypes", "requiresUserTypes", "userTypes")
_ROLE_KEYS = ("compatibleRoles", "supportedRoles", "requiresRoles")
_PRIV_KEYS = ("privileges", "requiredPrivileges", "requiresPrivileges")


def _forget_extensions():
    portal = session.get("portal_url") or ""
    _extension_cache.pop(portal, None)
    for key in list(_icon_cache):
        if key[0] == portal:
            _icon_cache.pop(key, None)


def _plain(value):
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _norm(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def _safe_id(value):
    token = re.sub(r"[^A-Za-z0-9]+", "-", str(value or "")).strip("-")
    return token or "extension"


def _text(value):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return re.sub(r"\s+", " ", text).strip()


def _maybe_json(value):
    if isinstance(value, str):
        raw = value.strip()
        if raw[:1] in "[{":
            try:
                return json.loads(raw)
            except (TypeError, ValueError, json.JSONDecodeError):
                return value
    return value


def _id_list(value):
    value = _maybe_json(value)
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    found = []
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item.strip():
                found.append(item.strip())
            elif isinstance(item, dict):
                item_id = item.get("id") or item.get("userLicenseTypeId") or item.get("roleId") or ""
                if item_id:
                    found.append(str(item_id))
    return found


def _pull_ids(blob, keys):
    if not isinstance(blob, dict):
        return []
    found = []
    for key in keys:
        if key in blob:
            found.extend(_id_list(blob.get(key)))
    props = _maybe_json(blob.get("properties"))
    if isinstance(props, dict):
        for key in keys:
            if key in props:
                found.extend(_id_list(props.get(key)))
    return found


def _privilege_parts(values):
    codes = []
    labels = []
    for value in values:
        if ":" in value and " " not in value:
            codes.append(value)
            labels.append(privilege_label(value))
        else:
            labels.append(value)
    return _unique(codes), _unique(labels)


def _extension_nodes(nodes):
    found = []
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        children = node.get("extensions") if isinstance(node.get("extensions"), list) else []
        if not children and node.get("isAppBundle") and isinstance(node.get("apps"), list):
            children = node["apps"]
        entitlements = node.get("entitlements") or []
        if children and (node.get("isAppBundle") or not entitlements):
            found.extend(_extension_nodes(children))
            continue
        if (node.get("title") or node.get("name") or entitlements):
            found.append(node)
    return found


def _is_editing_extension(name, entitlement):
    blob = _norm(name) + _norm(entitlement)
    return any(part in blob for part in ("advancedediting", "advediting", "utilitynetwork", "parcelfabric", "tracenetwork"))


def _is_pro_extension(listing_title, entitlement):
    if "arcgispro" not in _norm(listing_title):
        return False
    return _norm(entitlement) not in _PRO_CORE


def _keyword_text(listing):
    keywords = listing.get("typeKeywords") or []
    if isinstance(keywords, str):
        keywords = [keywords]
    return " ".join(str(item) for item in keywords)


def _keep_addon(listing, entitlement, spec_name):
    blob = " ".join([
        listing.get("title") or "",
        listing.get("type") or "",
        _keyword_text(listing),
        entitlement,
        spec_name,
    ])
    if "extension" in blob.lower():
        return True
    if _is_pro_extension(listing.get("title") or "", entitlement):
        return True
    return _is_editing_extension(listing.get("title") or "", entitlement) or _is_editing_extension(spec_name, entitlement)


def _pretty_entitlement(key):
    text = re.sub(r"N$", "", str(key or ""))
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text).replace("_", " ").strip()
    return text[:1].upper() + text[1:] if text else "Extension"


def _active_purchases(gis):
    try:
        res = gis._con.get("portals/self/purchases", {"status": "active"})
    except Exception:
        app.logger.warning("Could not read portal purchases", exc_info=True)
        return []
    if not isinstance(res, dict):
        return []
    now = time.time()
    items = []
    for key in ("purchases", "trials"):
        for purchase in res.get(key) or []:
            purchase = _plain(purchase)
            if not isinstance(purchase, dict):
                continue
            end = (purchase.get("provision") or {}).get("endDate", -1)
            end = _as_int(end)
            if end is None or end < 0 or end / 1000 >= now:
                items.append(purchase)
    return items


def _listing_assignments(gis, listing_id):
    start = 1
    seen = set()
    rows = []
    while start > 0 and start not in seen:
        seen.add(start)
        try:
            res = gis._con.get(
                f"content/listings/{listing_id}/userEntitlements",
                {"start": start, "num": 100},
            )
        except Exception:
            app.logger.warning("Could not read entitlements for %s", listing_id, exc_info=True)
            break
        if not isinstance(res, dict) or res.get("error"):
            break
        rows.extend(item for item in (res.get("userEntitlements") or []) if isinstance(item, dict))
        start = _as_int(res.get("nextStart")) or -1
    return rows


def _new_extension_group():
    return {
        "names": [],
        "description": "",
        "entitlement": "",
        "aliases": set(),
        "listing_id": "",
        "icon_item": "",
        "icon_file": "",
        "included": [],
        "explicit_types": [],
        "explicit_roles": [],
        "privilege_codes": [],
        "privilege_labels": [],
        "total": None,
        "unlimited": False,
        "pro": False,
        "editing": False,
        "transferable": False,
    }


def _remember_name(group, name):
    name = _text(name)
    if name and name not in group["names"]:
        group["names"].append(name)


def _remember_icon(group, item_id, thumbnail):
    thumb = str(thumbnail or "").strip()
    if thumb and not group["icon_file"]:
        group["icon_file"] = thumb
    if item_id and not group["icon_item"]:
        group["icon_item"] = item_id


def _absorb_requirements(group, blob):
    group["explicit_types"] = _unique(group["explicit_types"] + _pull_ids(blob, _TYPE_KEYS))
    group["explicit_roles"] = _unique(group["explicit_roles"] + _pull_ids(blob, _ROLE_KEYS))
    codes, labels = _privilege_parts(_pull_ids(blob, _PRIV_KEYS))
    group["privilege_codes"] = _unique(group["privilege_codes"] + codes)
    group["privilege_labels"] = _unique(group["privilege_labels"] + labels)
    if not group["description"]:
        group["description"] = _text((blob or {}).get("description") or (blob or {}).get("snippet") or "")[:2000]


def _find_group(groups, entitlement, title):
    entitlement_key = (entitlement or "").lower()
    title_key = _norm(title)
    for group in groups.values():
        if entitlement_key and entitlement_key in group["aliases"]:
            return group
        if title_key and title_key in group["aliases"]:
            return group
    return None


def _build_extensions(gis):
    try:
        user_types, roles = license_inventory(gis, detailed=True)
    except Exception:
        app.logger.warning("Could not read user types for extensions", exc_info=True)
        user_types, roles = [], []
    try:
        records = _license_records(gis)
    except Exception:
        app.logger.warning("Could not read license type records", exc_info=True)
        records = []
    type_names = {item["id"]: item["name"] for item in user_types}
    type_names.update(FALLBACK_USER_TYPES)
    org_type_ids = {item["id"] for item in user_types}
    role_names = {item["id"]: item["name"] for item in roles}
    role_names.update(BUILTIN_ROLES)
    role_codes = {item["id"]: set(item.get("privilege_codes") or []) for item in roles}
    pro_types = [
        item["id"]
        for item in user_types
        if any("arcgis pro" in str(app_name).lower() for app_name in (item.get("included_apps") or []))
    ]

    groups = {}
    for record in records:
        type_id = record.get("id") or ""
        for node in _extension_nodes(record.get("extensions")):
            node = _plain(node)
            entitlements = node.get("entitlements") or []
            if isinstance(entitlements, str):
                entitlements = [entitlements]
            entitlements = [str(item) for item in entitlements if item]
            title = node.get("title") or node.get("name") or (entitlements[0] if entitlements else "")
            key = "ent:" + entitlements[0].lower() if entitlements else "name:" + _norm(title)
            group = groups.get(key) or _new_extension_group()
            groups[key] = group
            _remember_name(group, title)
            if entitlements and not group["entitlement"]:
                group["entitlement"] = entitlements[0]
            for entitlement in entitlements:
                group["aliases"].add(entitlement.lower())
            if title:
                group["aliases"].add(_norm(title))
            if type_id and type_id not in group["included"]:
                group["included"].append(type_id)
            _absorb_requirements(group, node)
            _remember_icon(group, _item_id(node.get("id")), node.get("thumbnail") or node.get("thumbnailUrl"))
            group["editing"] = group["editing"] or _is_editing_extension(title, group["entitlement"])

    for purchase in _active_purchases(gis):
        listing = purchase.get("listing") or {}
        provision = purchase.get("provision") or {}
        if not isinstance(listing, dict):
            continue
        entitlements = ((provision.get("orgEntitlements") or {}).get("entitlements") or {})
        if not isinstance(entitlements, dict):
            continue
        listing_id = str(listing.get("itemId") or provision.get("itemId") or "")
        for entitlement, spec in entitlements.items():
            spec_name = ""
            total = None
            if isinstance(spec, dict):
                spec_name = spec.get("name") or spec.get("title") or spec.get("label") or ""
                total = _as_int(spec.get("num") if "num" in spec else spec.get("max"))
            else:
                total = _as_int(spec)
            entitlement = str(entitlement)
            if not _keep_addon(listing, entitlement, spec_name):
                continue
            group = _find_group(groups, entitlement, spec_name or listing.get("title") or "")
            if group is None:
                key = "ent:" + entitlement.lower()
                group = _new_extension_group()
                groups[key] = group
            group["transferable"] = True
            group["listing_id"] = listing_id or group["listing_id"]
            if not group["entitlement"]:
                group["entitlement"] = entitlement
            group["aliases"].add(entitlement.lower())
            _remember_name(group, spec_name)
            if len(entitlements) == 1:
                _remember_name(group, listing.get("title"))
            else:
                _remember_name(group, spec_name or _pretty_entitlement(entitlement))
            if total is not None and total < 0:
                group["unlimited"] = True
            elif total is not None:
                group["total"] = total
            elif len(entitlements) == 1:
                max_users = _as_int((provision.get("orgEntitlements") or {}).get("maxUsers"))
                if max_users is not None and max_users < 0:
                    group["unlimited"] = True
                elif max_users is not None:
                    group["total"] = max_users
            _absorb_requirements(group, listing)
            _absorb_requirements(group, provision)
            _remember_icon(group, listing_id, listing.get("thumbnail") or listing.get("thumbnailUrl"))
            group["pro"] = group["pro"] or _is_pro_extension(listing.get("title") or "", entitlement)
            group["editing"] = group["editing"] or _is_editing_extension(spec_name or listing.get("title") or "", entitlement)
            if listing.get("title"):
                group["aliases"].add(_norm(listing.get("title") if len(entitlements) == 1 else spec_name))

    listings = {}
    extensions = []
    used_ids = set()
    for group in groups.values():
        name = next((item for item in group["names"] if _norm(item) not in _PRO_CORE), "") or _pretty_entitlement(group["entitlement"])
        if group["listing_id"] and group["listing_id"] not in listings:
            listings[group["listing_id"]] = _listing_assignments(gis, group["listing_id"])
        addon_assigned = 0
        if group["listing_id"] and group["entitlement"]:
            wanted = group["entitlement"].lower()
            for row in listings[group["listing_id"]]:
                raw = row.get("entitlements") or []
                if isinstance(raw, str):
                    raw = [raw]
                if any(str(item).lower() == wanted for item in raw):
                    addon_assigned += 1
        included_ids = [type_id for type_id in group["included"] if type_id]
        explicit_types = [type_id for type_id in group["explicit_types"] if type_id in org_type_ids]
        if explicit_types:
            compatible = _unique(explicit_types + included_ids)
            requirements_known = True
        elif group["pro"]:
            compatible = _unique(pro_types + included_ids)
            requirements_known = True
        elif group["editing"]:
            compatible = _unique([type_id for type_id in _EDITING_TYPE_IDS if type_id in org_type_ids] + included_ids)
            requirements_known = True
        else:
            compatible = list(included_ids)
            requirements_known = bool(compatible)
        extra_ids = [type_id for type_id in compatible if type_id not in included_ids]
        explicit_roles = [role_id for role_id in group["explicit_roles"] if role_id in role_names]
        if explicit_roles:
            role_ids = explicit_roles
            any_role = False
        elif group["privilege_codes"]:
            required = set(group["privilege_codes"])
            role_ids = [role["id"] for role in roles if required.issubset(role_codes.get(role["id"], set()))]
            any_role = False
        else:
            role_ids = []
            any_role = True
        base = _safe_id(group["entitlement"] or name)
        extension_id = base
        suffix = 2
        while extension_id in used_ids:
            extension_id = f"{base}-{suffix}"
            suffix += 1
        used_ids.add(extension_id)
        total = group["total"]
        remaining = None if total is None else max(total - addon_assigned, 0)
        included_members = sum(item.get("assigned") or 0 for item in user_types if item["id"] in included_ids)
        transferable = bool(group["transferable"] and group["listing_id"] and group["entitlement"])
        if not transferable:
            note = "Included with the user type. This is not a separate add-on, so it cannot be moved from one member to another."
        elif not requirements_known:
            note = (
                "The portal did not report which user types can hold this extension. "
                "Members who are not Viewers are shown as eligible, and the portal accepts or rejects the move."
            )
        elif not compatible:
            note = "No user type in this organization can hold this extension."
        else:
            note = ""
        extensions.append({
            "id": extension_id,
            "name": name,
            "description": group["description"],
            "transferable": transferable,
            "addon_assigned": addon_assigned,
            "addon_total": total,
            "addon_remaining": remaining,
            "unlimited": bool(group["unlimited"] and total is None),
            "included_members": included_members,
            "included_user_types": [{"id": type_id, "name": type_names.get(type_id, type_id)} for type_id in included_ids],
            "eligible_user_types": [{"id": type_id, "name": type_names.get(type_id, type_id)} for type_id in extra_ids],
            "roles": [{"id": role_id, "name": role_names.get(role_id, role_id)} for role_id in role_ids],
            "any_role": any_role,
            "privileges": group["privilege_labels"],
            "note": note,
            "requirements_known": requirements_known,
            "listing_id": group["listing_id"],
            "entitlement": group["entitlement"],
            "included_ids": included_ids,
            "compatible_ids": compatible,
            "role_ids": role_ids,
            "icon_item": group["icon_item"],
            "icon_file": group["icon_file"] if group["icon_item"] or str(group["icon_file"]).startswith("http") else "",
        })
    extensions.sort(key=lambda item: item["name"].lower())
    return {"extensions": extensions, "listings": listings}


def _item_id(value):
    text = str(value or "")
    return text if re.fullmatch(r"[0-9a-fA-F]{32}", text) else ""


def _cached_extensions(gis):
    portal = session.get("portal_url") or ""
    now = time.monotonic()
    hit = _extension_cache.get(portal)
    if hit and now - hit[0] < _OWNED_TTL:
        return hit[1]
    data = _build_extensions(gis)
    _extension_cache[portal] = (now, data)
    return data


def _public_extension(item):
    icon = f"/api/extensions/{item['id']}/icon" if item.get("icon_file") else None
    return {
        "id": item["id"],
        "name": item["name"],
        "description": item["description"],
        "icon": icon,
        "transferable": item["transferable"],
        "addon_assigned": item["addon_assigned"],
        "addon_total": item["addon_total"],
        "addon_remaining": item["addon_remaining"],
        "unlimited": item["unlimited"],
        "included_members": item["included_members"],
        "included_user_types": item["included_user_types"],
        "eligible_user_types": item["eligible_user_types"],
        "roles": item["roles"],
        "any_role": item["any_role"],
        "privileges": item["privileges"],
        "note": item["note"],
        "requirements_known": item["requirements_known"],
    }


def _find_extension(gis, extension_id):
    data = _cached_extensions(gis)
    for item in data["extensions"]:
        if item["id"] == extension_id:
            return item, data
    return None, data


def _cached_people(gis, additional_usernames=()):
    people = {person["username"].lower(): person for person in org_people(gis)}
    for username in additional_usernames:
        key = str(username or "").strip().lower()
        if key and key not in people:
            person = find_member(gis, username)
            if person:
                people[key] = person
    return sorted(people.values(), key=lambda item: (item.get("full_name") or item["username"]).lower())


def _row_entitlements(row):
    raw = row.get("entitlements") or []
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.split(",") if part.strip()]
    return [str(item) for item in raw if item]


def _extension_users(gis, extension_id):
    ext, data = _find_extension(gis, extension_id)
    if ext is None:
        return None
    listing_rows = data["listings"].get(ext["listing_id"], []) if ext.get("listing_id") else []
    wanted = (ext.get("entitlement") or "").lower()
    addon = {}
    for row in listing_rows:
        username = str(row.get("username") or "").strip()
        if username and any(item.lower() == wanted for item in _row_entitlements(row)):
            addon[username.lower()] = username
    people = _cached_people(gis, addon.values())
    included_ids = set(ext["included_ids"])
    compatible_ids = set(ext["compatible_ids"])
    role_ids = set(ext["role_ids"])
    holders = []
    eligible = []
    seen = set()
    for person in people:
        key = person["username"].lower()
        seen.add(key)
        has_addon = key in addon
        has_included = person.get("user_type_id") in included_ids
        if has_addon or has_included:
            holders.append({**person, "has_addon": has_addon})
            continue
        if not ext["transferable"]:
            continue
        type_id = person.get("user_type_id") or ""
        if ext["requirements_known"]:
            type_ok = type_id in compatible_ids
        else:
            type_ok = not type_id or type_id.lower() not in VIEWER_TYPE_IDS
        role_ok = ext["any_role"] or person.get("role_id") in role_ids
        if type_ok and role_ok:
            eligible.append(person)
    for key, username in addon.items():
        if key in seen:
            continue
        holders.append({
            "id": username,
            "username": username,
            "full_name": "",
            "user_type_id": "",
            "user_type": "—",
            "role_id": "",
            "role": "—",
            "has_addon": True,
        })
    holders.sort(key=lambda item: (item.get("full_name") or item["username"]).lower())
    eligible.sort(key=lambda item: (item.get("full_name") or item["username"]).lower())
    return {"extension": _public_extension(ext), "holders": holders, "eligible": eligible}


def _set_entitlements(gis, listing_id, username, entitlements):
    res = gis._con.post(
        f"content/listings/{listing_id}/provisionUserEntitlements",
        {
            "userEntitlements": {"users": [username], "entitlements": list(entitlements)},
            "suppressCustomerEmail": True,
        },
    )
    if isinstance(res, dict) and res.get("success") is False:
        raise RuntimeError("The portal rejected the license change.")
    return res


def _portal_message(exc):
    text = str(exc).strip() or "The portal rejected the license change."
    return text.split("\n")[0][:500]


def _transfer_extension(gis, extension_id, source_name, target_name):
    ext, _data = _find_extension(gis, extension_id)
    if ext is None:
        return None, ("No extension with that id.", 404)
    if not ext["transferable"]:
        return None, ("This extension is included with the user type and cannot be moved.", 400)
    source_name = (source_name or "").strip()
    target_name = (target_name or "").strip()
    if not source_name or not target_name:
        return None, ("Choose a member on each side.", 400)
    if source_name.lower() == target_name.lower():
        return None, ("Choose two different members.", 400)
    current = _extension_users(gis, extension_id)
    source = next((item for item in current["holders"] if item["username"].lower() == source_name.lower()), None)
    target = next((item for item in current["eligible"] if item["username"].lower() == target_name.lower()), None)
    if source is None or not source.get("has_addon"):
        return None, ("The member on the left has this extension through a user type, so it cannot be moved.", 400)
    if target is None:
        return None, ("The member on the right cannot receive this extension.", 400)
    listing_id = ext["listing_id"]
    rows = _listing_assignments(gis, listing_id)
    wanted = ext["entitlement"].lower()

    def current_for(username):
        for row in rows:
            if str(row.get("username") or "").lower() == username.lower():
                return _row_entitlements(row)
        return []

    source_ents = current_for(source["username"])
    match = next((item for item in source_ents if item.lower() == wanted), None)
    if match is None:
        return None, ("That member does not have this add-on assigned.", 400)
    target_ents = current_for(target["username"])
    if any(item.lower() == wanted for item in target_ents):
        return None, ("That member already has this add-on.", 400)
    remaining = [item for item in source_ents if item != match]
    try:
        _set_entitlements(gis, listing_id, source["username"], remaining)
    except Exception as exc:
        return None, (f"Could not remove the extension. {_portal_message(exc)}", 502)
    try:
        _set_entitlements(gis, listing_id, target["username"], target_ents + [match])
    except Exception as exc:
        restored = True
        try:
            _set_entitlements(gis, listing_id, source["username"], source_ents)
        except Exception:
            restored = False
            app.logger.warning("Could not restore %s after a failed extension move", source["username"], exc_info=True)
        _forget_extensions()
        if restored:
            return None, (f"Could not assign the extension. It is still with {source['username']}. {_portal_message(exc)}", 502)
        log_activity(
            "extension_transfer",
            f"{(_actor()['actor_username'] or 'Someone')} removed {ext['name']} from {source['username']}. It could not be assigned to {target['username']}.",
            target_username=target["username"],
            details={
                "what": ext["name"],
                "extension_id": extension_id,
                "extension_name": ext["name"],
                "from": source["username"],
                "to": target["username"],
                "from_username": source["username"],
                "from_name": source.get("full_name") or "",
                "to_username": target["username"],
                "to_name": target.get("full_name") or "",
                "outcome": "partial",
            },
        )
        return None, (f"The extension was removed from {source['username']} and could not be assigned to {target['username']}. {_portal_message(exc)}", 502)
    _forget_extensions()
    payload = _extension_users(gis, extension_id)
    payload["ok"] = True
    payload["message"] = f"Moved {ext['name']} from {source['username']} to {target['username']}."
    return payload, None


def _assign_extension(gis, extension_id, username):
    ext, _data = _find_extension(gis, extension_id)
    if ext is None:
        return None, ("No extension with that id.", 404)
    if not ext["transferable"]:
        return None, ("This extension is included with the user type and cannot be assigned on its own.", 400)
    username = (username or "").strip()
    if not username:
        return None, ("Choose a member.", 400)
    if not ext["unlimited"] and ext["addon_remaining"] == 0:
        return None, ("No licenses remain for this extension.", 400)
    current = _extension_users(gis, extension_id)
    target = next((item for item in current["eligible"] if item["username"].lower() == username.lower()), None)
    if target is None:
        return None, ("That member cannot receive this extension.", 400)
    listing_id = ext["listing_id"]
    rows = _listing_assignments(gis, listing_id)
    wanted = ext["entitlement"].lower()
    existing = []
    for row in rows:
        if str(row.get("username") or "").lower() == target["username"].lower():
            existing = _row_entitlements(row)
            break
    if any(item.lower() == wanted for item in existing):
        return None, ("That member already has this add-on.", 400)
    try:
        _set_entitlements(gis, listing_id, target["username"], existing + [ext["entitlement"]])
    except Exception as exc:
        _forget_extensions()
        return None, (f"Could not assign the extension. {_portal_message(exc)}", 502)
    _forget_extensions()
    payload = _extension_users(gis, extension_id)
    payload["ok"] = True
    payload["message"] = f"Added {ext['name']} to {target['username']}."
    return payload, None


def _extension_icon(gis, item):
    thumb = item.get("icon_file") or ""
    item_id = item.get("icon_item") or ""
    if not thumb:
        return None
    if thumb.startswith("http://") or thumb.startswith("https://"):
        urls = [thumb]
    else:
        relative = thumb.lstrip("/")
        urls = []
        if item_id:
            root = gis._portal.resturl
            urls.append(f"{root}content/items/{item_id}/info/{relative}")
            urls.append(f"{root}content/listings/{item_id}/info/{relative}")
    token = getattr(gis._con, "token", None)
    for url in urls:
        try:
            resp = gis._con._session.get(url, params={"token": token} if token else None, timeout=30, stream=False)
        except Exception:
            app.logger.warning("Could not download extension icon %s", url, exc_info=True)
            continue
        content = resp.content or b""
        kind = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if resp.status_code != 200 or not content:
            continue
        if kind.startswith("image/"):
            return content, kind
        if content.startswith(b"\x89PNG"):
            return content, "image/png"
        if content.startswith(b"\xff\xd8"):
            return content, "image/jpeg"
        if content.startswith(b"GIF8"):
            return content, "image/gif"
        if content[8:12] == b"WEBP":
            return content, "image/webp"
    return None


@app.route("/api/extensions")
def api_extensions():
    gis, error = require_manager()
    if error is not None:
        return error
    try:
        data = _cached_extensions(gis)
    except Exception as exc:
        return jsonify({"error": f"Could not load extensions. {exc}"}), 502
    return jsonify({"extensions": [_public_extension(item) for item in data["extensions"]]})


@app.route("/api/extensions/<extension_id>/users")
def api_extension_users(extension_id):
    gis, error = require_manager()
    if error is not None:
        return error
    try:
        payload = _extension_users(gis, extension_id)
    except Exception as exc:
        return jsonify({"error": f"Could not load members for this extension. {exc}"}), 502
    if payload is None:
        return jsonify({"error": "No extension with that id."}), 404
    return jsonify(payload)


@app.route("/api/extensions/<extension_id>/transfer", methods=["POST"])
def api_extension_transfer(extension_id):
    gis, error = require_manager()
    if error is not None:
        return error
    body = _body()
    try:
        payload, failure = _transfer_extension(gis, extension_id, body.get("source"), body.get("target"))
    except Exception as exc:
        return jsonify({"error": f"Could not move the extension. {exc}"}), 502
    if failure is not None:
        message, status = failure
        return jsonify({"error": message}), status
    extension = (payload or {}).get("extension") or {}
    source_name = body.get("source") or ""
    target_name = body.get("target") or ""
    actor_name = _actor()["actor_username"] or "Someone"
    log_activity(
        "extension_transfer",
        f"{actor_name} moved {extension.get('name') or extension_id} from {source_name} to {target_name}.",
        target_username=target_name,
        details={
            "what": extension.get("name") or extension_id,
            "extension_id": extension_id,
            "extension_name": extension.get("name") or extension_id,
            "from": source_name,
            "to": target_name,
            "from_username": source_name,
            "to_username": target_name,
            "outcome": "success",
        },
    )
    return jsonify(payload)


@app.route("/api/extensions/<extension_id>/assign", methods=["POST"])
def api_extension_assign(extension_id):
    gis, error = require_manager()
    if error is not None:
        return error
    body = _body()
    try:
        payload, failure = _assign_extension(gis, extension_id, body.get("username"))
    except Exception as exc:
        return jsonify({"error": f"Could not assign the extension. {exc}"}), 502
    if failure is not None:
        message, status = failure
        return jsonify({"error": message}), status
    extension = (payload or {}).get("extension") or {}
    target_name = body.get("username") or ""
    actor_name = _actor()["actor_username"] or "Someone"
    log_activity(
        "extension_assign",
        f"{actor_name} assigned {extension.get('name') or extension_id} to {target_name}.",
        target_username=target_name,
        details={
            "what": extension.get("name") or extension_id,
            "extension_id": extension_id,
            "extension_name": extension.get("name") or extension_id,
            "from": "Available licenses",
            "to": target_name,
            "from_name": "Available licenses",
            "to_username": target_name,
            "outcome": "success",
        },
    )
    return jsonify(payload)


@app.route("/api/extensions/<extension_id>/icon")
def api_extension_icon(extension_id):
    gis, error = require_manager()
    if error is not None:
        return error
    try:
        item, _data = _find_extension(gis, extension_id)
    except Exception as exc:
        return jsonify({"error": f"Could not load extensions. {exc}"}), 502
    if item is None:
        return jsonify({"error": "No extension with that id."}), 404
    portal = session.get("portal_url") or ""
    cache_key = (portal, extension_id)
    now = time.monotonic()
    hit = _icon_cache.get(cache_key)
    if hit and now - hit[0] < _OWNED_TTL:
        content, kind = hit[1]
    else:
        loaded = _extension_icon(gis, item)
        if loaded is None:
            return jsonify({"error": "This extension has no icon."}), 404
        content, kind = loaded
        _icon_cache[cache_key] = (now, (content, kind))
    return Response(content, mimetype=kind)


@app.route("/api/catalog")
def api_catalog():
    gis, error = require_manager()
    if error is not None:
        return error
    try:
        user_types, roles = license_inventory(gis, detailed=True)
    except Exception as exc:
        return jsonify({"error": f"Could not load user types and roles. {exc}"}), 502
    return jsonify({"user_types": user_types, "roles": roles})


@app.route("/api/history")
def api_history():
    gis, error = require_requester_or_admin()
    if error is not None:
        return error
    try:
        limit = int(request.args.get("limit") or 100)
    except ValueError:
        limit = 100
    try:
        offset = int(request.args.get("offset") or 0)
    except ValueError:
        offset = 0
    action = (request.args.get("action") or "").strip() or None
    app_role = current_app_role()
    actor = None
    if app_role == "requester":
        actor = session.get("username") or (session.get("summary") or {}).get("username") or ""
        if not actor:
            return jsonify({"error": "Could not determine the signed-in user."}), 400
    try:
        payload = list_activity(limit=limit, offset=offset, action=action, actor_username=actor)
        payload["logins_last_week"] = login_counts_last_week(actor_username=actor)
        payload["scope"] = "self" if actor else "organization"
    except Exception as exc:
        return jsonify({"error": f"Could not load activity history. {exc}"}), 503
    return jsonify(payload)


_LICENSE_ACTIVITY_TABS = (
    {
        "id": "professional_plus",
        "label": "Professional Plus",
        "type_ids": {"gisprofessionaladvut"},
        "name_tokens": ("professional plus",),
    },
    {
        "id": "professional",
        "label": "Professional",
        "type_ids": {"gisprofessionalstdut"},
        "name_tokens": ("professional",),
    },
    {
        "id": "creator",
        "label": "Creator",
        "type_ids": {"creatorut", "advancedut"},
        "name_tokens": ("creator",),
    },
)


def _matches_license_tab(person, tab):
    type_id = str(person.get("user_type_id") or "").strip().lower()
    if type_id in tab["type_ids"]:
        return True
    name = str(person.get("user_type") or "").strip().lower()
    if not name:
        return False
    # Avoid treating "Professional Plus" as plain Professional.
    if tab["id"] == "professional":
        if "plus" in name:
            return False
        return name == "professional" or name.endswith(" professional")
    return any(token == name or token in name for token in tab["name_tokens"])


@app.route("/api/license-activity")
def api_license_activity():
    """Members by license type, split by portal sign-in in the last 7 days."""
    gis, error = require_signed_in_user()
    if error is not None:
        return error
    try:
        people = org_people(gis)
    except Exception as exc:
        return jsonify({"error": f"Could not load organization members. {exc}"}), 502
    days = 7
    cutoff = int(time.time() * 1000) - days * 24 * 60 * 60 * 1000
    tabs = []
    for tab in _LICENSE_ACTIVITY_TABS:
        matched = [person for person in people if _matches_license_tab(person, tab)]
        matched.sort(key=lambda item: ((item.get("full_name") or item["username"]).lower(), item["username"].lower()))
        active = []
        inactive = []
        for person in matched:
            last_login = person.get("last_login")
            row = {
                **person,
                "last_login_at": _login_iso(last_login),
            }
            if last_login and last_login >= cutoff:
                active.append(row)
            else:
                inactive.append(row)
        active.sort(key=lambda item: (-(item.get("last_login") or 0), (item.get("full_name") or item["username"]).lower()))
        tabs.append(
            {
                "id": tab["id"],
                "label": tab["label"],
                "active": active,
                "inactive": inactive,
                "active_count": len(active),
                "inactive_count": len(inactive),
                "total": len(matched),
            }
        )
    return jsonify({
        "days": days,
        "source": "portal",
        "tabs": tabs,
    })


@app.route("/api/requests", methods=["POST"])
def api_requests():
    gis, error = require_requester_or_admin()
    if error is not None:
        return error
    body = _body()
    subject = (body.get("subject") or "").strip()
    message = (body.get("message") or "").strip()
    category = (body.get("category") or "other").strip().lower()
    allowed = {"role", "user_type", "items", "groups", "extensions", "other"}
    if category not in allowed:
        category = "other"
    if not subject or not message:
        return jsonify({"error": "Enter a subject and message."}), 400
    if len(subject) > 200:
        return jsonify({"error": "Keep the subject under 200 characters."}), 400
    if len(message) > 5000:
        return jsonify({"error": "Keep the message under 5000 characters."}), 400
    summary = session.get("summary") or {}
    username = summary.get("username") or session.get("username") or ""
    full_name = summary.get("full_name") or username
    reply_to = (body.get("email") or session.get("email") or "").strip()
    labels = {
        "role": "Role change",
        "user_type": "User type change",
        "items": "Item ownership",
        "groups": "Group ownership",
        "extensions": "Extensions / licenses",
        "other": "Other request",
    }
    category_label = labels[category]
    mail_body = (
        f"Workspace request from {full_name} ({username})\n"
        f"Organization: {session.get('organization') or '—'}\n"
        f"Portal: {session.get('portal_url') or '—'}\n"
        f"Category: {category_label}\n"
        f"Reply-to: {reply_to or '—'}\n"
        f"\n"
        f"Subject: {subject}\n"
        f"\n"
        f"{message}\n"
    )
    try:
        sent = send_admin_email(f"[Workspace] {subject}", mail_body, reply_to=reply_to)
    except Exception as exc:
        return jsonify({"error": f"Could not send the request email. {exc}"}), 503
    log_activity(
        "admin_request",
        f"{username} sent a request to the admin: {subject}",
        target_username=username,
        details={
            "what": subject,
            "category": category,
            "category_label": category_label,
            "subject": subject,
            "message": message,
            "email": reply_to,
            "from": username,
            "from_username": username,
            "from_name": full_name,
            "to": sent.get("to") or "",
            "to_name": sent.get("to") or "Administrator",
            "admin_email": sent.get("to") or "",
            "outcome": "success",
        },
    )
    return jsonify({
        "ok": True,
        "message": f"Request sent to {sent.get('to') or 'the administrator'}.",
    })


def _ownership_response(gis, kind):
    context = _ownership_lookup(gis)
    owner = context["owner"]
    if owner:
        records = list_owned_items(gis, owner["username"]) if kind == "items" else list_owned_groups(gis, owner["username"])
        if kind == "items":
            _attach_rollback(gis, records)
    else:
        records = []
    return {**context, "records": records}


@app.route("/api/items", methods=["GET", "POST"])
def api_items():
    gis, error = require_manager()
    if error is not None:
        return error
    if request.method == "POST":
        context = _ownership_lookup(gis)
        owner = context["owner"]
        target = context["target"]
        selected = _ids()
        if not owner:
            return jsonify({"error": f"No member named {context['owner_query']}."}), 404
        if context["same_user"]:
            return jsonify({"error": "The new user must be different from the old user."}), 400
        if not target:
            return jsonify({"error": f"No member named {context['target_query']}."}), 404
        if not selected:
            return jsonify({"error": "Select at least one item."}), 400
        moved, failed = reassign_items(gis, selected, target["username"], owner["username"])
        _forget_owned(owner["username"])
        _forget_owned(target["username"])
        message, category = _move_message("item", moved, failed, target["username"])
        if moved or failed:
            log_transfer("item_reassign", "item", moved, owner, target, failed)
        payload = _ownership_response(gis, "items")
        payload["message"] = message
        payload["ok"] = category == "success"
        return jsonify(payload)
    return jsonify(_ownership_response(gis, "items"))


@app.route("/api/items/rollback", methods=["POST"])
def api_items_rollback():
    gis, error = require_manager()
    if error is not None:
        return error
    body = _body()
    owner_query = (body.get("owner") or "").strip()
    selected = _ids()
    if not owner_query:
        return jsonify({"error": "Choose the member who currently owns the items."}), 400
    owner = find_member(gis, owner_query)
    if owner is None:
        return jsonify({"error": f"No member named {owner_query}."}), 404
    if not selected:
        return jsonify({"error": "Select at least one item."}), 400
    moved, failed, returned_to = rollback_items(gis, selected, owner["username"])
    _forget_owned(owner["username"])
    for username in returned_to:
        _forget_owned(username)
    if moved and not failed:
        targets = ", ".join(returned_to)
        noun = "item" if len(moved) == 1 else "items"
        message = f"Rolled back {len(moved)} {noun} to {targets}."
        category = "success"
    elif moved and failed:
        message = f"Rolled back {len(moved)}. Could not roll back {len(failed)}: {'; '.join(failed)}"
        category = "error"
    elif failed:
        message = f"Could not roll back items. {'; '.join(failed)}"
        category = "error"
    else:
        message = "Select at least one item."
        category = "error"
    if moved or failed:
        actor_name = _actor()["actor_username"] or "Someone"
        phrase = _title_phrase(moved, "item")
        returned = ", ".join(returned_to)
        if moved and not failed:
            summary = f"{actor_name} rolled back {phrase} from {owner['username']} to {returned}."
            outcome = "success"
        elif moved:
            summary = f"{actor_name} rolled back {phrase} from {owner['username']} to {returned}. {len(failed)} failed."
            outcome = "partial"
        else:
            summary = f"{actor_name} could not roll back items from {owner['username']}."
            outcome = "failed"
        log_activity(
            "item_rollback",
            summary,
            target_username=returned,
            details={
                "what": phrase or "item rollback failed",
                "from": owner["username"],
                "to": returned_to,
                "from_username": owner["username"],
                "from_name": owner.get("full_name") or "",
                "to_username": returned,
                "items": moved,
                "failed": failed,
                "outcome": outcome,
            },
        )
    payload = _ownership_response(gis, "items")
    payload["message"] = message
    payload["ok"] = category == "success"
    return jsonify(payload)


@app.route("/api/items/recipients")
def api_item_recipients():
    gis, error = require_manager()
    if error is not None:
        return error
    owner_query = (request.args.get("owner") or "").strip()
    selected = [value for value in (request.args.get("ids") or "").split(",") if value.strip()]
    if not owner_query:
        return jsonify({"error": "Choose the member who currently owns the items."}), 400
    owner = find_member(gis, owner_query)
    if owner is None:
        return jsonify({"error": f"No member named {owner_query}."}), 404
    if not selected:
        return jsonify({"groups": [], "managers": [], "members": []})
    try:
        payload = item_group_recipients(gis, owner["username"], selected)
    except Exception as exc:
        return jsonify({"error": f"Could not load group membership. {exc}"}), 502
    return jsonify(payload)


@app.route("/api/groups", methods=["GET", "POST"])
def api_groups():
    gis, error = require_manager()
    if error is not None:
        return error
    if request.method == "POST":
        context = _ownership_lookup(gis)
        owner = context["owner"]
        target = context["target"]
        selected = _ids()
        if not owner:
            return jsonify({"error": f"No member named {context['owner_query']}."}), 404
        if context["same_user"]:
            return jsonify({"error": "The new user must be different from the old user."}), 400
        if not target:
            return jsonify({"error": f"No member named {context['target_query']}."}), 404
        if not selected:
            return jsonify({"error": "Select at least one group."}), 400
        moved, failed = reassign_groups(gis, selected, target["username"])
        _forget_owned(owner["username"])
        _forget_owned(target["username"])
        message, category = _move_message("group", moved, failed, target["username"])
        if moved or failed:
            log_transfer("group_reassign", "group", moved, owner, target, failed)
        payload = _ownership_response(gis, "groups")
        payload["message"] = message
        payload["ok"] = category == "success"
        return jsonify(payload)
    return jsonify(_ownership_response(gis, "groups"))


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def spa(path):
    asset = _DIST / path
    if path and asset.is_file():
        return send_from_directory(_DIST, path)
    index = _DIST / "index.html"
    if index.is_file():
        return send_from_directory(_DIST, "index.html")
    return jsonify({"error": "The web app has not been built."}), 503


if __name__ == "__main__":
    app.run(debug=True)
