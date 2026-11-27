# FINN accelerator IP (no shell, no bitfile) for Digilent Genesys ZU-5EV
# Part on board sticker: XCZU5EV-1SFVC784E  ->  xczu5ev-sfvc784-1-e
# Usage: python build_genesys.py <path/to/xxx_export.onnx> <target_fps> [mvau_wwidth_max]
import os, sys, torch
from brevitas.export import export_qonnx
import finn.builder.build_dataflow as build
import finn.builder.build_dataflow_config as build_cfg
from finn.util.pytorch import ToTensor
from qonnx.core.datatype import DataType
from qonnx.core.modelwrapper import ModelWrapper
from qonnx.transformation.insert_topk import InsertTopK
from qonnx.transformation.merge_onnx_models import MergeONNXModels

PART    = "xczu5ev-sfvc784-1-e"
onnx_in = os.path.abspath(sys.argv[1])
fps     = int(sys.argv[2])
wmax    = int(sys.argv[3]) if len(sys.argv) > 3 else 10000
bdir    = os.environ["FINN_BUILD_DIR"]
name    = os.path.basename(onnx_in).replace("_export.onnx", "")
out_dir = f"/home/shale/finn_builds/{name}_genesyszu5ev_fps{fps}"

def pre(model, cfg):   # same as build_bitfile.py: UINT8 image in, /255 inside
    ishape = model.get_tensor_shape(model.graph.input[0].name)
    p = cfg.output_dir + "/preproc.onnx"
    export_qonnx(ToTensor(), torch.randn(ishape), p, opset_version=11)
    pm = ModelWrapper(p)
    pm.set_tensor_datatype(pm.graph.input[0].name, DataType["UINT8"])
    return model.transform(MergeONNXModels(pm))

def post(model, cfg):  # same as build_bitfile.py: output = top-1 class index
    return model.transform(InsertTopK(k=1))

O = build_cfg.DataflowOutputType
cfg = build_cfg.DataflowBuildConfig(
    output_dir=out_dir,
    synth_clk_period_ns=10.0,
    fpga_part=PART,                     # chip only, no board shell
    target_fps=fps,
    mvau_wwidth_max=wmax,
    inject_steps_before={"step_qonnx_to_finn": [pre, post]},
    generate_outputs=[O.ESTIMATE_REPORTS, O.STITCHED_IP, O.OOC_SYNTH],
)
os.makedirs(out_dir, exist_ok=True)
print("IN :", onnx_in)
print("OUT:", out_dir)
sys.exit(build.build_dataflow_cfg(onnx_in, cfg))
