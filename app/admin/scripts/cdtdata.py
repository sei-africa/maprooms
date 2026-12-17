"""Read and write CDT station tables with optional elevation."""

import csv
from contextlib import nullcontext
from math import isfinite

import numpy as np


def _numbers(values, missval, *, observations=False):
    numbers = []
    for value in values:
        if value == missval or (observations and not value):
            numbers.append(np.nan)
        else:
            number = float(value)
            if not isfinite(number):
                raise ValueError('CDT numeric values must be finite')
            numbers.append(number)
    return np.asarray(numbers, dtype=float)


def read_cdt_stations_data(stn_file, sep=',', missval='-99'):
    """Read a path or text stream into a dictionary of CDT station data.

    IDs and dates remain strings. x, y and optional elv are numeric vectors.
    data is a dates-by-stations NumPy matrix. Missing numbers become NaN.
    """
    source = (nullcontext(stn_file) if hasattr(stn_file, 'read') else
              open(stn_file, encoding='utf-8-sig', newline=''))
    missval = str(missval)
    metadata = []
    dates = []
    observations = []
    with source as stream:
        for row in csv.reader(stream, delimiter=sep, strict=True):
            if len(row) < 2 or (metadata and len(row) != len(metadata[0]) + 1):
                raise ValueError('Inconsistent CDT station column count')
            label = row[0].strip()
            values = [value.strip() for value in row[1:]]
            if not label.isdecimal():
                if not label or dates or len(metadata) == 4:
                    raise ValueError('Invalid CDT metadata row')
                metadata.append(values)
                continue
            if len(metadata) not in (3, 4):
                raise ValueError('Expected three or four CDT metadata rows')
            dates.append(label)
            observations.append(_numbers(values, missval, observations=True))

    if not dates:
        raise ValueError('CDT station data must contain at least one observation row')
    ids = metadata[0]
    if not all(ids) or len(set(ids)) != len(ids):
        raise ValueError('CDT station IDs must be nonempty and unique')
    return {
        'id': ids,
        'x': _numbers(metadata[1], missval),
        'y': _numbers(metadata[2], missval),
        'elv': _numbers(metadata[3], missval) if len(metadata) == 4 else None,
        'dates': dates,
        'data': np.stack(observations),
    }


def write_cdt_stations_data(data, stn_file, na_strings='-99', sep=','):
    """Write CDT data to a path or text stream, accepting x/y or lon/lat."""
    ids = [str(value) for value in data['id']]
    dates = [str(value) for value in data['dates']]
    if not ids or not all(ids) or len(set(ids)) != len(ids):
        raise ValueError('CDT station IDs must be nonempty and unique')
    if not dates or not all(date.isdecimal() for date in dates):
        raise ValueError('Expected numeric CDT date strings')

    metadata = {
        'LON': data['x'] if 'x' in data else data['lon'],
        'LAT': data['y'] if 'y' in data else data['lat'],
    }
    if data.get('elv') is not None:
        metadata['ELV'] = data['elv']
    for key, values in metadata.items():
        vector = np.asarray(values, dtype=float)
        if vector.shape != (len(ids),) or np.isinf(vector).any():
            raise ValueError(f'Invalid CDT {key} vector')
        metadata[key] = vector
    observations = np.asarray(data['data'], dtype=float)
    if observations.shape != (len(dates), len(ids)) or np.isinf(observations).any():
        raise ValueError('Expected one CDT observation per date and station')

    def format_row(label, values):
        return [label] + [
            na_strings if np.isnan(value) else str(value).removesuffix('.0')
            for value in values
        ]

    target = (nullcontext(stn_file) if hasattr(stn_file, 'write') else
              open(stn_file, 'w', encoding='utf-8', newline=''))
    with target as stream:
        writer = csv.writer(stream, delimiter=sep, lineterminator='\n')
        writer.writerow(['ID', *ids])
        for label, values in metadata.items():
            writer.writerow(format_row(label, values))
        for date, values in zip(dates, observations):
            writer.writerow(format_row(date, values))
