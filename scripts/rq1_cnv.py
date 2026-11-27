"""RQ1 on CNV (CIFAR-10): PTQ vs. QAT, same architecture for all runs.

Usage (inside the FINN env, in ~/finn_builds):
  python rq1_cnv.py fp32 [epochs]              # train FP32 baseline -> rq1/cnv_fp32.pth  (default 30)
  python rq1_cnv.py ptq  W A [minmax|gptq]     # PTQ of the FP32 model
  python rq1_cnv.py qat  W A [epochs] [lr]     # QAT fine-tuning from FP32
  python rq1_cnv.py all                        # FP32 + PTQ/QAT for W8A8, W4A4, W2A2
Results are appended to rq1/results.jsonl; QONNX exports go to rq1/cnv_<method>_w<W>a<A>_export.onnx
Architecture = BNN-PYNQ CNV: 3x3 convs without padding, 64-64-pool-128-128-pool-256-256, FC 512-512-10.
"""
import json, os, sys, time
import torch, torch.nn as nn
from torchvision import datasets, transforms

import brevitas.nn as qnn
from brevitas.quant import Int8WeightPerTensorFloat, Int8WeightPerChannelFloat, Uint8ActPerTensorFloat
from brevitas.inject.enum import StatsOp, ScalingImplType
from brevitas.graph.calibrate import calibration_mode

OUT = "rq1"
FAKE = os.environ.get("RQ1_FAKE") == "1"   # quick smoke test without CIFAR-10
torch.manual_seed(0)
os.makedirs(OUT, exist_ok=True)


# ---------------------------------------------------------------- data
def loaders(batch=128):
    if FAKE:
        x, y = torch.rand(512, 3, 32, 32), torch.randint(0, 10, (512,))
        ds = torch.utils.data.TensorDataset(x, y)
        return (torch.utils.data.DataLoader(ds, batch_size=batch, shuffle=True),
                torch.utils.data.DataLoader(ds, batch_size=256),
                torch.utils.data.DataLoader(ds, batch_size=128))
    plain = transforms.ToTensor()          # [0,1], same as FINN's uint8/255 pre-processing
    aug = transforms.Compose([transforms.RandomCrop(32, padding=4),
                              transforms.RandomHorizontalFlip(), transforms.ToTensor()])
    tr = datasets.CIFAR10("data", train=True, download=True, transform=aug)
    te = datasets.CIFAR10("data", train=False, download=True, transform=plain)
    cal = torch.utils.data.Subset(datasets.CIFAR10("data", train=True, download=True, transform=plain),
                                  range(1024))                      # PTQ calibration: 1,024 images
    return (torch.utils.data.DataLoader(tr, batch_size=batch, shuffle=True, num_workers=2),
            torch.utils.data.DataLoader(te, batch_size=500),
            torch.utils.data.DataLoader(cal, batch_size=128))


# ---------------------------------------------------------------- model
class WQuant(Int8WeightPerTensorFloat):
    narrow_range = True


class WQuantAve(Int8WeightPerChannelFloat):
    """Per-channel, learned scale initialised from mean |w| (fewer weights round to 0 at 2 bit)."""
    narrow_range = True
    scaling_impl_type = ScalingImplType.PARAMETER_FROM_STATS
    scaling_stats_op = StatsOp.AVE


WQ = os.environ.get("WQ", "max")          # "max" (default, per-tensor max) or "ave"
WQC = WQuantAve if WQ == "ave" else WQuant
TAG = "" if WQ == "max" else "-ave"


def make_cnv(wbits=None, abits=None):
    q = wbits is not None
    conv = lambda i, o: (qnn.QuantConv2d(i, o, 3, bias=False, weight_quant=WQC, weight_bit_width=wbits)
                         if q else nn.Conv2d(i, o, 3, bias=False))
    lin = lambda i, o: (qnn.QuantLinear(i, o, bias=False, weight_quant=WQC, weight_bit_width=wbits)
                        if q else nn.Linear(i, o, bias=False))
    act = lambda: qnn.QuantReLU(act_quant=Uint8ActPerTensorFloat, bit_width=abits) if q else nn.ReLU()
    L = [qnn.QuantIdentity(act_quant=Uint8ActPerTensorFloat, bit_width=8, return_quant_tensor=False)
         if q else nn.Identity()]
    for i, o, pool in [(3, 64, False), (64, 64, True), (64, 128, False), (128, 128, True),
                       (128, 256, False), (256, 256, False)]:
        L += [conv(i, o), nn.BatchNorm2d(o), act()]
        if pool:
            L.append(nn.MaxPool2d(2))
    L.append(nn.Flatten())
    for i, o in [(256, 512), (512, 512)]:
        L += [lin(i, o), nn.BatchNorm1d(o), act(), nn.Dropout(0.2)]
    L.append(lin(512, 10))
    return nn.Sequential(*L)


