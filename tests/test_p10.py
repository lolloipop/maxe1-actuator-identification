"""P10 (mechanism A1/A2/M/V and compensation B): commands, write path, runner, loader and analyses.
SYNTHETIC TEST FIXTURES ONLY (maxe1lab.p10_fixture); no serial port is opened."""
from __future__ import annotations

import functools
import importlib.util
import json
import subprocess
import sys
import types
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab import p10_analysis as A  # noqa: E402
from maxe1lab import p10_commands as P  # noqa: E402
from maxe1lab import p10_fastsim as FS  # noqa: E402
from maxe1lab import p10_fixture as F  # noqa: E402
from maxe1lab.dxl_snapshot import BLOCK_LENGTH, BLOCK_START  # noqa: E402
from maxe1lab.gate2_control import run as gate2_run  # noqa: E402
from maxe1lab.p10_analysis import DEG_PER_TICK  # noqa: E402

RUNNER = ROOT / 'hardware_write_approved' / 'maxe1_p10_single_joint.py'
SESSION = ROOT / 'scripts' / 'run_p10_session.py'


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


SES = _load('run_p10_session', SESSION)
MECH = _load('analyze_p10_mech', ROOT / 'scripts' / 'analyze_p10_mech.py')


# ------------------------------------------------------------------------------------------------------------- commands
def test_every_command_and_condition_passes_the_offline_checks():
    r = P.check_all()
    assert r['pass'] and r['n'] == 53
    for v in r['results'].values():
        assert v['checks']['start_window_passes_preflight_room']
        assert v['checks']['goal_pwm_not_above_265'] and v['checks']['offset_within_gate2_cap']


def test_a2_hi_window_30_would_fail_preflight_room():
    from maxe1lab.gate2_control import Gate2Config
    c = Gate2Config()
    need = P.plan_for('A2_hi_up', P.Condition(), 1650).max_abs_offset()
    assert not c.band_lo + need <= 1650 <= c.band_hi - need          # why the window is 25
    assert P.COMMANDS['A2_hi_up'].start_range == (1595, 1645)


def test_a1_starts_raised_and_lowers_first():
    c = P.COMMANDS['A1_steps']
    assert c.start_range == (1460, 1500) and not c.start_ok(1501) and c.start_ok(1460)
    t = P.T_PRE + np.array([0.5, 1.5, 3.0])
    r = P.sampled_target('A1_steps', 1480.0, t)
    assert list(r) == [1500.0, 1530.0, 1500.0]                          # HOME, lowered by 30, back (raising)


def test_a2_orders_are_balanced():
    assert sorted(P.A2_ORDER) == sorted(['A2_lo_up', 'A2_lo_dn', 'A2_hi_up', 'A2_hi_dn'] * 3)
    up = P.sampled_target('A2_lo_up', 1380.0, P.T_PRE + np.array([0.9, 19.9]))
    dn = P.sampled_target('A2_lo_dn', 1380.0, P.T_PRE + np.array([0.9, 19.9]))
    assert list(up) == [1280.0, 1480.0] and list(dn) == [1480.0, 1280.0]


def test_b_factorial_compensation_shapes():
    cmd = P.COMMANDS['B_stair']
    t, r, u0 = P.command_trace(cmd, P.Condition(comp='B0'), 1500.0)
    assert np.array_equal(r, u0)
    k = int(round(P.PREVIEW_S / P.DT_GRID))
    _, _, up = P.command_trace(cmd, P.Condition(comp='BP'), 1500.0)
    assert np.allclose(up[:-k], r[k:])                                   # temporal only: u(t) = r(t + 0.1 s)
    _, _, ud = P.command_trace(cmd, P.Condition(comp='BD'), 1500.0)
    i_up = np.searchsorted(t, P.T_PRE + 1.0)          # holding 1540 after a lowering (increasing ticks) move
    i_dn = np.searchsorted(t, P.T_PRE + 4.0)          # holding 1540 after a raising (decreasing ticks) move
    assert ud[i_up] == pytest.approx(r[i_up] - P.M2B_C_LOWER)
    assert ud[i_dn] == pytest.approx(r[i_dn] - P.M2B_C_RAISE)
    _, _, upd = P.command_trace(cmd, P.Condition(comp='BPD'), 1500.0)
    assert upd[i_up] == pytest.approx(up[i_up] - P.M2B_C_LOWER)         # combined = preview, then the same offsets
    assert upd[i_dn] == pytest.approx(up[i_dn] - P.M2B_C_RAISE)
    assert P.B_FACTORS == {'B0': (0, 0), 'BP': (1, 0), 'BD': (0, 1), 'BPD': (1, 1)}
    assert 'planned-trajectory preview' in P.B_CONDITIONS['BP']


