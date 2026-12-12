#!/usr/bin/env python3
"""
generate.py - Lab 5: a tiny AUTOSAR configuration generator.

    python3 lab5_autosar/tools/generate.py --dbc lab5_autosar/config/cluster.dbc \
        --arxml lab5_autosar/config/SpeedMonitor.arxml --out lab5_autosar/gen

Plain idea: in a real AUTOSAR project nobody writes the glue code by hand.
Engineers describe the network (DBC or ARXML) and the software component
(ARXML), and a tool such as Vector DaVinci or EB tresos
writes the C code that connects everything. This script is a toy version of
that tool. It reads:
    cluster.dbc          which CAN messages and signals this ECU sends and receives
    SpeedMonitor.arxml   the component's ports, runnables and port-to-signal mapping
and writes:
    Com_Cfg.h/.c         Com's tables: I-PDUs, signals, bit positions, timeouts
    PduR_Cfg.h/.c        PduR's routing table
    CanIf_Cfg.h/.c       CanIf's table: which CAN ID is which PDU
    Rte_SpeedMonitor.h   the RTE API the component may call (Rte_Read_..., Rte_Write_...)
    Rte_Cbk.h, Rte_Main.h, Rte.c   the RTE itself: buffers, status, task bodies

It also checks the configuration, like real tools do: every mapped port must
exist, every signal must be in the DBC, and the C types must match.

Java analogy: an annotation processor (like Lombok or MapStruct) that writes
boring code at build time from a description, so humans don't.
"""
import argparse
import os
import sys
import xml.etree.ElementTree as ET

import cantools

NS = {"ar": "http://autosar.org/schema/r4.0"}
COM_MAIN_PERIOD_MS = 10


def die(msg):
    sys.exit("generate.py: configuration error: " + msg)


def text(el, path):
    found = el.find(path, NS)
    return found.text.strip() if found is not None and found.text else None


def last(ref):
    """'/Swcs/SpeedMonitor/VehicleSpeed' -> 'VehicleSpeed'"""
    return ref.rstrip("/").split("/")[-1]


# ---------------------------------------------------------------- ARXML side
def read_arxml(path):
    root = ET.parse(path).getroot()
    interfaces = {}
    for itf in root.iterfind(".//ar:SENDER-RECEIVER-INTERFACE", NS):
        elems = []
        for de in itf.iterfind("ar:DATA-ELEMENTS/ar:VARIABLE-DATA-PROTOTYPE", NS):
            elems.append((text(de, "ar:SHORT-NAME"), last(text(de, "ar:TYPE-TREF"))))
        interfaces[text(itf, "ar:SHORT-NAME")] = elems

    swcs = list(root.iterfind(".//ar:APPLICATION-SW-COMPONENT-TYPE", NS))
    if len(swcs) != 1:
        die("this toy generator expects exactly one APPLICATION-SW-COMPONENT-TYPE")
    swc = swcs[0]
    ports = {}
    for p in swc.iterfind("ar:PORTS/ar:R-PORT-PROTOTYPE", NS):
        ports[text(p, "ar:SHORT-NAME")] = ("R", last(text(p, "ar:REQUIRED-INTERFACE-TREF")))
    for p in swc.iterfind("ar:PORTS/ar:P-PORT-PROTOTYPE", NS):
        ports[text(p, "ar:SHORT-NAME")] = ("P", last(text(p, "ar:PROVIDED-INTERFACE-TREF")))
    for name, (_, itf) in ports.items():
        if itf not in interfaces:
            die(f"port {name} uses unknown interface {itf}")

    runnables = [(text(r, "ar:SHORT-NAME"), text(r, "ar:SYMBOL"))
                 for r in swc.iterfind(".//ar:RUNNABLE-ENTITY", NS)]
    init_runnables, periodic = [], {}
    for ev in swc.iterfind(".//ar:EVENTS/*", NS):
        target = last(text(ev, "ar:START-ON-EVENT-REF"))
        symbol = dict(runnables).get(target)
        if symbol is None:
            die(f"event {text(ev, 'ar:SHORT-NAME')} starts unknown runnable {target}")
        if ev.tag.endswith("INIT-EVENT"):
            init_runnables.append(symbol)
        elif ev.tag.endswith("TIMING-EVENT"):
            period_ms = int(round(float(text(ev, "ar:PERIOD")) * 1000))
            periodic.setdefault(period_ms, []).append(symbol)

    mappings = []
    for m in root.iterfind(".//ar:SENDER-RECEIVER-TO-SIGNAL-MAPPING", NS):
        port = last(text(m, "ar:DATA-ELEMENT-IREF/ar:CONTEXT-PORT-REF"))
        element = last(text(m, "ar:DATA-ELEMENT-IREF/ar:TARGET-DATA-PROTOTYPE-REF"))
        signal = last(text(m, "ar:SYSTEM-SIGNAL-REF"))
        if port not in ports:
            die(f"mapping uses unknown port {port}")
        direction, itf = ports[port]
        types = dict(interfaces[itf])
        if element not in types:
            die(f"port {port} has no data element {element}")
        mappings.append({"port": port, "element": element, "signal": signal,
                         "dir": direction, "ctype": types[element]})
    return {"swc": text(swc, "ar:SHORT-NAME"), "ports": ports, "interfaces": interfaces,
            "init": init_runnables, "periodic": periodic, "mappings": mappings,
            "runnables": [s for _, s in runnables]}


