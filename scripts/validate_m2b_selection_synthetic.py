"""OFFLINE_SYNTHETIC validation of acquisition_m2b (M2b posterior + EIG/uncertainty).  No real data is read.

Written 2026-12-11 by Claude Code (AI).  Synthetic trials are generated in memory from the M2b equations on the
REAL-v1 command set (gate2_control plans, dt ~ 47 ms with jitter, Gaussian noise 0.3 tick, rounding to integer
ticks); every trial carries label OFFLINE_SYNTHETIC; nothing is written under data/.
Output: results/run_m2b_selection_synthetic_validation/ (refuses to overwrite).

Criteria and expected effects were fixed in this docstring BEFORE the first run; they are reported as PASS/FAIL and
are not adjusted after seeing results.  Hyper-parameters are those fixed in acquisition_m2b.

V1 estimation (full training D0 + 12 commands, 8 noise seeds per truth)
   truths A (tau .08, d 1, dz 2, r 469, b +3.5), B (b 0), C (b -3.5), D (tau .02 = bound, b +3.5)
   PASS if, per truth: delay correct >= 90 %; median |b err| <= 1 tick; median |dz err| <= 1 tick;
   median |r rel err| <= 3 %; for A-C median |tau rel err| <= 30 % (D: tau reported only).
V2 posterior quality (truth A, early training D0 + step160 + sine110 + pulse60, 60 noise seeds)
   PASS if 90 % marginal Laplace intervals cover the truth for each of log tau, dz, log r, b in [0.75, 0.98],
   delay correct >= 90 %, and the 90 % posterior-predictive band (incl. sigma) covers [0.75, 0.98] of the
   samples of a held-out trial (triangle160).  Also reported: clip fraction, sample-vs-Laplace moments,
   shift between least-squares centre and posterior mode (in posterior SD), tau-at-bound behaviour (truth D).
V3 score consistency (truth A early fit, 8 remaining candidates)
   PASS if Spearman(mean K=32 scores over 20 seeds, K=1024 reference) >= 0.8 for EIG and for uncertainty,
   and EIG strictly decreases with sigma for every candidate while uncertainty is unchanged.
   Reported: seed-to-seed rank stability, argmax agreement with the reference, EIG-uncertainty Spearman.
V4 expected effects of the asymmetry parameters
   (a) asymmetric truth A, full training: M2 sigma_hat > M2b sigma_hat in every seed;
   (b) bias-only EIG (only b sampled) has Spearman >= 0.6 with each candidate's settled-hold time
       (samples where the command has been constant >= 0.3 s);
   (c) symmetric truth B: the 90 % interval of b covers 0 in >= 75 % of seeds (full training), and the
       median Spearman between M2 and M2b EIG rankings (early training, 5 seeds) >= 0.5.
   (d) asymmetric truth A, early training: M2 vs M2b EIG rankings and first picks are REPORTED (no criterion).
V5 reproducibility: a 4-step synthetic selection replay (M2b, eig) run twice in separate worker processes with
   the same seed gives identical picks and scores (PASS/FAIL); different seeds are reported.
V6 end-to-end synthetic replay (truth A; pool = 12 commands, noise seed set 1; test = same 12 commands, noise seed
   set 2; D0 start; budget 4; M2 and M2b learners x {eig, uncertainty, max_step} x seeds 0-2): pipeline check,
   picks and RMSE REPORTED only (no criterion; not used to tune anything).
"""
from __future__ import annotations

import json
import math
import sys
from datetime import datetime
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab import acquisition_m2b as B  # noqa: E402
from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab.gate2_control import pool_plan, step_plan  # noqa: E402
from maxe1lab.m2_asym import rollout_asym  # noqa: E402
from maxe1lab.models import DEG_PER_TICK  # noqa: E402
from maxe1lab.selectors_v4 import select_v4  # noqa: E402

OUT = ROOT / 'results' / 'run_m2b_selection_synthetic_validation'
LABEL = 'OFFLINE_SYNTHETIC'
FAMS, AMPS = ('step', 'sine', 'triangle', 'pulse'), (60, 110, 160)
POOL = [(f, a) for f in FAMS for a in AMPS]
TRUTHS = {'A': [0.08, 1, 2.0, 469.0, 3.5], 'B': [0.08, 1, 2.0, 469.0, 0.0], 'C': [0.08, 1, 2.0, 469.0, -3.5],
          'D': [0.02, 1, 2.0, 469.0, 3.5]}
