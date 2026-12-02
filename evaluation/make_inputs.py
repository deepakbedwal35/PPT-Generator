"""Build the local evaluation inputs.

Downloaded PDFs live in evaluation/inputs/downloads/ (see cases.json "file" fields). This script makes
everything else in evaluation/inputs/:

  synthetic PDFs (pdflatex):  math_heavy.pdf, figure_heavy.pdf, two_column.pdf, table_heavy.pdf, scanned.pdf
  extracts (poppler):         textbook_chapter.pdf (Grinstead & Snell ch. 11), two_page.pdf (Tardigrade, pp. 1-2)
  pasted text:                short_note.txt, medium.txt, long.txt (>200K chars), formulas.txt

    python3 evaluation/make_inputs.py
"""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
INPUTS = HERE / "inputs"
DOWNLOADS = INPUTS / "downloads"


def run(*cmd: str, cwd: Path | None = None) -> bytes:
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, timeout=300).stdout


def pdflatex(tex: str, name: str, extra: dict[str, bytes] | None = None) -> Path:
    """Compile tex twice in a temp dir and copy the PDF to inputs/<name>.pdf."""
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        for fname, data in (extra or {}).items():
            (folder / fname).write_bytes(data)
        (folder / "doc.tex").write_text(tex, encoding="utf-8")
        for _ in range(2):
            result = subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "doc.tex"],
                cwd=folder, capture_output=True, timeout=300,
            )
            if result.returncode:
                raise SystemExit(f"{name}: pdflatex failed\n" + result.stdout.decode(errors="replace")[-3000:])
        target = INPUTS / f"{name}.pdf"
        shutil.copy(folder / "doc.pdf", target)
    return target


ARTICLE = r"""\documentclass[11pt]{article}
\usepackage[margin=1in]{geometry}
\usepackage{amsmath,amssymb,booktabs,graphicx,multicol}
"""

# --------------------------------------------------------------------------- math-heavy

