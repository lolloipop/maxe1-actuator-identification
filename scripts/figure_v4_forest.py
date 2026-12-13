"""Figure 3 (v4, OFFLINE_SYNTHETIC): confirmatory paired differences per oracle condition.
Reads results/run_2026-12-09_v4_mismatch/confirmatory/analysis/confirmatory_F1_F2_SYNTHETIC.csv.
Presentation only (written after the analysis); it computes no new statistics."""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
A = ROOT / 'results/run_2026-12-09_v4_mismatch/' / (sys.argv[1] if len(sys.argv) > 1 else 'confirmatory') / 'analysis'
ORDER = ['S0_nominal', 'S1_rate_inactive', 'S2_rate_low', 'S3_slow_tau', 'S4_long_delay', 'S5_large_deadzone',
         'N1_high_noise', 'X1_quantized_lownoise', 'X2_backlash', 'X3_second_order', 'X4_asymmetric_load',
         'X5_accel_limit']
BLUE, INK, INK2, GRID, BAND = '#257de0', '#191919', '#666666', '#e6e6e6', '#f0f0f0'


def main() -> None:
    df = pd.read_csv(A / 'confirmatory_F1_F2_SYNTHETIC.csv')
    df['rel'] = 100 * df.mean_diff / df.comparator_mean
    df['lo'] = 100 * df.ci95_lo / df.comparator_mean
    df['hi'] = 100 * df.ci95_hi / df.comparator_mean
    fig, axes = plt.subplots(1, 2, figsize=(10, 5.2), sharey=True, sharex=True)
    y = {c: len(ORDER) - 1 - i for i, c in enumerate(ORDER)}
    for ax, fam, title in zip(axes, ('F1', 'F2'), ('EIG − max-step', 'EIG − uncertainty')):
        d = df[df.family == fam]
        ax.axvspan(-5, 5, color=BAND, zorder=0, lw=0)
        ax.axvline(0, color=INK2, lw=1, zorder=1)
        for _, r in d.iterrows():
            yy = y[r.condition]
            ax.plot([r.lo, r.hi], [yy, yy], color=BLUE, lw=2, solid_capstyle='round', zorder=2)
            sig = r.verdict != 'no evidence of a difference'
            ax.scatter([r.rel], [yy], s=42, zorder=3, color=BLUE if sig else 'white',
                       edgecolor=BLUE, linewidth=1.6)
        ax.set_title(title, color=INK, fontsize=11, loc='left')
        ax.grid(axis='x', color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        for s in ('top', 'right', 'left'):
            ax.spines[s].set_visible(False)
        ax.spines['bottom'].set_color(INK2)
        ax.tick_params(colors=INK2, length=0)
        ax.set_xlabel('Paired AULC difference, % of comparator mean\n← EIG lower error    EIG higher error →',
                      color=INK2, fontsize=9)
    axes[0].set_yticks(list(y.values()), [c.replace('_', ' ') for c in y], color=INK, fontsize=9)
    fig.text(0.01, 0.01, 'OFFLINE_SYNTHETIC, pre-registered v4, 30 paired seeds (2000–2029). Bars: seed-bootstrap 95% CI. '
             'Filled = Holm-adjusted permutation p < 0.05 and CI excludes 0. Grey band: ±5% SESOI.',
             fontsize=7.5, color=INK2)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    for ext in ('png', 'svg', 'pdf'):
        fig.savefig(A / f'Figure3_v4_forest_SYNTHETIC.{ext}', dpi=200)
    print('saved', A / 'Figure3_v4_forest_SYNTHETIC.png')


if __name__ == '__main__':
    main()
