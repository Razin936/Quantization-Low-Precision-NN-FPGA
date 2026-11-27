# make_mnist_bins.py -- dump the MNIST test set as raw bytes for the bare-metal board test
# Run inside the finn env:  python make_mnist_bins.py
import os, hashlib
import numpy as np
from torchvision import datasets

root = os.path.expanduser("~/finn_builds/data")      # same folder eval_accuracy.py used
out  = os.path.expanduser("~/genesys_sys/data")
os.makedirs(out, exist_ok=True)

ds   = datasets.MNIST(root, train=False, download=False)
imgs = ds.data.numpy().astype(np.uint8)              # (10000, 28, 28), raw pixels 0..255
labs = ds.targets.numpy().astype(np.uint8)           # (10000,)
assert imgs.shape == (10000, 28, 28) and labs.shape == (10000,)

imgs.tofile(f"{out}/mnist_images.bin")               # 10000 * 784 = 7,840,000 bytes, row-major
labs.tofile(f"{out}/mnist_labels.bin")               # 10,000 bytes
print("images:", imgs.shape, imgs.nbytes, "bytes  md5", hashlib.md5(imgs.tobytes()).hexdigest()[:8])
print("labels:", labs.shape, labs.nbytes, "bytes  first 10:", labs[:10].tolist())
print("written to", out)