def test_mech_studies_send_the_uncompensated_target():
    for exp in ('A1', 'A2', 'M', 'V'):
        for n in P.EXPERIMENTS[exp]:
            c = P.allowed_conditions(exp)[0]
            _, r, u = P.command_trace(P.COMMANDS[n], c, float(P.COMMANDS[n].home))
            assert np.array_equal(r, u)


# ----------------------------------------------------------------------------------------- frozen write path (gate2)
@pytest.mark.parametrize('name,cond', [('A1_steps', P.Condition(goal_pwm=25)), ('A1_steps', P.Condition(goal_pwm=265)),
                                       ('A2_hi_dn', P.Condition()), ('M_levels', P.Condition(mass_g=40)),
                                       ('V_steps', P.Condition(profile_velocity=45)),
                                       ('V_steps', P.Condition(profile_velocity=15)),
                                       ('B_msine', P.Condition(comp='BD')), ('B_steps', P.Condition(comp='BPD')),
                                       ('B_mixed', P.Condition(comp='BP'))])
def test_gate2_write_path_on_synthetic_plant(name, cond):
    cmd = P.COMMANDS[name]
    for start in cmd.start_range:
        bus = F.PlantBus(float(start), cond.mass_g, seed=1)
        writes = []
        raw = bus.raw_write
        bus.raw_write = lambda i, a, s, v: (writes.append((i, a, v)), raw(i, a, s, v))[1]
        rows = []
        s = gate2_run(bus.read, bus.read_block, bus.raw_write, rows.append, cond.config(),
                      P.plan_for(name, cond, start), clock=bus.now, sleep=bus.sleep, wall=lambda: 'T')
        assert s['stop_reason'] == 'plan_completed' and s['torque_off']['confirmed_off'] is True
        assert {(i, a) for i, a, _ in writes} <= {(1, 64), (1, 100), (1, 108), (1, 112), (1, 116)}
        assert [v for i, a, v in writes if a == 100] == [cond.goal_pwm]
        assert [v for i, a, v in writes if a == 112] == [cond.profile_velocity]
        goals = [v for i, a, v in writes if a == 116]
        assert 1150 <= min(goals) and max(goals) <= 1800 and max(abs(g - start) for g in goals) <= 160
        assert writes[-1] == (1, 64, 0) and bus.mem[(1, 64)] == 0


# -------------------------------------------------------------------------------------------------------------- runner
def _runner(*args):
    return subprocess.run([sys.executable, str(RUNNER), '--port', 'COM_DOES_NOT_EXIST', *args],
                          capture_output=True, text=True, timeout=120, encoding='utf-8', errors='replace')


def test_runner_refuses_without_phrase_or_with_unregistered_condition():
    base = ['--experiment', 'A1', '--command', 'A1_steps', '--pwm', '45', '--session', 'S1', '--repeat', '1']
    for extra in ([], ['--approve', 'yes'], ['--approve', 'P10-A1-A1_STEPS-PWM45-S1-R2-ID1']):
        r = _runner(*base, *extra)
        assert r.returncode == 3 and 'Refusing' in r.stdout
    for bad in (['--experiment', 'A1', '--command', 'A1_steps', '--pwm', '100'],       # PWM 100 not registered
                ['--experiment', 'A1', '--command', 'A1_steps', '--pwm', '300'],
                ['--experiment', 'V', '--command', 'V_steps', '--velocity', '60'],
                ['--experiment', 'B', '--command', 'A1_steps'],                         # command of another study
                ['--experiment', 'M', '--command', 'M_levels', '--mass-g', '30']):
        r = _runner(*bad, '--session', 'S1', '--repeat', '1', '--approve', 'x')
        assert r.returncode == 3 and 'Refusing' in r.stdout
    r = _runner('--dry-run', '--experiment', 'B', '--command', 'B_steps', '--comp', 'BD', '--start', '1500')
    assert r.returncode == 0 and json.loads(r.stdout)['pass'] is True


