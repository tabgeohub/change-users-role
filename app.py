"""ArcGIS organization dashboard: members, licenses, and ownership."""

import os
import re
import time
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory, session
from arcgis.gis import GIS

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "upgrade-users-local")

# Passwords and portal connections stay in this process.
_passwords = {}
_gis_cache = {}
_inventory_cache = {}
_owned_cache = {}
_INVENTORY_TTL = 300
_OWNED_TTL = 45
_DIST = Path(__file__).resolve().parent / "web" / "dist"

BUILTIN_ROLES = {
    "org_admin": "Administrator",
    "org_publisher": "Publisher",
    "org_user": "User",
}

BUILTIN_ROLE_DESCRIPTIONS = {
    "org_admin": "Manages the organization, members, content, and settings.",
    "org_publisher": "Creates and publishes content, and can manage groups.",
    "org_user": "Uses maps and apps shared with the organization, and can create content when the user type allows it.",
}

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


def remember_login(url, username, password):
    portal = (url or "").strip() or "https://www.arcgis.com"
    username = username.strip()
    session["signed_in"] = True
    session["portal_url"] = portal
    session["username"] = username
    _passwords[(portal, username)] = password


def credentials_from_session():
    load_env_file()
    if session.get("signed_in"):
        portal = session.get("portal_url")
        username = session.get("username")
        password = _passwords.get((portal, username))
        if password:
            return portal, username, password
    env_user = os.environ.get("ARCGIS_USERNAME", "").strip()
    env_password = os.environ.get("ARCGIS_PASSWORD", "")
    if env_user and env_password:
        portal = os.environ.get("ARCGIS_URL") or "https://www.arcgis.com"
        remember_login(portal, env_user, env_password)
        return portal, env_user, env_password
    return None


def current_gis():
    found = credentials_from_session()
    if not found:
        return None
    portal, username, password = found
    key = (portal, username)
    cached = _gis_cache.get(key)
    if cached is not None:
        return cached
    gis = connect(portal, username, password)
    _gis_cache[key] = gis
    return gis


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
    if isinstance(raw, dict):
        raw = raw.get("privileges") or []
    if isinstance(raw, str):
        raw = [raw]
    if raw is None:
        return []
    return _unique(code for code in raw if isinstance(code, str))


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
    try:
        role_objects = list(gis.users.roles.all())
    except Exception:
        role_objects = []
    privilege_lists = {}
    if detailed:
        for role in role_objects:
            role_id = getattr(role, "role_id", None)
            if role_id:
                privilege_lists[role_id] = _privilege_codes(role)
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

    for role in role_objects:
        role_id = getattr(role, "role_id", None)
        role_name = getattr(role, "name", None)
        if not role_id or not role_name:
            continue
        seen_roles.add(role_id)
        try:
            description = (getattr(role, "description", None) or "").strip()
        except Exception:
            description = ""
        roles.append(
            role_row(
                role_id,
                role_name,
                description or BUILTIN_ROLE_DESCRIPTIONS.get(role_id, ""),
                assigned_roles.get(role_id, 0),
            )
        )
    if not role_objects:
        for role_id, name in BUILTIN_ROLES.items():
            if role_id in seen_roles:
                continue
            roles.append(
                role_row(role_id, name, BUILTIN_ROLE_DESCRIPTIONS.get(role_id, ""), assigned_roles.get(role_id, 0))
            )
    for role_id, used in assigned_roles.items():
        if role_id in seen_roles or role_id in BUILTIN_ROLES:
            continue
        roles.append(role_row(role_id, role_id, "", used))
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


def _search_clause(text):
    token = re.sub(r"\s+", " ", re.sub(r"[^\w.@+\- ]", " ", text, flags=re.UNICODE)).strip()
    if not token:
        return ""
    quoted = '"' + token.replace('"', "") + '"'
    parts = [
        f"username:{quoted}",
        f"fullname:{quoted}",
        f"firstname:{quoted}",
        f"lastname:{quoted}",
    ]
    if " " not in token:
        parts.append(f"username:{token}*")
        parts.append(f"fullname:{token}*")
    return "(" + " OR ".join(parts) + ")"


