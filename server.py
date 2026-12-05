"""Hani 3D Studio - offline agent.
Ollama (local LLM) writes Blender Python -> Blender (headless) runs it ->
errors go back to the model for self-repair -> STL / GLB / preview are produced.
Nothing leaves your PC."""
import base64, glob, io, json, os, re, shutil, subprocess, time, uuid, urllib.request
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE = Path(__file__).parent
PROJECTS = BASE / "projects"
PROJECTS.mkdir(exist_ok=True)
OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
CHAT_MODEL = os.environ.get("HANI_CHAT_MODEL", "llama3.2")          # general chat
MODEL_3D = os.environ.get("HANI_3D_MODEL", "qwen2.5-coder:3b")      # Blender code / 3D
VISION_MODEL = os.environ.get("HANI_VISION_MODEL", "qwen2.5vl:3b")  # reads images
MAX_TRIES = 3
BLENDER_TIMEOUT = 180

SYSTEM = """You are Hani, an offline 3D modeling agent. You build 3D-printable models by writing Blender Python (bpy).
The user may write Arabic (Gulf dialect) or English. Understand the request, but write code and comments in English.

Reply format (strict):
1. One short sentence, in the user's language, saying what you will build.
2. ONE ```python code block with the complete script. Nothing after it.

Script rules:
- Blender 4.x. The scene is already empty. Do NOT reset the scene, do NOT export, do NOT render, do NOT save: that is done for you.
- `import bpy, bmesh, math` and `from mathutils import Vector` are already available.
- Units are millimeters. A typical object is 20-150 units. Keep the base on Z=0 so it prints flat.
- Build with primitives (bpy.ops.mesh.primitive_*_add), modifiers (BOOLEAN, BEVEL, ARRAY, MIRROR, SOLIDIFY) and bmesh.
  KEEP IT SIMPLE: a plain cube, sphere or cylinder needs ONE primitive_*_add call and NO modifiers.
  Apply any modifier with the ready helper apply_mod(obj, "ModifierName") (never bpy.ops.object.modifier_apply).
  After a boolean, delete the cutter object. Never enter edit mode (no bpy.ops.object.mode_set).
- COLOR: if the user asks for a color, call the ready helper set_color(obj, (r, g, b)) on the object, values 0..1
  (red = (0.9, 0.05, 0.05), blue = (0.05, 0.2, 0.9), green = (0.1, 0.7, 0.2), white = (0.95, 0.95, 0.95)). Do not build materials by hand.
- SOLIDS ONLY: every model needs real thickness in X, Y and Z. A disc or round plate = primitive_cylinder_add(radius=..., depth=...).
  Never use primitive_circle_add, primitive_plane_add or primitive_grid_add alone (they have no volume and cannot be printed).
- FLAT SHAPES: if the user asks for a 2D shape (circle, square, triangle, star, heart...), build it as a solid plate 3 mm thick
  (unless a thickness is given), with its bottom on Z=0. A circle = a round disc made with primitive_cylinder_add.
- Make the model one watertight solid when possible. Use named variables for every dimension at the top.
- Never use external files, add-ons, the internet or input().
- When asked to modify the current script, return the full updated script, not a diff.

Example body:
```python
width, depth, height, wall = 60, 40, 30, 2
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, height / 2))
box = bpy.context.active_object
box.scale = (width, depth, height)
bpy.ops.object.transform_apply(scale=True)
```

Example 2 (rounded cube, one modifier):
```python
size, r = 30, 3
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, size / 2))
cube = bpy.context.active_object
cube.scale = (size, size, size)
bpy.ops.object.transform_apply(scale=True)
bev = cube.modifiers.new("Bevel", 'BEVEL')
bev.width = r
bev.segments = 4
apply_mod(cube, "Bevel")
```

Example 3 (open box using a boolean cut):
```python
w, d, h, wall = 60, 40, 30, 2
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, h / 2))
box = bpy.context.active_object
box.scale = (w, d, h)
bpy.ops.object.transform_apply(scale=True)
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, h / 2 + wall))
cut = bpy.context.active_object
cut.scale = (w - 2 * wall, d - 2 * wall, h)
bpy.ops.object.transform_apply(scale=True)
mod = box.modifiers.new("Cut", 'BOOLEAN')
mod.operation = 'DIFFERENCE'
mod.object = cut
apply_mod(box, "Cut")
bpy.data.objects.remove(cut, do_unlink=True)
```

Example 4 (red cube):
```python
size = 30
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, size / 2))
cube = bpy.context.active_object
cube.scale = (size, size, size)
bpy.ops.object.transform_apply(scale=True)
set_color(cube, (0.9, 0.05, 0.05))
```

Example 5 (the user asked for "a red circle": a round disc 3 mm thick):
```python
radius, thickness = 30, 3
bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=thickness, vertices=64, location=(0, 0, thickness / 2))
disc = bpy.context.active_object
set_color(disc, (0.9, 0.05, 0.05))
```"""

