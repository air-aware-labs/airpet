# settings.py — what the parent set up on it, kept on its flash
#
# A maker edits config.py; a parent never sees a file. The setup page (setup.py) writes
# what it's told here, and pompom.load_config() fills from it whatever config.py left
# unset: the Wi-Fi networks (home, and the phone's hotspot), the token, the servers.
# Secrets live in it (a Wi-Fi password, the token), so it's never printed or sent.
import json

# The real AirTrack servers: the API, and the app's deep-link scheme for the pairing QR.
# A maker with a server of their own sets API_BASE and PAIR_SCHEME in config.py instead.
SERVERS = ("https://api.airawarelabs.com", "airtrack://")

PATH = "/flash/pompom_settings.json"

def load(path=None):
    """{"networks": [{"ssid", "password", "phone"}, ...], "token": ..., "api_base": ...,
    "pair_scheme": ..., "home": [lat, lon]} with every key present (empty when unset)."""
    data = {}
    try:
        with open(path or PATH) as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    networks = []
    for n in data.get("networks") or ():
        try:
            ssid = str(n.get("ssid") or "").strip()
        except AttributeError:
            continue
        if ssid:
            networks.append({"ssid": ssid, "password": str(n.get("password") or ""), "phone": bool(n.get("phone"))})
    home = data.get("home")
    if not (isinstance(home, (list, tuple)) and len(home) == 2):
        home = None
    return {"networks": networks, "token": data.get("token") or None,
            "api_base": data.get("api_base") or None, "pair_scheme": data.get("pair_scheme") or None,
            "home": home}

def save(data, path=None):
    try:
        with open(path or PATH, "w") as f:
            json.dump(data, f)
        return True
    except OSError as e:
        print("settings: couldn't save:", e)
        return False

def merge_networks(*lists):
    """Networks from several sources, the first source winning on a name clash, home
    networks before phones."""
    seen, out = set(), []
    for networks in lists:
        for n in networks or ():
            if n["ssid"] and n["ssid"] not in seen:
                seen.add(n["ssid"])
                out.append(n)
    return [n for n in out if not n.get("phone")] + [n for n in out if n.get("phone")]
