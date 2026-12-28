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
import matplotlib.pyplot as plt
from matplotlib.animation import PillowWriter
import time
from state_transitions import rate_matrix, draw_transitions

def diffusion_simulation(sim_input, particle_data):
    print('\nRun diffusion_simulation.py')
    rng = sim_input['rng']  # random streams, see initiate_simulation.py
    # Initialize particle localizations and add localization noise
    loc_error_matrix = rng['loc_error'].normal(0, sim_input['loc_error'], (sim_input['total_number_particles'], 3))

    columns_pd = ['x [µm]', 'y [µm]', 'frame', 'track_id', 'frametime']
    tracks = pd.DataFrame(columns = columns_pd)
    valid_x = ~np.isnan(particle_data['xPos'])

    tracks[columns_pd] = pd.DataFrame({
        columns_pd[0]: particle_data.loc[valid_x, 'xPos'].values + loc_error_matrix[valid_x, 0],  # x-values with error
        columns_pd[1]: particle_data.loc[valid_x, 'yPos'].values + loc_error_matrix[valid_x, 1],  # y-values with error
        columns_pd[2]: 0,  # Frame number of the starting positions
        columns_pd[3]: particle_data.loc[valid_x, 'particle'].values,  # Track ID
        columns_pd[4]: sim_input['frametime']  # frame time (constant)
    })
    
    # Initialize video recording if needed
    if sim_input['display_figures']:
        fig = plt.figure()
        ax = fig.add_subplot(111, projection='3d')
        # Manually open the video writer
        writer = PillowWriter(fps=5)  # Set the frame rate for GIF
        writer.setup(fig, "Diffusion.gif", dpi=200)

    # Start timing of the following loop
    start = time.time()
    
    # Main simulation loop
    for step_counter in range(1, int(sim_input['steps_simulation'] + 1)):

        temp_xyz_steps = np.zeros((sim_input['total_number_particles'], 3))
        
        for ii in range(sim_input['#_species']):
            # Get species-specific particles
            loc_species = np.where((particle_data['species'] == ii) & (particle_data['track_length_remaining'] > 0))[0]

            loc_state_changes = loc_species[particle_data.loc[loc_species, 'state_time_remaining'] < sim_input['steptime']]
            
            if len(loc_state_changes) > 0:
                change_states(particle_data, loc_state_changes, sim_input['species'][ii],
                              sim_input['steptime'], rng['states'])

            # Calculate random steps in X, Y, Z direction
            temp_xyz_steps[loc_species, :] = np.sqrt(
                2 * particle_data.loc[loc_species, 'active_diff_quot'].values[:, np.newaxis] * sim_input['frametime']/sim_input['oversampling']
            ) * rng['steps'].standard_normal((len(loc_species), 3))

            # Apply boundary conditions if needed
            if sim_input['confined_diffusion']:
                apply_boundary_conditions(particle_data, temp_xyz_steps, loc_species, sim_input)

            # Update particle positions
            particle_data.loc[loc_species, 'xPos'] += temp_xyz_steps[loc_species, 0] * (~particle_data.loc[loc_species, 'pos_reject'])
            particle_data.loc[loc_species, 'yPos'] += temp_xyz_steps[loc_species, 1] * (~particle_data.loc[loc_species, 'pos_reject'])
            particle_data.loc[loc_species, 'zPos'] += temp_xyz_steps[loc_species, 2] * (~particle_data.loc[loc_species, 'pos_reject'])

        # Decrease remaining track and state times
        check_length_remaining = particle_data['track_length_remaining'] > sim_input['avoidFloat0']
        particle_data.loc[check_length_remaining, 'track_length_remaining'] -= sim_input['steptime'] / sim_input['frametime']
        
        particle_data['state_time_remaining'] -= sim_input['steptime']
        
        # Mark particles that 'bleached' as NaN
        delete_entries = np.where(particle_data['track_length_remaining'] < sim_input['avoidFloat0'])[0]
        particle_data.loc[delete_entries, ['xPos', 'yPos','zPos']] = np.nan
        particle_data.loc[delete_entries, 'track_length_remaining'] = 0

        # Record the positions every frame
        if step_counter % sim_input['oversampling'] == 0:
            print(f'  Frame {step_counter // sim_input["oversampling"]}: {step_counter} steps simulated')
            
            if sim_input['display_figures']:
                plt.cla()  # Clear the plot for the new frame
                # ax = fig.add_subplot(111, projection='3d')
                ax.scatter(particle_data['xPos'], particle_data['yPos'], particle_data['zPos'])
                ax.set_xlim([0, sim_input['total_length_cell']])
                ax.set_ylim([-sim_input['radius_cell'], sim_input['radius_cell']])
                ax.set_zlim([-sim_input['radius_cell'], sim_input['radius_cell']])
                ax.set_xlabel('x (µm)')
                ax.set_ylabel('y (µm)')
                ax.set_zlabel('z (µm)')
                ax.set_title(f'frame: {step_counter // sim_input["oversampling"]}')
                # Save the current frame to the GIF
                writer.grab_frame()
            
            valid_x = ~np.isnan(particle_data['xPos'])
            loc_error_matrix[valid_x, :] = rng['loc_error'].normal(0, sim_input['loc_error'], (np.sum(valid_x), 3))
            tracks_temp = pd.DataFrame(columns = columns_pd)            
            tracks_temp[columns_pd] = pd.DataFrame({
                columns_pd[0]: particle_data.loc[valid_x, 'xPos'].values + loc_error_matrix[valid_x, 0],  # x-values with error
                columns_pd[1]: particle_data.loc[valid_x, 'yPos'].values + loc_error_matrix[valid_x, 1],  # y-values with error
                columns_pd[2]: step_counter // sim_input['oversampling'],  # 1, 2, ... (starting position: 0)
                columns_pd[3]: particle_data.loc[valid_x, 'particle'].values,  # Track ID
                columns_pd[4]: sim_input['frametime']  # Frame time (constant)
            })
            
            tracks = pd.concat([df for df in [tracks, tracks_temp] if not df.empty], ignore_index=True)
    print(f'  Number of remaining particles (not bleached): {np.sum(particle_data["track_length_remaining"] > sim_input["avoidFloat0"])}')

    if sim_input['display_figures']:
        # Manually close the video writer
        writer.finish()
        plt.close(fig)
        plt.show(block=False)
        plt.pause(0.1)

    # How long did the tracking take?
    end = time.time()
    rounded_time = round(end-start, 2)
    print(f"  Time for tracking: {rounded_time} seconds")

    return particle_data, tracks