def _option_matches(item, text):
    needle = text.lower()
    name = (item.get("name") or "").lower()
    item_id = str(item.get("id") or "").lower()
    if needle == item_id or needle == name:
        return True
    return len(needle) >= 2 and (needle in name or item_id.startswith(needle))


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


def _person_from_dict(record, type_names, role_names):
    username = str(record.get("username") or "").strip()
    if not username:
        return None
    type_id = record.get("userLicenseTypeId") or ""
    role_id = record.get("roleId") or record.get("role") or ""
    return {
        "id": record.get("id") or username,
        "username": username,
        "full_name": record.get("fullName") or record.get("fullname") or "",
        "user_type_id": type_id,
        "user_type": type_names.get(type_id) or FALLBACK_USER_TYPES.get(type_id, type_id or "—"),
        "role_id": role_id,
        "role": role_names.get(role_id) or BUILTIN_ROLES.get(role_id, role_id or "—"),
    }


def search_members(gis, text):
    """Members whose username, id, name, user type, or role matches the text."""
    text = (text or "").strip()
    if not text:
        return [], False
    try:
        user_types, roles = license_inventory(gis, detailed=False)
    except Exception:
        user_types, roles = [], []
    type_names = {item["id"]: item["name"] for item in user_types}
    type_names.update(FALLBACK_USER_TYPES)
    role_names = {item["id"]: item["name"] for item in roles}
    role_names.update(BUILTIN_ROLES)
    found = {}
    truncated = False

    def add(record, type_id="", role_id=""):
        if not isinstance(record, dict):
            return
        if type_id and not record.get("userLicenseTypeId"):
            record = {**record, "userLicenseTypeId": type_id}
        if role_id and not (record.get("roleId") or record.get("role")):
            record = {**record, "roleId": role_id}
        person = _person_from_dict(record, type_names, role_names)
        if person:
            found[person["username"].lower()] = person

    exact = find_member(gis, text)
    if exact:
        found[exact["username"].lower()] = exact
    clause = _search_clause(text)
    if clause:
        try:
            rows, hit_limit = _user_pages(gis, clause)
            truncated = truncated or hit_limit
            for row in rows:
                add(row)
        except Exception:
            app.logger.warning("Member text search failed for %s", text, exc_info=True)
    for item in user_types:
        if _SEARCH_LIMIT >= 0 and len(found) >= _SEARCH_LIMIT:
            truncated = True
            break
        if not _option_matches(item, text):
            continue
        try:
            rows, hit_limit = _user_pages(gis, "", user_type=item["id"])
            truncated = truncated or hit_limit
            for row in rows:
                add(row, type_id=item["id"])
        except Exception:
            app.logger.warning("Member type search failed for %s", item["id"], exc_info=True)
    for item in roles:
        if _SEARCH_LIMIT >= 0 and len(found) >= _SEARCH_LIMIT:
            truncated = True
            break
        if not _option_matches(item, text):
            continue
        try:
            rows, hit_limit = _user_pages(gis, "", role=item["id"])
            truncated = truncated or hit_limit
            for row in rows:
                add(row, role_id=item["id"])
        except Exception:
            app.logger.warning("Member role search failed for %s", item["id"], exc_info=True)
    people = sorted(found.values(), key=lambda person: ((person["full_name"] or person["username"]).lower(), person["username"].lower()))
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
            }
        )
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
    try:
        user = gis.users.get(username)
    except Exception:
        return None
    if user is None or not getattr(user, "username", None):
        return None
    if not member_in_org(gis, user):
        return None
    return member_brief(user)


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


def _forget_inventory():
    portal = session.get("portal_url")
    account = session.get("username")
    for key in list(_inventory_cache):
        if key[0] == portal and key[1] == account:
            _inventory_cache.pop(key, None)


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
        }
    )


