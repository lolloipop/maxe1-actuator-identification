"""Portfolio-sized versions of the final figures (larger type, explicit comparison bases).

Written 2026-12-13 by Claude Code (AI) at the researcher's request. Label: DERIVED_FROM_REAL_HARDWARE_LOGS.

Reads only the plotted-data CSV files written by make_final_figures_2026_12_13.py (which itself recomputes every
value from data/real and asserts agreement with the frozen reports). Before drawing, check() confirms that the
CSV values still reproduce the headline numbers in results/final_2026-12-13/final_quantification.json.
No raw file, frozen script or frozen result is read for writing or modified.

Output: figures/final_2026-12-13/portfolio/{fig_p_traces,fig_p_percommand,fig_p_settling,fig_p_repro}.pdf/.png
Run from research_repo/:  python scripts/make_portfolio_figures_2026_12_13.py
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'figures' / 'final_2026-12-13'
OUT = SRC / 'portfolio'
QUANT = ROOT / 'results' / 'final_2026-12-13' / 'final_quantification.json'
DEG_PER_TICK = 360.0 / 4096.0

NAVY, VERM, GREY, INK, INK2, LIGHT = '#1F3A68', '#C8501E', '#8A8A8A', '#1A1A1A', '#555555', '#C9C9C9'
STYLE = {'M1': dict(color=GREY, marker='o'), 'M2': dict(color=VERM, marker='s'), 'M2b': dict(color=NAVY, marker='D')}
NAMES = {'M1': 'M1 first-order lag', 'M2': 'M2 delay + dead band + rate limit', 'M2b': 'M2b = M2 + offset'}

plt.rcParams.update({
    'font.family': 'serif', 'font.serif': ['Times New Roman', 'STIXGeneral'], 'mathtext.fontset': 'stix',
    'font.size': 9, 'axes.titlesize': 9, 'axes.labelsize': 9, 'xtick.labelsize': 8.5, 'ytick.labelsize': 8.5,
    'legend.fontsize': 8.5, 'axes.linewidth': 0.7, 'xtick.major.width': 0.7, 'ytick.major.width': 0.7,
    'xtick.major.size': 3, 'ytick.major.size': 3, 'axes.edgecolor': INK2, 'axes.labelcolor': INK,
    'xtick.color': INK2, 'ytick.color': INK2, 'axes.spines.top': False, 'axes.spines.right': False,
    'axes.grid': False, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'savefig.dpi': 300, 'legend.frameon': False})


def load() -> dict[str, pd.DataFrame]:
    return {k: pd.read_csv(SRC / f'fig_{k}_data.csv') for k in ('c3_trials', 'per_command_rmse', 'settling',
                                                                 'repro_crossjoint')}


def check(d: dict[str, pd.DataFrame], tol: float = 1e-12) -> dict:
    """Confirm the plotted values reproduce the recomputed headline numbers; raise AssertionError otherwise."""
    q = json.loads(QUANT.read_text(encoding='utf-8'))['recomputed']
    pc = d['per_command_rmse']
    out = {}
    for s, key in (('C3', 'C3_REAL_v2'), ('C4', 'C4R')):
        means = pc[pc['set'] == s][['M1', 'M2', 'M2b']].mean()
        ref = q[key]['mean_rmse_deg_recomputed']
        for m in ('M1', 'M2', 'M2b'):
            assert abs(means[m] - ref[m]) < tol, (s, m, means[m], ref[m])
        out[s] = {m: float(means[m]) for m in ('M1', 'M2', 'M2b')}
        out[s]['n'] = int((pc['set'] == s).sum())
        out[s]['better'] = int((pc[pc['set'] == s]['M2b'] < pc[pc['set'] == s]['M2']).sum())
    assert (out['C3']['n'], out['C3']['better']) == (12, 12)
    assert (out['C4']['n'], out['C4']['better']) == (8, 8)
    r = d['repro_crossjoint']
    rr = r[r['panel'] == 'R'].astype({'M2': float, 'M2b': float})
    for s in ('S1', 'S2'):
        diff = (rr[rr['session'] == s]['M2b'] - rr[rr['session'] == s]['M2']).mean()
        ref = q['C4R']['R_M2b_minus_M2_by_session_deg'][s]
        assert abs(diff - ref) < tol, (s, diff, ref)
    out['R'] = {'n': len(rr), 'better': int((rr['M2b'] < rr['M2']).sum())}
    assert (out['R']['n'], out['R']['better']) == (18, 18)
    return out


def save(fig, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / f'{name}.pdf', bbox_inches='tight', pad_inches=0.03)
    fig.savefig(OUT / f'{name}.png', bbox_inches='tight', pad_inches=0.03)
    plt.close(fig)


def fig_traces(df: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(6.9, 2.25), gridspec_kw={'wspace': 0.22})
    for ax, (pid, title) in zip(axes, (('step_amp160_dir-1', '(a) step command, 160 ticks (14.1°)'),
                                        ('sine_amp110_dir-1', '(b) sine command, 110 ticks (9.7°)'))):
        z = df[df['trial'] == pid]
        t = z['t_s'].to_numpy()
        q0 = z['q_ticks'].iloc[0]
        deg = lambda c: (z[c].to_numpy() - q0) * DEG_PER_TICK  # noqa: E731
        ax.step(t, deg('u_ticks'), where='post', color=INK2, lw=0.9, ls=(0, (3, 2)), label='command $u$')
        for m in ('M1', 'M2', 'M2b'):
            ax.plot(t, deg(f'{m}_ticks'), color=STYLE[m]['color'], lw=1.2 if m != 'M2b' else 1.5, label=m)
        ax.plot(t, deg('q_ticks'), ls='none', marker='o', ms=2.4, color=INK, label='measured $q$', zorder=5)
        ax.set_title(title, loc='left', pad=3)
        ax.set_xlabel('time (s)')
    axes[0].set_ylabel('position (deg)\nnegative = arm raised')
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc='upper center', ncol=5, bbox_to_anchor=(0.5, 1.07), handlelength=1.8, columnspacing=1.4)
    save(fig, 'fig_p_traces')


def _dots(ax, sub: pd.DataFrame, title: str, xmax: float) -> None:
    labels = list(sub['command'])
    y = np.arange(len(labels))[::-1]
    for k, (_, row) in enumerate(sub.iterrows()):
        ax.plot([row['M2b'], row['M2']], [y[k]] * 2, color=LIGHT, lw=1.6, zorder=1, solid_capstyle='butt')
    for m in ('M1', 'M2', 'M2b'):
        ax.plot(sub[m], y, ls='none', ms=5.2 if m != 'M1' else 4.6, mew=0, label=NAMES[m], **STYLE[m], zorder=3)
        ax.axvline(sub[m].mean(), color=STYLE[m]['color'], lw=0.8, ls=(0, (2, 2)), zorder=0)
    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.set_xlim(0, xmax)
    ax.set_xlabel('open-loop RMSE (deg); dashed: mean')
    ax.set_title(title, loc='left', pad=3)
    ax.tick_params(axis='y', length=0)


def fig_percommand(pc: pd.DataFrame, s: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(6.9, 2.6), gridspec_kw={'wspace': 0.42, 'width_ratios': [1, 1]})
    c3 = pc[pc['set'] == 'C3']
    c4 = pc[pc['set'] == 'C4']
    _dots(axes[0], c3, f"(a) C3: 12 held-out commands, new session\n"
                       f"mean {s['C3']['M1']:.3f} / {s['C3']['M2']:.3f} / {s['C3']['M2b']:.3f}°; M2b < M2 for 12/12",
          2.4)
    _dots(axes[1], c4, f"(b) C4: 8 unseen waveforms, next day, no refit\n"
                       f"mean {s['C4']['M1']:.3f} / {s['C4']['M2']:.3f} / {s['C4']['M2b']:.3f}°; M2b < M2 for 8/8",
          1.45)
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc='upper center', ncol=3, bbox_to_anchor=(0.5, 1.13), handletextpad=0.3, columnspacing=1.6)
    save(fig, 'fig_p_percommand')


def fig_settling(st: pd.DataFrame) -> None:
    sets = ['C1', 'C2', 'C3', 'C4 S1', 'C4 S2', 'ID3']
    xt = ['C1', 'C2', 'C3', 'C4\nS1', 'C4\nS2', 'ID 3']
    fig, ax = plt.subplots(figsize=(3.4, 2.55))
    rng = np.random.default_rng(0)
    for i, s in enumerate(sets):
        for j, (mv, col, mk) in enumerate((('raising', NAVY, 'D'), ('lowering', VERM, 's'))):
            v = st[(st['set'] == s) & (st['move'] == mv)]['e_low_ticks'].to_numpy()
            x = i + (j - 0.5) * 0.38
            ax.plot(x + rng.uniform(-0.07, 0.07, len(v)), v, ls='none', marker=mk, ms=3.2, color=col, alpha=0.5,
                    mew=0, label=f'after {mv} move' if i == 0 else None)
            ax.plot([x - 0.14, x + 0.14], [v.mean()] * 2, color=col, lw=2.0, solid_capstyle='butt')
    ax.axhline(0, color=LIGHT, lw=0.8, zorder=0)
    ax.axvline(4.5, color=LIGHT, lw=0.8, ls=':', zorder=0)
    ax.set_xticks(range(len(sets)))
    ax.set_xticklabels(xt)
    ax.set_ylabel('settling error toward\nlowering side (ticks)')
    ax.text(2.0, 12.4, 'right shoulder (ID 1)', ha='center', fontsize=8.5, color=INK2)
    ax.text(5.0, 12.4, 'left (ID 3)', ha='center', fontsize=8.5, color=INK2)
    ax.set_ylim(-3, 13.5)
    ax.set_yticks([0, 5, 10])
    ax.legend(loc='upper center', bbox_to_anchor=(0.5, 1.14), ncol=2, handletextpad=0.2, markerscale=1.3)
    sec = ax.secondary_yaxis('right', functions=(lambda x: x * DEG_PER_TICK, lambda x: x / DEG_PER_TICK))
    sec.set_ylabel('deg', color=INK2)
    save(fig, 'fig_p_settling')


def fig_repro(r: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(3.5, 2.55), gridspec_kw={'width_ratios': [1.25, 1], 'wspace': 0.6})
    rr = r[r['panel'] == 'R'].astype({'M2': float, 'M2b': float})
    ax = axes[0]
    for i, s in enumerate(('S1', 'S2')):
        z = rr[rr['session'] == s]
        for a, b in zip(z['M2'], z['M2b']):
            ax.plot([i - 0.17, i + 0.17], [a, b], color=LIGHT, lw=0.7, zorder=1)
        ax.plot(np.full(len(z), i - 0.17), z['M2'], ls='none', ms=3.8, mew=0, label='M2' if i == 0 else None,
                **STYLE['M2'])
        ax.plot(np.full(len(z), i + 0.17), z['M2b'], ls='none', ms=3.8, mew=0, label='M2b' if i == 0 else None,
                **STYLE['M2b'])
    ax.set_xticks([0, 1])
    ax.set_xticklabels(['session 1', 'session 2'])
    ax.set_xlim(-0.55, 1.55)
    ax.set_ylim(0, 0.65)
    ax.set_ylabel('open-loop RMSE (deg)')
    ax.set_title('(a) R: 18 repeats,\nM2b < M2 in 18/18', loc='left', pad=3, fontsize=8.5)
    ax.legend(loc='lower left', ncol=2, handletextpad=0.2, columnspacing=0.7, borderaxespad=0.1)
    ax = axes[1]
    i3 = r[r['panel'] == 'ID3']
    vals = [float(i3[i3['recording'] == k]['M2b'].iloc[0]) for k in ('M2', 'M2b as fitted', 'M2b mirrored')]
    cats = ['M2', 'M2b\nraw', 'M2b\nmirror']
    ax.bar(range(3), vals, width=0.62, color=[VERM, LIGHT, NAVY], edgecolor='none')
    for k, v in enumerate(vals):
        ax.text(k, v + 0.015, f'{v:.2f}', ha='center', fontsize=8, color=INK)
    ax.set_xticks(range(3))
    ax.set_xticklabels(cats, fontsize=7.8)
    ax.set_ylim(0, 0.85)
    ax.set_title('(b) ID 3 (left), 4 runs,\nexploratory', loc='left', pad=3, fontsize=8.5)
    save(fig, 'fig_p_repro')


def main() -> None:
    d = load()
    s = check(d)
    fig_traces(d['c3_trials'])
    fig_percommand(d['per_command_rmse'], s)
    fig_settling(d['settling'])
    fig_repro(d['repro_crossjoint'])
    print('OK: plotted values reproduce the headline numbers;', json.dumps(s))


if __name__ == '__main__':
    main()