# ------------------------------------------------------------------ DBC side
def com_type(sig):
    if sig.length == 1:
        return "COM_BOOLEAN", "boolean"
    if sig.length <= 8:
        return ("COM_SINT8", "sint8") if sig.is_signed else ("COM_UINT8", "uint8")
    if sig.length <= 16:
        return ("COM_SINT16", "sint16") if sig.is_signed else ("COM_UINT16", "uint16")
    return ("COM_SINT32", "sint32") if sig.is_signed else ("COM_UINT32", "uint32")


def read_dbc(path, node):
    db = cantools.database.load_file(path)
    pdus, signals = [], []
    rx = [m for m in db.messages if node not in m.senders and any(node in s.receivers for s in m.signals)]
    tx = [m for m in db.messages if node in m.senders]
    for direction, msgs in (("COM_RX", rx), ("COM_TX", tx)):
        for m in msgs:
            attrs = m.dbc.attributes if m.dbc else {}
            timeout = attrs["ComRxTimeoutMs"].value if "ComRxTimeoutMs" in attrs else 0
            pdu = {"name": m.name, "id": len(pdus), "can_id": m.frame_id, "len": m.length,
                   "dir": direction, "period": m.cycle_time or 0,
                   "timeout": timeout if direction == "COM_RX" else 0}
            pdus.append(pdu)
            for s in m.signals:
                if direction == "COM_RX" and node not in s.receivers:
                    continue                      # Com only keeps signals this ECU uses
                ctype, rte_type = com_type(s)
                signals.append({"name": s.name, "id": len(signals), "pdu": pdu, "start": s.start,
                                "len": s.length, "order": "COM_LITTLE_ENDIAN" if s.byte_order == "little_endian"
                                else "COM_BIG_ENDIAN", "type": ctype, "rte_type": rte_type,
                                "init": int(s.raw_initial) if getattr(s, "raw_initial", None) is not None else 0})
    for p in pdus:
        if p["period"] and p["period"] % COM_MAIN_PERIOD_MS:
            die(f"{p['name']}: cycle time {p['period']} ms is not a multiple of {COM_MAIN_PERIOD_MS} ms")
    return pdus, signals


# --------------------------------------------------------------- writers
HEADER = "/* Generated by tools/generate.py from {src}. Do not edit: change the input and run `make gen`. */\n"


def write(out, name, content):
    with open(os.path.join(out, name), "w") as f:
        f.write(content)
    print("wrote", os.path.join(out, name))


