#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
This work is licensed under the CC BY 4.0 License.
You are free to share and adapt this work, even for commercial purposes,
as long as you provide appropriate credit to the original creator.

Original Creator: Johannes Hohlbein (Wageningen University & Research)
Date of Creation: September, 2024

Full license details can be found at https://creativecommons.org/licenses/by/4.0/
"""
    
import numpy as np
import pandas as pd
from state_transitions import (rate_matrix, equilibrium_occupancy,
                               draw_transitions, get_random_generators)

def initiate_simulation(sim_input):
    print('\nRun initiate_simulation.py')
    # Random streams, restarted here so that each simulation is reproducible (see 'random_seed')
    sim_input['rng'] = get_random_generators(sim_input)
    rng_positions = sim_input['rng']['positions']

    # Calculate some parameters from the input
    sim_input['total_number_particles'] = 0
    for ii in range(sim_input['#_species']):
        sim_input['total_number_particles'] +=  sim_input['species'][ii]['#_particles']
    
    print(f"  We simulate a total of {sim_input['total_number_particles']} particles")
    sim_input['#_species'] = len(sim_input['species'])
    
    sim_input['total_length_cell'] = float(2 * sim_input['radius_cell'] + sim_input['length_cell'])
    sim_input['total_duration_simulation'] = float(max(sim_input['tracklengths_steps']) * sim_input['frametime'] )
    sim_input['steptime'] = sim_input['frametime']/sim_input['oversampling']
    sim_input['steps_simulation'] = int(max(sim_input['tracklengths_steps']) * sim_input['oversampling'])
    
    print(f"  We simulate a total of {int(sim_input['steps_simulation'])} steps")

    # Simulate starting positions and prepare particle_data DataFrame
    particle_data = pd.DataFrame(np.zeros((sim_input['total_number_particles'], 12)), 
                                columns=['particle', 'species', 'xPos', 'yPos', 'zPos', 'pos_reject', 'active_state',
                                         'active_diff_quot', 'next_state', 'state_time_remaining', 'track_length', 'track_length_remaining'])
    float_strings = ['xPos', 'yPos', 'zPos','active_diff_quot','state_time_remaining']
    particle_data[float_strings] = particle_data[float_strings].astype(float)

    particle_data['particle'] = np.arange(0, sim_input['total_number_particles'])
    particle_data['pos_reject'] = True  # Initially, all positions are invalid

    temp_counter = 0

    for ii in range(sim_input['#_species']):
        start_idx = temp_counter
        end_idx = temp_counter + sim_input['species'][ii]['#_particles']
        particle_data.loc[start_idx:end_idx, 'species'] = ii
        temp_counter = end_idx

        # Avoid any rates being zero to avoid issues with probabilities
        sim_input['species'][ii]['rates'] = np.maximum(sim_input['species'][ii]['rates'], sim_input['avoidFloat0'])

    sum_pos_reject = particle_data['pos_reject'].sum()

    # Assign random positions and reject those outside cell boundaries
    while sum_pos_reject > 0:
        # Random X, Y, Z positions
        particle_data.loc[particle_data['pos_reject'], 'xPos'] = sim_input['total_length_cell'] * rng_positions.random(sum_pos_reject)
        particle_data.loc[particle_data['pos_reject'], 'yPos'] = 2 * sim_input['radius_cell'] * (rng_positions.random(sum_pos_reject) - 0.5)
        particle_data.loc[particle_data['pos_reject'], 'zPos'] = 2 * sim_input['radius_cell'] * (rng_positions.random(sum_pos_reject) - 0.5)
        
        radius_y_z_squared_temp = particle_data['yPos'] ** 2 + particle_data['zPos'] ** 2
        
        # Check boundaries
        reject_pos_left_part = (particle_data['xPos'] < sim_input['radius_cell']) & \
                            ((particle_data['xPos'] - sim_input['radius_cell']) ** 2 + radius_y_z_squared_temp > sim_input['radius_cell'] ** 2)
        reject_pos_cylinder_part = radius_y_z_squared_temp > sim_input['radius_cell'] ** 2
        reject_pos_right_part = (particle_data['xPos'] > (sim_input['length_cell'] + sim_input['radius_cell'])) & \
                             ((particle_data['xPos'] - (sim_input['length_cell'] + sim_input['radius_cell'])) ** 2 + radius_y_z_squared_temp > sim_input['radius_cell'] ** 2)
        
        particle_data['pos_reject'] = reject_pos_left_part | reject_pos_cylinder_part | reject_pos_right_part
        sum_pos_reject = particle_data['pos_reject'].sum()

    if sim_input['display_figures']:
        import matplotlib.pyplot as plt

        fig = plt.figure()
        ax = fig.add_subplot(111, projection='3d')
        ax.scatter(particle_data['xPos'], particle_data['yPos'], particle_data['zPos'])
        plt.show(block=False)  # non-blocking so the pipeline continues (esp. from a terminal)
        plt.pause(0.1)

    # Define states for each species
    for ii in range(sim_input['#_species']):
        print(f"  Species: {ii + 1}")
        loc_species = particle_data.index[particle_data['species'] == ii].tolist()
        diff_quot = sim_input['species'][ii]['diff_quot']

        for idx, dq in enumerate(diff_quot):
            print(f"    State {idx}:")
            print(f"      stepsize per frame (µm): {round(np.sqrt(2 * dq * sim_input['frametime']),2)}")
            print(f"      stepsize per step (µm): {round(np.sqrt(2 * dq * sim_input['frametime']/sim_input['oversampling']),2)}")
        
        # Starting states follow the equilibrium occupancies; next state and
        # time until the switch as for every later transition
        initiate_states(sim_input, particle_data, loc_species, sim_input['species'][ii])

        # Assign active diffusion quotient for each particle
        # Convert 'active_state' to a numpy array
        active_states = particle_data.loc[loc_species, 'active_state'].astype(int).to_numpy() 
        
        # Use the active_states array to index into the diff_quot list
        particle_data.loc[loc_species, 'active_diff_quot'] = np.array(sim_input['species'][ii]['diff_quot'])[active_states]

    # Set track lengths using an exponential distribution and round
    particle_data['track_length'] = np.ceil(sim_input['rng']['track_lengths'].exponential(sim_input['mean_track_length'], sim_input['total_number_particles']))
    particle_data['track_length_remaining'] = particle_data['track_length']

    return particle_data, sim_input


def initiate_states(sim_input, particle_data, loc_species, species):
    number_states = species['#_states']
    if number_states == 1:
        particle_data.loc[loc_species, 'active_state'] = 0
        particle_data.loc[loc_species, ['state_time_remaining', 'next_state']] = np.nan
        return

    K = rate_matrix(number_states, species['rates'])
    occupancy = equilibrium_occupancy(K)
    names = 'ABCD'
    for i in range(number_states):
        rates_out = ', '.join(f"k{names[i]}{names[j]} (1/s): {round(K[i, j], 2)}"
                              for j in range(number_states) if K[i, j] > 0)
        print(f"    {rates_out}, prob{names[i]}: {round(occupancy[i], 2)}")

    rng = sim_input['rng']['states']
    states = rng.choice(number_states, size=len(loc_species), p=occupancy)
    next_state, dwell_time = draw_transitions(states, K, rng)
    particle_data.loc[loc_species, 'active_state'] = states
    particle_data.loc[loc_species, 'next_state'] = next_state
    particle_data.loc[loc_species, 'state_time_remaining'] = dwell_time
