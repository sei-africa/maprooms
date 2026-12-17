import csv
import io
import os
import re
from datetime import datetime

from werkzeug.utils import secure_filename
from app.scripts._global import GLOBAL_CONFIG
from .cdtdata import read_cdt_stations_data

STATION_OBSERVATION_FILENAME = re.compile(
    r'^(precip|tmax|tmin|tmean|rhmin|rhmax|rhmean)_(\d{8})_(\d{8})\.csv$'
)

def _validate_station_observation_file(upload):
    if upload is None or not upload.filename:
        return 'no_file'
    filename = secure_filename(upload.filename)
    if not filename or filename != upload.filename:
        return 'invalid_filename'
    match = STATION_OBSERVATION_FILENAME.fullmatch(filename)
    if match is None:
        return 'invalid_filename'
    try:
        start_date = datetime.strptime(match.group(2), '%Y%m%d')
        end_date = datetime.strptime(match.group(3), '%Y%m%d')
    except ValueError:
        return 'invalid_dates'
    if start_date > end_date:
        return 'invalid_dates'
    return None

def _validate_cdt_station_data(upload):
    filename_match = STATION_OBSERVATION_FILENAME.fullmatch(upload.filename)
    filename_start = datetime.strptime(filename_match.group(2), '%Y%m%d')
    filename_end = datetime.strptime(filename_match.group(3), '%Y%m%d')

    try:
        stream = io.TextIOWrapper(upload.stream, encoding='utf-8-sig', newline='')
        try:
            station_data = read_cdt_stations_data(stream)
        finally:
            # Leave the original bytes available for upload.save().
            stream.detach()
            upload.stream.seek(0)
    except (ValueError, csv.Error, OSError):
        return 'invalid_cdt_format'

    dates = []
    for label in station_data['dates']:
        if len(label) != 8:
            return 'invalid_cdt_format'
        try:
            date = datetime.strptime(label, '%Y%m%d')
        except ValueError:
            return 'invalid_cdt_format'
        dates.append(date)

    if any(
        current <= previous
        for previous, current in zip(dates, dates[1:])
    ):
        return 'invalid_cdt_format'

    if dates[0] != filename_start or dates[-1] != filename_end:
        return 'date_range_mismatch'

    return None

def saveStationObservationFile(upload):
    try:
        error = _validate_station_observation_file(upload)
        if error:
            return {
                'status': 'error',
                'message_key': error,
                'file': None
            }
        error = _validate_cdt_station_data(upload)
        if error:
            return {
                'status': 'error',
                'message_key': error,
                'file': None
            }
        filename = secure_filename(upload.filename)
        stations_data = GLOBAL_CONFIG['stations_data']
        if isinstance(stations_data, dict):
            destination = stations_data['daily_dir']
        else:
            destination = stations_data
        os.makedirs(
            destination,
            exist_ok=True
        )
        upload.save(
            os.path.join(
                destination,
                filename
            )
        )
        return {
            'status': 'success',
            'message_key': 'upload_success',
            'file': filename
        }
    except Exception:
        return {
            'status': 'error',
            'message_key': 'upload_failed',
            'file': None
        }
