from flask import (
    Blueprint,
    render_template,
    request,
    g,
    abort
)
import json

from app.auth.index import roles_required
from app.scripts._global import (
    GLOBAL_CONFIG,
    selected_language
)
from app.scripts.maproom_items import (
    load_navigation_items,
    load_maproom_page_text,
    _url_args_nav_path
)
from .scripts import *

admin_bp = Blueprint(
    'admin',
    __name__,
    template_folder='templates',
    static_folder='static',
    static_url_path='/static/admin',
)

def render_template_admin_page(admin_page):
    if 'lang_code' in request.args:
        selected_language(request.args['lang_code'])
    page_contorl = page_control_admin(admin_page)
    mapNav = load_navigation_items([admin_page])
    nav_path = ['admin', admin_page]
    pageText = load_maproom_page_text(nav_path, 'admin')
    pageText['admin_page'] = admin_page
    return render_template(
        f'{admin_page}.html',
        dataUser=g.current_user,
        langUser=GLOBAL_CONFIG['language'],
        metInfo = GLOBAL_CONFIG['metInfo'],
        dataInfo=g.dataInfoCoverage,
        mapNav=mapNav,
        pageText=pageText,
        pageCtrl=page_contorl,
        pageType='admin',
        urlArgs=_url_args_nav_path(nav_path)
    )

@admin_bp.route('/set_languages_admin')
def set_languages_admin():
    pages = {
        'upload-forecasts': upload_forecasts,
        'upload-stations': upload_stations,
        'edit-maprooms': edit_maprooms
    }
    view = pages.get(request.args.get('admin_page'))
    if view is None:
        abort(404)
    return view()

@admin_bp.route('/upload_forecasts')
@roles_required('admin', 'datau')
def upload_forecasts():
    return render_template_admin_page('upload-forecasts')

def _upload_forecast_files(forecast_type):
    has_source = forecast_type in ('seasonal', 'monthly')
    source = request.form.get('source') if has_source else None
    variable = request.form.get('variable') if has_source else None
    issued = request.form.get('issued') if source == 'wass2s' else None
    result = saveForecastFiles(
        request.files.getlist('files'),
        forecast_type,
        source=source,
        variable=variable,
        issued=issued,
    )
    message_key = result.pop('message_key')
    result['message'] = page_control_admin('upload-forecasts')['messages'][message_key]
    return json.dumps(result)

@admin_bp.route('/upload_seasonal_forecast', methods=['POST'])
@roles_required('admin', 'datau')
def upload_seasonal_forecast():
    return _upload_forecast_files('seasonal')

@admin_bp.route('/upload_tendays_forecast', methods=['POST'])
@roles_required('admin', 'datau')
def upload_tendays_forecast():
    return _upload_forecast_files('tendays')

@admin_bp.route('/upload_monthly_forecast', methods=['POST'])
@roles_required('admin', 'datau')
def upload_monthly_forecast():
    return _upload_forecast_files('monthly')

@admin_bp.route('/upload_stations')
@roles_required('admin', 'datau')
def upload_stations():
    return render_template_admin_page('upload-stations')

@admin_bp.route('/upload_station_observation', methods=['POST'])
@roles_required('admin', 'datau')
def upload_station_observation():
    result = saveStationObservationFile(request.files.get('file'))
    message_key = result.pop('message_key')
    result['message'] = page_control_admin('upload-stations')['messages'][message_key]
    return json.dumps(result)

@admin_bp.route('/edit_maprooms')
@roles_required('admin', 'editmaps')
def edit_maprooms():
    return render_template_admin_page('edit-maprooms')
