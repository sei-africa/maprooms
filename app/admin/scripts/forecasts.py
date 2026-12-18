import os
import re
import shutil
import tempfile
from datetime import datetime

import pandas as pd
import xarray as xr
import yaml
from werkzeug.utils import secure_filename

from app.scripts._global import GLOBAL_CONFIG

PYCPT_FILE_PATTERNS = {
    'required': [
        r'^MME_deterministic_forecast_\d{4}\.nc$',
        r'^MME_forecast_prediction_error_variance_\d{4}\.nc$',
        r'^MME_probabilistic_forecast_\d{4}\.nc$',
        r'^obs\.nc$',
    ],
    'optional': [
        r'^MME_deterministic_hindcasts\.nc$',
        r'^MME_hindcast_prediction_error_variance\.nc$',
        r'^MME_probabilistic_hindcasts\.nc$',
        r'^MME_skill_scores\.nc$',
    ],
}
MONTH_PATTERN = r'(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)'
SEASON_TARGET_PATTERN = rf'(?:{MONTH_PATTERN})+'
WASS2S_VARIABLE_PATTERN = r'(?:PRCP|TEMP)'
VARIABLE_CODES = {'rainfall': 'PRCP', 'temperature': 'TEMP'}

def _wass2s_file_patterns(target_pattern):
    forecast_suffix = (
        rf'{WASS2S_VARIABLE_PATTERN}{target_pattern}_\d{{4}}\.nc'
    )
    return {
        'required': [
            rf'^Forecast_Det_{forecast_suffix}$',
            rf'^Forecast_Prob_{forecast_suffix}$',
            rf'^{WASS2S_VARIABLE_PATTERN}_predictand\.nc$',
        ],
        'optional': [],
    }

FORECAST_FILE_PATTERNS = {
    'seasonal': {
        'pycpt': PYCPT_FILE_PATTERNS,
        'wass2s': _wass2s_file_patterns(SEASON_TARGET_PATTERN),
    },
    'monthly': {
        'pycpt': PYCPT_FILE_PATTERNS,
        'wass2s': _wass2s_file_patterns(MONTH_PATTERN),
    },
    'tendays': {
        'required': [
            r'^PrecDaily\.nc$',
            r'^PrecExtreme\.nc$',
            r'^TavgDaily\.nc$',
            r'^TmaxDaily\.nc$',
            r'^TminDaily\.nc$',
        ],
        'optional': [
            r'^PrecDailyYrsPercentile\.nc$',
            r'^PrecHourly\.nc$',
            r'^TavgHourly\.nc$',
        ],
    },
}

class ForecastUploadError(Exception):
    def __init__(self, message_key):
        self.message_key = message_key
        super().__init__(message_key)

def _validate_forecast_files(files, forecast_type, source=None, variable=None):
    if forecast_type not in FORECAST_FILE_PATTERNS:
        return 'unknown_type'
    config = FORECAST_FILE_PATTERNS[forecast_type]
    if forecast_type in ('seasonal', 'monthly'):
        if source not in config:
            return 'invalid_source'
        if variable not in VARIABLE_CODES:
            return 'invalid_variable'
        config = config[source]
    if not files:
        return 'no_files'
    filenames = [secure_filename(upload.filename) for upload in files]
    if any(not name or name != upload.filename for name, upload in zip(filenames, files)):
        return 'invalid_files'
    if len(set(filenames)) != len(filenames):
        return 'duplicate_files'
    missing = [
        pattern for pattern in config['required']
        if not any(re.fullmatch(pattern, name) for name in filenames)
    ]
    allowed = config['required'] + config['optional']
    invalid = [
        name for name in filenames
        if not any(re.fullmatch(pattern, name) for pattern in allowed)
    ]
    if missing or invalid:
        return 'invalid_files'
    if source == 'wass2s':
        try:
            _wass2s_filename_metadata(filenames, forecast_type, variable)
        except ForecastUploadError as exc:
            return exc.message_key
    return None

def _stage_files(files, temporary_dir):
    filenames = []
    for upload in files:
        filename = secure_filename(upload.filename)
        upload.save(os.path.join(temporary_dir, filename))
        filenames.append(filename)
    return filenames

def _first_datetime(values):
    if getattr(values, 'ndim', 0) == 0:
        value = pd.Timestamp(values)
    else:
        value = pd.to_datetime(values).ravel()[0]
    if pd.isna(value):
        raise ForecastUploadError('invalid_metadata')
    return value

