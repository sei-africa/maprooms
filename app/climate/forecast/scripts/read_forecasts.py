import calendar
import os
from threading import RLock

import xarray as xr
from app.scripts._global import GLOBAL_CONFIG

xr.set_options(use_new_combine_kwarg_defaults=True)

# The netCDF4/HDF5 stack used by this application can segfault when Flask
# serves two forecast requests concurrently.  Keep access serialized and load
# each file into memory so no lazy reads escape the protected section.
_NETCDF_READ_LOCK = RLock()

PYCPT_FILENAMES = {
    'observation': 'obs.nc',
    'deterministic': 'MME_deterministic_forecast_{year}.nc',
    'prediction_error_variance': (
        'MME_forecast_prediction_error_variance_{year}.nc'
    ),
    'probabilistic': 'MME_probabilistic_forecast_{year}.nc',
}
WASS2S_VARIABLE_CODES = {
    'rainfall': 'PRCP',
    'temperature': 'TEMP',
}
WASS2S_PROBABILITY_CATEGORIES = {
    'PB': 1,
    'PN': 2,
    'PA': 3,
}


def _forecast_source(params):
    source = params.get('source', 'pycpt')
    if source not in ('pycpt', 'wass2s'):
        raise ValueError(f'Unknown forecast source: {source}')
    return source


def _wass2s_target_code(target):
    target_months = target.split('-')
    if len(target_months) == 1:
        return target_months[0]
    if len(target_months) not in (2, 3):
        raise ValueError(f'Invalid WASS2S forecast target: {target}')

    months = list(calendar.month_abbr)[1:]
    if any(month not in months for month in target_months):
        raise ValueError(f'Invalid WASS2S forecast target: {target}')
    if len(target_months) == 3:
        indices = [months.index(month) for month in target_months]
        if any((right - left) % 12 != 1 for left, right in zip(
            indices, indices[1:]
        )):
            raise ValueError(f'Invalid WASS2S forecast target: {target}')
        return ''.join(target_months)

    start = months.index(target_months[0])
    end = months.index(target_months[1])
    expanded = []
    index = start
    while True:
        expanded.append(months[index])
        if index == end:
            break
        index = (index + 1) % 12
        if len(expanded) > 12:
            raise ValueError(f'Invalid WASS2S forecast target: {target}')
    return ''.join(expanded)


def _forecast_filename(params, product):
    source = _forecast_source(params)
    if source == 'wass2s':
        try:
            variable = WASS2S_VARIABLE_CODES[params['variable']]
        except KeyError as exc:
            raise ValueError(
                f'Unknown WASS2S forecast variable: {params.get("variable")}'
            ) from exc
        target = _wass2s_target_code(params['target'])
        filenames = {
            'observation': f'{variable}_predictand.nc',
            'deterministic': (
                f'Forecast_Det_{variable}{target}_{params["year"]}.nc'
            ),
            'probabilistic': (
                f'Forecast_Prob_{variable}{target}_{params["year"]}.nc'
            ),
        }
        try:
            return filenames[product]
        except KeyError as exc:
            raise ValueError(
                f'WASS2S does not provide the forecast product: {product}'
            ) from exc

    try:
        pattern = PYCPT_FILENAMES[product]
    except KeyError as exc:
        raise ValueError(f'Unknown PyCPT forecast product: {product}') from exc
    return pattern.format(year=params['year'])

def _load_dataarray(path):
    with _NETCDF_READ_LOCK:
        data = xr.open_dataarray(path)
        try:
            data.load()
        finally:
            data.close()
    return data

def read_seasfcst_flexible_data(params):
    if _forecast_source(params) == 'wass2s':
        raise ValueError(
            'WASS2S does not provide prediction-error variance.'
        )
    obs = read_seasfcst_obs(params)
    mean = read_seasfcst_mean(params)
    var = read_seasfcst_var(params)
    fcst_ds = (
        xr.combine_by_coords(mean)
        .merge(xr.combine_by_coords(var))
    )
    return obs, fcst_ds

def read_seasfcst_flexible_point(params):
    obs_da, fcst_ds = read_seasfcst_flexible_data(params)
    obs, fcst = _get_point_data(
        obs_da, fcst_ds, params['pointsList'][0]
    )
    return obs, fcst