MATH_HEAVY = ARTICLE + r"""
\title{Fourier Analysis and Linear Systems: Lecture Notes}
\author{Evaluation corpus (synthetic)}
\date{}
\begin{document}
\maketitle
\section{Fourier series}
A function $f$ that is $2L$-periodic and piecewise smooth can be written as a Fourier series.
The coefficients measure how much of each harmonic the function contains.
\begin{align}
f(x) &= \frac{a_0}{2} + \sum_{n=1}^{\infty} \left[ a_n \cos\left(\frac{n\pi x}{L}\right) + b_n \sin\left(\frac{n\pi x}{L}\right) \right], \\
a_n &= \frac{1}{L}\int_{-L}^{L} f(x)\cos\left(\frac{n\pi x}{L}\right)\,dx, \qquad
b_n = \frac{1}{L}\int_{-L}^{L} f(x)\sin\left(\frac{n\pi x}{L}\right)\,dx .
\end{align}
For the square wave
\begin{equation}
f(x) = \begin{cases} -1, & -\pi < x < 0,\\ \phantom{-}1, & 0 < x < \pi, \end{cases}
\end{equation}
all $a_n$ vanish because $f$ is odd, and $b_n = \frac{2}{n\pi}\bigl(1-(-1)^n\bigr)$, so
\begin{equation}
f(x) = \frac{4}{\pi}\left( \sin x + \frac{\sin 3x}{3} + \frac{\sin 5x}{5} + \cdots \right).
\end{equation}
Near a jump the partial sums overshoot by about 9\% of the jump height: this is the Gibbs phenomenon,
and it does not disappear as more terms are added; it only becomes narrower.

\section{Parseval's identity and convergence}
Parseval's identity relates the energy of the signal to the energy of its coefficients:
\begin{equation}
\frac{1}{L}\int_{-L}^{L} |f(x)|^2\,dx = \frac{a_0^2}{2} + \sum_{n=1}^{\infty}\left(a_n^2 + b_n^2\right).
\end{equation}
Applied to the square wave it gives the classical sum $\sum_{k=0}^{\infty} \frac{1}{(2k+1)^2} = \frac{\pi^2}{8}$.
Dirichlet's theorem states that at a jump discontinuity the series converges to the midpoint
$\tfrac12\left[f(x^-)+f(x^+)\right]$.

\section{The Fourier transform}
For non-periodic signals the sum becomes an integral. With angular frequency $\omega$,
\begin{align}
\hat f(\omega) &= \int_{-\infty}^{\infty} f(t)\, e^{-i\omega t}\,dt, &
f(t) &= \frac{1}{2\pi}\int_{-\infty}^{\infty} \hat f(\omega)\, e^{i\omega t}\,d\omega .
\end{align}
Key properties: linearity; time shift $f(t-t_0) \mapsto e^{-i\omega t_0}\hat f(\omega)$; differentiation
$f'(t)\mapsto i\omega \hat f(\omega)$; and the convolution theorem
\begin{equation}
(f * g)(t) = \int_{-\infty}^{\infty} f(\tau)\,g(t-\tau)\,d\tau \quad\Longrightarrow\quad \widehat{f*g}(\omega)=\hat f(\omega)\,\hat g(\omega).
\end{equation}
The Gaussian $e^{-t^2/2}$ is its own transform up to a constant: $\hat f(\omega)=\sqrt{2\pi}\,e^{-\omega^2/2}$.

\section{Discrete Fourier transform as a matrix}
For $N$ samples the DFT is multiplication by the Fourier matrix $F_N$ with $\omega_N = e^{-2\pi i/N}$:
\begin{equation}
F_4 = \begin{pmatrix} 1 & 1 & 1 & 1 \\ 1 & \omega & \omega^2 & \omega^3 \\ 1 & \omega^2 & \omega^4 & \omega^6 \\ 1 & \omega^3 & \omega^6 & \omega^9 \end{pmatrix},
\qquad X_k = \sum_{n=0}^{N-1} x_n\, \omega_N^{kn}.
\end{equation}
The matrix satisfies $F_N^{*}F_N = N I$, so the inverse transform is $\frac{1}{N}F_N^{*}$.
The fast Fourier transform factors $F_N$ into $\log_2 N$ sparse stages, reducing the cost from
$O(N^2)$ to $O(N \log N)$ operations.

\section{Linear time-invariant systems}
An LTI system is described by its impulse response $h(t)$: the output is $y = h * x$, and in the
frequency domain $Y(\omega) = H(\omega)X(\omega)$. For the RC low-pass filter
\begin{equation}
RC\,\frac{dy}{dt} + y(t) = x(t) \quad\Longrightarrow\quad H(\omega) = \frac{1}{1+i\omega RC},\qquad
|H(\omega)| = \frac{1}{\sqrt{1+(\omega RC)^2}} ,
\end{equation}
so the cutoff frequency, where the gain falls to $1/\sqrt2$, is $\omega_c = 1/(RC)$.
The Nyquist--Shannon theorem says a signal band-limited to $f_{\max}$ is recovered exactly from
samples taken at a rate $f_s > 2 f_{\max}$; sampling slower causes aliasing.

\section{Worked example: heat equation}
The heat equation $u_t = k\,u_{xx}$ on $0<x<L$ with $u(0,t)=u(L,t)=0$ and $u(x,0)=f(x)$ is solved by
separation of variables:
\begin{equation}
u(x,t) = \sum_{n=1}^{\infty} b_n \sin\left(\frac{n\pi x}{L}\right) \exp\left(-k\left(\frac{n\pi}{L}\right)^2 t\right),
\qquad b_n = \frac{2}{L}\int_0^L f(x)\sin\left(\frac{n\pi x}{L}\right)dx .
\end{equation}
High harmonics decay fastest, which is why heat flow smooths out sharp temperature profiles.
\end{document}
"""

# --------------------------------------------------------------------------- figure-heavy

