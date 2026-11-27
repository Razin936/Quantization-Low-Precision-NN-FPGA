"""RQ1: PTQ vs. QAT on TFC (MNIST), same architecture for all runs.

Usage (inside the FINN env, in ~/finn_builds):
  python rq1_tfc.py fp32                      # train FP32 baseline -> rq1/tfc_fp32.pth
  python rq1_tfc.py ptq  W A  [minmax|gptq]   # post-training quantization of the FP32 model
  python rq1_tfc.py qat  W A  [epochs]        # quantization-aware fine-tuning from FP32
  python rq1_tfc.py all                       # everything for W8A8, W4A4, W2A2 (+ QAT W2A1)
Every run appends one line to rq1/results.jsonl and exports a QONNX model for FINN
to rq1/tfc_<method>_w<W>a<A>_export.onnx
"""
import json, os, sys, time
import torch, torch.nn as nn
from torchvision import datasets, transforms

import brevitas.nn as qnn
from brevitas.quant import Int8WeightPerTensorFloat, Uint8ActPerTensorFloat, SignedBinaryActPerTensorConst
from brevitas.graph.calibrate import calibration_mode

OUT = "rq1"
FAKE = os.environ.get("RQ1_FAKE") == "1"   # only for a quick smoke test without MNIST
torch.manual_seed(0)
os.makedirs(OUT, exist_ok=True)


# ---------------------------------------------------------------- data
def loaders(batch=256):
    if FAKE:
        x, y = torch.rand(2048, 1, 28, 28), torch.randint(0, 10, (2048,))
        ds = torch.utils.data.TensorDataset(x, y)
        return (torch.utils.data.DataLoader(ds, batch_size=batch, shuffle=True),
                torch.utils.data.DataLoader(ds, batch_size=500),
                torch.utils.data.DataLoader(torch.utils.data.Subset(ds, range(1024)), batch_size=256))
    tf = transforms.ToTensor()   # [0,1], same as FINN's uint8/255 pre-processing step
    tr = datasets.MNIST("data", train=True, download=True, transform=tf)
    te = datasets.MNIST("data", train=False, download=True, transform=tf)
    calib = torch.utils.data.Subset(tr, range(1024))          # PTQ calibration set: 1,024 images
    return (torch.utils.data.DataLoader(tr, batch_size=batch, shuffle=True),
            torch.utils.data.DataLoader(te, batch_size=500),
            torch.utils.data.DataLoader(calib, batch_size=256))


# ---------------------------------------------------------------- model
class WQuant(Int8WeightPerTensorFloat):
    narrow_range = True          # symmetric levels, e.g. {-1,0,1} for 2 bit


def make_tfc(wbits=None, abits=None, hidden=64):
    """TFC 784-64-64-64-10, bias-free linear + BN + ReLU (FINN-friendly).
    wbits/abits = None -> plain FP32 model with identical parameter names."""
    q = wbits is not None
    layers = [nn.Flatten()]
    layers.append(qnn.QuantIdentity(act_quant=Uint8ActPerTensorFloat, bit_width=8, return_quant_tensor=False)
                  if q else nn.Identity())
    dims = [784, hidden, hidden, hidden]
    for i in range(3):
        layers.append(qnn.QuantLinear(dims[i], dims[i + 1], bias=False, weight_quant=WQuant,
                                      weight_bit_width=wbits) if q else nn.Linear(dims[i], dims[i + 1], bias=False))
        layers.append(nn.BatchNorm1d(dims[i + 1]))
        if q and abits == 1:     # bipolar {-1,+1} activation (BNN style); FINN maps it to 1 threshold
            layers.append(qnn.QuantIdentity(act_quant=SignedBinaryActPerTensorConst, return_quant_tensor=False))
        else:
            layers.append(qnn.QuantReLU(act_quant=Uint8ActPerTensorFloat, bit_width=abits) if q else nn.ReLU())
        layers.append(nn.Dropout(0.2))
    layers.append(qnn.QuantLinear(hidden, 10, bias=False, weight_quant=WQuant, weight_bit_width=wbits)
                  if q else nn.Linear(hidden, 10, bias=False))
    return nn.Sequential(*layers)


