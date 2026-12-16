# CamStudio — Next-Gen Woodworking CNC CAM

Standalone next-generation application for generating high-quality G-code for wood CNC machines (Onefinity Elite 2 with MASSO G3 Touch controller and Makita RT0701C router).

Created in a separate `cam_studio/` directory without modifying the existing `boardcam/` application.

---

## 🪵 Implemented Best Practices for Woodworking

### 1. Grain-Aware Toolpaths
* **Problem:** In wood (especially walnut, maple, ash), milling across the grain at the tooth exit causes tear-out.
* **CamStudio solution:** Interactive grain angle (0°..180°). Pocket finishing passes are oriented strictly along the wood grain.
* **Climb Milling mode:** All cutting moves are made in one direction (thick chip at entry, zero at exit), which presses the fibers to the blank and yields a mirror finish.

### 2. Helical Ramp Entry
* **Problem:** A straight plunge loads the spindle, and the cutting speed at the bit tip is zero, causing burn marks in the wood.
* **Solution:** The bit enters helically (G2 with Z decreasing by 1 mm per revolution) at feed rate, finishing with a full cleaning circle at the bottom.

### 3. Smooth 3D Ramp Tabs (triangular bridges without stopping the machine)
* **Problem:** Regular rectangular bridges make the machine brake, lift in Z, move in X/Y and lower again, leaving steps and vibration marks.
* **Solution:** Triangular bridges with continuous interpolation $Z(s)$ along the perimeter length. The machine passes the bridges smoothly at full feed without stopping.

### 4. Chip Load & Speeds/Feeds Calculator
* **Formulas:**
  $$\text{Chip Load } c_z = \frac{F}{\text{RPM} \times \text{flutes}}$$
  $$\text{Feed } F = \text{RPM} \times \text{flutes} \times c_z$$
  $$\text{Cutting Speed } V_c = \frac{\pi \times D \times \text{RPM}}{1000}$$
* **Burn protection:** When $c_z < 0.035$ mm/tooth the system warns about overheating and fiber burn risk.
* **Makita RT0701C Dial Advisor:** Recommends the speed dial position (1..6) for the manual router.

### 5. Interactive 3D WebGL simulator
* Rotate (LMB), zoom (mouse wheel) and pan (Shift + LMB).
* Color differentiation: blue — along-grain passes, green — helical entry, amber — 3D profile bridges.
* A tab to view the finished G-code with a direct `.nc` download button for the Masso G3 controller.

---

## 🚀 Running the application

```bash
python3 cam_studio/run.py 8090
```

Then open in your browser: **http://127.0.0.1:8090/**