class _FakeSDK:
    """SYNTHETIC: stands in for dynamixel_sdk, backed by a PlantBus."""

    def __init__(self, bus):
        self.bus = bus
        mod = types.ModuleType('dynamixel_sdk')
        mod.COMM_SUCCESS = 0
        mod.PortHandler = lambda name: types.SimpleNamespace(openPort=lambda: True, setBaudRate=lambda b: True,
                                                             closePort=lambda: None)
        b = bus

        class PH:
            def __init__(self, v):
                pass

            def getTxRxResult(self, res):
                return 'fake'

            def _r(self, port, i, addr):
                v, err, dev = b.read(i, addr, 0)
                return v, 0, dev
            read1ByteTxRx = read2ByteTxRx = read4ByteTxRx = _r

            def readTxRx(self, port, i, start, length):
                assert (start, length) == (BLOCK_START, BLOCK_LENGTH)
                data, err, dev = b.read_block(i)
                return data, 0, dev

            def _w(self, port, i, addr, value):
                ok, err, dev = b.raw_write(i, addr, 0, value)
                return 0, dev
            write1ByteTxRx = write2ByteTxRx = write4ByteTxRx = _w
        mod.PacketHandler = PH
        self.module = mod


def test_runner_end_to_end_on_fake_sdk_writes_a_loadable_recording(tmp_path, monkeypatch):
    runner = _load('p10_runner', RUNNER)
    bus = F.PlantBus(1480.0, seed=4)
    monkeypatch.setitem(sys.modules, 'dynamixel_sdk', _FakeSDK(bus).module)
    monkeypatch.setattr(runner, 'run', functools.partial(gate2_run, clock=bus.now, sleep=bus.sleep))
    monkeypatch.setattr(runner.time, 'sleep', lambda s: None)
    phrase = 'P10-A1-A1_STEPS-PWM45-S1-R1-ID1'
    argv = ['x', '--experiment', 'A1', '--command', 'A1_steps', '--pwm', '45', '--session', 'S1', '--repeat', '1',
            '--approve', phrase, '--out-root', str(tmp_path)]
    monkeypatch.setattr(sys, 'argv', argv)
    assert runner.main() == 0
    used, log = A.load_folder(tmp_path)
    assert len(used) == 1 and used[0]['label'] == 'PWM45' and used[0]['condition']['goal_pwm'] == 45
    side = json.loads(next(tmp_path.rglob('*.summary.json')).read_text(encoding='utf-8'))
    assert side['approve_phrase'] == phrase and side['start_range'] == [1460, 1500]
    assert len(A.holds(used[0], 1.0)) == 2 * P.A1_CYCLES


def test_runner_refuses_start_outside_range_before_writing(tmp_path, monkeypatch):
    runner = _load('p10_runner2', RUNNER)
    bus = F.PlantBus(1510.0, seed=4)                       # below HOME: A1 must start at or above HOME
    sdk = _FakeSDK(bus)
    writes = []
    raw = bus.raw_write
    bus.raw_write = lambda *a: (writes.append(a), raw(*a))[1]
    monkeypatch.setitem(sys.modules, 'dynamixel_sdk', sdk.module)
    monkeypatch.setattr(sys, 'argv', ['x', '--experiment', 'A1', '--command', 'A1_steps', '--session', 'S1',
                                      '--repeat', '1', '--approve', 'P10-A1-A1_STEPS-PWM265-S1-R1-ID1',
                                      '--out-root', str(tmp_path)])
    assert runner.main() == 6 and writes == [] and not list(tmp_path.rglob('*.csv'))


# ------------------------------------------------------------------------------------------------------ session script
def test_session_phrases_match_the_runner_and_hand_studies_run_one_at_a_time():
    runner = _load('p10_runner3', RUNNER)
    for study in ('A1', 'A2', 'M', 'V', 'B'):
        for idx, name, cond, k in SES.schedule(study, 'S1'):
            argv = SES.args_for(study, name, cond, 'S1', k)
            assert argv[-1] == runner.phrase_for(study, name, cond.label(study), 'S1', k)
            assert 1 <= k <= runner.MAX_REPEAT and cond in P.allowed_conditions(study)
    assert len(SES.schedule('A2', 'S1')) == 12 and len(SES.schedule('M', 'S1')) == 12
    assert sorted(set(x[1] for x in SES.schedule('B', 'S1'))) == sorted(P.EXPERIMENTS['B'])
    assert len(SES.schedule('B', 'S1')) == len(SES.schedule('B', 'S2')) == 32
    assert len(SES.schedule('A1', 'S1')) == len(SES.schedule('A1', 'S2')) == 9
    assert {(n, c.comp) for _, n, c, _ in SES.schedule('B', 'S1')} == {(n, c.comp) for _, n, c, _ in
                                                                       SES.schedule('B', 'S2')}
    for study in ('A2', 'M'):          # refused before anything is started (never runs the runner in a test)
        r = subprocess.run([sys.executable, str(SESSION), '--study', study, '--session', 'S1', '--from', '1',
                            '--to', '2', '--rest-s', '0'], capture_output=True, text=True, timeout=60)
        assert r.returncode == 3 and 'Refusing' in r.stdout