EARLY = [('step', 160), ('sine', 110), ('pulse', 60)]
START = 1450.0


def phi_of(tr):                                       # truth list -> (phi, delay)
    return np.array([math.log(tr[0]), tr[2], math.log(tr[3]), tr[4]]), int(tr[1])


def make_trial(plan, truth, seed, noise=0.3):
    rng = np.random.default_rng(seed)
    t = np.cumsum(np.r_[0.0, 0.047 + 0.004 * rng.standard_normal(int(plan.duration_s / 0.047))])
    u = np.round(START + np.array([plan.offset(x) for x in t]))
    phi, d = phi_of(truth)
    q = rollout_asym(t, u, START, B.theta_from_phi(phi, d)) + noise * rng.standard_normal(len(t))
    return {'id': plan.name, 't': t, 'u': u, 'q': np.round(q), 'q0': START, 'label': LABEL, 'human_approved': True}


def dataset(truth, seed, cmds):
    out = [make_trial(step_plan(30, 3, -1), truth, 10_000 * seed + 1)]
    out += [make_trial(pool_plan(f, a, -1), truth, 10_000 * seed + 100 + POOL.index((f, a))) for f, a in cmds]
    return out


def cand(tr):
    return {k: tr[k] for k in ('id', 't', 'u', 'q0', 'label', 'human_approved')} | {
        'family': tr['id'].split('_')[0], 'amp': int(tr['id'].split('_amp')[1].split('_')[0])}


def rmse_deg(pred, q):
    return float(np.sqrt(np.mean(((np.asarray(pred) - q) * DEG_PER_TICK) ** 2)))


# ------------------------------------------------------------------ V1 / V2 workers
def job_fit(args):
    key, seed, cmds = args
    truth = TRUTHS[key]
    data = dataset(truth, seed, cmds)
    m2 = M.fit_m2_v3(data)
    f = B.fit_m2b(data, m2.theta)
    phi_t, d_t = phi_of(truth)
    mu, cov = f.laplace[f.delay]
    sd = np.sqrt(np.diag(cov))
    cover = (np.abs(mu - phi_t) <= 1.645 * sd).tolist()
    res = {'key': key, 'seed': seed, 'n_train': len(data), 'delay_hat': f.delay, 'delay_true': d_t,
           'theta_hat': f.theta, 'sigma_m2b': f.sigma_ls, 'sigma_m2': m2.sigma, 'phi_hat': mu.tolist(),
           'post_sd': sd.tolist(), 'cover90': cover, 'delay_weights': f.delay_weights}
    if len(cmds) < len(POOL):                                   # early training: predictive check
        held = make_trial(pool_plan('triangle', 160, -1), truth, 10_000 * seed + 999)
        rng = np.random.default_rng(seed)
        smp = B.sample_posterior_m2b(f, 400, rng)
        Y = B.candidate_rollouts(smp, {'t': held['t'], 'u': held['u'], 'q0': START})
        Y = Y + f.sigma * rng.standard_normal(Y.shape)
        lo, hi = np.percentile(Y, 5, axis=0), np.percentile(Y, 95, axis=0)
        res['pred_cover90'] = float(np.mean((held['q'][1:] >= lo) & (held['q'][1:] <= hi)))
    return res


def summarize_v1(rows):
    out = {}
    for key in TRUTHS:
        r = [x for x in rows if x['key'] == key]
        tr = TRUTHS[key]
        th = np.array([x['theta_hat'] for x in r])
        s = {'n': len(r), 'delay_correct': float(np.mean([x['delay_hat'] == tr[1] for x in r])),
             'med_abs_b_err': float(np.median(np.abs(th[:, 5] - tr[4]))),
             'med_abs_dz_err': float(np.median(np.abs(th[:, 2] - tr[2]))),
             'med_rate_rel_err': float(np.median(np.abs(th[:, 4] - tr[3]) / tr[3])),
             'med_tau_rel_err': float(np.median(np.abs(th[:, 0] - tr[0]) / tr[0])),
             'sigma_m2_gt_sigma_m2b_all': bool(all(x['sigma_m2'] > x['sigma_m2b'] for x in r)),
             'b_cover90_frac': float(np.mean([x['cover90'][3] for x in r]))}
        s['PASS'] = bool(s['delay_correct'] >= 0.9 and s['med_abs_b_err'] <= 1 and s['med_abs_dz_err'] <= 1
                         and s['med_rate_rel_err'] <= 0.03 and (key == 'D' or s['med_tau_rel_err'] <= 0.30))
        out[key] = s
    return out