def list_owned_items(gis, username):
    def load():
        rows = []
        seen = set()
        try:
            folders = []
            for index, page in enumerate(_content_pages(gis, username)):
                if index == 0:
                    folders = [folder for folder in (page.get("folders") or []) if isinstance(folder, dict)]
                for item in page.get("items") or []:
                    _add_item(rows, seen, item, "Root")
            for folder in folders:
                folder_id = folder.get("id")
                if not folder_id:
                    continue
                folder_name = folder.get("title") or folder.get("name") or "Folder"
                for page in _content_pages(gis, username, folder_id):
                    for item in page.get("items") or []:
                        _add_item(rows, seen, item, folder_name)
        except Exception:
            app.logger.warning("Content paging failed for %s", username, exc_info=True)
            if not rows:
                try:
                    found = gis.content.search(query=_owner_query(username), max_items=10000) or []
                except Exception:
                    found = []
                for item in found:
                    _add_item(
                        rows,
                        seen,
                        {
                            "id": getattr(item, "id", None),
                            "title": getattr(item, "title", None),
                            "type": getattr(item, "type", None),
                        },
                        "Root",
                    )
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


def reassign_items(gis, item_ids, target, owner):
    moved = []
    failed = []
    for item_id in item_ids:
        title = item_id
        try:
            item = gis.content.get(item_id)
            if item is None:
                failed.append(f"{item_id}: item was not found")
                continue
            title = getattr(item, "title", None) or item_id
            item_owner = getattr(item, "owner", None) or owner
            # Reassign from the owner's root content path. Including the folder id
            # in that path makes ArcGIS reject the move with a 403.
            response = gis._con.post(
                f"content/users/{item_owner}/items/{item_id}/reassign",
                {"f": "json", "targetUsername": target, "targetFolderName": "/"},
            )
            if isinstance(response, dict) and response.get("success") is True:
                moved.append(title)
            else:
                failed.append(title)
        except Exception as exc:
            failed.append(f"{title}: {exc}")
    return moved, failed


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
        for role in gis.users.roles.all():
            if getattr(role, "role_id", None) == role_id:
                role_name = role.name or role_name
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


def remember_portal(gis, portal_url, username, password):
    viewer = signed_in_is_viewer(gis)
    session["is_viewer"] = viewer
    session["organization"] = org_title(gis)
    remember_login(portal_url, username, password)
    _gis_cache[(session["portal_url"], session["username"])] = gis
    return viewer


def _empty_session():
    return {
        "signed_in": False,
        "can_manage": False,
        "organization": "",
        "account": "",
        "full_name": "",
        "user_type": "",
        "role": "",
    }


def public_session(gis):
    if "is_viewer" not in session:
        session["is_viewer"] = signed_in_is_viewer(gis)
    if "organization" not in session:
        session["organization"] = org_title(gis)
    summary = session.get("summary")
    if not summary:
        summary = account_summary(gis)
        session["summary"] = {
            "username": summary.get("username") or "",
            "full_name": summary.get("full_name") or "",
            "user_type": summary.get("user_type") or "",
            "role": summary.get("role") or "",
        }
        summary = session["summary"]
    return {
        "signed_in": True,
        "can_manage": not session.get("is_viewer"),
        "organization": session.get("organization") or "",
        "account": summary.get("username") or session.get("username") or "",
        "full_name": summary.get("full_name") or "",
        "user_type": summary.get("user_type") or "",
        "role": summary.get("role") or "",
    }


def require_gis():
    try:
        gis = current_gis()
    except Exception as exc:
        return None, (jsonify({"error": f"Could not sign in. {exc}"}), 401)
    if gis is None:
        return None, (jsonify({"error": "Sign in required.", **_empty_session()}), 401)
    return gis, None


def require_manager():
    gis, error = require_gis()
    if error is not None:
        return None, error
    if "is_viewer" not in session:
        session["is_viewer"] = signed_in_is_viewer(gis)
    if session.get("is_viewer"):
        return None, (jsonify({"error": "Viewers can only search users."}), 403)
    return gis, None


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