def test_b_order_is_block_balanced_latin_square():
    for ses in ('S1', 'S2'):
        runs = [(n, c.comp) for _, n, c, _ in SES.schedule('B', ses)]
        assert sorted(runs) == sorted((n, c) for n in P.EXPERIMENTS['B'] for c in P.B_CONDITIONS)   # each once
        for b in range(4):
            block = runs[8 * b:8 * b + 8]
            assert sorted(n for n, _ in block) == sorted(P.EXPERIMENTS['B'])                       # each target once
            assert all(sum(c == k for _, c in block) == 2 for k in P.B_CONDITIONS)                 # each condition twice


def test_a1_session_2_runs_the_pwm_order_backwards():
    s1 = [c.goal_pwm for _, _, c, _ in SES.schedule('A1', 'S1')]
    s2 = [c.goal_pwm for _, _, c, _ in SES.schedule('A1', 'S2')]
    assert s1 == list(P.A1_PWM_ORDER) and s2 == s1[::-1]


# ------------------------------------------------------------------------------------------------- fixture and loader
def test_fixture_refuses_data_real():
    with pytest.raises(ValueError):
        F.record(ROOT / 'data' / 'real' / 'p10_incoming', 'A1', 'A1_steps', P.Condition(), 'S1', 1, 1480,
                 '20000101_000001')


def test_loader_exclusions(tmp_path):
    p = F.record(tmp_path, 'M', 'M_levels', P.Condition(mass_g=20), 'S1', 1, 1500, '20000101_000001', seed=1)
    F.record(tmp_path, 'M', 'M_levels', P.Condition(mass_g=20), 'S1', 1, 1500, '20000101_000002', seed=2)
    used, log = A.load_folder(tmp_path)
    assert len(used) == 1 and used[0]['stamp'] == '20000101000001'          # first valid per key
    side = p.with_suffix('.summary.json')
    s = json.loads(side.read_text(encoding='utf-8'))
    s['start_probe'] = s['start_position'] + 4
    side.write_text(json.dumps(s), encoding='utf-8')
    used, log = A.load_folder(tmp_path)
    assert any('moved between probe' in x.get('excluded', '') for x in log) and used[0]['stamp'] == '20000101000002'
    used, log = A.load_folder(tmp_path, after='20000101000001')
    assert any(x.get('skipped') == 'recorded before the freeze' for x in log)


def test_target_follows_the_start_minus_probe_shift(tmp_path):
    F.record(tmp_path, 'A1', 'A1_steps', P.Condition(), 'S1', 1, 1480, '20000101_000001', seed=1)
    z = A.load_folder(tmp_path)[0][0]
    z['probe'] = z['start'] - 2
    r = A.target_of(z)
    late = z['t'] > P.T_PRE
    assert np.allclose(r[late], P.sampled_target('A1_steps', float(z['probe']), z['t'][late]) + 2)


# ------------------------------------------------------------------------------- metric correctness (ground truth)
def _z(command, comp='B0', q_of=None, dt=0.05):
    """A hand-made trial: the target r and the sent command u on a 20 Hz clock, q = q_of(t, r, u)."""
    cmd = P.COMMANDS[command]
    tt, rr, uu = P.command_trace(cmd, P.Condition(comp=comp), 1500.0)
    t = np.arange(0.0, P.duration(cmd), dt)
    r = np.interp(t, tt, rr)
    u = np.round(np.interp(t, tt, uu))
    z = {'t': t, 'u': u, 'command': command, 'start': 1500, 'probe': 1500, 'pwm': np.zeros_like(t)}
    z['q'] = q_of(t, A.target_of(z), u)
    return z