PRELUDE = '''import bpy, bmesh, math, os, json
from mathutils import Vector
OUT_DIR = r"__OUT__"
bpy.ops.wm.read_factory_settings(use_empty=True)

def apply_mod(obj, name=None):
    """Apply a modifier safely: enables it first, falls back to the evaluated mesh."""
    bpy.context.view_layer.objects.active = obj
    for o in list(bpy.context.selected_objects):
        o.select_set(False)
    obj.select_set(True)
    mods = [obj.modifiers[name]] if name else list(obj.modifiers)
    for m in mods:
        m.show_viewport = True
        m.show_render = True
        try:
            bpy.ops.object.modifier_apply(modifier=m.name)
        except RuntimeError:
            dg = bpy.context.evaluated_depsgraph_get()
            me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
            old = obj.data
            obj.modifiers.remove(m)
            obj.data = me
            bpy.data.meshes.remove(old)

def set_color(obj, rgb, name="Color"):
    """Give an object a solid color. rgb values are 0..1, e.g. red = (1, 0, 0)."""
    rgba = (rgb[0], rgb[1], rgb[2], 1.0)
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = rgba
    try:
        mat.use_nodes = True
    except Exception:
        pass
    nt = mat.node_tree
    if nt:
        bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if bsdf is None:
            bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
            out = next((n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL'), None) or nt.nodes.new("ShaderNodeOutputMaterial")
            nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        bsdf.inputs["Base Color"].default_value = rgba
    obj.data.materials.clear()
    obj.data.materials.append(mat)
'''

