import xml.etree.ElementTree as ET
import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path
import math

flow_xml = Path("flowmon.xml")  # ändra till "flowmon-results.xml" om det är din fil
queue_csv = Path("queue_events.csv")

def ns_to_seconds(val: str) -> float:
    # Hanterar strängar som "+4.26296e+13ns" eller "0ns"
    if val is None:
        return 0.0
    s = str(val).strip()
    if s.endswith("ns"):
        s = s[:-2]
    try:
        return float(s) * 1e-9
    except Exception:
        return 0.0

# --- Läs FlowMonitor XML ---
tree = ET.parse(flow_xml)
root = tree.getroot()

rows = []

# --- Försök 1: nyare schema: direktlista av <FlowStats flowId=... packets=... bytes=... ...>
found_new_schema = False
for st in root.findall(".//FlowStats[@flowId]"):
    found_new_schema = True
    flow_id = int(st.get("flowId"))

    # Dessa fält finns i nya exporten (namn kan variera mellan versioner)
    packets = int(st.get("packets", "0"))
    bytes_  = int(st.get("bytes", "0"))

    # Fördröjnings/jitter-summor från prober (kan saknas i vissa byggen)
    delay_sum_s  = ns_to_seconds(st.get("delayFromFirstProbeSum"))
    jitter_sum_s = ns_to_seconds(st.get("jitterFromFirstProbeSum"))

    # Tider kan saknas i denna layout; om de finns, använd dem
    t_first_tx = st.get("timeFirstTxPacket")
    t_last_rx  = st.get("timeLastRxPacket")
    if t_first_tx is not None and t_last_rx is not None:
        try:
            t_first = float(t_first_tx)
            t_last  = float(t_last_rx)
            dur = max(1e-12, t_last - t_first)
        except Exception:
            dur = 0.0
    else:
        dur = 0.0  # bestäms senare via kötrace om möjligt

    rows.append({
        "flowId": flow_id,
        "txPackets": packets,            # ny schema rapporterar oftast samlat antal
        "rxPackets": packets,            # konservativt antagande om RX=packets (justeras ej)
        "lostPackets": 0,                # okänt i denna export
        "Throughput_Mbps": (bytes_ * 8 / 1e6 / dur) if dur > 0 else math.nan,
        "AvgDelay_ms": (delay_sum_s / max(1, packets)) * 1e3 if packets > 0 else math.nan,
        "AvgJitter_ms": (jitter_sum_s / max(1, packets)) * 1e3 if packets > 0 else math.nan,
        "PLR": math.nan,                 # saknas -> NaN
        "_dur": dur,
        "_bytes": bytes_,
    })

# --- Försök 2: äldre schema: <Flow><FlowStats txPackets=... rxPackets=... ...>
if not found_new_schema:
    for flow in root.findall(".//Flow"):
        stats = flow.find("FlowStats")
        if stats is None:
            continue

        def getf(key, cast=float, default=0.0):
            v = stats.get(key)
            if v is None:
                return default
            try:
                return cast(v)
            except Exception:
                return default

        fid = int(flow.get("flowId") or getf("flowId", int, 0))
        tx_packets = getf("txPackets", int, 0)
        rx_packets = getf("rxPackets", int, 0)
        tx_bytes   = getf("txBytes",   int, 0)
        rx_bytes   = getf("rxBytes",   int, 0)
        time_first_tx = getf("timeFirstTxPacket", float, 0.0)
        time_last_rx  = getf("timeLastRxPacket",  float, time_first_tx)
        delay_sum  = getf("delaySum",  float, 0.0)   # sekunder
        jitter_sum = getf("jitterSum", float, 0.0)
        lost_packets = getf("lostPackets", int, 0)

        dur = max(1e-12, time_last_rx - time_first_tx)
        throughput_mbps = (rx_bytes * 8) / dur / 1e6 if dur > 0 else math.nan
        avg_delay_ms = (delay_sum / max(1, rx_packets)) * 1000.0 if rx_packets > 0 else math.nan
        avg_jitter_ms = (jitter_sum / max(1, rx_packets)) * 1000.0 if rx_packets > 0 else math.nan
        plr = lost_packets / max(1, (rx_packets + lost_packets)) if (rx_packets + lost_packets) > 0 else math.nan

        rows.append({
            "flowId": fid,
            "txPackets": tx_packets,
            "rxPackets": rx_packets,
            "lostPackets": lost_packets,
            "PLR": plr,
            "Throughput_Mbps": throughput_mbps,
            "AvgDelay_ms": avg_delay_ms,
            "AvgJitter_ms": avg_jitter_ms,
            "_dur": dur,
            "_bytes": rx_bytes
        })

# Om inga rader hittades: ge ett tydligt fel
if not rows:
    raise SystemExit("Hittade inga flödesstatistikposter i flowmon.xml. Kontrollera att simuleringen producerar FlowMonitor-data.")

df = pd.DataFrame(rows).sort_values("flowId")

# Om throughput saknas i nya schemat (pga okänd duration), försök uppskatta duration via kötracen
if df["Throughput_Mbps"].isna().any():
    est_dur = None
    if queue_csv.exists():
        q = pd.read_csv(queue_csv)
        if "time" in q.columns and len(q) > 0:
            est_dur = max(1e-6, q["time"].max() - q["time"].min())
    if est_dur is None:
        # fallback: använd max _dur vi redan har
        est_dur = max(1e-6, float(df["_dur"].max()))
    if est_dur > 0:
        missing = df["Throughput_Mbps"].isna()
        df.loc[missing, "Throughput_Mbps"] = df.loc[missing, "_bytes"] * 8 / 1e6 / est_dur

# Spara summering utan hjälp-kolumner
out = df.drop(columns=[c for c in ["_dur","_bytes"] if c in df.columns])
out.to_csv("flow_summary.csv", index=False)

# --- Rita diagram ---
def bar_plot(series, title, ylabel, filename):
    if series.dropna().empty:
        return
    plt.figure()
    plt.bar(out["flowId"].astype(str), series)
    plt.title(title)
    plt.xlabel("Flow ID")
    plt.ylabel(ylabel)
    plt.tight_layout()
    plt.savefig(filename, dpi=150)

bar_plot(out["Throughput_Mbps"], "Throughput per flow (Mb/s)", "Mb/s", "throughput.png")
bar_plot(out["AvgDelay_ms"], "Genomsnittlig end-to-end-fördröjning (ms)", "ms", "delay.png")
bar_plot(out["AvgJitter_ms"], "Genomsnittlig jitter (ms)", "ms", "jitter.png")
bar_plot(out["PLR"], "Packet Loss Ratio", "Andel förlorade paket", "plr.png")

# --- Köhändelser över tid ---
if queue_csv.exists():
    q = pd.read_csv(queue_csv)
    if "time" in q.columns and "event" in q.columns and "bytes" in q.columns:
        q["t_bin"] = q["time"].round(1)
        agg = q.pivot_table(index="t_bin", columns="event", values="bytes", aggfunc="sum").fillna(0)
        agg.to_csv("queue_time_series.csv")

        plt.figure()
        for col in agg.columns:
            plt.plot(agg.index, agg[col], label=col)
        plt.title("Köhändelser över tid (bytes per 0.1 s)")
        plt.xlabel("Tid (s)")
        plt.ylabel("Bytes")
        plt.legend()
        plt.tight_layout()
        plt.savefig("queue_events.png", dpi=150)

print("Klart. Filer skapade: flow_summary.csv, throughput.png, delay.png, jitter.png, plr.png, queue_time_series.csv (om kötrace fanns), queue_events.png (om kötrace fanns)")