def apply_boundary_conditions(particle_data, temp_xyz_steps, loc_species, sim_input):
    # Left part of the cell boundary condition
    reject_pos_left_part = (particle_data.loc[loc_species, 'xPos'][loc_species] + temp_xyz_steps[loc_species, 0] < sim_input['radius_cell']) & (
        (particle_data.loc[loc_species, 'xPos'] + temp_xyz_steps[loc_species, 0] - sim_input['radius_cell'])**2 +
        (particle_data.loc[loc_species, 'yPos'] + temp_xyz_steps[loc_species, 1])**2 +
        (particle_data.loc[loc_species, 'zPos'] + temp_xyz_steps[loc_species, 2])**2 > sim_input['radius_cell']**2
    )

    # Cylindrical part of the boundary condition
    reject_pos_cylinder_part = (
        (particle_data.loc[loc_species, 'yPos'] + temp_xyz_steps[loc_species, 1])**2 +
        (particle_data.loc[loc_species, 'zPos'] + temp_xyz_steps[loc_species, 2])**2 > sim_input['radius_cell']**2
    )

    # Right part of the cell boundary condition
    reject_pos_right_part = (particle_data.loc[loc_species, 'xPos'] + temp_xyz_steps[loc_species, 0] > (sim_input['length_cell'] + sim_input['radius_cell'])) & (
        (particle_data.loc[loc_species, 'xPos'] + temp_xyz_steps[loc_species, 0] - (sim_input['length_cell'] + sim_input['radius_cell']))**2 +
        (particle_data.loc[loc_species, 'yPos'] + temp_xyz_steps[loc_species, 1])**2 +
        (particle_data.loc[loc_species, 'zPos'] + temp_xyz_steps[loc_species, 2])**2 > sim_input['radius_cell']**2
    )

    # Combine all positions that violate the boundary conditions
    particle_data.loc[loc_species, 'pos_reject'] = reject_pos_left_part | reject_pos_cylinder_part | reject_pos_right_part


def change_states(particle_data, loc_state_changes, species, steptime, rng):
    """
    Move particles to their next state and draw when and where they go from there.

    Repeated until no switch is left within this step, with the time drawn for a
    new state added to what was left of the old one. The states are then exact at
    every simulation step, also if some last shorter than a step.
    """
    K = rate_matrix(species['#_states'], species['rates'])
    states = particle_data.loc[loc_state_changes, 'active_state'].to_numpy().astype(int)
    next_state = particle_data.loc[loc_state_changes, 'next_state'].to_numpy().astype(int)
    time_remaining = particle_data.loc[loc_state_changes, 'state_time_remaining'].to_numpy(float, copy=True)

    switching = np.flatnonzero(time_remaining < steptime)
    while len(switching) > 0:
        states[switching] = next_state[switching]
        next_state[switching], dwell_time = draw_transitions(states[switching], K, rng)
        time_remaining[switching] += dwell_time
        switching = switching[time_remaining[switching] < steptime]

    particle_data.loc[loc_state_changes, 'active_state'] = states
    particle_data.loc[loc_state_changes, 'active_diff_quot'] = np.array(species['diff_quot'])[states]
    particle_data.loc[loc_state_changes, 'next_state'] = next_state
    particle_data.loc[loc_state_changes, 'state_time_remaining'] = time_remaining
