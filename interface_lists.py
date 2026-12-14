"""Find and remove RouterOS interface lists (v6 API paths)."""
from routeros_api import RouterOsApiError

# Menus whose entries may point at an interface list; defaults are not in /export,
# so these are read live.
REFERENCING_MENUS = (
    "/ip/firewall/filter/print", "/ip/firewall/nat/print", "/ip/firewall/mangle/print",
    "/ip/firewall/raw/print", "/interface/bridge/filter/print",
    "/ip/neighbor/discovery-settings/print", "/tool/mac-server/print",
    "/tool/mac-server/mac-winbox/print", "/interface/detect-internet/print",
)


def find_references(api, list_names):
    """Return {menu: [entries]} for every entry whose value names one of `list_names`."""
    references = {}
    for menu in REFERENCING_MENUS:
        try:
            rows = api.talk(menu)
        except RouterOsApiError:
            continue  # menu absent on this RouterOS version/package set
        hits = [row for row in rows if set(row.values()) & set(list_names)]
        if hits:
            references[menu] = hits
    return references


def remove_lists(api, list_names):
    for member in api.talk("/interface/list/member/print"):
        if member["list"] in list_names:
            api.talk("/interface/list/member/remove", {".id": member[".id"]})
    for interface_list in api.talk("/interface/list/print"):
        if interface_list["name"] in list_names:
            api.talk("/interface/list/remove", {".id": interface_list[".id"]})


def recreate_script(api, list_names):
    """RouterOS console code that rebuilds the given lists and their members as they are now."""
    commands = [f"/interface list add name={name}" for name in list_names]
    commands += [f"/interface list member add list={member['list']} interface={member['interface']}"
                 for member in api.talk("/interface/list/member/print") if member["list"] in list_names]
    return "; ".join(commands)
