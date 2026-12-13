"""Figures for the final manuscript (v1.3) and the research portfolio, drawn from the RAW CSV logs.

Written 2026-12-13 by Claude Code (AI).  Offline only.  Every curve and point is computed here from the raw CSV files
with the frozen parameters of results/run_real_v2/real_v2_report.json (fitted on the 25 REAL-v1 training trials; no
refit) and the frozen model code, except the selection learning curves, which are read from the exported data of
paper v1.2 (outputs/paper_submission_2026-12-11/figures/fig4_data.csv, written by the frozen REAL-v1 R3 replay).
Each figure is saved as vector PDF and as PNG, together with a CSV of the plotted numbers.

Colour encoding (fixed across all figures; markers differ as a second channel):
  M1 grey circle, M2 vermilion square, M2b navy diamond; measured q black dots; command u dashed grey.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab.c4_commands import T_PRE  # noqa: E402
from maxe1lab.m2_asym import rollout_asym  # noqa: E402
from maxe1lab.models import DEG_PER_TICK, rollout  # noqa: E402
from maxe1lab.real_trials import load_gate2_trial  # noqa: E402

DATA = ROOT / 'data' / 'real'
RES = ROOT / 'results'
OUT = ROOT / 'figures' / 'final_2026-12-13'
FIG4 = ROOT.parent / 'outputs' / 'paper_submission_2026-12-11' / 'figures' / 'fig4_data.csv'

NAVY, VERM, GREY, INK, INK2, LIGHT = '#1F3A68', '#C8501E', '#8A8A8A', '#1A1A1A', '#555555', '#BDBDBD'
STYLE = {'M1': dict(color=GREY, marker='o'), 'M2': dict(color=VERM, marker='s'), 'M2b': dict(color=NAVY, marker='D')}
plt.rcParams.update({
    'font.family': 'serif', 'font.serif': ['Times New Roman', 'STIXGeneral'], 'mathtext.fontset': 'stix',
    'font.size': 8, 'axes.titlesize': 8, 'axes.labelsize': 8, 'xtick.labelsize': 7, 'ytick.labelsize': 7,
    'legend.fontsize': 7, 'axes.linewidth': 0.6, 'xtick.major.width': 0.6, 'ytick.major.width': 0.6,
    'xtick.major.size': 2.5, 'ytick.major.size': 2.5, 'axes.edgecolor': INK2, 'axes.labelcolor': INK,
    'xtick.color': INK2, 'ytick.color': INK2, 'axes.spines.top': False, 'axes.spines.right': False,
    'axes.grid': False, 'pdf.fonttype': 42, 'ps.fonttype': 42, 'savefig.dpi': 300, 'legend.frameon': False})


def _mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


EX = _mod('explore_real_v1', ROOT / 'scripts' / 'explore_real_v1.py')
C4R = _mod('analyze_c4r', ROOT / 'scripts' / 'analyze_c4r.py')
V2 = json.loads((RES / 'run_real_v2' / 'real_v2_report.json').read_text(encoding='utf-8'))
V1 = json.loads((RES / 'run_2026-12-11_real_v1' / 'real_v1_report.json').read_text(encoding='utf-8'))
CR = json.loads((RES / 'run_c4r' / 'c4r_report.json').read_text(encoding='utf-8'))
P4 = json.loads((RES / 'run_p4_axis3_explore_2026-12-12' / 'p4_axis3.json').read_text(encoding='utf-8'))
FITS = V2['fits']


def pred(model: str, z: dict) -> np.ndarray:
    if model == 'M1':
        return rollout(z['t'], z['u'], z['q'][0], 'M1', FITS['M1'])
    if model == 'M2':
        return M.predict(z, FITS['M2']['theta'])
    return rollout_asym(z['t'], z['u'], z['q'][0], FITS[model]['theta'])


def rmse(p, q, mask=None) -> float:
    e = (np.asarray(p, float) - np.asarray(q, float)) * DEG_PER_TICK
    e = e if mask is None else e[mask]
    return float(np.sqrt(np.mean(e * e)))


def save(fig, name: str, rows: list[dict] | None = None) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / f'{name}.pdf', bbox_inches='tight', pad_inches=0.02)
    fig.savefig(OUT / f'{name}.png', bbox_inches='tight', pad_inches=0.02)
    plt.close(fig)
    if rows:
        with open(OUT / f'{name}_data.csv', 'w', newline='', encoding='utf-8') as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def c3_trials() -> list[dict]:
    return [load_gate2_trial(DATA / 'gate2_incoming' / 'c3' / e['file']) for e in V2['c3_log'] if 'used_for' in e]


def c4r_trials() -> list[dict]:
    out = []
    for e in CR['log']:
        if 'used' not in e:
            continue
        s = 'S1' if '_S1_' in e['file'] else 'S2'
        p = DATA / 'c4r_incoming' / s / e['file']
        z = load_gate2_trial(p)
        side = json.loads(p.with_suffix('.summary.json').read_text(encoding='utf-8'))
        z.update(session=s, command=side['plan']['name'], file=e['file'], repeat=side.get('repeat'))
        out.append(z)
    return out


C3_LABEL = {'step': 'step', 'sine': 'sine', 'triangle': 'triangle', 'pulse': 'pulse'}
C4_LABEL = {'stair_mixed': 'staircase', 'small_steps': 'small steps', 'chirp': 'chirp 0.1-1 Hz',
            'multisine': 'multisine', 'ramps': 'ramps', 'random_steps': 'irregular steps',
            'slow_sine': 'sine 0.2 Hz', 'fast_sine': 'sine 1.2 Hz'}


# ---------------------------------------------------------------- Fig. A: two C3 trials
def fig_trials() -> None:
    trials = {z['id']: z for z in c3_trials()}
    fig, axes = plt.subplots(2, 1, figsize=(3.45, 3.35), sharex=False)
    rows = []
    for ax, pid, title in zip(axes, ('step_amp160_dir-1', 'sine_amp110_dir-1'),
                              ('(a) step command, 160 ticks', '(b) sine command, 110 ticks')):
        z = trials[pid]
        t, u, q = z['t'], z['u'], z['q']
        deg = lambda x: (np.asarray(x, float) - q[0]) * DEG_PER_TICK  # noqa: E731
        ax.step(t, deg(u), where='post', color=INK2, lw=0.8, ls=(0, (3, 2)), label='command $u$')
        for m in ('M1', 'M2', 'M2b'):
            ax.plot(t, deg(pred(m, z)), color=STYLE[m]['color'], lw=1.1 if m != 'M2b' else 1.3, label=m)
        ax.plot(t, deg(q), ls='none', marker='o', ms=1.9, color=INK, label='measured $q$', zorder=5)
        ax.set_title(title, loc='left', pad=2)
        ax.set_ylabel('position (deg)')
        for k in range(len(t)):
            rows.append({'trial': pid, 't_s': t[k], 'u_ticks': u[k], 'q_ticks': q[k],
                         **{f'{m}_ticks': float(pred(m, z)[k]) for m in ('M1', 'M2', 'M2b')}})
    axes[1].set_xlabel('time (s)')
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc='upper center', ncol=5, bbox_to_anchor=(0.53, 1.04), handlelength=1.5, columnspacing=0.9,
               handletextpad=0.4)
    fig.tight_layout(h_pad=0.6)
    save(fig, 'fig_c3_trials', rows)


# ---------------------------------------------------------------- Fig. B: per-command RMSE, C3 and C4
def _dotpanel(ax, labels, vals, title):
    y = np.arange(len(labels))[::-1]
    for i, lab in enumerate(labels):
        ax.plot([vals['M2'][i], vals['M2b'][i]], [y[i], y[i]], color=LIGHT, lw=1.0, zorder=1)
    for m in ('M1', 'M2', 'M2b'):
        ax.plot(vals[m], y, ls='none', ms=3.6 if m != 'M2b' else 3.4, mec='white', mew=0.4, label=m,
                zorder=3, **STYLE[m])
    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.set_title(title, loc='left', pad=2)
    ax.set_xlabel('open-loop RMSE (deg)')
    ax.set_xlim(0, None)
    ax.tick_params(axis='y', length=0)
    ax.spines['left'].set_visible(False)


def fig_percommand() -> None:
    per3 = V2['per_trial_rmse_deg']
    order = [f'{f}_amp{a}_dir-1' for f in ('step', 'sine', 'triangle', 'pulse') for a in (60, 110, 160)]
    lab3 = [f"{C3_LABEL[k.split('_')[0]]} {k.split('_amp')[1].split('_')[0]}" for k in order]
    # recompute from raw files and check against the frozen report
    zs = {z['id']: z for z in c3_trials()}
    v3 = {m: [rmse(pred(m, zs[k]), zs[k]['q']) for k in order] for m in ('M1', 'M2', 'M2b')}
    for m in v3:
        assert np.allclose(v3[m], [per3[m][k] for k in order], atol=1e-12), m
    trials = c4r_trials()
    names = list(C4_LABEL)
    v4 = {m: [] for m in ('M1', 'M2', 'M2b')}
    for n in names:
        zz = [z for z in trials if z['command'] == n]
        for m in v4:
            v4[m].append(float(np.mean([rmse(pred(m, z), z['q'], z['t'] >= T_PRE) for z in zz])))
    for m in v4:
        assert np.allclose(v4[m], [CR['C4']['per_command_rmse_deg'][m][n] for n in names], atol=1e-12), m
    fig, axes = plt.subplots(1, 2, figsize=(7.05, 2.45), gridspec_kw={'wspace': 0.42})
    _dotpanel(axes[0], lab3, v3, '(a) C3: 12 repeated pool commands (REAL-v2)')
    _dotpanel(axes[1], [C4_LABEL[n] for n in names], v4, '(b) C4: 8 waveform shapes not used for fitting (REAL-C4R)')
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc='upper center', ncol=3, bbox_to_anchor=(0.5, 1.06), handletextpad=0.3)
    rows = [{'set': 'C3', 'command': l, **{m: v3[m][i] for m in v3}} for i, l in enumerate(lab3)]
    rows += [{'set': 'C4', 'command': C4_LABEL[n], **{m: v4[m][i] for m in v4}} for i, n in enumerate(names)]
    save(fig, 'fig_per_command_rmse', rows)


# ---------------------------------------------------------------- Fig. C: settling error, both joints
def _v1_files(log_key: str) -> list[Path]:
    out = []
    for e in V1[log_key]:
        if 'used_for' not in e:
            continue
        p = DATA / 'gate2_incoming' / e['file']
        if not p.exists():
            p = DATA / 'gate2_incoming' / 'c1_rerecord' / e['file']
        out.append(p)
    return out


def settling_rows() -> list[dict]:
    """e_low: settling error toward the LOWERING side of the command, in ticks (positive = the joint rests on the
    lowering side).  ID 1: lowering = increasing ticks, so e_low = q - u.  ID 3 is mounted mirror-image: e_low = u - q.
    A move is 'raising' or 'lowering' by the sign of the command change before the segment, in body coordinates."""
    rows = []
    sets = {'C1': [load_gate2_trial(p) for p in _v1_files('c1_log')],
            'C2': [load_gate2_trial(p) for p in _v1_files('c2_log')],
            'C3': c3_trials()}
    for s, trials in sets.items():
        for r in EX.steady_state(trials):
            rows.append({'set': s, 'joint': 'ID1', 'move': 'raising' if r['direction'] == 'down' else 'lowering',
                         'e_low_ticks': r['err_ticks']})
    c4 = [z for z in c4r_trials() if '_C4_' in z['file']]
    for s in ('S1', 'S2'):
        for r in C4R.holds([z for z in c4 if z['session'] == s]):
            rows.append({'set': f'C4 {s}', 'joint': 'ID1', 'move': 'raising' if r['direction'] == 'down' else 'lowering',
                         'e_low_ticks': r['err_ticks']})
    for h in P4['holds']:
        raising = h['direction'] == 'backward'
        rows.append({'set': 'ID3', 'joint': 'ID3', 'move': 'raising' if raising else 'lowering',
                     'e_low_ticks': h['shortfall_ticks'] if raising else -h['shortfall_ticks']})
    return rows


def fig_settling() -> None:
    rows = settling_rows()
    sets = ['C1', 'C2', 'C3', 'C4 S1', 'C4 S2', 'ID3']
    xt = ['C1', 'C2', 'C3', 'C4\nS1', 'C4\nS2', 'ID 3\n(left)']
    fig, ax = plt.subplots(figsize=(3.45, 2.25))
    rng = np.random.default_rng(0)
    for i, s in enumerate(sets):
        for j, (mv, col, mk) in enumerate((('raising', NAVY, 'D'), ('lowering', VERM, 's'))):
            v = np.array([r['e_low_ticks'] for r in rows if r['set'] == s and r['move'] == mv])
            x = i + (j - 0.5) * 0.36
            ax.plot(x + rng.uniform(-0.07, 0.07, len(v)), v, ls='none', marker=mk, ms=2.4, color=col, alpha=0.55,
                    mew=0, label=f'after {mv} move' if i == 0 else None)
            ax.plot([x - 0.13, x + 0.13], [v.mean()] * 2, color=col, lw=1.6, solid_capstyle='butt')
    ax.axhline(0, color=LIGHT, lw=0.7, zorder=0)
    ax.axvline(4.5, color=LIGHT, lw=0.6, ls=':', zorder=0)
    ax.set_xticks(range(len(sets)))
    ax.set_xticklabels(xt)
    ax.set_ylabel('settling error toward\nlowering side (ticks)')
    ax.text(1.0, 13.6, 'right shoulder (ID 1)', ha='center', fontsize=6.8, color=INK2)
    ax.text(5.0, 13.6, 'left', ha='center', fontsize=6.8, color=INK2)
    ax.set_ylim(-4, 14.5)
    ax.legend(loc='upper center', bbox_to_anchor=(0.5, 1.2), ncol=2, handletextpad=0.2, markerscale=1.6)
    fig.tight_layout()
    save(fig, 'fig_settling', rows)


# ---------------------------------------------------------------- Fig. D: cross-session and cross-joint
def fig_repro() -> None:
    rr = [z for z in c4r_trials() if '_R_' in z['file']]
    fig, axes = plt.subplots(1, 2, figsize=(3.45, 2.0), gridspec_kw={'width_ratios': [1.25, 1], 'wspace': 0.55})
    rows = []
    ax = axes[0]
    for i, s in enumerate(('S1', 'S2')):
        zz = [z for z in rr if z['session'] == s]
        a = np.array([rmse(pred('M2', z), z['q'], z['t'] >= T_PRE) for z in zz])
        b = np.array([rmse(pred('M2b', z), z['q'], z['t'] >= T_PRE) for z in zz])
        for k in range(len(a)):
            ax.plot([i - 0.16, i + 0.16], [a[k], b[k]], color=LIGHT, lw=0.6, zorder=1)
            rows.append({'panel': 'R', 'session': s, 'recording': zz[k]['file'], 'M2': a[k], 'M2b': b[k]})
        ax.plot(np.full(len(a), i - 0.16), a, ls='none', ms=2.8, mew=0, label='M2' if i == 0 else None, **STYLE['M2'])
        ax.plot(np.full(len(b), i + 0.16), b, ls='none', ms=2.8, mew=0, label='M2b' if i == 0 else None, **STYLE['M2b'])
    ax.set_xticks([0, 1])
    ax.set_xticklabels(['session S1', 'session S2'])
    ax.set_xlim(-0.5, 1.5)
    ax.set_ylim(0, None)
    ax.set_ylabel('RMSE (deg)')
    ax.set_title('(a) R: 9 recordings / session', loc='left', pad=2)
    ax = axes[1]
    mm = P4['mean_rmse_deg_moving_runs']
    cats = ['M2', 'M2b\nas fitted', 'M2b\nmirrored']
    vals = [mm['raw']['M2'], mm['raw']['M2b'], mm['mirrored']['M2b']]
    cols = [VERM, LIGHT, NAVY]
    ax.bar(range(3), vals, width=0.6, color=cols, edgecolor='none')
    for k, v in enumerate(vals):
        ax.text(k, v + 0.015, f'{v:.2f}', ha='center', fontsize=6.6, color=INK)
        rows.append({'panel': 'ID3', 'session': '', 'recording': cats[k].replace('\n', ' '), 'M2': '', 'M2b': v})
    ax.set_xticks(range(3))
    ax.set_xticklabels(cats, fontsize=6.4)
    ax.set_ylim(0, 0.85)
    ax.set_title('(b) ID 3, 4 runs', loc='left', pad=2)
    axes[0].legend(loc='lower left', ncol=2, handletextpad=0.2, columnspacing=0.6, borderaxespad=0.1)
    fig.tight_layout()
    save(fig, 'fig_repro_crossjoint', rows)


# ---------------------------------------------------------------- Fig. E: selection replay
def fig_selection() -> None:
    with open(FIG4, encoding='utf-8') as fh:
        data = list(csv.DictReader(fh))
    b = [int(r['budget']) for r in data]
    fig, ax = plt.subplots(figsize=(3.45, 1.95))
    spec = [('eig', 'EIG', NAVY, 'D', '-'), ('max_step', 'max-step', VERM, 's', '-'),
            ('uniform', 'uniform', '#3B7D4F', '^', '--'), ('random', 'random', GREY, 'o', ':')]
    for key, lab, col, mk, ls in spec:
        ax.plot(b, [float(r[key]) for r in data], color=col, marker=mk, ms=2.8, lw=1.0, ls=ls, label=lab)
    ax.axhline(V1['R3']['floor_rmse_deg'], color=INK2, lw=0.6, ls=(0, (1, 1.5)))
    ax.text(6.0, V1['R3']['floor_rmse_deg'] - 0.072, 'M2 fitted on D0 + all 12 C1 trials', fontsize=6.3,
            color=INK2, ha='center')
    ax.set_xlabel('number of selected C1 trials')
    ax.set_ylabel('mean C2 test RMSE (deg)')
    ax.set_ylim(0.3, 1.12)
    ax.legend(ncol=2, loc='upper right', handlelength=1.8, columnspacing=0.8)
    fig.tight_layout()
    save(fig, 'fig_selection', [{k: r[k] for k in ('budget', 'eig', 'max_step', 'uniform', 'random')} for r in data])


if __name__ == '__main__':
    fig_trials()
    fig_percommand()
    fig_settling()
    fig_repro()
    fig_selection()
    print('written to', OUT)