FIGURES = {
    "rotor": r"""\draw[thick] (0,0) circle (0.3); \foreach \a in {90,210,330} { \draw[very thick,fill=gray!30] (0,0) -- (\a:2.8) -- (\a+8:2.6) -- cycle; }
\draw[thick] (0,-0.3) -- (0,-4); \node at (0,-4.4) {tower}; \node at (2.4,2.4) {blade}; \node at (0.9,0) {hub};""",
    "power": r"""\draw[->] (0,0) -- (7,0) node[right] {wind speed (m/s)}; \draw[->] (0,0) -- (0,4.5) node[above] {power (MW)};
\draw[very thick,blue] (1,0) -- (1.2,0) .. controls (2.5,0.3) and (3.5,3) .. (4.2,3.5) -- (6,3.5); \draw[dashed] (6,3.5) -- (6,0);
\node[below] at (1,0) {cut-in 3}; \node[below] at (4.2,0) {rated 12}; \node[below] at (6,0) {cut-out 25};""",
    "nacelle": r"""\draw[thick,rounded corners] (0,0) rectangle (8,2.5); \draw[fill=gray!20] (0.4,0.7) rectangle (1.8,1.8) node[midway] {shaft};
\draw[fill=blue!15] (2.2,0.5) rectangle (4.2,2) node[midway] {gearbox}; \draw[fill=green!15] (4.6,0.5) rectangle (6.6,2) node[midway] {generator};
\draw[fill=red!15] (6.9,0.7) rectangle (7.7,1.8) node[midway,rotate=90] {brake}; \draw[->,thick] (-1,1.25) -- (0,1.25);""",
    "farm": r"""\foreach \x in {0,2,4,6} { \foreach \y in {0,2.5} { \draw[thick] (\x,\y) -- (\x,\y+1.5); \draw (\x,\y+1.5) circle (0.15);
\draw[thick] (\x,\y+1.5) -- ++(90:0.9); \draw[thick] (\x,\y+1.5) -- ++(210:0.9); \draw[thick] (\x,\y+1.5) -- ++(330:0.9);} }
\draw[->,very thick,blue] (-2,2) -- (-0.8,2) node[midway,above] {wind};""",
    "betz": r"""\draw[->] (0,0) -- (7,0) node[right] {$a$ (induction factor)}; \draw[->] (0,0) -- (0,4.5) node[above] {$C_p$};
\draw[very thick,red,domain=0:0.5,samples=40,smooth] plot ({\x*12},{4*\x*(1-\x)*(1-\x)*6.5}); \draw[dashed] (4,0) -- (4,3.85) -- (0,3.85);
\node[left] at (0,3.85) {16/27}; \node[below] at (4,0) {1/3};""",
    "grid": r"""\node[draw,rounded corners,fill=green!10] (t) at (0,0) {turbines}; \node[draw,rounded corners,fill=blue!10] (s) at (4,0) {substation};
\node[draw,rounded corners,fill=orange!10] (h) at (8,0) {HV grid}; \node[draw,rounded corners,fill=gray!10] (b) at (4,-2) {battery storage};
\draw[->,thick] (t) -- node[above] {33 kV} (s); \draw[->,thick] (s) -- node[above] {220 kV} (h); \draw[<->,thick] (s) -- (b);""",
}