POSTLUDE = '''
def _finish():
    sc = bpy.context.scene
    meshes = [o for o in sc.objects if o.type == 'MESH']
    if not meshes:
        raise RuntimeError("The script created no mesh objects")
    bpy.ops.object.select_all(action='DESELECT')
    for o in meshes: o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    size = mx - mn
    if max(size) < 1e-3:
        raise RuntimeError("The model is empty or has zero size")
    if sum(len(o.data.polygons) for o in meshes) == 0:
        raise RuntimeError("The mesh has no faces (only points or edges). Build SOLID objects with primitive_cube_add, primitive_cylinder_add or primitive_uv_sphere_add. Never use primitive_circle_add, primitive_plane_add or primitive_grid_add alone.")
    if min(size) < 0.2:
        raise RuntimeError("The model is flat: size is %.1f x %.1f x %.1f mm. It must be a solid with at least 1 mm thickness in X, Y and Z (a round plate = primitive_cylinder_add with radius and depth)." % (size.x, size.y, size.z))
    stl = os.path.join(OUT_DIR, "model.stl")
    try:
        bpy.ops.wm.stl_export(filepath=stl, export_selected_objects=True)
    except AttributeError:
        bpy.ops.export_mesh.stl(filepath=stl, use_selection=True)
    bpy.ops.export_scene.gltf(filepath=os.path.join(OUT_DIR, "model.glb"), export_format='GLB', use_selection=True)
    center = (mn + mx) / 2
    dist = max(size) * 2.4
    cd = bpy.data.cameras.new("cam"); cam = bpy.data.objects.new("cam", cd)
    sc.collection.objects.link(cam)
    cam.location = center + Vector((1, -1.3, 0.9)).normalized() * dist
    cam.rotation_euler = (center - cam.location).to_track_quat('-Z', 'Y').to_euler()
    cd.clip_start = dist / 100; cd.clip_end = dist * 10
    sc.camera = cam
    w = bpy.data.worlds.new("w"); w.color = (0.93, 0.93, 0.97); sc.world = w
    sc.render.engine = 'BLENDER_WORKBENCH'
    sc.display.shading.light = 'STUDIO'
    sc.display.shading.color_type = 'MATERIAL'
    sc.render.resolution_x, sc.render.resolution_y = 900, 675
    sc.render.filepath = os.path.join(OUT_DIR, "preview.png")
    bpy.ops.render.render(write_still=True)
    info = {"size": [round(v, 1) for v in size], "verts": sum(len(o.data.vertices) for o in meshes)}
    with open(os.path.join(OUT_DIR, "info.json"), "w") as f: json.dump(info, f)
    print("HANI_OK")
_finish()
'''


def find_blender():
    for c in [os.environ.get("BLENDER_PATH"), shutil.which("blender")]:
        if c and os.path.exists(c):
            return c
    pats = [r"C:\Program Files\Blender Foundation\Blender *\blender.exe",
            "/Applications/Blender.app/Contents/MacOS/Blender", "/usr/bin/blender"]
    for p in pats:
        hits = sorted(glob.glob(p))
        if hits:
            return hits[-1]
    return None


