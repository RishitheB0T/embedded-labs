"""vecutest - a small test-automation toolkit for the virtual-ecu virtual ECU.

    vecu_udp_bus  python-can driver for virtual-ecu's UDP bus (registered as "vecu_udp")
    dbc           decode/encode frames with vehicle.dbc (cantools) + the E2E checksum
    bench         SIL bench: start plant, ECU and rest-bus, record and query the bus
    scenario      play YAML test scenarios on a bench
    sil           the real cruise-control C code in-process, through ctypes (Labs 1, 2, 4)
    mil           the Python "model" of the same controller and car (Lab 1)
    reqs          requirements file and the traceability matrix (Lab 2)
    hil           a pretend HIL rig with an XIL-style API (Lab 7)
"""
__version__ = "1.0.0"
