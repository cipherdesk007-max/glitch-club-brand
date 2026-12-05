# Glitch Club — brand kit

Grafiche e intro del canale YouTube **Glitch Club** (@GlitchClub-Official).

**Stile (v5): "il club al tramonto".** La facciata Art Déco di un locale in stile Miami, costruita e renderizzata in Blender (Cycles): insegna "Glitch Club" a lettere scatolate 3D con tubi al neon e alone, stemma tondo "GC", pensilina con lampadine, porte con oblò, tappeto rosso, palme illuminate dal basso, asfalto bagnato.

- `grafiche/` banner 2560x1440 e 2048x1152 (insegna dentro l'area sicura di YouTube), avatar 800x800 (stemma GC), filigrana 150x150
- `intro/` intro con sonoro, 1920x1080 e verticale 1080x1920: l'insegna si accende lettera per lettera. `GlitchClub_intro_lunga_*` dura 5,5 secondi (l'insegna accesa resta di più), `GlitchClub_intro_*` è la prima versione da 4 secondi
- `scena-club/gc_blender.py` la scena (Blender 4.5 LTS): `--mode banner|avatar`, `--passes 1` salva la luce di ogni lettera in un EXR separato
- `scena-club/gc_mix.py` monta l'intro dai passaggi di luce nel compositor (nessun nuovo render 3D)
- `scena-club/finish_stills.py` rifinitura ed esportazione di banner, avatar e filigrana
- `suono/` sintesi del sonoro dell'intro (numpy/scipy, nessun campione esterno) e script di montaggio con ffmpeg
- `scena-blender/`, `scena-vice/`, `scena/` versioni precedenti scartate

Font dell'insegna: Pricedown (Typodermic, licenza desktop gratuita: si usa in grafiche e video, il file del font non si ridistribuisce, quindi non è nel repository: va messo in `fonts/pricedown.ttf` accanto allo script).
