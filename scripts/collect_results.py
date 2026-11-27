"""Collect per-design data for the RQ2 correlation / cost-model analysis.
Run in ~/finn_builds inside the FINN env:   python collect_results.py
Writes all_designs.csv and prints it.
Per design: measured synthesis totals (partition_util.rpt, fallback ooc json), FINN estimate,
and from the final model: MACs, BOPs, weight bits, threshold entries and threshold bits.
"""
import glob, json, os, re
from qonnx.core.modelwrapper import ModelWrapper
import numpy as np

MODELS = ["intermediate_models/step_create_stitched_ip.onnx",
          "intermediate_models/phase_generate_outputs.onnx",
          "intermediate_models/phase_build_hardware.onnx",
          "intermediate_models/step_generate_estimate_reports.onnx"]


def attr(node, name, default=None):
    for a in node.attribute:
        if a.name == name:
            if a.type == 2: return a.i
            if a.type == 3: return a.s.decode()
            if a.type == 7: return list(a.ints)
            if a.type == 1: return a.f
    return default


def bits_of(dt_str):
    if dt_str is None: return None
    s = str(dt_str)
    if "BIPOLAR" in s or "BINARY" in s: return 1
    if "TERNARY" in s: return 2
    m = re.search(r"(\d+)", s)
    return int(m.group(1)) if m else None


def model_stats(d):
    path = next((f"{d}/{m}" for m in MODELS if os.path.exists(f"{d}/{m}")), None)
    if path is None:
        return {}
    model = ModelWrapper(path)
    # descend into dataflow partition if present
    for n in model.graph.node:
        if n.op_type == "StreamingDataflowPartition":
            model = ModelWrapper(attr(n, "model"))
            break
    macs = bops = wbits_total = thr_entries = thr_bits = 0
    nmvau = nthr = 0
    for n in model.graph.node:
        op = n.op_type
        if op.startswith("MVAU") or op.startswith("VVAU"):
            nmvau += 1
            mw, mh = attr(n, "MW"), attr(n, "MH")
            reps = int(np.prod(attr(n, "numInputVectors", [1])))
            wb = bits_of(attr(n, "weightDataType"))
            ab = bits_of(attr(n, "inputDataType"))
            if mw and mh and wb and ab:
                macs += mw * mh * reps
                bops += mw * mh * reps * wb * ab
                wbits_total += mw * mh * wb
            if len(n.input) > 2 and not attr(n, "noActivation", 0):
                t = model.get_initializer(n.input[2])
                if t is not None:
                    tb = bits_of(model.get_tensor_datatype(n.input[2])) or bits_of(attr(n, "accDataType")) or 32
                    thr_entries += t.size; thr_bits += t.size * tb; nthr += 1
        elif op.startswith("Thresholding"):
            t = model.get_initializer(n.input[1])
            if t is not None:
                tb = bits_of(model.get_tensor_datatype(n.input[1])) or bits_of(attr(n, "weightDataType")) or 32
                thr_entries += t.size; thr_bits += t.size * tb; nthr += 1
    return dict(n_mvau=nmvau, n_thr_units=nthr, macs=macs, bops=bops, weight_bits=wbits_total,
                thr_entries=thr_entries, thr_bits=thr_bits, model=os.path.basename(path))


def measured(d):
    r = f"{d}/stitched_ip/finn_design_partition_util.rpt"
    if os.path.exists(r):
        for line in open(r):
            if "finn_design_wrapper" in line and line.startswith("|"):
                f = [x.strip() for x in line.split("|")]
                if len(f) >= 12 and f[3].isdigit(): return dict(src="synth", lut=int(f[3]), ff=int(f[7]), bram18=2 * int(f[8]) + int(f[9]), dsp=int(f[11]))
    j = f"{d}/report/ooc_synth_and_timing.json"
    if os.path.exists(j):
        o = json.load(open(j))
        return dict(src="ooc", lut=o.get("LUT"), ff=o.get("FF"),
                    bram18=2 * o.get("BRAM_36K", 0) + o.get("BRAM_18K", 0), dsp=o.get("DSP"))
    return dict(src="none")


def estimate(d):
    j = f"{d}/report/estimate_layer_resources.json"
    if not os.path.exists(j):
        return {}
    t = json.load(open(j)).get("total", {})
    return dict(est_lut=t.get("LUT"), est_bram18=t.get("BRAM_18K"), est_dsp=t.get("DSP"))


def fmax(d):
    j = f"{d}/report/ooc_synth_and_timing.json"
    return round(json.load(open(j)).get("fmax_mhz", 0), 1) if os.path.exists(j) else None


rows = []
for d in sorted(glob.glob("*_aupzu3_*")):
    if not os.path.isdir(d):
        continue
    row = dict(design=d)
    try:
        row.update(measured(d)); row.update(estimate(d)); row.update(model_stats(d)); row["fmax"] = fmax(d)
    except Exception as e:
        row["error"] = repr(e)[:120]
    rows.append(row)

cols = ["design", "src", "lut", "ff", "bram18", "dsp", "fmax", "est_lut", "est_bram18", "est_dsp",
        "n_mvau", "n_thr_units", "macs", "bops", "weight_bits", "thr_entries", "thr_bits", "model", "error"]
with open("all_designs.csv", "w") as f:
    f.write(",".join(cols) + "\n")
    for r in rows:
        f.write(",".join(str(r.get(c, "")) for c in cols) + "\n")
print(open("all_designs.csv").read())