def _copy_staged_files(temporary_dir, destination, filenames):
    os.makedirs(destination, exist_ok=True)
    for filename in filenames:
        shutil.copy2(
            os.path.join(temporary_dir, filename),
            os.path.join(destination, filename),
        )

def _forecast_directory(forecast_type, source, variable):
    forecast_config = GLOBAL_CONFIG.get('forecast_data', {}).get(
        forecast_type, {}
    )
    source_config = forecast_config.get(source)
    if not isinstance(source_config, dict):
        raise ForecastUploadError('invalid_source')
    variable_config = source_config.get(variable)
    if not isinstance(variable_config, dict) or not variable_config.get('dir'):
        raise ForecastUploadError('invalid_variable')
    return variable_config['dir']

def _wass2s_filename_metadata(filenames, forecast_type, variable):
    variable_code = VARIABLE_CODES[variable]
    if (
        len(filenames) != 3
        or f'{variable_code}_predictand.nc' not in filenames
    ):
        raise ForecastUploadError('invalid_files')

    target_pattern = (
        SEASON_TARGET_PATTERN
        if forecast_type == 'seasonal'
        else MONTH_PATTERN
    )
    matches = {}
    for kind in ('Det', 'Prob'):
        filename_pattern = (
            rf'^Forecast_{kind}_'
            rf'(?P<variable>{WASS2S_VARIABLE_PATTERN})'
            rf'(?P<target>{target_pattern})_'
            rf'(?P<year>\d{{4}})\.nc$'
        )
        matches[kind] = next(
            (
                match
                for filename in filenames
                if (
                    match := re.fullmatch(filename_pattern, filename)
                )
            ),
            None,
        )

    deterministic = matches['Det']
    probabilistic = matches['Prob']
    if deterministic is None or probabilistic is None:
        raise ForecastUploadError('invalid_files')
    if deterministic.groupdict() != probabilistic.groupdict():
        raise ForecastUploadError('invalid_files')
    if deterministic.group('variable') != variable_code:
        raise ForecastUploadError('invalid_files')

    target = deterministic.group('target')
    target_months = re.findall(MONTH_PATTERN, target)
    if not target_months or ''.join(target_months) != target:
        raise ForecastUploadError('invalid_files')
    return {
        'forecast_year': deterministic.group('year'),
        'target_months': target_months,
    }

def _issued_month(value):
    if not value or not re.fullmatch(r'\d{4}-(?:0[1-9]|1[0-2])', value):
        raise ForecastUploadError('invalid_issued')
    try:
        return datetime.strptime(value, '%Y-%m')
    except ValueError as exc:
        raise ForecastUploadError('invalid_issued') from exc

def _pycpt_forecast_metadata(temporary_dir, filenames):
    deterministic_filename = next(
        (
            name
            for name in filenames
            if re.fullmatch(r'MME_deterministic_forecast_\d{4}\.nc', name)
        ),
        None,
    )
    if deterministic_filename is None:
        raise ForecastUploadError('invalid_files')

    try:
        deterministic_path = os.path.join(temporary_dir, deterministic_filename)
        with xr.open_dataarray(deterministic_path) as forecast:
            issued = _first_datetime(forecast.S.values)
            target_start = _first_datetime(forecast.Ti.values)
            target_end = _first_datetime(forecast.Tf.values)
    except ForecastUploadError:
        raise
    except Exception as exc:
        raise ForecastUploadError('invalid_metadata') from exc

    issued_year = issued.strftime('%Y')
    forecast_years = {
        match.group(1)
        for filename in filenames
        if (match := re.search(r'_(\d{4})\.nc$', filename))
    }
    if forecast_years != {issued_year}:
        raise ForecastUploadError('forecast_year_mismatch')

    return issued, target_start, target_end

def _save_pycpt_forecast(
    temporary_dir, filenames, forecast_type, variable
):
    issued, target_start, target_end = _pycpt_forecast_metadata(
        temporary_dir, filenames
    )
    if forecast_type == 'seasonal':
        target = f"{target_start.strftime('%b')}-{target_end.strftime('%b')}"
    else:
        target = target_start.strftime('%b')

    destination = os.path.join(
        _forecast_directory(forecast_type, 'pycpt', variable),
        issued.strftime('%Y'),
        issued.strftime('%b'),
        target,
    )
    _copy_staged_files(temporary_dir, destination, filenames)

