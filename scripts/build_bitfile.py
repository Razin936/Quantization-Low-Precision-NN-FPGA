# Full FINN build (bitstream). Usage: python build_bitfile.py tfc|cnv [board] [target_fps]
import os, sys, torch
from brevitas.export import export_qonnx
import finn.builder.build_dataflow as build
import finn.builder.build_dataflow_config as build_cfg
from finn.util.pytorch import ToTensor
from qonnx.core.datatype import DataType
from qonnx.core.modelwrapper import ModelWrapper
from qonnx.transformation.insert_topk import InsertTopK
from qonnx.transformation.merge_onnx_models import MergeONNXModels

net   = sys.argv[1] if len(sys.argv) > 1 else "tfc"
board = sys.argv[2] if len(sys.argv) > 2 else "Pynq-Z2"
dflt  = {"tfc": (100000, 10000), "cnv": (1000, 80)}   # target_fps, mvau_wwidth_max
fps   = int(sys.argv[3]) if len(sys.argv) > 3 else dflt[net][0]
bdir  = os.environ["FINN_BUILD_DIR"]
tag = net if "_w" in net else net + "_w1a1"; net = tag.split("_")[0]
onnx_in = f"{bdir}/{tag}_export.onnx"
out_dir = f"{bdir}/{tag}_{board.replace('-','').lower()}_fps{fps}"

def pre(model, cfg):
    ishape = model.get_tensor_shape(model.graph.input[0].name)
    p = cfg.output_dir + "/preproc.onnx"
    export_qonnx(ToTensor(), torch.randn(ishape), p, opset_version=11)
    pm = ModelWrapper(p)
    pm.set_tensor_datatype(pm.graph.input[0].name, DataType["UINT8"])
    return model.transform(MergeONNXModels(pm))

def post(model, cfg):
    return model.transform(InsertTopK(k=1))

O = build_cfg.DataflowOutputType
cfg = build_cfg.DataflowBuildConfig(
    output_dir=out_dir,
    synth_clk_period_ns=10.0,
    board=board,
    shell_flow_type=build_cfg.ShellFlowType.VIVADO_ZYNQ,
    target_fps=fps,
    mvau_wwidth_max=dflt[net][1],
    inject_steps_before={"step_qonnx_to_finn": [pre, post]},
    generate_outputs=[O.ESTIMATE_REPORTS, O.STITCHED_IP, O.OOC_SYNTH,
                      O.BITFILE, O.PYNQ_DRIVER, O.DEPLOYMENT_PACKAGE],
)
print("OUT:", out_dir)
sys.exit(build.build_dataflow_cfg(onnx_in, cfg))
