import torch, json
from torchvision import datasets, transforms
from brevitas_examples.bnn_pynq.models import model_with_cfg
tf = transforms.ToTensor()
data = {"TFC": datasets.MNIST("data", train=False, download=True, transform=tf),
        "CNV": datasets.CIFAR10("data", train=False, download=True, transform=tf)}
res = {}
for net in ["TFC", "CNV"]:
    loader = torch.utils.data.DataLoader(data[net], batch_size=500)
    for cfg in ["1W1A", "1W2A", "2W2A"]:
        model, _ = model_with_cfg(f"{net}_{cfg}", pretrained=True); model.eval()
        ok = n = 0
        with torch.no_grad():
            for x, y in loader:
                ok += (model(x).argmax(1) == y).sum().item(); n += len(y)
        res[f"{net}_{cfg}"] = round(100 * ok / n, 2)
        print(f"{net}_{cfg}: {res[f'{net}_{cfg}']:.2f} %", flush=True)
json.dump(res, open("accuracy_pretrained.json", "w"), indent=1)
