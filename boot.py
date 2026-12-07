# boot.py — replaces UIFlow2's stock boot.py on the device (deployed by `just deploy`).
#
# The stock file calls startup(), which reads a set of network settings from NVS
# (net_mode, protocol, ip_addr, netmask, gateway, dns) and raises ESP_ERR_NVS_NOT_FOUND
# if any is missing — which they are unless UIFlow's own setup screen has saved them.
# That exception stops the boot before main.py runs: a blank screen and no clue why.
# AirPet doesn't use UIFlow's startup menu or its network setup (pulse.py joins Wi-Fi
# from config.py), so there's nothing here to do. The firmware's _boot.py has already
# mounted /flash and changed into it by the time this runs.
#
# To get the stock behaviour back, restore /flash/boot_uiflow.py.bak or reflash with
# M5Burner.

_uiflow_run_main = True     # the firmware checks this before running main.py
