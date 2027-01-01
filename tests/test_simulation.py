#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tests of the diffusion simulation and of the D histograms against known answers.
Run with:  python -m pytest tests     (or: python tests/test_simulation.py)
"""
import contextlib
import io
import os
import sys

import matplotlib
matplotlib.use('Agg')
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from diff_coeffs_from_tracks_fast import diff_coeffs_from_tracks_fast, diff_coeffs_per_track
from diffusion_simulation import diffusion_simulation
from fit_data_with_MCDDA_sptPALM import fitFunc
from initiate_simulation import initiate_simulation
from set_parameters_simulation import set_parameters_simulation
from state_transitions import draw_transitions, equilibrium_occupancy, rate_matrix

RATES = {2: [40, 60], 3: [120, 397, 260, 95, 0, 0], 4: [100, 400, 125, 40, 60, 30]}


def quiet(function, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args)


def make_input(number_states, diff_quot, rates, particles, **settings):
    sim_input = quiet(set_parameters_simulation)
    sim_input['random_seed'] = 1
    sim_input.update(settings)
    sim_input['species'] = [{'#_states': number_states, '#_particles': particles,
                             'diff_quot': np.array(diff_quot, float),
                             'rates': np.array(rates, float)}]
    sim_input['#_species'] = 1
    return sim_input


def simulate(sim_input):
    particles, sim_input = quiet(initiate_simulation, sim_input)
    start = particles['active_state'].to_numpy().astype(int)
    particles, tracks = quiet(diffusion_simulation, sim_input, particles)
    return start, particles['active_state'].to_numpy().astype(int), tracks


def test_dwell_time_is_set_by_all_exits():
    K = rate_matrix(3, RATES[3])
    states = np.ones(400000, int)
    next_state, dwell_time = draw_transitions(states, K, np.random.default_rng(1))
    assert abs(dwell_time.mean() * (397 + 260) - 1) < 0.01
    assert abs((next_state == 0).mean() - 397 / (397 + 260)) < 0.005


def test_equilibrium_occupancy():
    # linear schemes: detailed balance, step by step
    kAB, kBA, kBC, kCB, kCD, kDC = RATES[4]
    p = np.cumprod([1, kAB / kBA, kBC / kCB, kCD / kDC])
    assert np.allclose(equilibrium_occupancy(rate_matrix(4, RATES[4])), p / p.sum())
    # a cycle has a net flux, so only the balance of every state holds
    K = rate_matrix(3, [10, 20, 30, 40, 50, 60])
    p = equilibrium_occupancy(K)
    assert np.allclose(p @ K, p * K.sum(axis=1))


def test_occupancies_stay_at_equilibrium():
    # Particles start at equilibrium, so nothing may change while they move
    for n in (2, 3, 4):
        sim_input = make_input(n, [0] * n, RATES[n], 40000, mean_track_length=1e7,
                               confined_diffusion=False, tracklengths_steps=np.arange(1, 21))
        expected = equilibrium_occupancy(rate_matrix(n, RATES[n]))
        for states in simulate(sim_input)[:2]:
            occupancy = np.bincount(states, minlength=n) / len(states)
            assert np.all(np.abs(occupancy - expected) < 0.012), (n, occupancy, expected)


def test_free_diffusion_and_localisation_error():
    sim_input = make_input(1, [2.0], [0], 30000, confined_diffusion=False)
    _, _, tracks = simulate(sim_input)
    D, _ = quiet(diff_coeffs_from_tracks_fast, tracks, sim_input)
    D_mean = D.drop_duplicates('track_id')['D_coeff'].mean()
    assert abs(D_mean - 2.0) < 0.04
    # the switch for the correction works: + loc_error^2/frametime without it
    sim_input['correct_diff_calc_loc_error'] = False
    D, _ = quiet(diff_coeffs_from_tracks_fast, tracks, sim_input)
    shift = D.drop_duplicates('track_id')['D_coeff'].mean() - D_mean
    assert np.isclose(shift, 0.035 ** 2 / 0.01)
    # and the per-track function gives the same values, with and without it
    for switch in (True, False):
        sim_input['correct_diff_calc_loc_error'] = switch
        D, _ = quiet(diff_coeffs_from_tracks_fast, tracks, sim_input)
        per_track = diff_coeffs_per_track(tracks, sim_input).set_index('track_id')['diff_coeffs_filtered']
        same = D.drop_duplicates('track_id').set_index('track_id')['D_coeff'].reindex(per_track.index)
        in_range = same.notna()
        assert in_range.sum() > 10000
        assert np.allclose(per_track[in_range].astype(float), same[in_range].astype(float))


def test_missing_localisations():
    # A third of the localisations is missing. The error of a position (30 nm) is in a step once,
    # however many frames the step spans: D is right also for molecules that hardly move.
    rng = np.random.default_rng(1)
    para = make_input(1, [1.0], [0], 1, loc_error=0.03, track_memory=3)
    for D_true in (0.0, 0.2):
        steps = rng.normal(0, np.sqrt(2 * D_true * para['frametime']), (20000, 12, 2))
        positions = np.cumsum(steps, axis=1) + rng.normal(0, 0.03, steps.shape)
        track_id, frame = np.nonzero(rng.random((20000, 12)) > 1 / 3)
        tracks = pd.DataFrame({'x [µm]': positions[track_id, frame, 0], 'y [µm]': positions[track_id, frame, 1],
                               'frame': frame, 'track_id': track_id})
        # gaps of up to 3 frames only, as tracking with this memory makes them
        gap = tracks.groupby('track_id')['frame'].diff().groupby(tracks['track_id']).max()
        tracks = tracks[tracks['track_id'].map(gap <= 4)]
        D, _ = quiet(diff_coeffs_from_tracks_fast, tracks, para)
        D = D.drop_duplicates('track_id').set_index('track_id')
        per_track = diff_coeffs_per_track(tracks, para, 2, 8).set_index('track_id')['diff_coeffs_filtered']
        assert abs(D['D_coeff'].mean() - D_true) < 0.004, D['D_coeff'].mean()
        assert abs(per_track.mean() - D_true) < 0.004, per_track.mean()
        same = D['D_coeff'].reindex(per_track.index)
        in_range = same.notna()
        assert in_range.sum() > 5000
        assert np.allclose(per_track[in_range].astype(float), same[in_range].astype(float))


def test_wrong_number_of_rates_is_refused():
    for number_states, rates in ((2, [10]), (3, [10, 20]), (3, [10, 20, 30, 40]), (4, [10] * 5), (4, [10] * 7)):
        try:
            rate_matrix(number_states, rates)
        except ValueError:
            continue
        raise AssertionError(f'{number_states} states with {len(rates)} rates were accepted')
    # one state: rates are not used, files may contain some
    assert np.array_equal(rate_matrix(1, [0, 0]), [[0]])


def test_frames_are_consecutive():
    # 0.03/10 is not exact in floating point
    for frametime in (0.01, 0.03):
        sim_input = make_input(1, [1.0], [0], 2000, frametime=frametime)
        frames = np.unique(simulate(sim_input)[2]['frame'].to_numpy(float))
        assert np.array_equal(frames, np.arange(7))


def test_histograms_are_sorted_by_track_length():
    # Two-step tracks with small steps, four-step tracks with large ones
    rows, sizes = [], {2: 0.02, 4: 0.4}
    for track_id in range(200):
        steps = 4 if track_id % 3 == 0 else 2
        rows += [[i * sizes[steps], 0.0, i, track_id] for i in range(steps + 1)]
    tracks = pd.DataFrame(rows, columns=['x [µm]', 'y [µm]', 'frame', 'track_id'])
    para = make_input(1, [1.0], [0], 1, loc_error=0.0)
    _, matrix = quiet(diff_coeffs_from_tracks_fast, tracks, para)
    for steps, count in ((2, 133), (4, 67)):
        D = sizes[steps] ** 2 / (4 * para['frametime'])
        hist = matrix[steps].to_numpy()
        assert hist.sum() == count
        first = np.flatnonzero(hist)
        assert len(first) == 1
        assert matrix['Bins'][first[0]] <= D * (1 + 1e-9) and D < matrix['Bins'][first[0] + 1]
    assert matrix[3].sum() == 0
    # same D as the per-track function
    assert np.isclose(diff_coeffs_per_track(tracks, para)['diff_coeffs_filtered'].max(), 4.0)


def test_random_seed():
    first, second = (simulate(make_input(2, [0, 2], RATES[2], 2000))[2] for _ in range(2))
    assert first.equals(second)
    other = simulate(make_input(2, [0, 2], RATES[2], 2000, random_seed=2))[2]
    assert not first.equals(other)


def test_fit_function_sets_all_states():
    for n in (1, 2, 3, 4):
        rates = RATES.get(n, [])
        sim_input = make_input(n, [1.0] * n, rates or [0], 2000)
        values = [0.5 * i for i in range(n)] + list(rates)
        quiet(fitFunc, values, sim_input)
        assert np.allclose(sim_input['species'][0]['diff_quot'], values[:n])
        if n > 1:
            assert np.allclose(sim_input['species'][0]['rates'], rates)


if __name__ == '__main__':
    for name, function in list(globals().items()):
        if name.startswith('test_'):
            function()
            print('passed:', name)
