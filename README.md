# Roto Exploder for Nuke

**Break apart dense Roto nodes into separate, manageable pieces for dramatically better performance.**

Dense roto nodes with hundreds of shapes are painfully slow in Nuke. RotoExploder splits them into individual nodes — making them much faster to scrub, toggle, and work with.

![Nuke 13–16+](https://img.shields.io/badge/Nuke-13%E2%80%9316%2B-blue)
![Python](https://img.shields.io/badge/Python-Pure%20Python-green)
![License](https://img.shields.io/badge/License-BSD%203--Clause-orange)
![Platform](https://img.shields.io/badge/Platform-Win%20%7C%20Mac%20%7C%20Linux-lightgrey)

---

<p align="center">
  <img src="images/RotoExploderUI.png" alt="Roto Exploder UI" width="420">
</p>

---

## Features

- **Explode by Layer or Shape** — one node per layer, or one node per individual shape
- **Depth Control** — limit how deep into the hierarchy to explode
- **Binary Merge Tree** — efficient O(log n) merging of exploded nodes
- **Multiple Layouts** — Grid, Column, or Tree node arrangement in the DAG
- **Analysis Tool** — preview structure and estimates before committing
- **Progress Tracking** — real-time feedback in the panel and Script Editor
- **Memory Optimization** — chunked processing for large roto work
- **Pure Python** — no compilation, works on Nuke 13–16+

---

## Installation

### 1. Copy the plugin folder

Clone or download this repo and copy it to your `.nuke` directory:

| OS | Path |
|---|---|
| **Windows** | `C:\Users\<YourName>\.nuke\RotoExploder\` |
| **Mac / Linux** | `~/.nuke/RotoExploder/` |

Your `.nuke` folder should look like this:

```
.nuke/
└── RotoExploder/
    ├── roto_exploder.py
    └── roto_menu.py
```

> Only `roto_exploder.py` and `roto_menu.py` need to be in the folder. The other files (`LICENSE`, `README.md`, `install/`, etc.) are optional.

### 2. Update your `init.py`

Add the following to `~/.nuke/init.py` (create it if it doesn't exist):

```python
import nuke
import sys
import os

roto_exploder_path = os.path.join(os.path.expanduser('~'), '.nuke', 'RotoExploder')
if os.path.exists(roto_exploder_path):
    nuke.pluginAddPath(roto_exploder_path)
    if roto_exploder_path not in sys.path:
        sys.path.insert(0, roto_exploder_path)
    print(f"Loaded RotoExploder from: {roto_exploder_path}")
```

### 3. Update your `menu.py`

Add the following to `~/.nuke/menu.py` (create it if it doesn't exist):

```python
import nuke
import sys
import os

roto_exploder_path = os.path.join(os.path.expanduser('~'), '.nuke', 'RotoExploder')
if os.path.exists(roto_exploder_path) and roto_exploder_path not in sys.path:
    sys.path.insert(0, roto_exploder_path)

if os.path.exists(roto_exploder_path):
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "exploder_menu",
            os.path.join(roto_exploder_path, "roto_menu.py")
        )
        exploder_menu = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exploder_menu)
        exploder_menu.register_menu()
        print("RotoExploder menu loaded successfully")
    except Exception as e:
        print(f"Error loading RotoExploder menu: {e}")
```

> Full example files are included in the [`install/`](install/) folder.

### 4. Restart Nuke

Check the Script Editor for:

```
Loaded RotoExploder from: [path]
RotoExploder menu loaded successfully
```

The menu appears at **Nodes → Roto → Explode Roto Structure**.

---

## Usage

1. **Select** a Roto or RotoPaint node
2. **Launch** with `Ctrl+Shift+E` (or Nodes → Roto → Explode Roto Structure)
3. **Analyze** — click "Analyze Selected Roto Node" to preview the structure
4. **Configure** your options:
   - **Mode:** Layer (one node per layer) or Shape (one node per shape)
   - **Depth:** All levels, or limit to top 1–3 levels
   - **Merge mode:** How to combine results (usually `over`)
   - **Layout:** Grid (recommended), Column, or Tree
   - **Spacing:** Vertical distance between nodes
5. **Explode** — the original node is disabled and new nodes are created with a merge tree

### Explosion Modes

| Mode | Creates | Best for |
|---|---|---|
| **Layer** | One Roto node per layer | Organized structures, faster processing |
| **Shape** | One Roto node per shape | Granular per-shape control |

### Depth Control

| Setting | Behavior |
|---|---|
| All levels | Explode the entire hierarchy |
| Level 1 | Top-level layers only |
| Levels 1–2 | Top 2 levels; deeper layers stay grouped |
| Levels 1–3 | Top 3 levels; deeper layers stay grouped |

---

## Typical Workflows

**Outsourced roto cleanup** — Vendor delivers a single dense node with 300+ shapes → Explode by Layer (depth 1–2) to break into manageable pieces.

**Performance optimization** — Complex roto is choking playback → Explode and disable layers you're not currently working on.

**Reorganization** — Messy hierarchy needs restructuring → Explode, reorganize manually, then recombine if needed.

---

## Performance Tips

- Layer mode is faster than Shape mode
- Use depth limits for very deep hierarchies
- Grid layout works best for 10–100+ nodes
- Close unnecessary Viewers before exploding
- Large explosions (500+ shapes) may take 1–2 minutes
- The tool automatically pauses viewers during processing

---

## Troubleshooting

| Problem | Solution |
|---|---|
| `No module named roto_exploder` | Verify the `RotoExploder` folder is in `.nuke/` and both `init.py` and `menu.py` are updated. Restart Nuke. |
| Menu doesn't appear | Check Script Editor for errors. Verify `menu.py` syntax and paths. |
| No shapes found | Ensure the Roto node has shapes. Click Analyze to inspect the structure. |
| Explosion is slow | Normal for 500+ shapes. Try Layer mode, increase depth limit, or lower chunk size. |
| Too many nodes | Use Layer mode with a depth limit. Analyze first to check estimates. |
| Nodes overlapping | Increase spacing or switch to Grid layout. |

---

## Known Limitations

- Processes the current frame only
- Animated shape attributes are preserved but not analyzed
- Cannot undo explosion (original node is disabled, not deleted — save first)
- Very large explosions (1000+ nodes) may slow Nuke's UI

---

## Technical Details

- **Algorithm:** Recursive layer traversal with depth limiting
- **Merge strategy:** Binary tree — O(log n) depth vs O(n) for linear
- **Memory:** Chunked processing in Shape mode (configurable)
- **Performance:** ~0.1–0.15 seconds per node created

---

## File Structure

```
RotoExploder/
├── roto_exploder.py        # Main tool (all logic + UI panel)
├── roto_menu.py            # Menu registration
├── install/
│   ├── init_example.py     # Example ~/.nuke/init.py additions
│   └── menu_example.py     # Example ~/.nuke/menu.py additions
├── README.md
├── LICENSE
└── .gitignore
```

---

## Requirements

- Nuke 13.0+
- PySide2 or PySide6 (bundled with Nuke)
- No external dependencies

---

## License

[BSD 3-Clause](LICENSE) — Copyright (c) 2026, Marten Blumen

---

## Author

**Marten Blumen** — [martyblumen.com](https://www.martyblumen.com/)