# ------------------------------------------------------------------ V5 / V6 workers
def replay(args):
    learner, method, seed, truth_key, budget = args
    truth = TRUTHS[truth_key]
    d0 = dataset(truth, 7, [])                                          # D0 only
    hidden = {tr['id']: tr for tr in dataset(truth, 11, POOL)[1:]}      # pool responses (noise set 1)
    test = dataset(truth, 23, POOL)[1:]                                 # replicate recordings (noise set 2)
    cands = [cand(hidden[f'{f}_amp{a}_dir-1']) for f, a in POOL]
    hist, used, rows = list(d0), [], []
    for it in range(budget):
        if learner == 'M2b':
            fit = B.fit_m2b(hist)
            prop, info = B.select_m2b(cands, fit, used, method=method, iteration=it, seed=seed, phase='synth')
        else:
            fit = M.fit_m2_v3(hist)
            prop, info = select_v4(cands, fit, used, method=method, iteration=it, seed=seed, phase='synth')
        used.append(prop)
        hist.append(hidden[prop['id']])
        if learner == 'M2b':
            f2 = B.fit_m2b(hist)
            err = float(np.mean([rmse_deg(rollout_asym(z['t'], z['u'], z['q'][0], f2.theta), z['q']) for z in test]))
        else:
            f2 = M.fit_m2_v3(hist)
            err = float(np.mean([rmse_deg(M.predict(z, f2.theta), z['q']) for z in test]))
        rows.append({'learner': learner, 'method': method, 'seed': seed, 'budget': it + 1, 'pick': prop['id'],
                     'test_rmse_deg': err,
                     'scores': [(r['candidate_id'], r.get('eig'), r.get('uncertainty')) for r in info.get('scores', [])]})
    return rows


