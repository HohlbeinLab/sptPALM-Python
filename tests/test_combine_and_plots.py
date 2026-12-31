#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tests of combining movies and of the plots per copy number and per cell.
Run with:  python -m pytest tests     (or: python tests/test_combine_and_plots.py)
"""
import contextlib
import io
import os
import sys
import tempfile

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from skimage.io import imsave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from combine_analysed_data_sptPALM import combine_analysed_data_sptPALM
from helper_functions import randomize_label_image
from plot_combined_data_sptPALM import plot_stacked_diff_histo
from plot_single_cell_analysis_sptPALM import plot_tracks_in_cells
from set_parameters_sptPALM import set_parameters_sptPALM


def quiet(function, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args)


def make_parameters(folder, **settings):
    para = quiet(set_parameters_sptPALM)
    para.update({'data_dir': os.path.join(folder, ''), 'default_output_dir': '', 'dpi': 50, **settings})
    return para


def make_movie(number_tracks, locs_per_track):
    """Tracks are numbered from 0, as trackpy does."""
    ids = np.repeat(np.arange(number_tracks), locs_per_track)
    frames = np.tile(np.arange(locs_per_track), number_tracks) + ids * locs_per_track
    return {'tracks': pd.DataFrame({'x [µm]': ids * 1.0, 'y [µm]': 0.0, 'frame': frames, 'track_id': ids}),
            'scta_table': pd.DataFrame({'cell_id': [1]}),
            'diff_coeffs_filtered_list': pd.DataFrame({'diff_coeffs_filtered': np.ones(number_tracks)})}


def combine(numbers_of_tracks, condition_files):
    with tempfile.TemporaryDirectory() as folder:
        para = make_parameters(folder, condition_files=condition_files,
                               condition_names=[f'condition {i}' for i in range(len(condition_files))])
        movies = {i: make_movie(n, 3) for i, n in enumerate(numbers_of_tracks)}
        return quiet(combine_analysed_data_sptPALM, {'movies': movies, 'input_parameter': para}, para)[0]


def test_tracks_of_different_movies_stay_apart():
    combined = combine([4, 5, 6, 2], [[0, 1, 2], [3, 0]])
    for condition, expected in [(0, 4 + 5 + 6), (1, 2 + 4)]:
        lengths = combined['anaDDA_tracks'][condition].groupby('track_id').size()
        assert len(lengths) == expected, f'{len(lengths)} tracks instead of {expected}'
        assert (lengths == 3).all()


def test_a_movie_that_does_not_exist_is_refused():
    try:
        combine([4, 5], [[0, 2]])
    except ValueError as error:
        assert 'non-existing movie' in str(error)
    else:
        raise AssertionError('no error')


def test_copynumber_intervals_include_both_ends():
    copynumbers = [1, 99, 100, 101, 200, 201, 300, 301, 400]
    with tempfile.TemporaryDirectory() as folder:
        para = make_parameters(folder)
        data = {'input_parameter': para, '#_conditions': 1, 'condition_names': ['A'],
                'diff_data': {0: pd.DataFrame({'diff_coeffs_filtered': 1.0, 'copynumber': copynumbers})}}
        quiet(plot_stacked_diff_histo, data, para)
        counts = [sum(bar.get_height() for bar in ax.patches) for ax in plt.gcf().axes]
    plt.close('all')
    assert counts == [3, 2, 2, 2], counts


def test_each_track_is_drawn_once_in_the_colour_of_its_diffusion_coefficient():
    # Track k lies at x = 10 k pixels. Cell 1 has three tracks of different length, cell 2 has one.
    diffs = pd.DataFrame({'track_id': [0, 1, 2, 3], 'cell_id': [1, 1, 1, 2], 'diff_coeffs_filtered': [0.1, 0.8, 1.6, 2.4]})
    with tempfile.TemporaryDirectory() as folder:
        para = make_parameters(folder, fn_proc_brightfield='cells.tif', fn_locs='test.csv')
        imsave(os.path.join(folder, 'cells.tif'), np.zeros((60, 60), np.uint8), check_contrast=False)
        ids = np.repeat([0, 1, 2, 3], [5, 3, 4, 3])
        para['scta_tracks_csv'] = pd.DataFrame({'track_id': ids, 'cell_id': np.where(ids == 3, 2, 1),
                                                'x [µm]': 10 * ids * para['pixelsize'], 'y [µm]': np.arange(len(ids)) * para['pixelsize']})
        para['scta_table'] = pd.DataFrame({'cell_id': [1, 2], '#tracks (filtered for #tracks per cell)': [3, 1]})
        para['diff_coeffs_filtered_list'] = diffs
        quiet(plot_tracks_in_cells, para)
        lines = plt.gcf().axes[0].lines
        drawn = {int(round(line.get_xdata()[0] / 10)): (len(line.get_xdata()), line.get_color()) for line in lines}
    plt.close('all')
    assert len(lines) == 4 and sorted(drawn) == [0, 1, 2, 3], f'{len(lines)} lines, tracks {sorted(drawn)}'
    assert [drawn[k][0] for k in range(4)] == [5, 3, 4, 3]
    scale = para['plot_diff_hist_max'] * para['scta_vis_rangemax']
    for track_id, diff in zip(diffs['track_id'], diffs['diff_coeffs_filtered']):
        assert np.allclose(drawn[track_id][1], plt.get_cmap('hot', 1000)(diff / scale)), f'colour of track {track_id}'


def test_label_image_with_decimal_numbers():
    labels = np.array([[0, 1, 1], [2, 0, 5]])
    for dtype in (np.float32, np.uint16):
        shuffled = randomize_label_image(labels.astype(dtype))
        assert ((shuffled == 0) == (labels == 0)).all() and sorted(np.unique(shuffled)) == [0, 1, 2, 5]
        assert shuffled[0, 1] == shuffled[0, 2]


def test_default_conditions_can_be_combined():
    para = quiet(set_parameters_sptPALM)
    movies = [movie for condition in para['condition_files'] for movie in condition]
    assert sorted(movies) == list(range(len(para['fn_locs'])))


if __name__ == '__main__':
    for name, test in list(globals().items()):
        if name.startswith('test_'):
            test()
            print('passed:', name)