# ---------------------------------------------------------------- helpers
@torch.no_grad()
def evaluate(model, test):
    model.eval(); ok = n = 0
    for x, y in test:
        ok += (model(x).argmax(1) == y).sum().item(); n += len(y)
    return round(100 * ok / n, 2)


def train(model, data, epochs, lr, wd=5e-4):
    opt = torch.optim.SGD(model.parameters(), lr=lr, momentum=0.9, weight_decay=wd, nesterov=True)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=lr, total_steps=epochs * len(data))
    lossf = nn.CrossEntropyLoss()
    for ep in range(epochs):
        model.train(); t = time.time()
        for x, y in data:
            opt.zero_grad(); lossf(model(x), y).backward(); opt.step(); sched.step()
        print(f"  epoch {ep + 1}/{epochs} done ({time.time() - t:.0f} s)", flush=True)


def load_fp32_into(qmodel):
    sd = torch.load(f"{OUT}/cnv_fp32.pth")
    _, unexpected = qmodel.load_state_dict(sd, strict=False)
    assert not unexpected, unexpected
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
        export_qonnx(model, torch.rand(1, 3, 32, 32), path)
        return path
    except Exception as e:
        print("  export failed:", e)
        return None


def log(rec):
    rec["time"] = time.strftime("%Y-%m-%d %H:%M")
    with open(f"{OUT}/results.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")
    print("RESULT", json.dumps(rec), flush=True)


# ---------------------------------------------------------------- runs
def run_fp32(epochs=30):
    data, test, _ = loaders()
    m = make_cnv()
    t = time.time(); train(m, data, epochs, 0.1)
    torch.save(m.state_dict(), f"{OUT}/cnv_fp32.pth")
    log({"net": "CNV", "method": "fp32", "w": 32, "a": 32, "acc": evaluate(m, test),
         "epochs": epochs, "seconds": round(time.time() - t)})


def run_ptq(w, a, algo="gptq"):
    _, test, calib = loaders()
    m = load_fp32_into(make_cnv(w, a))
    t = time.time()
    calibrate(m, calib)
    if algo == "gptq":
        gptq(m, calib)
    log({"net": "CNV", "method": f"ptq-{algo}", "w": w, "a": a, "acc": evaluate(m, test),
         "seconds": round(time.time() - t), "onnx": export(m, f"cnv_ptq-{algo}_w{w}a{a}")})


def run_qat(w, a, epochs=10, lr=0.01):
    data, test, calib = loaders()
    m = load_fp32_into(make_cnv(w, a))
    calibrate(m, calib)
    t = time.time(); train(m, data, epochs, lr)
    log({"net": "CNV", "method": "qat" + TAG, "w": w, "a": a, "acc": evaluate(m, test), "epochs": epochs,
         "lr": lr, "seconds": round(time.time() - t), "onnx": export(m, f"cnv_qat{TAG}_w{w}a{a}")})


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    arg = sys.argv[2:]
    if cmd == "fp32":
        run_fp32(int(arg[0]) if arg else 30)
    elif cmd == "ptq":
        run_ptq(int(arg[0]), int(arg[1]), arg[2] if len(arg) > 2 else "gptq")
    elif cmd == "qat":
        run_qat(int(arg[0]), int(arg[1]), int(arg[2]) if len(arg) > 2 else 10,
                float(arg[3]) if len(arg) > 3 else 0.01)
    elif cmd == "all":
        if not os.path.exists(f"{OUT}/cnv_fp32.pth"):
            run_fp32()
        for w, a in [(8, 8), (4, 4), (2, 2)]:
            run_ptq(w, a, "minmax")
            run_ptq(w, a, "gptq")
        run_qat(8, 8, 3, 0.005)
        run_qat(4, 4, 10, 0.01)
        run_qat(2, 2, 20, 0.02)
        print("ALL DONE")