def gen_com(out, pdus, signals, mapped, src):
    h = [HEADER.format(src=src), "#ifndef COM_CFG_H\n#define COM_CFG_H\n",
         f"#define COM_NUM_IPDUS      {len(pdus)}u",
         f"#define COM_NUM_SIGNALS    {len(signals)}u",
         f"#define COM_MAIN_PERIOD_MS {COM_MAIN_PERIOD_MS}u   /* Com_MainFunctionRx/Tx are called this often */\n",
         "/* Handles: every layer names a PDU or signal by a small number, never by text. */"]
    for p in pdus:
        h.append(f"#define ComConf_ComIPdu_{p['name']:<20} {p['id']}u   /* CAN ID 0x{p['can_id']:03X}, {p['dir'][4:]} */")
    for s in signals:
        h.append(f"#define ComConf_ComSignal_{s['name']:<18} {s['id']}u")
    h.append("\n#endif")
    write(out, "Com_Cfg.h", "\n".join(h) + "\n")

    c = [HEADER.format(src=src), '#include "Com.h"', '#include "Rte_Cbk.h"\n',
         "const Com_IPduConfigType Com_IPduConfig[COM_NUM_IPDUS] = {",
         "    /* name,               direction, bytes, period ms, rx timeout ms */"]
    for p in pdus:
        c.append(f'    {{ "{p["name"]}",{" " * (16 - len(p["name"]))}{p["dir"]}, {p["len"]}u, {p["period"]}u, {p["timeout"]}u }},')
    c.append("};\n")
    c.append("const Com_SignalConfigType Com_SignalConfig[COM_NUM_SIGNALS] = {")
    c.append("    /* name, I-PDU, start bit, bits, byte order, type, init value, rx notification, timeout notification */")
    for s in signals:
        cb = f"Rte_COMCbk_{s['name']}, Rte_COMCbkTOut_{s['name']}" if s["name"] in mapped["rx"] else "NULL_PTR, NULL_PTR"
        c.append(f'    {{ "{s["name"]}", ComConf_ComIPdu_{s["pdu"]["name"]}, {s["start"]}u, {s["len"]}u, '
                 f'{s["order"]}, {s["type"]}, {s["init"]}u, {cb} }},')
    c.append("};")
    write(out, "Com_Cfg.c", "\n".join(c) + "\n")


def gen_pdur(out, pdus, src):
    h = [HEADER.format(src=src), "#ifndef PDUR_CFG_H\n#define PDUR_CFG_H\n", '#include "ComStack_Types.h"\n',
         "typedef enum { PDUR_COM, PDUR_CANIF, PDUR_CANTP } PduR_ModuleType;\n",
         "typedef struct {\n    PduIdType       src_pdu;\n    PduR_ModuleType dest;\n    PduIdType       dest_pdu;\n} PduR_RouteType;\n",
         f"#define PDUR_NUM_RX_ROUTES {sum(p['dir'] == 'COM_RX' for p in pdus)}u",
         f"#define PDUR_NUM_TX_ROUTES {sum(p['dir'] == 'COM_TX' for p in pdus)}u\n",
         "extern const PduR_RouteType PduR_RxRoutes[PDUR_NUM_RX_ROUTES];",
         "extern const PduR_RouteType PduR_TxRoutes[PDUR_NUM_TX_ROUTES];\n\n#endif"]
    write(out, "PduR_Cfg.h", "\n".join(h) + "\n")
    c = [HEADER.format(src=src), '#include "PduR_Cfg.h"\n',
         "/* Received from CanIf: where does each PDU go? (Diagnostic PDUs would go to PDUR_CANTP.) */",
         "const PduR_RouteType PduR_RxRoutes[PDUR_NUM_RX_ROUTES] = {"]
    c += [f"    {{ {p['id']}u, PDUR_COM, {p['id']}u }},   /* {p['name']} */" for p in pdus if p["dir"] == "COM_RX"]
    c += ["};\n", "/* Sent by Com: which lower layer carries it? */",
          "const PduR_RouteType PduR_TxRoutes[PDUR_NUM_TX_ROUTES] = {"]
    c += [f"    {{ {p['id']}u, PDUR_CANIF, {p['id']}u }},   /* {p['name']} */" for p in pdus if p["dir"] == "COM_TX"]
    c.append("};")
    write(out, "PduR_Cfg.c", "\n".join(c) + "\n")


