from flask import Blueprint, request, send_file, g, session, after_this_request
from flask import current_app as app
import json
import os
import io
from pypdf import PdfReader, PdfWriter
from app.scripts._colors import COLORS_MAPROOM
from app.scripts.subdivision import get_subdivisions_data
from app.scripts.colorbar import matplotlib_invalid_colors
from app.scripts.imagepng import raster_colorbar_imagePng
from .scripts.sqlite import getDataTemporalCoverage
from app.auth.index import login_required
from app.dst_api.scripts.util import response_download_file
from app.scripts.leaflet_download import (
    check_leaflet_data_access,
    get_leaflet_grid,
    create_leaflet_file
)

misc = Blueprint(
    'misc',
    __name__,
    static_folder='static',
    static_url_path='/static/misc',
)


@misc.before_app_request
def prepare_leaflet_download():
    if request.method != 'POST':
        return

    if 'download' not in request.args:
        return

    if not (request.endpoint or '').endswith('_map'):
        return

    if not session.get('logged_in'):
        return '', 401

    return _prepare_leaflet_download()


@login_required
def _prepare_leaflet_download():
    file_format = request.args['download']

    if file_format not in ['tif', 'nc']:
        return '', 400

    try:
        area = json.loads(request.args['area'])
        params = request.get_json()

        if not isinstance(area, dict) or not isinstance(params, dict):
            return '', 400

        check_leaflet_data_access(
            request.endpoint,
            params,
            g.current_user
        )

    except PermissionError:
        return '', 403
    except (KeyError, ValueError, TypeError):
        return '', 400

    g.leaflet_download = file_format
    g.leaflet_area = area
    g.leaflet_params = params.copy()

    after_this_request(send_leaflet_download)


def send_leaflet_download(response):
    if response.status_code != 200:
        return response

    result = response.get_json(force=True, silent=True)

    if not isinstance(result, dict) or result.get('status') != 0:
        return app.response_class(status=422)

    if 'leaflet_grid' not in g:
        return app.response_class(status=422)

    try:
        data = g.leaflet_grid
        out = result['data']
        params = g.leaflet_params

        data.setdefault('date', out.get('date', params.get('issued', '')))
        data.setdefault('longname', out['ckeys'].get('title', ''))
        data.setdefault('units', '')
        data.setdefault(
            'varid',
            params.get('parameter') or params.get('variable') or 'clim_var'
        )
        data['mapType'] = params.get('mapType', request.endpoint)

        bands = [
            get_leaflet_grid(
                data,
                g.leaflet_area,
                g.current_user
            )
        ]

        # forecast terciles
        if 'category' in data:
            category = dict(
                data,
                data=data['category'],
                varid='category',
                longname='0 Below, 1 Normal, 2 Above',
                units=''
            )
            bands.append(
                get_leaflet_grid(
                    category,
                    g.leaflet_area,
                    g.current_user
                )
            )

        file_format = g.leaflet_download

        out_data, mimetype = create_leaflet_file(
            bands, file_format
        )

        filename = f'leaflet_map.{file_format}'

        return response_download_file(
            out_data,
            filename,
            mimetype
        )

    except PermissionError:
        return app.response_class(status=403)
    except (KeyError, ValueError, TypeError, IndexError):
        return app.response_class(status=422)

@misc.route('/map_subdivisions_data')
def map_subdivisions_data():
    sub_data = get_subdivisions_data()
    return json.dumps(sub_data)

@misc.route('/maproom_colors')
def maproom_colors():
    return json.dumps(COLORS_MAPROOM)

@misc.route('/preview_user_colobar', methods=['POST'])
def preview_user_colobar():
    params = request.get_json()
    user_col = matplotlib_invalid_colors(
        params['color_cbar']
    )
    if user_col is not None:
        return json.dumps(
                {
                    'status': -1,
                    'colors': user_col
                }
            )

    cbar_png = raster_colorbar_imagePng(
        params['color_cbar']
    )
    return json.dumps(
            {
                'status': 0,
                'colors': cbar_png
            }
        )

@misc.route('/enso_system_alert')
def enso_system_alert():
    pdf_file = 'apcc_enso_alert_criteria.pdf'
    pdf_path = os.path.join(misc.root_path, 'static', 'pdfs', pdf_file)

    reader = PdfReader(pdf_path)
    writer = PdfWriter()

    for page in reader.pages:
        writer.add_page(page)

    # Custom browser tab title
    writer.add_metadata({
        '/Title': 'ENSO Alert System'
    })

    pdf_buffer = io.BytesIO()
    writer.write(pdf_buffer)
    pdf_buffer.seek(0)

    return send_file(
        pdf_buffer,
        mimetype='application/pdf',
        as_attachment=False,
        download_name='enso_system_alert.pdf'
    )

# @misc.route('/enso_system_alert')
# def enso_system_alert():
#     pdf_file = 'apcc_enso_alert_criteria.pdf'
#     pdf_path = os.path.join(misc.root_path, 'static', 'pdfs', pdf_file)
#     return send_file(
#         pdf_path,
#         mimetype='application/pdf',
#         as_attachment=False,
#         download_name='enso_system_alert.pdf'
#     )

@misc.route('/enso_temporal_coverage', methods=['POST'])
def enso_temporal_coverage():
    params = request.get_json()
    obj = getDataTemporalCoverage(params['table'], params['parent'])
    return json.dumps(obj)
