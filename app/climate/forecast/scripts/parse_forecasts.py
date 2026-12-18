import calendar
import os

from app.scripts.util import load_yaml_file


def _directory_names(path):
    return sorted(
        name
        for name in os.listdir(path)
        if os.path.isdir(os.path.join(path, name))
    )


def _target_months(target, short_months):
    months = target.split('-')
    if any(month not in short_months for month in months):
        raise ValueError(f'Invalid forecast target directory: {target}')
    return [short_months.index(month) for month in months]


def _default_target(targets, issued_month, temporal_resolution):
    short_months = list(calendar.month_abbr)[1:]
    issued_index = short_months.index(issued_month)
    valid_targets = []
    for target in targets:
        indices = _target_months(target, short_months)
        if temporal_resolution == 'monthly' and len(indices) != 1:
            continue
        if temporal_resolution == 'seasonal' and len(indices) < 2:
            continue
        lead = (indices[0] - issued_index) % 12
        duration = ((indices[-1] - indices[0]) % 12) + 1
        sort_key = (
            (lead, target)
            if temporal_resolution == 'monthly'
            else (duration, lead, target)
        )
        valid_targets.append((sort_key, target))

    if not valid_targets:
        raise ValueError(
            f'No valid {temporal_resolution} forecast target found.'
        )
    valid_targets.sort()
    return valid_targets[0][1]


def parse_forecast_dirs(fcst_dir, temporal_resolution):
    if temporal_resolution not in ('seasonal', 'monthly'):
        raise ValueError(
            f'Unknown forecast temporal resolution: {temporal_resolution}'
        )

    full_months = list(calendar.month_name)[1:]
    short_months = list(calendar.month_abbr)[1:]
    year_dirs = [
        year
        for year in _directory_names(fcst_dir)
        if year.isdigit() and len(year) == 4
    ]
    if not year_dirs:
        raise ValueError('No years directory found')

    out = {'years': year_dirs, 'forecast': {}}
    for year in year_dirs:
        year_path = os.path.join(fcst_dir, year)
        issued_dirs = [
            month
            for month in _directory_names(year_path)
            if month in short_months
        ]
        if not issued_dirs:
            raise ValueError(
                f'No {temporal_resolution} forecast found, year: {year}'
            )

        issued = [
            {
                'val': month,
                'text': full_months[short_months.index(month)],
            }
            for month in short_months
            if month in issued_dirs
        ]
        targets = {}
        for month in issued_dirs:
            issue_path = os.path.join(year_path, month)
            target_dirs = _directory_names(issue_path)
            if not target_dirs:
                raise ValueError(
                    f'No target directory found, issued month: {month}'
                )
            targets[month] = target_dirs

        out['forecast'][year] = {
            'issued': issued,
            'targets': targets,
        }

    latest_year = max(year_dirs, key=int)
    issued = out['forecast'][latest_year]['issued']
    latest_issued = max(
        (item['val'] for item in issued),
        key=short_months.index,
    )
    targets = out['forecast'][latest_year]['targets'][latest_issued]
    out['display'] = {
        'year': int(latest_year),
        'month': latest_issued,
        'target': _default_target(
            targets, latest_issued, temporal_resolution
        ),
    }
    return out


def parse_seasonal_forecast_dirs(fcst_dir):
    return parse_forecast_dirs(fcst_dir, 'seasonal')


def parse_monthly_forecast_dirs(fcst_dir):
    return parse_forecast_dirs(fcst_dir, 'monthly')


def parse_tendays_forecast_dirs(fcst_dir):
    issued_dirs = _directory_names(fcst_dir)
    if not issued_dirs:
        raise ValueError('No 10-days forecast found')

    info_path = os.path.join(fcst_dir, issued_dirs[-1], 'info.yaml')
    info = load_yaml_file(info_path)
    info_keys = ['spatial_resolution', 'spatial_coverage']
    info_var = {key: info[key] for key in info_keys}
    info_var['temporal_coverage'] = {
        'start': issued_dirs[0],
        'end': issued_dirs[-1],
    }
    return {'info': info_var, 'issued': issued_dirs}
