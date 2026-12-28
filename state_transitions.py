#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
This work is licensed under the CC BY 4.0 License.
You are free to share and adapt this work, even for commercial purposes,
as long as you provide appropriate credit to the original creator.

Original Creator: Johannes Hohlbein (Wageningen University & Research)

Full license details can be found at https://creativecommons.org/licenses/by/4.0/
"""

import numpy as np

# Order of the entries in species['rates'], as (from, to) with A=0, B=1, C=2, D=3
_TRANSITIONS = {
    1: [],
    2: [(0, 1), (1, 0)],                                  # kAB, kBA
    3: [(0, 1), (1, 0), (1, 2), (2, 1), (0, 2), (2, 0)],  # kAB, kBA, kBC, kCB, kAC, kCA
    4: [(0, 1), (1, 0), (1, 2), (2, 1), (2, 3), (3, 2)],  # linear: kAB, kBA, kBC, kCB, kCD, kDC
}


def rate_matrix(number_states, rates):
    """Matrix K with K[i, j] = rate (1/s) from state i to state j; diagonal zero."""
    if number_states not in _TRANSITIONS:
        raise ValueError("Only 1 to 4 states are supported!")
    transitions = _TRANSITIONS[number_states]
    # A single state has no rates; what is entered there (e.g. a 0) is not used
    if number_states > 1 and len(rates) != len(transitions):
        names = ', '.join('k' + 'ABCD'[i] + 'ABCD'[j] for i, j in transitions)
        raise ValueError(f"{number_states} states need {len(transitions)} rates ({names}), "
                         f"but {len(rates)} were given. Use 0 for a transition that does not occur.")
    K = np.zeros((number_states, number_states))
    for (i, j), k in zip(transitions, rates):
        K[i, j] = k
    return K


def equilibrium_occupancy(K):
    """Fraction of particles in each state at equilibrium (solves p*Q = 0, sum(p) = 1)."""
    n = len(K)
    Q = K - np.diag(K.sum(axis=1))
    A = np.vstack([Q.T, np.ones(n)])
    p = np.linalg.lstsq(A, np.append(np.zeros(n), 1.0), rcond=None)[0]
    p = np.clip(p, 0, None)
    return p / p.sum()


def draw_transitions(states, K, rng):
    """
    Next state and time (s) until the switch, for particles that just entered `states`.

    All exits of a state compete: the time spent in state i is exponential with
    the SUM of its exit rates, whichever exit is taken, and exit j is taken with
    probability K[i, j] / sum(K[i, :]). Drawing the time from the rate of the
    chosen exit alone would make a state with two exits last too long (twice, on
    average).
    """
    exit_rates = K.sum(axis=1)
    cum_prob = np.cumsum(K, axis=1) / exit_rates[:, None]
    u = rng.random(len(states))
    next_state = (u[:, None] >= cum_prob[states]).sum(axis=1)
    # u can only reach the last edge by rounding
    next_state = np.minimum(next_state, len(K) - 1)
    dwell_time = rng.exponential(1.0, len(states)) / exit_rates[states]
    return next_state, dwell_time


def get_random_generators(sim_input):
    """
    Independent random streams for the parts of the simulation.

    With sim_input['random_seed'] set, a simulation is reproducible, and because
    the streams are separate, a small change of a rate does not reshuffle the
    diffusion steps. The fit needs that: it compares simulations with slightly
    different parameters. None gives a different result every time.
    """
    seeds = np.random.SeedSequence(sim_input.get('random_seed')).spawn(5)
    names = ['positions', 'states', 'track_lengths', 'steps', 'loc_error']
    return {name: np.random.default_rng(s) for name, s in zip(names, seeds)}
