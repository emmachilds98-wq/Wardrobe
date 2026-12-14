# Real Dave preview (runs on Emma's PC only)

The "Real Dave" view in an outfit shows a photo of Dave wearing that outfit. The picture is made on Emma's own
PC by `server.py`, with free local models (ComfyUI with Qwen-Image-Edit and the Dave face model). Nothing of Dave
is in this repository or on the published page: his photos, the face model and every picture made stay in
`C:\Users\Emma\DaveAI`, and nothing is uploaded anywhere.

## How the page finds it

* The page only looks for the service on a computer where it was opened once with `?real=1`
  (for example `https://emmachilds98-wq.github.io/Wardrobe/?real=1`; `?real=0` turns it off again).
  Anyone else's browser never tries to reach their own computer.
* With that set, the page asks `http://127.0.0.1:7861/health` when it loads. If the service answers, the outfit
  view gets a **Real Dave** button next to 3D model / Photos / Split / Drawing. If not, nothing changes.
* Real Dave is never remembered as the starting view, so opening an outfit never starts a picture by itself.
  Choosing it stops the 3D model (less work for the graphics card), sends the pieces' shop photos to the service,
  and shows the picture when it is ready. Pictures are kept per outfit, so a second look is instant;
  **Make another** asks for a fresh one.
* It does not work inside the claude.ai artifact, which cannot reach the PC. Use the GitHub Pages copy on the PC.
* Chrome may ask once whether the page may "access other apps and services on this device": say Allow.

## The service

```
python server.py --config C:\Users\Emma\DaveAI\preview\config.json
```

It listens on 127.0.0.1 only (never the network) and answers only the origins in `allowed_origins`.
Jobs run one at a time, at below-normal priority, through the generator command.

`config.json`:

```json
{
  "port": 7861,
  "allowed_origins": ["https://emmachilds98-wq.github.io", "http://localhost:8000", "http://127.0.0.1:8000"],
  "dave_image": "C:/Users/Emma/DaveAI/outputs/approved/dave.png",
  "cache_dir": "C:/Users/Emma/DaveAI/outputs/wardrobe",
  "command": ["C:/Users/Emma/DaveAI/ComfyUI_windows_portable/python_embeded/python.exe",
              "C:/Users/Emma/DaveAI/work/wardrobe_swap.py",
              "--dave", "{dave}", "--out", "{out}", "--desc", "{desc}", "--garments", "{garments}"],
  "timeout_s": 900
}
```

## Generator contract

The command is run in the job's folder (`cache_dir/<job>/`) with:

* `{dave}`: the approved photo of Dave,
* `{garments}`: one argument per piece photo (garment_0.jpg, garment_1.png, ...),
* `{desc}`: the pieces in words, e.g. "Jack & Jones Harrington jacket, beige, Corduroy Trousers, Dark Olive",
* `{out}`: where to write the finished PNG.

It must exit 0 and write `{out}`. On Emma's PC this is `work\wardrobe_swap.py`, which runs the same chain as the
final stills: outfit-swap edit (Qwen-Image-Edit-2509, garment photos as extra image inputs), then a face refine
against Dave's approved photo, then the outfit colour check. The job folder also keeps `request.json` and
`generator.log`.

## Endpoints

| | |
|---|---|
| `GET /health` | `{"ok": true, "service": "dave-preview", "busy": n}` |
| `POST /preview` | `{outfit, name, again, pieces: [{item, what, col, shape, name, img (data URI)}]}` → `{job, status}` |
| `GET /job/<job>` | `{job, status: queued / working / done / failed, ahead?, error?}` |
| `GET /image/<job>` | `{img: data URI, made}` (JSON, so only the allowed pages can read it) |
