import os

from app.scripts._global import GLOBAL_CONFIG
from app.scripts.util import load_yaml_file

from .parse_forecasts import (
    parse_forecast_dirs,
    parse_tendays_forecast_dirs,
)
from .read_forecasts import (
    _forecast_filename,
    _load_dataarray,
)


def _forecast_config(temporal_resolution, source, variable):
    try:
        return GLOBAL_CONFIG['forecast_data'][temporal_resolution][source][
            variable
        ]
    except KeyError as exc:
        raise ValueError(
            'Unknown forecast combination: '
            f'{temporal_resolution}/{source}/{variable}'
        ) from exc


def get_forecast_info(temporal_resolution, variable, source='pycpt'):
    forecast_data = _forecast_config(
        temporal_resolution, source, variable
    )
    forecast_dir = forecast_data['dir']
    if not os.path.exists(forecast_dir):
        return {
            'status': -1,
            'message': (
                f'No {source} {variable} {temporal_resolution} '
                'forecast found.'
            ),
        }

    try:
        forecast = parse_forecast_dirs(
            forecast_dir, temporal_resolution
        )
        forecast['resolution'] = _get_forecast_spatial_resolution(
            forecast['display'],
            forecast_data,
            temporal_resolution,
            source,
            variable,
        )
        forecast['source'] = source
        return {'status': 0, 'data': forecast}
    except Exception as exc:
        return {'status': -1, 'message': str(exc)}


def get_seasonal_forecast_info(variable, source='pycpt'):
    return get_forecast_info('seasonal', variable, source)


def get_monthly_forecast_info(variable, source='pycpt'):
    return get_forecast_info('monthly', variable, source)


def _get_forecast_spatial_resolution(
    forecast_parameters,
    forecast_data,
    temporal_resolution,
    source,
    variable,
):
    params = {
        'temporalRes': temporal_resolution,
        'source': source,
        'variable': variable,
        'year': str(forecast_parameters['year']),
        'issued': forecast_parameters['month'],
        'target': forecast_parameters['target'],
    }
    forecast_dir = os.path.join(
        forecast_data['dir'],
        params['year'],
        params['issued'],
        params['target'],
    )
    filename = _forecast_filename(params, 'deterministic')
    path = os.path.join(forecast_dir, filename)
    if not os.path.exists(path):
        raise ValueError(
            f'Deterministic forecast file {filename} not found.'
        )

    forecast = _load_dataarray(path)
    longitude = forecast[forecast_data['lon']].values
    latitude = forecast[forecast_data['lat']].values
    if len(longitude) < 2 or len(latitude) < 2:
        raise ValueError(
            'The forecast grid must contain at least two coordinates '
            'in each spatial dimension.'
        )
    return {
        'lon': abs(float(longitude[1] - longitude[0])),
        'lat': abs(float(latitude[1] - latitude[0])),
    }


def get_tendays_forecast_info():
    forecast_dir = GLOBAL_CONFIG['forecast_data']['tendays']['dir']
    try:
        forecast = parse_tendays_forecast_dirs(forecast_dir)
        return {'status': 0, 'data': forecast}
    except Exception as exc:
        return {'status': -1, 'message': str(exc)}


def get_tendays_forecast_target(date):
    forecast_dir = GLOBAL_CONFIG['forecast_data']['tendays']['dir']
    info_path = os.path.join(forecast_dir, date, 'info.yaml')
    if not os.path.exists(info_path):
        return {
            'status': -1,
            'message': 'Ten-days forecast information not found.',
        }

    info = load_yaml_file(info_path)
    target = {
        'start': info['start_date'],
        'end': info['end_date'],
    }
    return {'status': 0, 'data': target}