FIGURE_TEXT = [
    ("Rotor and tower", "rotor", "Figure 1: Three-blade horizontal-axis rotor mounted on a tubular tower.",
     "Modern utility-scale wind turbines almost all use a three-blade horizontal-axis rotor. Three blades give a good "
     "balance between aerodynamic efficiency, cost and smooth rotation: two-blade rotors wobble when yawing, and more "
     "blades add mass and cost while capturing little extra energy. Blades of large offshore machines exceed 100 metres "
     "and are made of glass- or carbon-fibre reinforced epoxy. The tower lifts the rotor into faster, less turbulent wind; "
     "because wind speed grows with height, taller towers raise annual energy yield."),
    ("Power curve", "power", "Figure 2: Typical power curve with cut-in, rated and cut-out wind speeds.",
     "A turbine's power curve shows electrical output against hub-height wind speed. Below the cut-in speed of about "
     "3 m/s the turbine does not generate. Between cut-in and the rated speed (around 12 m/s) power rises roughly with "
     "the cube of wind speed, since the kinetic power of the air stream is $P = \\tfrac12 \\rho A v^3$. Above rated speed the "
     "blades are pitched to hold output at rated power, and at the cut-out speed of about 25 m/s the rotor is stopped "
     "to protect the structure."),
    ("Inside the nacelle", "nacelle", "Figure 3: Drivetrain inside the nacelle: main shaft, gearbox, generator and brake.",
     "The nacelle houses the drivetrain. The slow main shaft (10-20 rpm) drives a gearbox that raises the speed to "
     "about 1500 rpm for a conventional induction generator. Direct-drive designs remove the gearbox and use a large "
     "permanent-magnet generator instead, trading higher magnet cost for fewer moving parts and less maintenance, which "
     "matters offshore. A mechanical brake and the blade pitch system together stop the rotor."),
    ("Betz limit", "betz", "Figure 4: Power coefficient versus axial induction factor, peaking at the Betz limit.",
     "No turbine can extract all the kinetic energy of the wind, because the air must keep moving to leave the rotor. "
     "Momentum theory gives the power coefficient $C_p = 4a(1-a)^2$, where a is the axial induction factor. The maximum, "
     "16/27 or about 59.3 percent, occurs at a = 1/3 and is called the Betz limit. Real rotors reach a $C_p$ of about "
     "0.45 to 0.50 because of blade drag, tip losses and wake rotation."),
    ("Wind farm layout", "farm", "Figure 5: Wind farm layout with turbines spaced in rows across the prevailing wind.",
     "Turbines in a farm shade each other: the wake behind a rotor is slower and more turbulent. To limit wake losses, "
     "turbines are typically spaced 5 to 10 rotor diameters apart in the prevailing wind direction and 3 to 5 diameters "
     "across it. Even so, wake effects cost large offshore farms around 10 percent of their potential output. Wake "
     "steering, which yaws upstream turbines slightly, can deflect wakes away from downstream machines."),
    ("Grid connection", "grid", "Figure 6: Grid connection through a substation, with optional battery storage.",
     "Each turbine's output is stepped up to a medium-voltage collector system, commonly 33 kV, then to transmission "
     "voltage at a substation. Because wind output varies, grid operators combine forecasting, reserves and increasingly "
     "battery storage to balance supply and demand. Power electronics in modern turbines also provide grid services such "
     "as reactive power support and fault ride-through."),
]


def figure_png(body: str, workdir: Path, name: str) -> bytes:
    # standalone.cls is not in BasicTeX: size the page to the picture's box with pdfTeX primitives.
    tex = ("\\documentclass{article}\n\\usepackage{tikz}\n\\pagestyle{empty}\n\\begin{document}\n"
           "\\setbox0\\hbox{\\begin{tikzpicture}\n" + body + "\n\\end{tikzpicture}}\n"
           "\\pdfpagewidth=\\dimexpr\\wd0+24pt\\relax \\pdfpageheight=\\dimexpr\\ht0+\\dp0+24pt\\relax\n"
           "\\hoffset=-1in \\voffset=-1in \\topmargin=0pt \\headheight=0pt \\headsep=0pt \\oddsidemargin=0pt\n"
           "\\noindent\\kern12pt\\vbox{\\vskip-\\topskip\\vskip12pt\\box0}\n\\end{document}\n")
    (workdir / f"{name}.tex").write_text(tex)
    run("pdflatex", "-interaction=nonstopmode", "-halt-on-error", f"{name}.tex", cwd=workdir)
    run("pdftoppm", "-png", "-singlefile", "-r", "150", f"{name}.pdf", name, cwd=workdir)
    return (workdir / f"{name}.png").read_bytes()


def make_figure_heavy() -> None:
    with tempfile.TemporaryDirectory() as d:
        pngs = {f"{k}.png": figure_png(v, Path(d), k) for k, v in FIGURES.items()}
    parts = [ARTICLE, r"\title{Wind Turbine Engineering: An Illustrated Primer}\author{Evaluation corpus (synthetic)}\date{}",
             r"\begin{document}\maketitle"]
    for heading, fig, caption, text in FIGURE_TEXT:
        parts.append(f"\\section{{{heading}}}\n{text}\n\n\\begin{{center}}\\includegraphics[width=0.6\\textwidth]{{{fig}.png}}\\\\\n{caption}\\end{{center}}\n")
    parts.append(r"\end{document}")
    pdflatex("\n".join(parts), "figure_heavy", pngs)