def _save_wass2s_forecast(
    temporary_dir, filenames, forecast_type, variable, issued
):
    issued_month = _issued_month(issued)
    metadata = _wass2s_filename_metadata(
        filenames, forecast_type, variable
    )
    target_months = metadata['target_months']
    target = (
        f'{target_months[0]}-{target_months[-1]}'
        if forecast_type == 'seasonal'
        else target_months[0]
    )
    destination = os.path.join(
        _forecast_directory(forecast_type, 'wass2s', variable),
        issued_month.strftime('%Y'),
        issued_month.strftime('%b'),
        target,
    )
    _copy_staged_files(temporary_dir, destination, filenames)

def _save_forecast(
    temporary_dir, filenames, forecast_type, source, variable, issued=None
):
    if source == 'pycpt':
        _save_pycpt_forecast(
            temporary_dir, filenames, forecast_type, variable
        )
    elif source == 'wass2s':
        _save_wass2s_forecast(
            temporary_dir,
            filenames,
            forecast_type,
            variable,
            issued,
        )
    else:
        raise ForecastUploadError('invalid_source')

def _save_seasonal_forecast(
    temporary_dir, filenames, source, variable, issued=None
):
    _save_forecast(
        temporary_dir,
        filenames,
        'seasonal',
        source,
        variable,
        issued,
    )

def _save_monthly_forecast(
    temporary_dir, filenames, source, variable, issued=None
):
    _save_forecast(
        temporary_dir,
        filenames,
        'monthly',
        source,
        variable,
        issued,
    )

def _save_tendays_forecast(temporary_dir, filenames):
    daily_path = os.path.join(temporary_dir, 'PrecDaily.nc')
    try:
        with xr.open_dataset(daily_path) as dataset:
            issued_time = dataset.attrs['creation_date']
            issued_date = datetime.strptime(
                issued_time, '%a %b %d %H:%M:%S EAT %Y'
            ).strftime('%Y-%m-%d')
            start_date = dataset.time.isel(time=0).dt.strftime('%Y-%m-%d').item()
            end_date = dataset.time.isel(time=-1).dt.strftime('%Y-%m-%d').item()
            minlon = round(float(dataset.lon.min().values), 4)
            maxlon = round(float(dataset.lon.max().values), 4)
            minlat = round(float(dataset.lat.min().values), 4)
            maxlat = round(float(dataset.lat.max().values), 4)
            rlon = round(float(dataset.lon.values[1] - dataset.lon.values[0]), 4)
            rlat = round(float(dataset.lat.values[1] - dataset.lat.values[0]), 4)
    except Exception as exc:
        raise ForecastUploadError('invalid_metadata') from exc

    forecast_info = {
        'issued_date': issued_date,
        'start_date': start_date,
        'end_date': end_date,
        'spatial_resolution': {'lon': rlon, 'lat': rlat},
        'spatial_coverage': {
            'minlon': minlon,
            'maxlon': maxlon,
            'minlat': minlat,
            'maxlat': maxlat,
        },
    }
    destination = os.path.join(
        GLOBAL_CONFIG['forecast_data']['tendays']['dir'], issued_date
    )
    _copy_staged_files(temporary_dir, destination, filenames)
    with open(os.path.join(destination, 'info.yaml'), 'w', encoding='utf-8') as file:
        yaml.safe_dump(
            forecast_info,
            file,
            sort_keys=False,
            allow_unicode=True,
            default_flow_style=False,
        )

def saveForecastFiles(
    files,
    forecast_type,
    source=None,
    variable=None,
    issued=None,
):
    try:
        error = _validate_forecast_files(
            files, forecast_type, source, variable
        )
        if error:
            return {'status': 'error', 'message_key': error, 'files': []}

        with tempfile.TemporaryDirectory(prefix='maprooms-forecast-') as temporary_dir:
            filenames = _stage_files(files, temporary_dir)
            if forecast_type == 'seasonal':
                _save_seasonal_forecast(
                    temporary_dir,
                    filenames,
                    source,
                    variable,
                    issued,
                )
            elif forecast_type == 'monthly':
                _save_monthly_forecast(
                    temporary_dir,
                    filenames,
                    source,
                    variable,
                    issued,
                )
            elif forecast_type == 'tendays':
                _save_tendays_forecast(temporary_dir, filenames)

        return {
            'status': 'success',
            'message_key': 'upload_success',
            'files': filenames,
        }
    except ForecastUploadError as exc:
        return {'status': 'error', 'message_key': exc.message_key, 'files': []}
    except Exception:
        return {'status': 'error', 'message_key': 'upload_failed', 'files': []}