def read_seasfcst_obs_point(params):
    obs = read_seasfcst_obs(params)
    return _get_point_observation(obs, params['pointsList'][0])

def read_seasfcst_anomaly_data(params):
    obs = read_seasfcst_obs(params)
    mean = read_seasfcst_mean(params)
    obs_mean = obs.mean(dim='T')
    return mean - obs_mean

def read_seasfcst_obs(params):
    fcst_path = _get_seasfcst_path(params)
    obs_file = _forecast_filename(params, 'observation')
    obs_path = os.path.join(fcst_path, obs_file)
    if not os.path.exists(obs_path):
        raise ValueError(f'Observation file "{obs_file}" not found.')
    return _load_dataarray(obs_path)

def read_seasfcst_mean(params):
    fcst_path = _get_seasfcst_path(params)
    mean_file = _forecast_filename(params, 'deterministic')
    mean_path = os.path.join(fcst_path, mean_file)
    if not os.path.exists(mean_path):
        raise ValueError(
            f'Deterministic forecast file {mean_file} not found.'
        )
    return _load_dataarray(mean_path)

def read_seasfcst_var(params):
    if _forecast_source(params) == 'wass2s':
        raise ValueError(
            'WASS2S does not provide prediction-error variance.'
        )
    fcst_path = _get_seasfcst_path(params)
    var_file = _forecast_filename(params, 'prediction_error_variance')
    var_path = os.path.join(fcst_path, var_file)
    if not os.path.exists(var_path):
        raise ValueError(
            f'Forecast prediction error variance file {var_file} not found.'
        )
    return _load_dataarray(var_path)

def read_seasfcst_proba(params):
    fcst_path = _get_seasfcst_path(params)
    proba_file = _forecast_filename(params, 'probabilistic')
    proba_path = os.path.join(fcst_path, proba_file)
    if not os.path.exists(proba_path):
        raise ValueError(
            f'Probabilistic_forecast file {proba_file} not found.'
        )
    probability = _load_dataarray(proba_path)
    if _forecast_source(params) == 'wass2s':
        if 'probability' not in probability.dims:
            raise ValueError(
                'The WASS2S probability dimension was not found.'
            )
        categories = list(WASS2S_PROBABILITY_CATEGORIES)
        available = probability['probability'].values.tolist()
        if any(category not in available for category in categories):
            raise ValueError(
                'WASS2S probabilities must contain PB, PN and PA.'
            )
        probability = (
            probability.sel(probability=categories)
            .rename({'probability': 'C'})
            .assign_coords(
                C=[WASS2S_PROBABILITY_CATEGORIES[key] for key in categories]
            )
            * 100
        )
    return probability

def get_seasfcst_times(params):
    mean = read_seasfcst_mean(params)
    return {
        'time': _get_seasfcst_time(mean['T']),
        'start': _get_seasfcst_time(mean.Ti),
        'end': _get_seasfcst_time(mean.Tf),
        'issued': _get_seasfcst_time(mean.S)
    }

def _get_seasfcst_path(params):
    temporal_resolution = params.get('temporalRes', 'seasonal')
    source = _forecast_source(params)
    try:
        fcst_dir = GLOBAL_CONFIG['forecast_data'][temporal_resolution][
            source
        ][params['variable']]['dir']
    except KeyError as exc:
        raise ValueError(
            'Unknown forecast combination: '
            f'{temporal_resolution}/{source}/{params.get("variable")}'
        ) from exc
    return os.path.join(
        fcst_dir,
        str(params['year']),
        params['issued'],
        params['target']
    )

def _get_seasfcst_time(time):
    tmp = time.values
    tmp = tmp.astype('datetime64[D]')[0]
    return tmp.astype(str).item()

def _get_point_data(obs_da, fcst_ds, loc):
    obs = _get_point_observation(obs_da, loc)
    fcst = fcst_ds.sel(
        X=float(loc['lon']),
        Y=float(loc['lat']),
        method='nearest'
    )
    return obs, fcst


def _get_point_observation(obs_da, loc):
    return obs_da.sel(
        X=float(loc['lon']),
        Y=float(loc['lat']),
        method='nearest'
    )