@app.route("/api/session", methods=["GET", "POST", "DELETE"])
def api_session():
    if request.method == "DELETE":
        portal = session.get("portal_url")
        username = session.get("username")
        _gis_cache.pop((portal, username), None)
        _passwords.pop((portal, username), None)
        _forget_inventory()
        session.clear()
        return jsonify(_empty_session())

    if request.method == "POST":
        body = _body()
        portal_url = body.get("portal_url") or "https://www.arcgis.com"
        username = (body.get("username") or "").strip()
        password = body.get("password") or ""
        if not username or not password:
            return jsonify({"error": "Enter a username and password."}), 400
        try:
            gis = connect(portal_url, username, password)
            remember_portal(gis, portal_url, username, password)
        except Exception as exc:
            return jsonify({"error": f"Could not sign in. {exc}"}), 401
        return jsonify(public_session(gis))

    gis, error = require_gis()
    if error is not None:
        payload, status = error
        message = ""
        if hasattr(payload, "get_json"):
            message = (payload.get_json(silent=True) or {}).get("error") or ""
        if status == 401 and message == "Sign in required.":
            return jsonify(_empty_session())
        return error
    return jsonify(public_session(gis))


@app.route("/api/users")
def api_users():
    gis, error = require_gis()
    if error is not None:
        return error
    query = (request.args.get("q") or "").strip()
    username = (request.args.get("username") or "").strip()
    text = query or username
    include_details = request.args.get("details") == "1"
    people, truncated = search_members(gis, text) if text else ([], False)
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
            return jsonify({"error": problem}), 400
        _forget_inventory()
        _forget_owned(user.username)
        user = gis.users.get(username) or user
        try:
            user_types, roles = license_inventory(gis, detailed=True)
        except Exception:
            pass
        admin_count = next((item.get("assigned") or 0 for item in roles if item["id"] == "org_admin"), 0)

    snapshot = member_snapshot(user, user_types, roles)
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


@app.route("/api/members/<username>/reassign", methods=["POST"])
def api_member_reassign(username):
    """Move every item and group this member owns to another member."""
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
    requested = body.get("kinds") or ["items", "groups"]
    if isinstance(requested, str):
        requested = [requested]
    kinds = [kind for kind in requested if kind in ("items", "groups")]
    if not kinds:
        return jsonify({"error": "Nothing to assign."}), 400

    lines = []
    failed = []
    moved_any = False
    if "items" in kinds:
        owned = list_owned_items(gis, user.username)
        if owned:
            moved, item_failed = reassign_items(
                gis,
                [row["id"] for row in owned],
                target["username"],
                user.username,
            )
            if moved:
                moved_any = True
                noun = "item" if len(moved) == 1 else "items"
                lines.append(f"Assigned {len(moved)} {noun} to {target['username']}.")
            failed.extend(item_failed)
    if "groups" in kinds:
        owned = list_owned_groups(gis, user.username)
        if owned:
            moved, group_failed = reassign_groups(gis, [row["id"] for row in owned], target["username"])
            if moved:
                moved_any = True
                noun = "group" if len(moved) == 1 else "groups"
                lines.append(f"Assigned {len(moved)} {noun} to {target['username']}.")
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
            message = f"{' '.join(lines)} Could not assign {len(failed)}: {detail}"
        else:
            message = f"Could not assign them. {detail}"
    elif moved_any:
        message = " ".join(lines)
    else:
        message = "This member has nothing to assign."
    return jsonify({
        "ok": moved_any and not failed,
        "message": message,
        "item_count": item_count,
        "group_count": group_count,
        "items": owned_items,
        "groups": owned_groups,
    })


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


def _ownership_response(gis, kind):
    context = _ownership_lookup(gis)
    owner = context["owner"]
    target = context["target"]
    if owner and target:
        records = list_owned_items(gis, owner["username"]) if kind == "items" else list_owned_groups(gis, owner["username"])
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
        payload = _ownership_response(gis, "items")
        payload["message"] = message
        payload["ok"] = category == "success"
        return jsonify(payload)
    return jsonify(_ownership_response(gis, "items"))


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