# ---------------------------------------------------------------- helpers
@torch.no_grad()
def evaluate(model, test):
    model.eval(); ok = n = 0
    for x, y in test:
        ok += (model(x).argmax(1) == y).sum().item(); n += len(y)
    return round(100 * ok / n, 2)


def train(model, data, epochs, lr):
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs * len(data))
    lossf = nn.CrossEntropyLoss()
    for ep in range(epochs):
        model.train()
        for x, y in data:
            opt.zero_grad(); lossf(model(x), y).backward(); opt.step(); sched.step()
        print(f"  epoch {ep + 1}/{epochs} done", flush=True)


def load_fp32_into(qmodel):
    sd = torch.load(f"{OUT}/tfc_fp32.pth")
    missing, unexpected = qmodel.load_state_dict(sd, strict=False)
    assert not unexpected, unexpected      # missing = only quantizer parameters
    return qmodel


@torch.no_grad()
def calibrate(model, calib):
    model.eval()
    with calibration_mode(model):
        for x, _ in calib:
            model(x)


@torch.no_grad()
def gptq(model, calib):
    from brevitas.graph.gptq import gptq_mode
    model.eval()
    with gptq_mode(model, use_quant_activations=True, create_weight_orig=False) as g:
        for _ in range(g.num_layers):
            for x, _ in calib:
                g.model(x)
            g.update()


def export(model, name):
    try:
        from brevitas.export import export_qonnx
        model.eval()
        path = f"{OUT}/{name}_export.onnx"
        export_qonnx(model, torch.rand(1, 1, 28, 28), path)
        return path
    except Exception as e:                  # export problems must not lose the accuracy result
        print("  export failed:", e)
        return None


def log(rec):
    rec["time"] = time.strftime("%Y-%m-%d %H:%M")
    with open(f"{OUT}/results.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")
    print("RESULT", json.dumps(rec), flush=True)


# ---------------------------------------------------------------- runs
def run_fp32(epochs=10):
    data, test, _ = loaders()
    m = make_tfc()
    t = time.time(); train(m, data, epochs, 1e-3)
    torch.save(m.state_dict(), f"{OUT}/tfc_fp32.pth")
    log({"net": "TFC", "method": "fp32", "w": 32, "a": 32, "acc": evaluate(m, test),
         "epochs": epochs, "seconds": round(time.time() - t)})


def run_ptq(w, a, algo="gptq"):
    _, test, calib = loaders()
    m = load_fp32_into(make_tfc(w, a))
    t = time.time()
    calibrate(m, calib)                     # activation scales from 1,024 images
    if algo == "gptq":
        gptq(m, calib)                      # error-compensating weight rounding
    acc = evaluate(m, test)
    name = f"tfc_ptq-{algo}_w{w}a{a}"
    log({"net": "TFC", "method": f"ptq-{algo}", "w": w, "a": a, "acc": acc,
         "seconds": round(time.time() - t), "onnx": export(m, name)})


def run_qat(w, a, epochs=5):
    data, test, calib = loaders()
    m = load_fp32_into(make_tfc(w, a))
    calibrate(m, calib)                     # start QAT from calibrated scales
    t = time.time(); train(m, data, epochs, float(os.environ.get('QAT_LR', '1e-4')))
    acc = evaluate(m, test)
    name = f"tfc_qat_w{w}a{a}"
    log({"net": "TFC", "method": "qat", "w": w, "a": a, "acc": acc, "epochs": epochs,
         "seconds": round(time.time() - t), "onnx": export(m, name)})


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "fp32":
        run_fp32(int(sys.argv[2]) if len(sys.argv) > 2 else 10)
    elif cmd == "ptq":
        run_ptq(int(sys.argv[2]), int(sys.argv[3]), sys.argv[4] if len(sys.argv) > 4 else "gptq")
    elif cmd == "qat":
        run_qat(int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else 5)
    elif cmd == "all":
        if not os.path.exists(f"{OUT}/tfc_fp32.pth"):
            run_fp32()
        for w, a in [(8, 8), (4, 4), (2, 2)]:
            run_ptq(w, a, "minmax")
            run_ptq(w, a, "gptq")
            run_qat(w, a)
        run_qat(2, 1)                       # RQ2 pair to W1A2 (same BOPs)
        print("ALL DONE")
