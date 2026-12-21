"""Employee portraits: one saved prompt per employee, one cached picture made from it by ComfyUI (Juggernaut XL).

The prompt is a shared template with small, repeatable changes (hair, attire, place) taken from the employee id, so the same person
always gets the same prompt; it is saved on the employee row. The picture is a cache: it is made once, kept as a file under the studio
folder, and made again only when asked (`force`). ComfyUI is optional; without it the prompt is still saved.
"""
from __future__ import annotations

import base64
import hashlib
import json
import random
import re
import time
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request

from . import studio, vfs
from .errors import ChakraError

DEFAULT_URL = "http://127.0.0.1:8188"
NEGATIVE = ("cgi, 3d render, airbrushed, plastic skin, smooth skin, heavy makeup, overly revealing, swimsuit, cartoon, anime, deformed hands, extra fingers, "
            "bad anatomy, watermark, text, logo, blurry, lowres, formal suit, studio backdrop")
HERITAGE = ["Russian", "French", "Italian", "German", "British"]
HAIR_COLORS = ["platinum blonde", "golden blonde", "light ash brown", "chestnut brown", "dark chocolate brown", "jet black",
               "auburn", "copper red", "strawberry blonde", "dark blonde", "medium brown", "soft black"]
HAIR_STYLES = ["tied back in a loose low bun with wispy strands", "worn loose in soft shoulder-length waves", "sleek in a high ponytail",
               "in a messy side braid", "in a short tousled bob with sun-lightened ends", "in long curls pinned half up", "in a relaxed low twist",
               "held back with a silk scarf", "in beach waves with a center part", "in a low chignon", "in a side-swept pixie cut", "half-up half-down with loose curls"]
ATTIRE = ["a breathable white linen button-down with rolled-up sleeves and a light beige linen midi skirt, a delicate gold pendant",
          "a fitted white tank top and a flowing printed maxi skirt, small gold hoops", "a chic Italian summer outfit: a silk camisole, tailored linen trousers and leather sandals",
          "an effortless French-girl look: a striped breton top, high-waisted jeans and a straw bag", "a ribbed tank top, a cotton maxi skirt and sunglasses pushed up into her hair",
          "a sleeveless sundress in soft terracotta with a thin belt", "a relaxed linen shirt over a tank top and wide-leg cream trousers",
          "an elegant evening look: a black satin bodycon midi dress with strappy sandals, a light cardigan over her shoulders"]
PLACES = ["standing on a sunlit cobblestone street in a coastal Mediterranean town", "on a terrace above a harbour with white boats behind her", "at a pavement cafe in a sunny old-town square",
          "beside a lemon tree on a hillside villa terrace", "on a seaside promenade with palm trees", "in a flower-filled lane with pastel shuttered houses",
          "on a ferry deck with the coast behind her", "in a golden-hour market square"]
TONE = {"owner": "cheerful, friendly and confident", "lead": "cheerful, friendly and easygoing", "specialist": "cheerful, friendly and curious"}
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}


def _pick(options: list[str], seed: int, salt: int) -> str:
    return options[(seed >> (salt * 4)) % len(options)]


def seed_of(emp_id: str) -> int:
    return int(hashlib.sha256(emp_id.encode()).hexdigest()[:8], 16)


def build_prompt(emp: dict, role_name: str) -> str:
    s = seed_of(emp["id"])
    return (f"medium waist-up candid portrait of a {24 + s % 14}-year-old European woman, {_pick(HERITAGE, s, 0)} heritage, fair complexion, sharp dark brown eyes, bright friendly smile, "
            f"{_pick(HAIR_COLORS, s, 4)} hair {_pick(HAIR_STYLES, s, 5)}, wearing {_pick(ATTIRE, s, 2)}, {_pick(PLACES, s, 3)}, {TONE.get(emp['level'], 'relaxed')} expression, "
            f"a small hint of her work as {role_name}, golden hour natural sunlight, shallow depth of field, shot on Canon EOS R5, 50mm f/1.4 lens, natural skin texture, authentic lifestyle photography")


def _call(base: str, path: str, body: dict | None = None, timeout: float = 30):
    req = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise ChakraError("runtime_error", f"ComfyUI answered {e.code}: {e.read().decode('utf-8', 'replace')[:300]}") from e
    except (urllib.error.URLError, OSError) as e:
        raise ChakraError("runtime_error", f"cannot reach ComfyUI at {base}: {getattr(e, 'reason', e)}") from e