def main() -> None:
    if OUT.exists():
        raise SystemExit(f'{OUT} exists; not overwriting')
    rep = {'label': LABEL, 'run_at': datetime.now().isoformat(timespec='seconds'),
           'hyperparameters': {'prior_mean': B.M2B_PRIOR.mean.tolist(), 'prior_sd': B.M2B_PRIOR.sd.tolist(),
                               'fd_step': B.FD_STEP_B.tolist(), 'K': B.N_POSTERIOR_SAMPLES,
                               'sigma_floor': M.SIGMA_FLOOR, 'delay_weight_cutoff': B.DELAY_WEIGHT_CUTOFF}}
    with Pool(6) as pool:
        v1 = pool.map(job_fit, [(k, s, POOL) for k in TRUTHS for s in range(8)])
        v2 = pool.map(job_fit, [('A', 100 + s, EARLY) for s in range(60)])
        v2d = pool.map(job_fit, [('D', 200 + s, EARLY) for s in range(10)])
        v5 = pool.map(replay, [('M2b', 'eig', 0, 'A', 4), ('M2b', 'eig', 0, 'A', 4), ('M2b', 'eig', 1, 'A', 4)])
        v6 = pool.map(replay, [(L, m, s, 'A', 4) for L in ('M2', 'M2b') for m in ('eig', 'uncertainty', 'max_step')
                               for s in range(3)])
    # V1
    rep['V1'] = summarize_v1(v1)
    # V2
    cov = np.array([x['cover90'] for x in v2], float).mean(axis=0)
    pc = float(np.mean([x['pred_cover90'] for x in v2]))
    dc = float(np.mean([x['delay_hat'] == 1 for x in v2]))
    rep['V2'] = {'n': len(v2), 'cover90_logtau_dz_logr_b': cov.tolist(), 'pred_cover90_mean': pc,
                 'delay_correct': dc,
                 'PASS': bool(np.all((cov >= 0.75) & (cov <= 0.98)) and dc >= 0.9 and 0.75 <= pc <= 0.98)}
    rep['V2_tau_at_bound_truthD'] = {'post_sd_logtau': [x['post_sd'][0] for x in v2d],
                                     'prior_sd_logtau': float(B.M2B_PRIOR.sd[0]),
                                     'cover90_logtau': float(np.mean([x['cover90'][0] for x in v2d]))}
    # detailed sample quality on one early fit (truth A, seed 100)
    data = dataset(TRUTHS['A'], 100, EARLY)
    m2 = M.fit_m2_v3(data)
    f = B.fit_m2b(data, m2.theta)
    mu, C = f.laplace[f.delay]
    rng = np.random.default_rng(0)
    raw = rng.multivariate_normal(mu, C, 4000)
    clipped = B.clip_phi(raw)
    clip_frac = np.mean(np.abs(raw - clipped) > 1e-12, axis=0)
    smp = np.array([p for d, p in B.sample_posterior_m2b(f, 4000, np.random.default_rng(1)) if d == f.delay])
    sd = np.sqrt(np.diag(C))
    obj = lambda x: float(np.sum([np.sum((rollout_asym(z['t'], z['u'], z['q'][0], B.theta_from_phi(x, f.delay))  # noqa: E731
                                          - z['q']) ** 2) for z in data])) / (2 * f.sigma ** 2) + float(B.M2B_PRIOR.penalty(x)[0])
    mode = minimize(obj, mu, method='Powell', options={'xtol': 1e-4, 'ftol': 1e-8}).x
    rep['V2_sample_quality_one_fit'] = {
        'clip_fraction_logtau_dz_logr_b': clip_frac.tolist(),
        'sample_mean_minus_centre_in_sd': ((smp.mean(axis=0) - mu) / sd).tolist(),
        'sample_sd_over_laplace_sd': (smp.std(axis=0) / sd).tolist(),
        'cov_condition_number': float(np.linalg.cond(C)),
        'posterior_corr': np.corrcoef(raw, rowvar=False).round(3).tolist(),
        'ls_centre_minus_posterior_mode_in_sd': ((mu - mode) / sd).tolist(),
        'delay_weights': f.delay_weights}
    # V3 score consistency
    rem = [cand(make_trial(pool_plan(fa, a, -1), TRUTHS['A'], 5000 + i)) for i, (fa, a) in enumerate(POOL)
           if (fa, a) not in EARLY][:8]
    def scores(fit, K, seed, sigma=None):  # noqa: E306
        smp = B.sample_posterior_m2b(fit, K, np.random.default_rng(seed))
        out = []
        for c in rem:
            Y = B.candidate_rollouts(smp, c)
            out.append(B.scores_from_rollouts(Y, sigma or fit.sigma))
        return np.array(out)                                  # [n_cand, 2] (unc, eig)
    ref = scores(f, 1024, 999)
    runs = np.array([scores(f, 32, s) for s in range(20)])
    mean32 = runs.mean(axis=0)
    rho_eig = float(spearmanr(mean32[:, 1], ref[:, 1])[0])
    rho_unc = float(spearmanr(mean32[:, 0], ref[:, 0])[0])
    pair = [spearmanr(runs[i][:, 1], runs[j][:, 1])[0] for i in range(20) for j in range(i + 1, 20)]
    argmax_agree = float(np.mean([np.argmax(r[:, 1]) == np.argmax(ref[:, 1]) for r in runs]))
    s_lo, s_hi = scores(f, 256, 5, sigma=0.5), scores(f, 256, 5, sigma=2.0)
    rep['V3'] = {'spearman_mean32_vs_ref1024_eig': rho_eig, 'spearman_mean32_vs_ref1024_unc': rho_unc,
                 'seed_to_seed_spearman_eig_median': float(np.median(pair)),
                 'argmax_eig_agrees_with_ref_frac': argmax_agree,
                 'eig_vs_uncertainty_spearman_ref': float(spearmanr(ref[:, 0], ref[:, 1])[0]),
                 'eig_decreases_with_sigma_all': bool(np.all(s_lo[:, 1] > s_hi[:, 1])),
                 'uncertainty_independent_of_sigma': bool(np.allclose(s_lo[:, 0], s_hi[:, 0])),
                 'candidates': [c['id'] for c in rem], 'ref_scores_unc_eig': ref.tolist()}
    rep['V3']['PASS'] = bool(rho_eig >= 0.8 and rho_unc >= 0.8 and rep['V3']['eig_decreases_with_sigma_all']
                             and rep['V3']['uncertainty_independent_of_sigma'])
    # V4 (a)
    v4a = all(x['sigma_m2'] > x['sigma_m2b'] for x in v1 if x['key'] == 'A')
    # V4 (b) bias-only EIG vs settled-hold time
    def hold_time(c):  # noqa: E306
        u, t = np.asarray(c['u']), np.asarray(c['t'])
        last = 0.0
        tot = 0.0
        for k in range(1, len(u)):
            if u[k] != u[k - 1]:
                last = t[k]
            elif t[k] - last >= 0.3:
                tot += t[k] - t[k - 1]
        return tot
    allc = [cand(make_trial(pool_plan(fa, a, -1), TRUTHS['A'], 6000 + i)) for i, (fa, a) in enumerate(POOL)]
    mu_b = mu.copy()
    rngb = np.random.default_rng(3)
    bs = rngb.normal(mu[3], math.sqrt(C[3, 3]), 256)
    phis = np.repeat(mu_b[None], 256, axis=0)
    phis[:, 3] = bs
    eig_b = []
    for c in allc:
        Y = B.rollout_batch_m2b(c['t'], np.asarray(c['u'])[None], np.array([START]), phis, f.delay)[:, 0, 1:]
        eig_b.append(B.scores_from_rollouts(Y, f.sigma)[1])
    holds = [hold_time(c) for c in allc]
    rho_b = float(spearmanr(eig_b, holds)[0])
    # V4 (c) symmetric truth
    b_cover = rep['V1']['B']['b_cover90_frac']
    rho_sym = []
    rho_asym, first = [], []
    for key, seeds in (('B', range(300, 305)), ('A', range(100, 105))):
        for s in seeds:
            dat = dataset(TRUTHS[key], s, EARLY)
            m2f = M.fit_m2_v3(dat)
            fb = B.fit_m2b(dat, m2f.theta)
            rest = [cand(x) for x in dataset(TRUTHS[key], s, POOL)[1:] if (x['id'].split('_')[0],
                    int(x['id'].split('_amp')[1].split('_')[0])) not in EARLY]
            from maxe1lab.acquisition_v3 import candidate_scores
            e2 = [r['eig'] for r in candidate_scores(m2f, rest, np.random.default_rng(s))]
            eb = [r['eig'] for r in B.candidate_scores_m2b(fb, rest, np.random.default_rng(s))]
            rho = float(spearmanr(e2, eb)[0])
            (rho_sym if key == 'B' else rho_asym).append(rho)
            if key == 'A':
                first.append({'seed': s, 'M2_first': rest[int(np.argmax(e2))]['id'],
                              'M2b_first': rest[int(np.argmax(eb))]['id'], 'sigma_m2': m2f.sigma,
                              'sigma_m2b': fb.sigma})
    rep['V4'] = {'a_sigma_m2_gt_m2b_all_seeds_truthA': v4a,
                 'b_spearman_biasonly_eig_vs_hold_time': rho_b,
                 'b_detail': [{'id': c['id'], 'hold_s': h, 'eig_b': e} for c, h, e in zip(allc, holds, eig_b)],
                 'c_b_cover90_truthB_full': b_cover, 'c_spearman_m2_vs_m2b_eig_truthB_median': float(np.median(rho_sym)),
                 'd_spearman_m2_vs_m2b_eig_truthA': rho_asym, 'd_first_picks_truthA': first}
    rep['V4']['PASS'] = bool(v4a and rho_b >= 0.6 and b_cover >= 0.75 and np.median(rho_sym) >= 0.5)
    # V5
    same = v5[0] == v5[1]
    rep['V5'] = {'identical_same_seed_separate_processes': bool(same),
                 'picks_seed0': [r['pick'] for r in v5[0]], 'picks_seed1': [r['pick'] for r in v5[2]],
                 'PASS': bool(same)}
    # V6
    rows6 = [r for res in v6 for r in res]
    rep['V6_reported_only'] = [{k: r[k] for k in ('learner', 'method', 'seed', 'budget', 'pick', 'test_rmse_deg')}
                               for r in rows6]
    rep['V1_rows'], rep['V2_rows'] = v1, v2
    rep['ALL_PASS'] = all(rep[k]['PASS'] for k in ('V2', 'V3', 'V4', 'V5')) and all(
        v['PASS'] for v in rep['V1'].values())
    OUT.mkdir(parents=True)
    (OUT / 'validation_report.json').write_text(json.dumps(rep, indent=2, default=float) + '\n', encoding='utf-8')
    brief = {k: rep[k] for k in ('V1', 'V2', 'V2_tau_at_bound_truthD', 'V2_sample_quality_one_fit', 'ALL_PASS')}
    brief['V3'] = {k: v for k, v in rep['V3'].items() if k not in ('ref_scores_unc_eig', 'candidates')}
    brief['V4'] = {k: v for k, v in rep['V4'].items() if k != 'b_detail'}
    brief['V5'] = rep['V5']
    print(json.dumps(brief, indent=1, default=float))


if __name__ == '__main__':
    main()