# --------------------------------------------------------------------------- two-column paper

TWO_COLUMN_SECTIONS = [
    ("Introduction", "Urban heat islands (UHIs) are metropolitan areas that are significantly warmer than their rural "
     "surroundings. The difference is largest at night, when city surfaces release heat stored during the day, and can "
     "reach several degrees Celsius in large cities. UHIs raise cooling energy demand, worsen air quality by speeding up "
     "ozone formation, and increase heat-related illness during heat waves. This paper reviews the physical causes of "
     "UHIs, the methods used to measure them, and the effectiveness of common mitigation strategies."),
    ("Physical causes", "Four mechanisms dominate. First, dark materials such as asphalt and roofing have low albedo and "
     "absorb most incoming solar radiation. Second, buildings, roads and concrete have high thermal mass and release heat "
     "slowly after sunset. Third, replacing vegetation and soil with impervious surfaces removes evaporative cooling, so "
     "more of the absorbed energy becomes sensible heat. Fourth, tall buildings trap long-wave radiation in narrow street "
     "canyons, reducing the sky view factor, and anthropogenic heat from vehicles, air conditioners and industry adds "
     "further energy to the urban boundary layer."),
    ("Measurement methods", "Surface UHIs are mapped with thermal infrared satellite sensors such as Landsat and MODIS, "
     "which measure land surface temperature over whole cities. Canopy-layer UHIs, which describe the air people breathe, "
     "are measured with fixed weather stations and with mobile traverses in which instrumented vehicles drive transects "
     "between the urban core and rural areas. Satellite surface temperatures usually show larger urban-rural differences "
     "in daytime, while air temperature differences peak at night. Low-cost sensor networks and crowdsourced data from "
     "personal weather stations now provide much denser coverage."),
    ("Mitigation strategies", "Cool roofs coated with high-albedo materials reflect more sunlight and lower roof surface "
     "temperatures by tens of degrees on sunny days. Cool pavements apply the same idea to roads and parking lots. Urban "
     "greening, including street trees, parks and green roofs, cools through shading and evapotranspiration; large parks "
     "create a park cool island that extends into nearby streets. Water features and permeable pavements help in a similar "
     "way. Planning measures such as orienting streets to channel prevailing winds also improve ventilation."),
    ("Trade-offs", "Mitigation measures interact with climate and urban form. Highly reflective pavements can raise the "
     "radiant load on pedestrians by reflecting sunlight onto them. Trees need water and space for roots and can reduce "
     "ventilation in narrow canyons if their crowns are dense. Cool roofs reduce winter solar gains, a disadvantage in cold "
     "climates. Effective plans therefore combine several measures and target neighbourhoods with the most vulnerable "
     "residents, such as the elderly and people without air conditioning."),
    ("Conclusion", "Urban heat islands result from predictable physical processes and can be reduced with established "
     "techniques. Combining satellite and ground measurements gives the most complete picture of where cities overheat. "
     "Greening and reflective surfaces are the most widely adopted interventions, and their benefits grow as heat waves "
     "become more frequent under climate change."),
]


def make_two_column() -> None:
    body = "\n".join(f"\\section{{{h}}}\n{t}\n\n{t}\n" for h, t in TWO_COLUMN_SECTIONS)
    tex = (r"\documentclass[10pt,twocolumn]{article}\usepackage[margin=0.7in]{geometry}"
           r"\title{Urban Heat Islands: Causes, Measurement and Mitigation}\author{Evaluation corpus (synthetic)}\date{}"
           r"\begin{document}\maketitle" + "\n" + body + r"\end{document}")
    pdflatex(tex, "two_column")


# --------------------------------------------------------------------------- table-heavy