def _base(ctx, req: dict) -> str:
    return str(req.get("baseUrl") or ctx.settings.get("comfyui_url") or DEFAULT_URL).rstrip("/")


def _checkpoint(ctx, base: str, req: dict) -> str:
    names = json.loads(_call(base, "/object_info/CheckpointLoaderSimple"))["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
    want = str(req.get("checkpoint") or ctx.settings.get("comfyui_checkpoint") or "")
    pick = want if want in names else next((n for n in names if "juggernaut" in n.lower()), "")
    if not pick:
        raise ChakraError("config_missing", "no Juggernaut XL checkpoint in ComfyUI (set comfyui_checkpoint)")
    return pick


def _faces(ctx, req: dict):
    """Reference face pictures from `facesDir`/`portrait_faces_dir`; none configured means text-to-image only."""
    d = str(req.get("facesDir") or ctx.settings.get("portrait_faces_dir") or "")
    return sorted(p for p in Path(d).iterdir() if p.suffix.lower() in IMG_EXT) if d and Path(d).is_dir() else []


def _upload(base: str, f) -> str:
    """Put the reference face in ComfyUI's input folder; returns the name it has there."""
    boundary = "----chakra" + hashlib.sha1(f.name.encode()).hexdigest()[:12]
    name = "chakra_face_" + re.sub(r"[^A-Za-z0-9_.-]", "_", f.name)
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n").encode() + f.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(base + "/upload/image", body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())["name"]
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        raise ChakraError("runtime_error", f"cannot upload the reference face to ComfyUI: {getattr(e, 'reason', e)}") from e


def _graph(ckpt: str, prompt: str, seed: int, face: str = "") -> dict:
    """Juggernaut XL text to image; with a reference picture, image to image from it."""
    g = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": NEGATIVE, "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {"width": 832, "height": 1216, "batch_size": 1}},
        "5": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0], "seed": seed,
                                                     "steps": 20, "cfg": 6, "sampler_name": "dpmpp_2m", "scheduler": "karras", "denoise": 1}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "ImageScale", "inputs": {"image": ["6", 0], "upscale_method": "lanczos", "width": 416, "height": 608, "crop": "disabled"}},  # a small file: it is a profile picture
        "8": {"class_type": "SaveImage", "inputs": {"images": ["7", 0], "filename_prefix": "chakra_portrait"}},
    }
    if face:  # image to image: the reference seeds pose, light and likeness; low denoise keeps that face while the prompt changes hair, eyes and attire
        g |= {
            "10": {"class_type": "LoadImage", "inputs": {"image": face}},
            "11": {"class_type": "ImageScale", "inputs": {"image": ["10", 0], "upscale_method": "lanczos", "width": 832, "height": 1216, "crop": "center"}},
            "12": {"class_type": "VAEEncode", "inputs": {"pixels": ["11", 0], "vae": ["1", 2]}},
        }
        g["5"]["inputs"] |= {"latent_image": ["12", 0], "denoise": 0.5}
    return g


def _employee(ctx, req: dict) -> tuple[dict, str]:
    emp = studio._get(ctx, "virtual_employees", req.get("employeeId"), "employee")
    roles = {r["id"]: r for r in studio._rows(ctx, "role_templates")}
    return emp, roles.get(emp["role_template_id"], {}).get("name", "")


def _ensure_prompt(ctx, emp: dict, role_name: str) -> dict:
    if emp["portrait_prompt"] and emp["portrait_seed"]:
        return emp
    return studio._save(ctx, "virtual_employees", dict(emp) | {"portrait_prompt": build_prompt(emp, role_name), "portrait_seed": str(seed_of(emp["id"]))})


def _file(ctx, emp: dict):
    return studio.images_root(ctx) / emp["portrait_path"] if emp["portrait_path"] else None  # the row holds the path inside the images folder


