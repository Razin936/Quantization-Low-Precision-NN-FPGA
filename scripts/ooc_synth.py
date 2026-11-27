import sys
from qonnx.core.modelwrapper import ModelWrapper
from finn.transformation.fpgadataflow.synth_ooc import SynthOutOfContext
d = sys.argv[1].rstrip("/")
m = ModelWrapper(f"{d}/intermediate_models/step_create_stitched_ip.onnx")
m = m.transform(SynthOutOfContext(part="xczu3eg-sfvc784-2-e", clk_period_ns=10.0))
r = m.get_metadata_prop("res_total_ooc_synth")
print("OOC", d, r, flush=True)
open(f"{d}/report/ooc_synth_manual.txt", "w").write(str(r))