def test_errors_are_measured_against_the_target_not_the_sent_command():
    z = _z('B_stair', 'BPD', lambda t, r, u: u.copy())         # perfect tracking of the COMPENSATED command
    r = A.target_of(z)
    w = A.window_mask(z)
    m = A.tracking(z)
    assert m['rmse_deg'] > 0.1
    assert m['rmse_deg'] == pytest.approx(np.sqrt(np.mean((z['u'][w] - r[w]) ** 2)) * DEG_PER_TICK)
    errs = sorted({round(h['err_q_minus_r'], 3) for h in A.holds(z)})
    assert errs == sorted({round(-P.M2B_C_RAISE), round(-P.M2B_C_LOWER)})     # the offsets themselves, not 0
    se = A.command_side_effects(z)
    assert se['max_abs_u_minus_r_ticks'] > 5


def test_known_offset_and_hysteresis_give_c_and_h():
    off = _z('A2_lo_up', q_of=lambda t, r, u: r + 3.0)               # constant offset towards increasing ticks
    hs = A.holds(off, 1.0)
    assert {h['move'] for h in hs} == {'raise', 'lower'}
    d = A.decompose(hs)
    assert d['c_ticks'] == pytest.approx(3.0) and d['h_ticks'] == pytest.approx(0.0)

    def hyst(t, r, u):                                               # stays 2 ticks short of every move (h = 2)
        q, last = r.copy(), 0.0
        for i in range(1, len(r)):
            if r[i] != r[i - 1]:
                last = np.sign(r[i] - r[i - 1])
            q[i] = r[i] - 2.0 * last
        return q
    d = A.decompose(A.holds(_z('A2_lo_up', q_of=hyst), 1.0))
    assert d['c_ticks'] == pytest.approx(0.0) and d['h_ticks'] == pytest.approx(2.0)
    m = A.tracking(off)
    assert m['rmse_deg'] == pytest.approx(3.0 * DEG_PER_TICK) and m['max_abs_deg'] == pytest.approx(3.0 * DEG_PER_TICK)


def test_known_delay_and_evaluation_windows():
    lag = 0.2
    z = _z('B_steps', q_of=lambda t, r, u: np.interp(t - lag, t, r))
    r = A.target_of(z)
    for w in ('primary', 'waveform', 'late'):
        k = A.window_mask(z, w)
        assert A.tracking(z, w)['rmse_deg'] == pytest.approx(np.sqrt(np.mean((z['q'][k] - r[k]) ** 2)) * DEG_PER_TICK)
    assert not A.window_mask(z, 'late')[np.searchsorted(z['t'], P.T_PRE + 0.4)]
    assert all(abs(h['err_q_minus_r']) < 1e-9 for h in A.holds(z))         # settled long before the evaluated sample
    assert all(h['settle_s'] is not None and h['settle_s'] <= lag + 0.06 for h in A.holds(z))


def test_hold_guard_keeps_the_preview_out_of_the_hold_error():
    z = _z('B_steps', 'BP', lambda t, r, u: u.copy())                # tracks the previewed command exactly
    assert all(abs(h['err_q_minus_r']) < 1e-9 for h in A.holds(z))         # guard 0.12 s > preview 0.10 s
    assert any(abs(h['err_q_minus_r']) > 5 for h in A.holds(z, 0.6, 0.0))  # without the guard the next move leaks in


# --------------------------------------------------------------------------------------- the two synthetic paths
@pytest.mark.parametrize('name,cond,start', [('A1_steps', P.Condition(goal_pwm=265), 1480),
                                             ('A1_steps', P.Condition(goal_pwm=25), 1480),
                                             ('B_stair', P.Condition(comp='BPD'), 1500)])
def test_fast_simulator_agrees_with_the_gate2_fixture(tmp_path, name, cond, start):
    m = FS.Mech(noise_ticks=0.0, F_move_sd=0.0, F_run_sd=0.0, jitter_sd=0.0, probe_shift_p=0.0)
    exp = P.COMMANDS[name].experiment
    F.record(tmp_path, exp, name, cond, 'S1', 1, start, '20000101_000001', m, seed=1)
    zf = A.load_folder(tmp_path)[0][0]
    zs = FS.simulate_batch(m, name, cond, np.random.default_rng(1), 1, starts=np.array([start]))[0]
    zs.update(command=name)
    hf, hs = A.holds(zf, 0.6), A.holds(zs, 0.6)
    assert len(hf) == len(hs) > 0
    assert max(abs(a['shortfall'] - b['shortfall']) for a, b in zip(hf, hs)) <= 1.0
    assert A.tracking(zf)['rmse_deg'] == pytest.approx(A.tracking(zs)['rmse_deg'], abs=0.05)