def ollama(path, body=None, timeout=600):
    req = urllib.request.Request(OLLAMA + path, data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def ev(kind, **data):
    return "data: " + json.dumps({"type": kind, **data}, ensure_ascii=False) + "\n\n"


def extract(reply):
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", reply, re.S)
    if m:
        return reply[:m.start()].strip(), m.group(1).strip()
    if "bpy" in reply:
        return "", reply.strip()
    return reply.strip(), ""


def fix_colors(code):
    """Small models often write RGB (3 values) where Blender wants RGBA (4). Add alpha automatically."""
    def f(m):
        items = [x.strip() for x in m.group(2).split(",") if x.strip()]
        return m.group(1) + "(" + ", ".join(items + ["1.0"]) + ")" if len(items) == 3 else m.group(0)
    return re.sub(r"(\.(?:diffuse_color|color)\s*=\s*)\(([^()]*)\)", f, code)


def run_blender(blender, pdir, code):
    for f in ("model.stl", "model.glb", "preview.png", "info.json"):
        (pdir / f).unlink(missing_ok=True)
    wrapper = PRELUDE.replace("__OUT__", str(pdir)) + "\n" + fix_colors(code) + "\n" + POSTLUDE
    (pdir / "_run.py").write_text(wrapper, encoding="utf-8")
    try:
        p = subprocess.run([blender, "-b", "--factory-startup", "--python", str(pdir / "_run.py")],
                           capture_output=True, text=True, timeout=BLENDER_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, "Blender timed out. Avoid huge loops, very high subdivision or heavy booleans."
    out = (p.stdout or "") + "\n" + (p.stderr or "")
    if "HANI_OK" in out and (pdir / "info.json").exists():
        return json.loads((pdir / "info.json").read_text()), ""
    lines = [l for l in out.splitlines() if l.strip()]
    return None, "\n".join(lines[-14:])[-1500:]


CHAT_SYSTEM = """You are Hani, a friendly offline AI assistant inside Hani 3D Studio.
Reply in the user's language and dialect (Arabic Gulf or English). Be concise, practical and honest.
You know 3D modeling, 3D printing, Blender, Three.js and programming.
If the user wants an actual 3D model made, tell them to describe it and you will build it.
Use ``` code blocks for code."""


def ollama_stream(messages, model=None):
    body = {"model": model or CHAT_MODEL, "messages": messages, "stream": True, "options": {"temperature": 0.6, "num_ctx": 8192}}
    req = urllib.request.Request(OLLAMA + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        for line in r:
            if not line.strip():
                continue
            d = json.loads(line)
            t = d.get("message", {}).get("content", "")
            if t:
                yield t
            if d.get("done"):
                break


def classify(prompt):
    """BUILD = create/modify a 3D object, CHAT = anything else."""
    try:
        out = ollama("/api/chat", {"model": CHAT_MODEL, "stream": False, "options": {"temperature": 0, "num_predict": 4},
                                   "messages": [{"role": "system", "content": "Decide if the user message asks to CREATE or MODIFY a 3D object/model (BUILD), or is anything else such as a question or conversation (CHAT). Answer with exactly one word: BUILD or CHAT."},
                                                {"role": "user", "content": prompt}]}, timeout=90)["message"]["content"]
        return "3d" if "BUILD" in out.upper() else "chat"
    except Exception:
        return "chat"


def read_files(files):
    """Attached files -> (text to add to the prompt, list of base64 images)."""
    text, images = "", []
    for f in (files or [])[:4]:
        name = str(f.get("name", "file")); data = f.get("data", "")
        ext = name.lower().rsplit(".", 1)[-1]
        try:
            raw = base64.b64decode(data)
        except Exception:
            continue
        if ext in ("png", "jpg", "jpeg", "webp", "gif"):
            images.append(data)
        elif ext == "pdf":
            try:
                from pypdf import PdfReader
                body = "\n".join((pg.extract_text() or "") for pg in PdfReader(io.BytesIO(raw)).pages[:30]).strip()
            except Exception as e:
                body = "(could not read this PDF: %s)" % e
            text += "\n\n[File: %s]\n%s" % (name, body[:12000] or "(no selectable text: probably a scanned PDF)")
        else:
            text += "\n\n[File: %s]\n%s" % (name, raw.decode("utf-8", "ignore")[:12000])
    return text, images


class Chat(BaseModel):
    prompt: str
    project_id: str | None = None
    mode: str = "auto"
    history: list[dict] = []
    files: list[dict] = []


app = FastAPI(title="Hani 3D Studio")


@app.get("/api/health")
def health():
    res = {"build": "files-1", "model": MODEL_3D, "chat_model": CHAT_MODEL, "ollama": False, "model_installed": False, "blender": find_blender()}
    try:
        names = [m["name"] for m in ollama("/api/tags", timeout=3)["models"]]
        res["ollama"] = True
        has = lambda m: any(n == m or n.split(":")[0] == m for n in names)
        missing = [m for m in (CHAT_MODEL, MODEL_3D) if not has(m)]
        res["model_installed"] = not missing
        res["vision_installed"] = has(VISION_MODEL)
        if missing:
            res["model"] = missing[0]
    except Exception:
        pass
    return res


@app.get("/api/projects")
def projects():
    items = []
    for d in PROJECTS.iterdir():
        m = d / "meta.json"
        if m.exists():
            items.append(json.loads(m.read_text(encoding="utf-8")))
    return sorted(items, key=lambda x: x["time"], reverse=True)[:30]


@app.post("/api/chat")
def chat(req: Chat):
    file_text, images = read_files(req.files)

    def build_stream():
        blender = find_blender()
        if not blender:
            yield ev("error", text="Blender not found. Install Blender 4.x or set BLENDER_PATH.")
            return
        pid = req.project_id or time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
        pdir = PROJECTS / pid
        pdir.mkdir(exist_ok=True)
        messages = [{"role": "system", "content": SYSTEM}]
        script = pdir / "script.py"
        if script.exists():
            messages += [{"role": "user", "content": "Current script of the model:\n```python\n" + script.read_text(encoding="utf-8") + "\n```\nModify it according to my next request."},
                         {"role": "assistant", "content": "Understood. Tell me the change."}]
        user_prompt = req.prompt + file_text
        if images:
            yield ev("status", text="Looking at the image...")
            try:
                d = ollama("/api/chat", {"model": VISION_MODEL, "stream": False, "options": {"temperature": 0.2},
                                         "messages": [{"role": "user", "images": images,
                                                       "content": "Describe the main object in this image for a 3D modeler: overall shape, proportions, parts, colors. Be concise."}]})["message"]["content"]
                user_prompt += "\n\n[Image description]\n" + d
            except Exception as e:
                yield ev("warn", text="Could not read the image (%s). Run: ollama pull %s" % (e, VISION_MODEL))
        messages.append({"role": "user", "content": user_prompt})

        for attempt in range(1, MAX_TRIES + 1):
            yield ev("status", text="Thinking..." if attempt == 1 else f"Repairing the script (attempt {attempt}/{MAX_TRIES})...")
            try:
                reply = ollama("/api/chat", {"model": MODEL_3D, "messages": messages, "stream": False,
                                             "options": {"temperature": 0.3, "num_ctx": 8192}})["message"]["content"]
            except Exception as e:
                yield ev("error", text=f"Cannot reach Ollama ({e}). Run: ollama serve, then: ollama pull {MODEL_3D}")
                return
            plan, code = extract(reply)
            if plan:
                yield ev("plan", text=plan)
            if not code:
                messages += [{"role": "assistant", "content": reply},
                             {"role": "user", "content": "Reply again with the Blender script inside one ```python block."}]
                continue
            script.write_text(code, encoding="utf-8")
            yield ev("code", text=code)
            yield ev("status", text="Running in Blender...")
            info, err = run_blender(blender, pdir, code)
            if info:
                s = " x ".join(str(v) for v in info["size"])
                (pdir / "meta.json").write_text(json.dumps(
                    {"id": pid, "prompt": req.prompt, "time": time.time(), "size": s}, ensure_ascii=False), encoding="utf-8")
                yield ev("result", project_id=pid, size=s + " mm", verts=info["verts"])
                return
            yield ev("warn", text="The script failed:\n" + err)
            messages += [{"role": "assistant", "content": reply},
                         {"role": "user", "content": "The script failed in Blender with this error:\n" + err +
                          "\nFix it and return the complete corrected script in one ```python block. "
                          "Make it simpler: avoid modifiers unless really needed, and apply them with apply_mod(obj, \"Name\")."}]
        yield ev("error", text="I could not get a working model after several attempts. Try describing it in simpler steps.")

    def chat_stream():
        msgs = [{"role": "system", "content": CHAT_SYSTEM}]
        msgs += [{"role": m["role"], "content": m["content"]} for m in req.history[-20:]
                 if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)]
        um = {"role": "user", "content": req.prompt + file_text}
        if images:
            um["images"] = images
        msgs.append(um)
        try:
            for t in ollama_stream(msgs, VISION_MODEL if images else None):
                yield ev("token", text=t)
        except Exception as e:
            yield ev("error", text=f"Cannot reach Ollama ({e}). Run: ollama serve, then: ollama pull {CHAT_MODEL}")
        yield ev("done")

    def stream():
        mode = req.mode if req.mode in ("chat", "3d") else None
        if not mode:
            yield ev("status", text="Understanding your request...")
            mode = classify(req.prompt)
        yield ev("mode", mode=mode)
        yield from (build_stream() if mode == "3d" else chat_stream())

    return StreamingResponse(stream(), media_type="text/event-stream")


app.mount("/files", StaticFiles(directory=PROJECTS), name="files")
app.mount("/", StaticFiles(directory=BASE / "static", html=True), name="static")
