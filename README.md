# Glitch Club — brand kit

Grafiche del canale YouTube **Glitch Club** (@GlitchClub-Official).

**Stile attuale (v4): tramonto fotorealistico in Blender** — render Cycles di una baia al tramonto: oceano simulato, palme, skyline nella foschia, logo "Glitch Club" estruso in 3D con faccia a gradiente giallo-arancio-magenta, bordi cromati e contorno nero.

- `grafiche/` banner 2560x1440 (logo dentro l'area sicura di YouTube), avatar 800x800 ("GC" 3D), filigrana 150x150
- `scena-blender/gc_blender.py` scena completa (Blender 4.5 LTS): `--mode banner|avatar`, `--intro 1` per l'intro da 4 secondi, `--alpha 1` per il logo su sfondo trasparente
- `scena-blender/finish_stills.py` rifinitura finale (colore, nitidezza, grana) ed esportazione
- `scena-vice/`, `scena/` versioni precedenti scartate (Three.js)

Font del logo: Pricedown (Typodermic, licenza desktop gratuita: si usa in grafiche e video, il file del font non si ridistribuisce, quindi non e' nel repository: va messo in `fonts/pricedown.ttf` accanto allo script).
