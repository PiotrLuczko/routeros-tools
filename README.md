# routeros-tools

Small command-line tools I use to look after the MikroTik devices on my home network.
Pure Python 3 standard library: no dependencies to install. Tested with Python 3.10–3.14.

RouterOS v7 is reached through its REST API and v6 through the classic RouterOS API,
behind one shared interface, so most tools work on a mixed network.

## Tools

| Script | What it does |
|---|---|
| `mndp_discover.py` | finds MikroTik devices on the LAN via MNDP (UDP 5678), the same way Winbox does |
| `config_backup.py` | discovers devices and saves each one's `/export` into `configs/<date>_<time>/`; with `--on-device` each device also keeps an encrypted `/system backup`, rotated to the newest few |
| `export_masking.py` | prints a RouterOS `/export` with every secret masked, safe to show on screen or paste into a chat |
| `update_check.py` | reports, per device, whether RouterOS **and** the RouterBOARD firmware are up to date (they are upgraded separately) |
| `routeros_upgrade.py` | upgrades one device from local `.npk` packages, then its RouterBOARD firmware |

Library modules used by the tools: `routeros_rest.py` and `routeros_api.py` (minimal clients),
`routeros_device.py`, `device_files.py` (file transfer, through a short-lived FTP service limited to one
address where REST or the v6 API cannot do it), `interface_lists.py`, `routeros_duration.py`,
`routeros_versions.py`.

## safe_change: changes with a dead-man switch

The RouterOS API has no safe mode. `safe_change.py` adds one: before changing anything it plants a
one-shot scheduler on every device involved that undoes the change after 3 minutes. The schedulers are
removed only after fresh connections prove the result stays healthy for a whole stability window.
If a change locks you out or breaks a wireless link, the devices roll themselves back.
`wireless_health.py` provides health checks for wireless links to use as the `is_healthy` callback.

## Setup

```
cp credentials.ini.example credentials.ini
chmod 600 credentials.ini    # then fill in the logins
./mndp_discover.py
./config_backup.py
```

`credentials.ini` has a `[default]` login plus optional per-device `[<ip>]` sections.
Keep it, and the `configs/` folder (exports include secrets), out of version control.

## Tests

```
python3 -m unittest discover -s tests -t .
```

## License

[MIT](LICENSE)
