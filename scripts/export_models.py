import torch
from brevitas.export import export_qonnx
from brevitas_examples.bnn_pynq.models import model_with_cfg
for net, shape in [("tfc", (1,1,28,28)), ("cnv", (1,3,32,32))]:
    for w, a in [(1,2), (2,2)]:
        name = f"{net.upper()}_{w}W{a}A"
        model, _ = model_with_cfg(name, pretrained=True)
        model.eval()
        out = f"{net}_w{w}a{a}_export.onnx"
        export_qonnx(model, torch.randn(shape), out)
        print("OK", name, "->", out)