def test_fast_simulator_flags_irregular_sampling():
    m = FS.Mech(jitter_sd=0.03)
    runs = FS.simulate_batch(m, 'V_steps', P.Condition(), np.random.default_rng(0), 4)
    assert all(z['excluded'] == (z['dt_cv'] > 0.25) for z in runs) and any(z['excluded'] for z in runs)


# ------------------------------------------------------------------------------------------------------------ analyses
def _study(tmp_path, study, params=None, seed=5, sessions=('S1',)):
    F.build_study(tmp_path, study, params, seed=seed, sessions=sessions)
    used, _ = A.load_folder(tmp_path / study)
    return used


def test_a1_on_h_gf_plant_finds_the_raising_threshold(tmp_path):
    used = _study(tmp_path, 'A1', sessions=('S1', 'S2'))
    res = MECH.study_a1(used)
    assert res['complete_design'] and res[MECH.A1C]['supported'] and res[MECH.A1B]['supported']
    assert res['per_pwm'][25]['raise']['stalled_fraction'] == 1.0
    assert res['per_pwm'][265]['raise']['completed_fraction'] == 1.0


def test_a1_on_a_friction_only_plant_is_not_called_a_gravity_threshold(tmp_path):
    used = _study(tmp_path, 'A1', F.PlantParams(G0=0.0, G_per_gram=0.0, F=4.2), sessions=('S1', 'S2'))
    res = MECH.study_a1(used)                                   # raising works from 5*4.2 = 21 PWM
    assert res['complete_design'] and not res[MECH.A1C]['supported'] and not res[MECH.A1B]['supported']


def _stop(path, keep_fraction, reason='operator_interrupt'):
    """Turn a completed synthetic recording into a stopped one (rows after the stop removed, stop_reason set)."""
    lines = path.read_text(encoding='utf-8-sig').splitlines(keepends=True)
    keep = 1 + int((len(lines) - 1) * keep_fraction)
    path.write_text(''.join(lines[:keep]), encoding='utf-8-sig')
    side = path.with_suffix('.summary.json')
    s = json.loads(side.read_text(encoding='utf-8'))
    s['stop_reason'] = reason
    side.write_text(json.dumps(s), encoding='utf-8')


def test_a1_stopped_runs_are_reported_and_their_finished_moves_kept(tmp_path):
    F.build_study(tmp_path, 'A1', seed=5, sessions=('S1', 'S2'))
    p = next(x for x in sorted((tmp_path / 'A1' / 'S1').glob('*PWM25*.csv')))
    _stop(p, 0.6)
    used, log = A.load_folder(tmp_path / 'A1')
    stopped = A.load_stopped(tmp_path / 'A1')
    assert len(used) == 17 and any('did not complete' in x.get('excluded', '') for x in log)
    assert len(stopped) == 1 and stopped[0]['stop_reason'] == 'operator_interrupt' and stopped[0]['repeat'] == 1
    assert MECH.study_a1(used)['complete_design'] is False              # without the rule the design would be lost
    res = MECH.study_a1(used, stopped)
    assert res['complete_design'] and res['n_moves_from_stopped_runs'] > 0
    assert len(res['in_progress_at_stop']) <= 1                         # the move at the stop: listed, not counted
    assert res[MECH.A1B]['supported'] and res[MECH.A1C]['supported']
    assert res['sensitivity_all_attempts'] == {MECH.A1B: True, MECH.A1C: True, MECH.A1A: True}


def test_a2_detects_position_dependent_c_and_not_a_constant_offset(tmp_path):
    res = MECH.study_a2(_study(tmp_path / 'eff', 'A2', F.PlantParams(theta1500_deg=30.0)))
    assert res['complete_design'] and res[MECH.A2B]['supported']
    null = MECH.study_a2(_study(tmp_path / 'null', 'A2', F.PlantParams(G0=0.0, G_per_gram=0.0, offset_c=4.5)))
    assert null['complete_design'] and not null[MECH.A2B]['supported']


def test_m_detects_a_mass_effect_and_not_a_null(tmp_path):
    res = MECH.study_m(_study(tmp_path / 'eff', 'M', F.PlantParams(G_per_gram=0.06)))
    assert res['complete_design'] and res[MECH.M1]['supported']
    null = MECH.study_m(_study(tmp_path / 'null', 'M', F.PlantParams(G_per_gram=0.0)))
    assert not null[MECH.M1]['supported']


