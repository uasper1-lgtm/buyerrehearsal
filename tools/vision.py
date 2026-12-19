"""Fetch the on-device model assets, outside app requests."""
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

root=Path(__file__).resolve().parents[1]
src=root/"node_modules/@mediapipe/tasks-vision"
dest=root/"buyerrehearsal/static/vision"
dest.mkdir(exist_ok=True,parents=True)
shutil.copytree(src/"wasm",dest/"wasm",dirs_exist_ok=True)
shutil.copy(src/"vision_bundle.mjs",dest)

def fetch(kind):
    model=kind+"_landmarker"
    variant=model+"_lite" if kind=="pose" else model
    name=dest/(kind+".task")
    if name.exists():
        return
    url=f"https://storage.googleapis.com/mediapipe-models/{model}/{variant}/float16/1/{variant}.task"
    with urlopen(url,timeout=90) as response:
        data=response.read()
    if len(data)<500000:
        raise ValueError(f"Bad model: {kind}")
    name.write_bytes(data)
    print(kind,len(data))

with ThreadPoolExecutor(3) as pool:
    list(pool.map(fetch,["face","pose","hand"]))