def gen_canif(out, pdus, src):
    h = [HEADER.format(src=src), "#ifndef CANIF_CFG_H\n#define CANIF_CFG_H\n", '#include "ComStack_Types.h"\n',
         "typedef struct {\n    uint32    can_id;\n    uint8     dlc;      /* frames shorter than this are dropped (DLC check) */\n    PduIdType pdu;\n} CanIf_PduConfigType;\n",
         f"#define CANIF_NUM_RX_PDUS {sum(p['dir'] == 'COM_RX' for p in pdus)}u",
         f"#define CANIF_NUM_TX_PDUS {sum(p['dir'] == 'COM_TX' for p in pdus)}u\n",
         "extern const CanIf_PduConfigType CanIf_RxPduConfig[CANIF_NUM_RX_PDUS];",
         "extern const CanIf_PduConfigType CanIf_TxPduConfig[CANIF_NUM_TX_PDUS];\n\n#endif"]
    write(out, "CanIf_Cfg.h", "\n".join(h) + "\n")
    c = [HEADER.format(src=src), '#include "CanIf_Cfg.h"\n',
         "/* The ONLY place in the stack where CAN IDs appear. */",
         "const CanIf_PduConfigType CanIf_RxPduConfig[CANIF_NUM_RX_PDUS] = {"]
    c += [f"    {{ 0x{p['can_id']:03X}u, {p['len']}u, {p['id']}u }},   /* {p['name']} */" for p in pdus if p["dir"] == "COM_RX"]
    c += ["};\n", "const CanIf_PduConfigType CanIf_TxPduConfig[CANIF_NUM_TX_PDUS] = {"]
    c += [f"    {{ 0x{p['can_id']:03X}u, {p['len']}u, {p['id']}u }},   /* {p['name']} */" for p in pdus if p["dir"] == "COM_TX"]
    c.append("};")
    write(out, "CanIf_Cfg.c", "\n".join(c) + "\n")