TABLES = [
    ("Rechargeable battery chemistries",
     "The table compares common rechargeable chemistries by typical specific energy, cycle life and nominal cell voltage. "
     "Values are typical ranges; real cells vary with design.",
     ["Chemistry", "Specific energy (Wh/kg)", "Cycle life", "Cell voltage (V)"],
     [["Lead-acid", "30-50", "200-500", "2.0"], ["Nickel-metal hydride", "60-120", "300-500", "1.2"],
      ["Lithium iron phosphate (LFP)", "90-160", "2000-5000", "3.2"], ["Lithium NMC", "150-250", "1000-2000", "3.6-3.7"],
      ["Lithium titanate (LTO)", "50-80", "5000-20000", "2.4"], ["Sodium-ion", "100-160", "2000-4000", "3.0"]]),
    ("Applications and suitability",
     "Choice of chemistry depends on the application. Electric cars value energy density, grid storage values cycle life "
     "and cost, and starter batteries value low cost and high surge current.",
     ["Application", "Preferred chemistry", "Main reason"],
     [["Car starter battery", "Lead-acid", "Cheap, high surge current"], ["Electric car (long range)", "Lithium NMC", "High energy density"],
      ["Electric bus, grid storage", "LFP", "Long cycle life, thermal stability"], ["Fast-charging buses", "LTO", "Very fast charging, very long life"],
      ["Hybrid cars (older)", "NiMH", "Robust, proven in hybrids"]]),
    ("Safety characteristics",
     "Thermal runaway is a chain reaction in which heat releases more heat. Its onset temperature differs strongly by "
     "cathode material: phosphate cathodes release little oxygen when they decompose.",
     ["Chemistry", "Thermal runaway onset", "Relative risk"],
     [["Lithium cobalt oxide", "about 150 C", "High"], ["Lithium NMC", "about 210 C", "Medium"],
      ["LFP", "about 270 C", "Low"], ["LTO", "very high", "Very low"]]),
    ("Cost trends",
     "Average lithium-ion battery pack prices fell steeply over the past decade, driven by scale, better cathodes and "
     "simpler pack designs. LFP packs are generally cheaper than NMC packs because they contain no nickel or cobalt.",
     ["Year", "Average pack price (USD/kWh)", "Main driver"],
     [["2013", "about 780", "Early, small-scale production"], ["2016", "about 345", "Scaling of EV production"],
      ["2019", "about 180", "Larger cells, better chemistry"], ["2023", "about 140", "Cell-to-pack designs, LFP growth"]]),
]


def make_table_heavy() -> None:
    parts = [ARTICLE, r"\title{Rechargeable Batteries: A Comparison in Tables}\author{Evaluation corpus (synthetic)}\date{}",
             r"\begin{document}\maketitle"]
    for i, (heading, text, header, rows) in enumerate(TABLES, 1):
        spec = "l" * len(header)
        lines = [f"\\section{{{heading}}}", text, "", "\\begin{center}", f"Table {i}: {heading}\\\\[4pt]",
                 f"\\begin{{tabular}}{{{spec}}}", "\\toprule", " & ".join(header) + " \\\\", "\\midrule"]
        lines += [" & ".join(r) + " \\\\" for r in rows]
        lines += ["\\bottomrule", "\\end{tabular}", "\\end{center}"]
        parts.append("\n".join(lines))
    parts.append(r"\end{document}")
    pdflatex("\n".join(parts), "table_heavy")


# --------------------------------------------------------------------------- scanned (image-only)


def make_scanned() -> None:
    """Pages of math_heavy.pdf rendered to images and re-wrapped: no selectable text at all."""
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        run("pdftoppm", "-png", "-r", "100", "-gray", str(INPUTS / "math_heavy.pdf"), "page", cwd=folder)
        pngs = {p.name: p.read_bytes() for p in sorted(folder.glob("page-*.png"))}
    pages = "\n".join(f"\\noindent\\includegraphics[width=\\paperwidth,height=\\paperheight]{{{n}}}\\newpage" for n in pngs)
    tex = (r"\documentclass{article}\usepackage[margin=0pt,paperwidth=8.5in,paperheight=11in]{geometry}\usepackage{graphicx}"
           r"\pagestyle{empty}\begin{document}" + "\n" + pages + "\n" + r"\end{document}")
    pdflatex(tex, "scanned", pngs)


# --------------------------------------------------------------------------- extracts and pasted text