def test_v_rate_follows_profile_velocity(tmp_path):
    res = MECH.study_v(_study(tmp_path, 'V'))
    assert res['complete_design'] and res[MECH.V1]['supported']


def test_incomplete_design_is_not_tested(tmp_path):
    used = _study(tmp_path, 'M')[:5]
    assert MECH.study_m(used) == {'complete_design': False}


def _b(tmp_path, params):
    F.build_study(tmp_path, 'B', params, seed=6, sessions=('S1', 'S2'))
    out = tmp_path / 'out'
    r = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'analyze_p10_b.py'), '--fixture-dir', str(tmp_path),
                        '--out', str(out)], capture_output=True, text=True, timeout=1800)
    assert r.returncode == 0, r.stderr
    return json.loads((out / 'p10_b_report.json').read_text(encoding='utf-8'))


def test_b_analysis_end_to_end_on_h_gf_plant(tmp_path):
    rep = _b(tmp_path, F.PlantParams())
    assert rep['label'] == 'SYNTHETIC_FIXTURE' and rep['complete_design'] and rep['n_used'] == 64
    assert set(rep['primary']) == {'P1', 'P2'} and set(rep['secondary']) == {'S1', 'S2', 'S3', 'S4'}
    assert rep['primary']['P2']['supported'] and rep['secondary']['S2']['supported']
    assert rep['primary']['P1']['contrast'] == 'BPD - BP' and rep['primary']['P2']['unit'] == 'step target x session'
    assert len(rep['primary']['P1']['diffs']) == 8 and len(rep['primary']['P2']['diffs']) == 8
    assert 'NOT control performance' in rep['exploratory_model_prediction']['note']
    assert rep['stopped_runs'] == []


def test_b_direction_offsets_do_not_help_a_plant_without_offsets(tmp_path):
    rep = _b(tmp_path, F.PlantParams(G0=0.0, G_per_gram=0.0, F=0.5, F_move_sd=0.0, F_run_sd=0.0))
    assert rep['complete_design'] and not rep['primary']['P2']['supported'] and not rep['secondary']['S2']['supported']


def test_real_analyses_refuse_before_freeze():
    for script, extra in (('analyze_p10_b.py', []), ('analyze_p10_mech.py', ['--study', 'A1'])):
        hashfile = ROOT / 'results' / 'run_2026-12-12_p10_prereg' / (
            'prereg_hash_p10_b.json' if 'b.py' in script else 'prereg_hash_p10_mech.json')
        if hashfile.exists():
            pytest.skip('frozen: the REAL analysis must not be started from a test')
        r = subprocess.run([sys.executable, str(ROOT / 'scripts' / script), *extra], capture_output=True, text=True,
                           timeout=120)
        assert r.returncode != 0 and 'not frozen' in (r.stdout + r.stderr)


def test_session_rerecords_a_measurement_exclusion_up_to_three_times_and_stops_on_a_safety_stop(monkeypatch):
    calls = []

    def fake(status):
        def run_once(a, idx, name, cond, k, attempt):
            calls.append((idx, attempt))
            return status
        return run_once
    monkeypatch.setattr(sys, 'argv', ['x', '--study', 'B', '--session', 'S1', '--from', '1', '--to', '2', '--rest-s', '0'])
    monkeypatch.setattr(SES, 'run_once', fake('excluded'))
    assert SES.main() == 0 and calls == [(1, 1), (1, 2), (1, 3), (1, 4), (2, 1), (2, 2), (2, 3), (2, 4)]
    calls.clear()
    monkeypatch.setattr(SES, 'run_once', fake('abort'))
    assert SES.main() == 2 and calls == [(1, 1)]                 # a stop is never re-run automatically


def test_move_rate_recovers_a_known_constant_speed():
    def ramp(t, r, u):                     # every move at exactly 200 tick/s, starting at the target jump
        q, cur = r.copy(), r[0]
        for i in range(1, len(r)):
            dt = t[i] - t[i - 1]
            cur = cur + np.clip(r[i] - cur, -200 * dt, 200 * dt)
            q[i] = cur
        return q
    z = _z('V_steps', q_of=ramp)
    rates = A.move_rate(z, 100.0)
    assert len(rates) == 4 and all(abs(x - 200.0) < 2.0 for x in rates)