def prompts(ctx, req: dict) -> dict:
    """Save a portrait prompt for every active employee of a division (or the one employee) that has none."""
    studio._owner(ctx, req)
    rebuild = bool(req.get("rebuild"))  # write the prompts again from the current template (a changed template does not touch saved ones otherwise)
    if req.get("employeeId"):
        emps = [studio._get(ctx, "virtual_employees", req["employeeId"], "employee")]
    else:
        studio._get(ctx, "divisions", req.get("divisionId"), "division")
        emps = [e for e in studio._rows(ctx, "virtual_employees", division_id=req["divisionId"]) if e["status"] == "active"]
    roles = {r["id"]: r for r in studio._rows(ctx, "role_templates")}
    out = [_ensure_prompt(ctx, dict(e) | ({"portrait_prompt": ""} if rebuild else {}), roles.get(e["role_template_id"], {}).get("name", "")) for e in emps]
    return {"items": [{"id": e["id"], "prompt": e["portrait_prompt"], "seed": e["portrait_seed"]} for e in out]}


def get(ctx, req: dict) -> dict:
    studio._gate(ctx, req)
    emp, _ = _employee(ctx, req)
    f = _file(ctx, emp)
    img = "data:image/png;base64," + base64.b64encode(f.read_bytes()).decode() if f and f.is_file() else ""
    return {"employeeId": emp["id"], "image": img, "prompt": emp["portrait_prompt"], "seed": emp["portrait_seed"]}


def generate(ctx, req: dict) -> dict:
    """Make the picture from the saved prompt, once. Cached unless `force`; `prompt` replaces the saved prompt and forces a new picture."""
    studio._owner(ctx, req)
    emp, role = _employee(ctx, req)
    if req.get("prompt"):
        emp = studio._save(ctx, "virtual_employees", dict(emp) | {"portrait_prompt": studio._t(req, "prompt", limit=1500)})
    emp = _ensure_prompt(ctx, emp, role)
    f = _file(ctx, emp)
    if f and f.is_file() and not req.get("force") and not req.get("prompt"):
        return {"employeeId": emp["id"], "cached": True, "path": emp["portrait_path"]}
    base = _base(ctx, req)
    seed = random.randint(0, 2**32 - 1) + (int(req["variation"]) if req.get("variation") else 0)  # a fresh seed each picture
    faces = _faces(ctx, req)
    face = _upload(base, random.choice(faces)) if faces else ""  # a random face picture each time, so pictures differ
    graph = _graph(_checkpoint(ctx, base, req), emp["portrait_prompt"], seed, face)
    vfs.write_json(ctx, "workflows/portrait-img2img.json", graph, indent=2)  # kept so the same workflow can be opened and tried by hand in ComfyUI
    queued = json.loads(_call(base, "/prompt", {"prompt": graph}))
    pid, deadline = queued["prompt_id"], time.time() + float(ctx.settings.get("comfyui_timeout") or 600)
    while time.time() < deadline:
        hist = json.loads(_call(base, f"/history/{pid}")).get(pid)
        if hist and hist.get("outputs"):
            img = next(i for o in hist["outputs"].values() for i in o.get("images", []))
            q = urllib.parse.urlencode({"filename": img["filename"], "subfolder": img.get("subfolder", ""), "type": img.get("type", "output")})
            rel = f"portraits/{emp['id']}.png"
            dest = studio.images_root(ctx) / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(_call(base, f"/view?{q}", timeout=60))
            studio._save(ctx, "virtual_employees", dict(emp) | {"portrait_path": rel, "portrait_seed": str(seed)})
            return {"employeeId": emp["id"], "cached": False, "path": rel, "reference": face, "workflow": "workflows/portrait-img2img.json"}
        if hist and hist.get("status", {}).get("status_str") == "error":
            raise ChakraError("runtime_error", "ComfyUI could not make the picture (see its console)")
        time.sleep(1.5)
    raise ChakraError("runtime_error", f"ComfyUI did not finish within the time limit ({base})")


def status(ctx, req: dict) -> dict:
    studio._gate(ctx, req)
    base = _base(ctx, req)
    try:
        return {"url": base, "reachable": True, "checkpoint": _checkpoint(ctx, base, req)}
    except ChakraError as e:
        return {"url": base, "reachable": e.code != "runtime_error", "checkpoint": "", "message": e.message}


COMMANDS = {("studio", "portrait-prompts"): prompts, ("studio", "portrait-get"): get, ("studio", "portrait-generate"): generate, ("studio", "portrait-status"): status}