def extract_pages(src: Path, first: int, last: int, name: str) -> None:
    with tempfile.TemporaryDirectory() as d:
        run("pdfseparate", "-f", str(first), "-l", str(last), str(src), str(Path(d) / "p-%04d.pdf"))
        pages = sorted(str(p) for p in Path(d).glob("p-*.pdf"))
        run("pdfunite", *pages, str(INPUTS / f"{name}.pdf"))


SHORT_NOTE = """Meeting note - switching the team to code review before merge.
All changes go through a pull request reviewed by one other engineer. Reviews should happen within one working day.
Small pull requests (under 400 lines) get faster, better reviews. Automated tests and the linter must pass before review.
Reviewers check correctness first, then readability; style nits are marked optional. Authors respond to every comment.
"""

FORMULAS = """Classical mechanics: formula sheet

Newton's second law: F = m a, or in general F = dp/dt where p = m v is momentum.
Work-energy theorem: W = ∫ F · dr = ΔK, with kinetic energy K = (1/2) m v².
Gravitational potential energy near Earth: U = m g h, with g ≈ 9.81 m/s². In general U = -G M m / r.
Conservation of mechanical energy: K₁ + U₁ = K₂ + U₂ when only conservative forces act.
Impulse: J = ∫ F dt = Δp. In an isolated system total momentum is conserved: Σ pᵢ = constant.
Uniform circular motion: centripetal acceleration a = v²/r = ω² r, where ω = 2π/T.
Rotational dynamics: τ = r × F, τ = I α, angular momentum L = I ω, rotational kinetic energy K = (1/2) I ω².
Moments of inertia: solid sphere I = (2/5) M R², thin rod about centre I = (1/12) M L², solid disc I = (1/2) M R².
Simple harmonic motion: x(t) = A cos(ω t + φ) with ω = √(k/m) for a spring and ω = √(g/L) for a small-angle pendulum.
Period of a spring: T = 2π √(m/k). Energy in SHM: E = (1/2) k A².
Kepler's third law: T² = (4π² / (G M)) a³ for a planet orbiting a star of mass M.
Escape velocity: v_esc = √(2 G M / R); for Earth about 11.2 km/s.
Projectile motion without drag: range R = v₀² sin(2θ) / g, maximum height H = v₀² sin²θ / (2g).
Lagrangian mechanics: L = T − V and the Euler–Lagrange equation d/dt (∂L/∂q̇) − ∂L/∂q = 0.
Hamiltonian: H = Σ pᵢ q̇ᵢ − L, with Hamilton's equations q̇ = ∂H/∂p and ṗ = −∂H/∂q.
Damped oscillator: m ẍ + b ẋ + k x = 0; it is underdamped when b² < 4 m k, critically damped when b² = 4 m k.
"""


def make_texts() -> None:
    (INPUTS / "short_note.txt").write_text(SHORT_NOTE, encoding="utf-8")
    (INPUTS / "formulas.txt").write_text(FORMULAS, encoding="utf-8")
    photo = run("pdftotext", "-f", "1", "-l", "6", str(DOWNLOADS / "wiki_photosynthesis.pdf"), "-").decode("utf-8", "replace")
    (INPUTS / "medium.txt").write_text(photo[:9000], encoding="utf-8")
    book = run("pdftotext", "-f", "250", "-l", "520", str(DOWNLOADS / "grinstead_probability.pdf"), "-").decode("utf-8", "replace")
    long_text = book[:260_000]
    assert len(long_text) > 200_000, len(long_text)
    (INPUTS / "long.txt").write_text(long_text, encoding="utf-8")


def main() -> None:
    INPUTS.mkdir(exist_ok=True)
    pdflatex(MATH_HEAVY, "math_heavy")
    make_figure_heavy()
    make_two_column()
    make_table_heavy()
    make_scanned()
    extract_pages(DOWNLOADS / "grinstead_probability.pdf", 413, 440, "textbook_chapter")
    extract_pages(DOWNLOADS / "wiki_tardigrade.pdf", 1, 2, "two_page")
    make_texts()
    for path in sorted(INPUTS.glob("*.*")):
        print(f"{path.name:28s} {path.stat().st_size:>10,d} bytes")


if __name__ == "__main__":
    main()