def gen_rte(out, arx, signals, src):
    swc = arx["swc"]
    by_name = {s["name"]: s for s in signals}
    apis = []
    for m in arx["mappings"]:
        s = by_name.get(m["signal"])
        if s is None:
            die(f"system signal {m['signal']} is not in the DBC (or not used by this ECU)")
        if s["rte_type"] != m["ctype"]:
            die(f"type mismatch: port {m['port']}.{m['element']} is {m['ctype']}, "
                f"but signal {s['name']} is {s['rte_type']} in Com")
        if (m["dir"] == "R") != (s["pdu"]["dir"] == "COM_RX"):
            die(f"direction mismatch: port {m['port']} vs signal {s['name']}")
        apis.append(dict(m, sig=s))

    h = [HEADER.format(src=src), f"#ifndef RTE_{swc.upper()}_H\n#define RTE_{swc.upper()}_H\n",
         '#include "Std_Types.h"\n',
         "/* Return codes of the RTE API (values as in the AUTOSAR RTE specification). */",
         "#define RTE_E_OK               ((Std_ReturnType)0u)",
         "#define RTE_E_COM_STOPPED      ((Std_ReturnType)128u)  /* communication is switched off */",
         "#define RTE_E_NEVER_RECEIVED   ((Std_ReturnType)133u)  /* no value has arrived yet: you got the init value */",
         "#define RTE_E_MAX_AGE_EXCEEDED ((Std_ReturnType)64u)   /* the last value is too old (sender went silent) */\n",
         f"/* The API that component {swc} may use. It never sees CAN IDs, bytes or bits. */"]
    for a in apis:
        if a["dir"] == "R":
            h.append(f"Std_ReturnType Rte_Read_{a['port']}_{a['element']}({a['ctype']} *data);")
        else:
            h.append(f"Std_ReturnType Rte_Write_{a['port']}_{a['element']}({a['ctype']} data);")
    h.append(f"\n/* The component's runnables: written by hand in swc/{swc}.c, called by the RTE. */")
    h += [f"void {r}(void);" for r in arx["runnables"]]
    h.append("\n#endif")
    write(out, f"Rte_{swc}.h", "\n".join(h) + "\n")

    rx = [a for a in apis if a["dir"] == "R"]
    cbk = [HEADER.format(src=src), "#ifndef RTE_CBK_H\n#define RTE_CBK_H\n",
           "/* Com calls these when a signal arrives, or when it stops arriving (deadline monitoring). */"]
    for a in rx:
        cbk.append(f"void Rte_COMCbk_{a['sig']['name']}(void);")
        cbk.append(f"void Rte_COMCbkTOut_{a['sig']['name']}(void);")
    cbk.append("\n#endif")
    write(out, "Rte_Cbk.h", "\n".join(cbk) + "\n")

    main = [HEADER.format(src=src), "#ifndef RTE_MAIN_H\n#define RTE_MAIN_H\n",
            "void Rte_Start(void);   /* runs the init runnables once */"]
    main += [f"void Rte_Task_{p}ms(void);   /* runnables with a {p} ms timing event */" for p in sorted(arx["periodic"])]
    main.append("\n#endif")
    write(out, "Rte_Main.h", "\n".join(main) + "\n")

    c = [HEADER.format(src=src), f'#include "Rte_{swc}.h"', '#include "Rte_Cbk.h"', '#include "Rte_Main.h"',
         '#include "Com.h"\n',
         "/* Reception status per received signal: set by Com's callbacks, read by Rte_Read_*. */"]
    for a in rx:
        n = a["sig"]["name"]
        c.append(f"static boolean Rte_{n}_Received = FALSE;")
        c.append(f"static boolean Rte_{n}_TimedOut = FALSE;")
        c.append(f"void Rte_COMCbk_{n}(void) {{ Rte_{n}_Received = TRUE; Rte_{n}_TimedOut = FALSE; }}")
        c.append(f"void Rte_COMCbkTOut_{n}(void) {{ Rte_{n}_TimedOut = TRUE; }}\n")
    for a in apis:
        n = a["sig"]["name"]
        if a["dir"] == "R":
            c += [f"Std_ReturnType Rte_Read_{a['port']}_{a['element']}({a['ctype']} *data)",
                  "{",
                  f"    (void)Com_ReceiveSignal(ComConf_ComSignal_{n}, data);",
                  f"    if (!Rte_{n}_Received) {{ return RTE_E_NEVER_RECEIVED; }}",
                  f"    if (Rte_{n}_TimedOut) {{ return RTE_E_MAX_AGE_EXCEEDED; }}",
                  "    return RTE_E_OK;", "}\n"]
        else:
            c += [f"Std_ReturnType Rte_Write_{a['port']}_{a['element']}({a['ctype']} data)",
                  "{",
                  f"    return (Com_SendSignal(ComConf_ComSignal_{n}, &data) == E_OK) ? RTE_E_OK : RTE_E_COM_STOPPED;",
                  "}\n"]
    c.append("void Rte_Start(void)\n{")
    c += [f"    {r}();" for r in arx["init"]]
    c.append("}\n")
    for p in sorted(arx["periodic"]):
        c.append(f"void Rte_Task_{p}ms(void)\n{{")
        c += [f"    {r}();" for r in arx["periodic"][p]]
        c.append("}\n")
    write(out, "Rte.c", "\n".join(c))


def main():
    ap = argparse.ArgumentParser(description="toy AUTOSAR configuration generator")
    ap.add_argument("--dbc", required=True)
    ap.add_argument("--arxml", required=True)
    ap.add_argument("--node", default="CLUSTER", help="which DBC node is this ECU")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    pdus, signals = read_dbc(a.dbc, a.node)
    arx = read_arxml(a.arxml)
    mapped = {"rx": {m["signal"] for m in arx["mappings"] if m["dir"] == "R"}}
    src = f"{os.path.basename(a.dbc)} + {os.path.basename(a.arxml)}"
    gen_com(a.out, pdus, signals, mapped, src)
    gen_pdur(a.out, pdus, src)
    gen_canif(a.out, pdus, src)
    gen_rte(a.out, arx, signals, src)


if __name__ == "__main__":
    main()
